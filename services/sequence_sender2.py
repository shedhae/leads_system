"""
Sequence Sender Service — IMAP / SMTP + Celery

Drop-in alternative to sequence_sender_service.py for users who cannot use
Postmark (e.g. pending domain validation).  The outbound transport and the
reply-detection mechanism are replaced; every other piece of business logic
(DB writes, sequence state machine, Agent 4 response generation) is identical.

Transport changes vs the Postmark version
──────────────────────────────────────────
  Postmark (original)          │  IMAP / SMTP (this file)
  ─────────────────────────────┼──────────────────────────────────────────────
  HTTP POST to Postmark API    │  smtplib STARTTLS / SSL send
  Postmark inbound webhook     │  IMAP UNSEEN poll (Celery beat every N sec)
  Postmark Message-ID header   │  RFC 5322 Message-ID set in MIME envelope
  Postmark metadata fields     │  not needed — we look up by Message-ID from DB

Seven-step reply pipeline (called for every IMAP reply that matches a sent email):
  1. Find original email via In-Reply-To header → locate contact
  2. Find the active (or interrupted) sequence
  3. Save reply → email_replies table
  4. sequence.status = "interrupted"
  5. Cancel pending emails (status → "failed")
  6. Call Agent 4 generate_reply_response()
  7. Generate response + send immediately via SMTP

Entry points:
  start_sequence(sequence_id)       called by API — same signature as original
  poll_imap_replies()               Celery beat task — replaces webhook
  send_email_task(email_id)         Celery task — sends one email via SMTP
  send_response_email_task(email_id)Celery task — sends Agent 4 response via SMTP
  process_reply(imap_message)       processes one parsed IMAP reply end-to-end

Required .env additions:
  SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS, SMTP_USE_STARTTLS
  IMAP_HOST, IMAP_PORT, IMAP_USER, IMAP_PASS
  IMAP_MAILBOX (default "INBOX"), IMAP_POLL_INTERVAL (default "120")
"""

from __future__ import annotations

import imaplib
import logging
import os
import smtplib
import ssl
import sys
import uuid
from datetime import datetime, timedelta, timezone
from email import message_from_bytes
from email.header import decode_header as _decode_header
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional

# Ensure project root is on sys.path regardless of Celery working directory
_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from celery import Celery
from sqlalchemy.exc import IntegrityError

from agents.agent4_copywriter import generate_reply_response
from config.config import settings
from db.Crud.email_reply import create_email_reply, reply_exists
from db.database import SessionLocal
from db.models.campaign import Campaign as CampaignModel
from db.models.company import Company as CompanyModel
from db.models.contact import Contact as ContactModel
from db.models.email import Email as EmailModel, EmailStatus
from db.models.email_reply import EmailReply as EmailReplyModel
from db.models.sequence import Sequence as SequenceModel
from services.audit_log import audit
from services.output_guard import scrub_outbound_email

logger = logging.getLogger(__name__)

# ═══════════════════════════════════════════════════════════════════════════════
# CELERY APP
# ═══════════════════════════════════════════════════════════════════════════════

celery_app = Celery(
    "sequence_sender2",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    beat_schedule={
        "poll-imap-for-replies": {
            "task": "sequence_sender2.poll_imap_replies",
            "schedule": float(settings.IMAP_POLL_INTERVAL),
        },
        "cleanup-stuck-emails": {
            "task": "sequence_sender2.cleanup_stuck_emails",
            "schedule": 600.0,  # every 10 minutes
        },
    },
)


# ═══════════════════════════════════════════════════════════════════════════════
# SMTP — outbound sending
# ═══════════════════════════════════════════════════════════════════════════════

def _send_via_smtp(
    to: str,
    subject: str,
    body: str,
    message_id: str,
    in_reply_to: Optional[str] = None,
) -> bool:
    """
    Send a single email via SMTP (STARTTLS on port 587 or direct SSL on 465).

    Sets the RFC 5322 Message-ID header (for future In-Reply-To matching) and
    optionally In-Reply-To + References (for conversation threading).

    Returns True on success, False on any error.
    """
    msg = MIMEMultipart("alternative")
    msg["From"]       = settings.SENDER_EMAIL
    msg["To"]         = to
    msg["Subject"]    = subject
    msg["Message-ID"] = message_id
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"]  = in_reply_to   # some clients need this for threading

    # Attach both plain-text and HTML parts — clients pick the best one
    msg.attach(MIMEText(body, "plain", "utf-8"))
    msg.attach(MIMEText(body, "html",  "utf-8"))

    host = settings.SMTP_HOST
    port = int(settings.SMTP_PORT)
    use_starttls = settings.SMTP_USE_STARTTLS.lower() in ("true", "1", "yes")

    try:
        context = ssl.create_default_context()
        context.minimum_version = ssl.TLSVersion.TLSv1_2

        if use_starttls:
            # Port 587: plain connect → EHLO → STARTTLS → login → send
            with smtplib.SMTP(host, port, timeout=30) as server:
                server.ehlo()
                server.starttls(context=context)
                server.ehlo()
                server.login(settings.SMTP_USER, settings.SMTP_PASS)
                server.sendmail(settings.SENDER_EMAIL, [to], msg.as_string())
        else:
            # Port 465: direct SSL from the start
            with smtplib.SMTP_SSL(host, port, context=context, timeout=30) as server:
                server.login(settings.SMTP_USER, settings.SMTP_PASS)
                server.sendmail(settings.SENDER_EMAIL, [to], msg.as_string())

        return True

    except smtplib.SMTPAuthenticationError as exc:
        logger.error("SMTP authentication failed for %s: %s", to, exc)
        return False
    except smtplib.SMTPRecipientsRefused as exc:
        logger.error("SMTP recipient refused %s: %s", to, exc)
        return False
    except Exception as exc:
        logger.error("SMTP send failed to %s: %s", to, exc)
        return False


# ═══════════════════════════════════════════════════════════════════════════════
# IMAP — reply polling helpers
# ═══════════════════════════════════════════════════════════════════════════════

def _decode_header_value(raw: Optional[str]) -> str:
    """Decode an RFC 2047 encoded header value (e.g. =?utf-8?q?...?=)."""
    if not raw:
        return ""
    parts = []
    for part, charset in _decode_header(raw):
        if isinstance(part, bytes):
            parts.append(part.decode(charset or "utf-8", errors="replace"))
        else:
            parts.append(part)
    return "".join(parts)


def _decode_part(part) -> str:
    charset = part.get_content_charset() or "utf-8"
    payload = part.get_payload(decode=True) or b""
    return payload.decode(charset, errors="replace")


def _extract_text_body(msg) -> str:
    """Walk a parsed email.message.Message and return the best plain-text body."""
    plain = ""
    html  = ""

    if not msg.is_multipart():
        text = _decode_part(msg)
        if msg.get_content_type() == "text/plain":
            return text
        return text  # HTML fallback for single-part

    for part in msg.walk():
        if "attachment" in str(part.get("Content-Disposition", "")):
            continue
        ct = part.get_content_type()
        if ct == "text/plain" and not plain:
            plain = _decode_part(part)
        elif ct == "text/html" and not html:
            html = _decode_part(part)

    return plain or html


def _normalize_mid(raw: str) -> str:
    """Normalize a Message-ID to canonical <local@domain> form.

    Gmail and Outlook sometimes strip angle brackets from In-Reply-To headers
    before delivery. Normalizing ensures the DB lookup always succeeds regardless
    of which form the client sends.
    """
    s = raw.strip()
    if s and not s.startswith("<"):
        s = f"<{s}>"
    if s and not s.endswith(">"):
        s = f"{s}>"
    return s


def _reopen_as_unseen(uid: bytes) -> None:
    """Re-mark an IMAP message as UNSEEN so the next poll retries it.

    Called when process_reply fails with a non-benign error — prevents the
    reply from being silently lost because _fetch_unseen_messages already
    marked it SEEN before processing started.
    """
    try:
        mail = _open_imap()
        mail.store(uid, "-FLAGS", "\\Seen")
        mail.logout()
    except Exception as exc:
        logger.error("Failed to re-mark uid=%s as UNSEEN: %s", uid, exc)


def _open_imap() -> imaplib.IMAP4_SSL:
    """Open and authenticate an IMAP4_SSL connection."""
    mail = imaplib.IMAP4_SSL(settings.IMAP_HOST, int(settings.IMAP_PORT))
    mail.login(settings.IMAP_USER, settings.IMAP_PASS)
    mail.select(settings.IMAP_MAILBOX)
    return mail


def _fetch_unseen_messages() -> list[dict]:
    """
    Connect via IMAP, fetch all UNSEEN messages, parse them into dicts,
    mark each as SEEN, and return the list.

    Each dict has:
        uid         bytes — IMAP sequence number (used to mark SEEN)
        from_addr   str
        subject     str
        message_id  str — the client's SMTP Message-ID (our thread_id)
        in_reply_to str — matches our sent EmailModel.message_id
        body        str — best available plain-text body
    """
    results = []
    try:
        mail = _open_imap()

        _, data = mail.search(None, "UNSEEN")
        uids = data[0].split() if data and data[0] else []

        for uid in uids:
            try:
                _, msg_data = mail.fetch(uid, "(RFC822)")
                if not msg_data or not msg_data[0]:
                    continue
                raw_bytes = msg_data[0][1]
                parsed = message_from_bytes(raw_bytes)

                results.append({
                    "uid":         uid,
                    "from_addr":   _decode_header_value(parsed.get("From", "")),
                    "subject":     _decode_header_value(parsed.get("Subject", "")),
                    "message_id":  (parsed.get("Message-ID") or "").strip(),
                    "in_reply_to": (parsed.get("In-Reply-To") or "").strip(),
                    "body":        _extract_text_body(parsed),
                })

                # Mark SEEN so we don't process it again next poll
                mail.store(uid, "+FLAGS", "\\Seen")

            except Exception as exc:
                logger.error("Error parsing IMAP message uid=%s: %s", uid, exc)

        mail.logout()

    except imaplib.IMAP4.error as exc:
        logger.error("IMAP connection/auth error: %s", exc)
    except Exception as exc:
        logger.error("Unexpected IMAP error: %s", exc)

    return results


# ═══════════════════════════════════════════════════════════════════════════════
# start_sequence — called by API (identical logic to original)
# ═══════════════════════════════════════════════════════════════════════════════

def start_sequence(sequence_id: int) -> dict:
    """
    Activate a draft sequence and schedule its emails via Celery ETA tasks.

    Returns:
        {"ok": True,  "sequence_id": ..., "emails_scheduled": N}
        {"ok": False, "error": "<reason>"}
    """
    db = SessionLocal()
    try:
        seq = db.query(SequenceModel).filter(SequenceModel.id == sequence_id).first()
        if not seq:
            return {"ok": False, "error": "sequence_not_found"}
        if seq.status != "validated":
            return {"ok": False, "error": f"sequence_not_validated_status_{seq.status}"}

        emails = (
            db.query(EmailModel)
            .filter(EmailModel.sequence_id == sequence_id)
            .order_by(EmailModel.delay_days.asc())
            .all()
        )
        if not emails:
            return {"ok": False, "error": "no_emails_in_sequence"}

        now = datetime.now(timezone.utc)
        seq.status     = "active"
        seq.started_at = now
        seq.updated_at = now

        for email in emails:
            email.scheduled_at = now + timedelta(days=email.delay_days)
            email.updated_at   = now

        db.commit()

        for email in emails:
            send_email_task.apply_async(args=[email.id], eta=email.scheduled_at)
            logger.info(
                "Queued email_id=%d (seq=%d) — ETA %s",
                email.id, sequence_id, email.scheduled_at.isoformat(),
            )

        return {"ok": True, "sequence_id": sequence_id, "emails_scheduled": len(emails)}

    finally:
        db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# send_email_task — Celery task (SMTP transport)
# ═══════════════════════════════════════════════════════════════════════════════

def _load_send_context(email_id: int, db):
    """Load email, sequence, and contact for a send task. Returns (email, seq, contact, error_key)."""
    email = db.query(EmailModel).filter(EmailModel.id == email_id).first()
    if not email:
        return None, None, None, "email_not_found"
    seq = db.query(SequenceModel).filter(SequenceModel.id == email.sequence_id).first()
    if not seq:
        return email, None, None, "sequence_not_found"
    contact = db.query(ContactModel).filter(ContactModel.id_contact == seq.contact_id).first()
    if not contact or not contact.mail_address:
        return email, seq, None, "contact_email_missing"
    return email, seq, contact, None


def _check_send_order(email_id: int, seq_id: int, db) -> tuple[int | None, str | None]:
    """Return (my_index, error_key). 'prev_not_sent' means caller should raise retry."""
    all_emails = (
        db.query(EmailModel)
        .filter(EmailModel.sequence_id == seq_id)
        .order_by(EmailModel.delay_days.asc())
        .all()
    )
    my_index = next((i for i, e in enumerate(all_emails) if e.id == email_id), None)
    if my_index is None:
        return None, "email_index_error"
    if my_index > 0:
        prev = all_emails[my_index - 1]
        if prev.status not in {"sent", "opened", "clicked", "replied"}:
            return my_index, "prev_not_sent"
    return my_index, None


def _apply_send_success(email, contact, seq, my_index: int, all_count: int, message_id: str, db) -> bool:
    """Persist sent state, update contact/sequence, return True if sequence completed."""
    now = datetime.now(timezone.utc)
    email.status        = "sent"
    email.sent_at       = now
    email.message_id    = message_id
    email.is_processing = False
    email.updated_at    = now
    seq.updated_at      = now

    if my_index == 0 and contact.status == "pending":
        contact.status     = "contacted"
        contact.updated_at = now

    completed = (my_index == all_count - 1)
    if completed:
        seq.status       = "completed"
        seq.completed_at = now
        logger.info("Sequence %d completed after last email", seq.id)

    db.commit()
    return completed


def _handle_smtp_failure(task_self, email, db) -> dict:
    """Release is_processing lock, retry with backoff, or mark permanently failed."""
    now = datetime.now(timezone.utc)
    email.is_processing = False
    email.updated_at    = now
    db.commit()

    if task_self.request.retries < task_self.max_retries:
        raise task_self.retry(countdown=60 * (2 ** task_self.request.retries))

    email.status     = "failed"
    email.updated_at = datetime.now(timezone.utc)
    db.commit()
    logger.error("email_id=%d permanently failed after %d attempts", email.id, email.attempts)
    return {"ok": False, "error": "max_retries_exceeded"}


@celery_app.task(
    bind=True,
    max_retries=3,
    name="sequence_sender2.send_email_task",
)
def send_email_task(self, email_id: int) -> dict:
    """
    Send a single sequence email via SMTP.

    Safety checks:
      - sequence must be "active"
      - email must not already be processing
      - previous email in sequence must be sent first

    Retry logic:
      - SMTP failure → exponential backoff (60 s → 120 s → 240 s), max 3 attempts
      - Previous email not yet sent → retry every 30 min for up to 24 h (48 retries)
    """
    db = SessionLocal()
    try:
        email, seq, contact, load_err = _load_send_context(email_id, db)
        if load_err:
            logger.error("send_email_task load error=%s email_id=%d", load_err, email_id)
            return {"ok": False, "error": load_err}

        if seq.status != "active":
            logger.info("Skipping email_id=%d — sequence %d is '%s'", email_id, seq.id, seq.status)
            return {"ok": False, "skipped": True, "reason": f"sequence_{seq.status}"}

        if email.is_processing:
            logger.warning("email_id=%d is already being processed", email_id)
            return {"ok": False, "skipped": True, "reason": "already_processing"}

        my_index, order_err = _check_send_order(email_id, seq.id, db)
        if order_err == "email_index_error":
            return {"ok": False, "error": "email_index_error"}
        if order_err == "prev_not_sent":
            raise self.retry(countdown=1800, max_retries=48)

        now = datetime.now(timezone.utc)
        email.is_processing   = True
        email.last_attempt_at = now
        email.attempts       += 1
        email.updated_at      = now
        db.commit()

        # LLM05 — scrub the drip email at the SMTP boundary too. Drip bodies
        # come from Agent 4 generation at sequence creation time but the admin
        # may have edited them via PATCH /emails/{id}. Fail closed if the
        # final bytes contain leaks or credentials.
        scrub = scrub_outbound_email(email.subject, email.body, context="drip_send")
        if scrub.block_send:
            email.status        = EmailStatus.FAILED
            email.is_processing = False
            email.updated_at    = datetime.now(timezone.utc)
            db.commit()
            audit(
                "drip_send_blocked_by_scrubber",
                email_id=email_id,
                sequence_id=seq.id,
                issue_count=len(scrub.issues),
            )
            logger.error(
                "Drip email send blocked by output scrubber — email_id=%d, issues=%d",
                email_id, len(scrub.issues),
            )
            return {"ok": False, "error": "blocked_by_output_scrubber"}

        # Drip-sequence emails are standalone — In-Reply-To intentionally omitted.
        # It is only set in send_response_email_task (Agent 4 replies).
        sender_domain = settings.SENDER_EMAIL.split("@")[-1]
        message_id    = f"<{uuid.uuid4().hex}@{sender_domain}>"
        all_count     = db.query(EmailModel).filter(EmailModel.sequence_id == seq.id).count()

        success = _send_via_smtp(
            to=contact.mail_address,
            subject=scrub.subject,
            body=scrub.body,
            message_id=message_id,
            in_reply_to=None,
        )

        if success:
            completed = _apply_send_success(email, contact, seq, my_index, all_count, message_id, db)
            if completed:
                try:
                    from agents.agent5_analyzer import refresh_launched_campaign_metrics
                    refresh_launched_campaign_metrics()
                except Exception as exc:
                    logger.warning("Metrics refresh failed: %s", str(exc)[:200])
            logger.info("Sent email_id=%d → %s (seq=%d)", email_id, contact.mail_address, seq.id)
            return {"ok": True, "email_id": email_id, "message_id": message_id}

        return _handle_smtp_failure(self, email, db)

    finally:
        db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# handle_imap_reply — core reply processing (replaces handle_reply_webhook)
# ═══════════════════════════════════════════════════════════════════════════════

def handle_imap_reply(imap_msg: dict) -> dict:
    """
    Process a single inbound reply that was fetched via IMAP.

    Steps 1-5 of the 7-step pipeline:
      1. Use In-Reply-To to find the original sent email → locate contact
      2. Locate the active/interrupted sequence
      3. Save reply → email_replies table
      4. sequence.status = "interrupted"
      5. Cancel all remaining pending emails in the sequence

    Args:
        imap_msg: dict produced by _fetch_unseen_messages()
            {from_addr, subject, message_id, in_reply_to, body}

    Returns:
        {"ok": True,  "reply_id": ..., "sequence_id": ..., "original_email_id": ...}
        {"ok": False, "error": "<reason>"}
    """
    # Normalize In-Reply-To: Gmail/Outlook sometimes strip angle brackets
    in_reply_to = _normalize_mid(imap_msg.get("in_reply_to", ""))
    from_addr   = imap_msg.get("from_addr", "").strip()
    subject     = imap_msg.get("subject", "").strip()
    body        = imap_msg.get("body", "").strip()
    thread_id   = imap_msg.get("message_id", "").strip()  # client's SMTP Message-ID

    if not in_reply_to or in_reply_to == "<>":
        logger.debug("IMAP message from %s has no In-Reply-To — skipping", from_addr)
        return {"ok": False, "skipped": True, "reason": "no_in_reply_to"}

    # Fast deduplication check before opening a DB session
    if thread_id and reply_exists(thread_id):
        logger.info("Duplicate reply thread_id=%s — skipping", thread_id)
        return {"ok": False, "skipped": True, "reason": "duplicate"}

    db = SessionLocal()
    try:
        # Step 1 — look up by normalized Message-ID, then fall back to bare form
        original_email = (
            db.query(EmailModel)
            .filter(EmailModel.message_id == in_reply_to)
            .first()
        )
        if not original_email:
            # Defensive: stored value might be without brackets
            bare = in_reply_to.strip("<>")
            original_email = (
                db.query(EmailModel)
                .filter(EmailModel.message_id == bare)
                .first()
            )
        if not original_email:
            logger.debug(
                "No sent email with message_id=%s (from=%s) — not our sequence",
                in_reply_to, from_addr,
            )
            return {"ok": False, "error": "original_email_not_found"}

        # Step 2 — find the sequence
        seq = db.query(SequenceModel).filter(
            SequenceModel.id == original_email.sequence_id
        ).first()
        if not seq:
            return {"ok": False, "error": "sequence_not_found"}

        # Optional: validate that the From address matches the expected contact
        contact = db.query(ContactModel).filter(
            ContactModel.id_contact == seq.contact_id
        ).first()
        if contact and contact.mail_address:
            # Extract bare address from "Name <addr>" format
            bare_from = from_addr.split("<")[-1].rstrip(">").strip().lower()
            if contact.mail_address.lower() != bare_from:
                logger.warning(
                    "Reply From=%s doesn't match contact %s — "
                    "processing anyway (could be alias)",
                    from_addr, contact.mail_address,
                )

        now = datetime.now(timezone.utc)

        # Step 3 — save reply (guard against concurrent-poll duplicate via IntegrityError)
        try:
            reply = create_email_reply(
                email_id=original_email.id,
                sequence_id=seq.id,
                from_address=from_addr,
                subject=subject,
                body=body,
                received_at=now,
                thread_id=thread_id,
                db=db,
            )
        except IntegrityError:
            db.rollback()
            logger.info("Duplicate reply thread_id=%s caught at DB level — skipping", thread_id)
            return {"ok": False, "skipped": True, "reason": "duplicate"}

        # Step 4 — mark original email as replied
        original_email.status     = "replied"
        original_email.replied_at = now
        original_email.updated_at = now

        # Step 4 (cont.) — interrupt the sequence
        seq.status     = "interrupted"
        seq.updated_at = now

        # Step 4 (cont.) — update contact status to "replied"
        if contact:
            contact.status     = "replied"
            contact.updated_at = now

        # Step 5 — cancel pending emails
        cancelled = (
            db.query(EmailModel)
            .filter(
                EmailModel.sequence_id == seq.id,
                EmailModel.status == "pending",
            )
            .all()
        )
        for pending in cancelled:
            pending.status     = "failed"
            pending.updated_at = now

        db.commit()

        logger.info(
            "IMAP reply saved (reply_id=%d, from=%s) — seq %d interrupted, %d emails cancelled",
            reply.id, from_addr, seq.id, len(cancelled),
        )

        return {
            "ok": True,
            "reply_id": reply.id,
            "sequence_id": seq.id,
            "original_email_id": original_email.id,
        }

    finally:
        db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# send_response_email_task — Celery task (SMTP transport)
# ═══════════════════════════════════════════════════════════════════════════════

@celery_app.task(
    bind=True,
    max_retries=3,
    name="sequence_sender2.send_response_email_task",
)
def send_response_email_task(self, email_id: int) -> dict:
    """
    Send a generated response email (from Agent 4) via SMTP.

    Bypasses sequence-status and email-order checks because the sequence is
    already "interrupted" — this email lives outside the drip schedule.
    Threading is set using email.in_reply_to_message_id (the client's SMTP
    Message-ID captured during IMAP polling).
    """
    db = SessionLocal()
    try:
        email = db.query(EmailModel).filter(EmailModel.id == email_id).first()
        if not email:
            logger.error("send_response_email_task: email_id=%d not found", email_id)
            return {"ok": False, "error": "email_not_found"}

        if email.is_processing:
            return {"ok": False, "skipped": True, "reason": "already_processing"}

        seq = db.query(SequenceModel).filter(SequenceModel.id == email.sequence_id).first()
        if not seq:
            return {"ok": False, "error": "sequence_not_found"}

        contact = db.query(ContactModel).filter(
            ContactModel.id_contact == seq.contact_id
        ).first()
        if not contact or not contact.mail_address:
            return {"ok": False, "error": "contact_email_missing"}

        now = datetime.now(timezone.utc)
        email.is_processing   = True
        email.last_attempt_at = now
        email.attempts       += 1
        email.updated_at      = now
        db.commit()

        # Final LLM05 scrub at the SMTP boundary. If the admin somehow edited
        # the body to reintroduce a leak/credential, fail closed before bytes
        # leave the building.
        scrub = scrub_outbound_email(email.subject, email.body, context="reply_send")
        if scrub.block_send:
            email.status        = EmailStatus.REJECTED
            email.is_processing = False
            email.updated_at    = datetime.now(timezone.utc)
            db.commit()
            audit(
                "reply_send_blocked_by_scrubber",
                email_id=email_id,
                sequence_id=seq.id,
                issue_count=len(scrub.issues),
            )
            logger.error(
                "Response send blocked by output scrubber — email_id=%d, issues=%d",
                email_id, len(scrub.issues),
            )
            return {"ok": False, "error": "blocked_by_output_scrubber"}

        sender_domain = settings.SENDER_EMAIL.split("@")[-1]
        message_id    = f"<{uuid.uuid4().hex}@{sender_domain}>"

        success = _send_via_smtp(
            to=contact.mail_address,
            subject=scrub.subject,
            body=scrub.body,
            message_id=message_id,
            in_reply_to=email.in_reply_to_message_id,  # client's SMTP Message-ID
        )

        now = datetime.now(timezone.utc)

        if success:
            email.status       = "sent"
            email.sent_at      = now
            email.message_id   = message_id
            email.is_processing = False
            email.updated_at   = now
            db.commit()
            logger.info(
                "Response sent via SMTP — email_id=%d → %s (seq=%d, in_reply_to=%s)",
                email_id, contact.mail_address, seq.id, email.in_reply_to_message_id,
            )
            return {"ok": True, "email_id": email_id, "message_id": message_id}

        email.is_processing = False
        email.updated_at    = now
        db.commit()

        if self.request.retries < self.max_retries:
            countdown = 60 * (2 ** self.request.retries)
            raise self.retry(countdown=countdown)

        email.status     = "failed"
        email.updated_at = datetime.now(timezone.utc)
        db.commit()
        logger.error(
            "Response email_id=%d permanently failed after %d attempts",
            email_id, email.attempts,
        )
        return {"ok": False, "error": "max_retries_exceeded"}

    finally:
        db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# process_reply — steps 6 + 7: Agent 4 response + immediate send
# ═══════════════════════════════════════════════════════════════════════════════

def process_reply(imap_msg: dict) -> dict:
    """
    Complete 7-step reply pipeline for one IMAP message.

    Steps 1-5 are handled by handle_imap_reply().
    Steps 6-7 (Agent 4 response generation + immediate send) are handled here.

    Returns:
        {"ok": True, "reply_id": ..., "response_email_id": ..., "intent": ...}
        {"ok": False, "error": "<reason>"}  on any upstream failure
    """
    # Steps 1-5
    result = handle_imap_reply(imap_msg)

    if not result.get("ok"):
        # "duplicate" means the reply was already saved on a previous poll.
        # That can happen when steps 6-7 (Agent 4 + send) threw an exception
        # on the first attempt: the IMAP message was re-marked UNSEEN for retry,
        # but the next poll hits the dedup guard and returns early — so the
        # response is never generated.
        # Recovery: look up the existing reply and attempt steps 6-7 only if
        # no response email has been created for it yet.
        if result.get("reason") == "duplicate":
            thread_id = (imap_msg.get("message_id") or "").strip()
            if not thread_id:
                return result
            db_check = SessionLocal()
            try:
                reply_rec = (
                    db_check.query(EmailReplyModel)
                    .filter(EmailReplyModel.thread_id == thread_id)
                    .first()
                )
                if not reply_rec:
                    return result
                # A response email already exists for this thread → truly done
                response_exists = (
                    db_check.query(EmailModel)
                    .filter(EmailModel.in_reply_to_message_id == thread_id)
                    .first()
                )
                if response_exists:
                    logger.info(
                        "process_reply: duplicate reply thread_id=%s already has "
                        "response email_id=%d — skipping", thread_id, response_exists.id,
                    )
                    return {"ok": False, "skipped": True, "reason": "response_already_generated"}
                # No response was created — override result so steps 6-7 run
                logger.info(
                    "process_reply: duplicate reply thread_id=%s has no response yet "
                    "— recovering steps 6-7", thread_id,
                )
                result = {
                    "ok": True,
                    "reply_id": reply_rec.id,
                    "sequence_id": reply_rec.sequence_id,
                }
            finally:
                db_check.close()
        else:
            return result

    reply_id    = result["reply_id"]
    sequence_id = result["sequence_id"]

    # Step 6 — load context and call Agent 4
    db = SessionLocal()
    try:
        reply   = db.query(EmailReplyModel).filter(EmailReplyModel.id == reply_id).first()
        seq     = db.query(SequenceModel).filter(SequenceModel.id == sequence_id).first()
        contact = db.query(ContactModel).filter(ContactModel.id_contact == seq.contact_id).first()
        company = db.query(CompanyModel).filter(CompanyModel.id_company == contact.id_company).first()
        campaign= db.query(CampaignModel).filter(CampaignModel.id_campaign == seq.campaign_id).first()

        if not reply or not reply.thread_id:
            logger.error(
                "process_reply: reply %d missing client SMTP Message-ID — "
                "cannot thread response", reply_id,
            )
            return {"ok": False, "error": "missing_client_message_id"}

        # Build chronological conversation thread
        prior_emails = (
            db.query(EmailModel)
            .filter(
                EmailModel.sequence_id == sequence_id,
                EmailModel.sent_at.isnot(None),
            )
            .order_by(EmailModel.sent_at.asc())
            .all()
        )
        prior_replies = (
            db.query(EmailReplyModel)
            .filter(
                EmailReplyModel.sequence_id == sequence_id,
                EmailReplyModel.id != reply_id,
            )
            .order_by(EmailReplyModel.received_at.asc())
            .all()
        )

        thread: list[dict] = []
        for e in prior_emails:
            thread.append({
                "direction": "outbound",
                "subject":   e.subject,
                "body":      e.body,
                "ts":        e.sent_at,
            })
        for r in prior_replies:
            thread.append({
                "direction": "inbound",
                "subject":   r.subject or "",
                "body":      r.body or "",
                "ts":        r.received_at,
            })
        thread.sort(key=lambda m: m["ts"] or datetime.min)

        try:
            response = generate_reply_response(
                service=campaign.service if campaign else "",
                contact_name=contact.name or "",
                contact_title=contact.title or "",
                company_name=company.name if company else "",
                reply_subject=reply.subject or "",
                reply_body=reply.body or "",
                thread=thread,
            )
        except Exception as agent_exc:
            logger.error(
                "process_reply: Agent 4 failed for reply_id=%d (seq=%d): %s",
                reply_id, sequence_id, agent_exc,
            )
            return {"ok": False, "error": "agent4_failed"}

        # Step 6b — advance contact status from the detected reply intent.
        # The intent reflects what the prospect actually said, so we update the
        # contact now — independently of whether the drafted reply is later
        # approved/sent. Intents without a clear lifecycle meaning (question,
        # objection, need_more_info, out_of_office, wrong_person, other) leave
        # the contact on "replied". Committed by the db.commit() below.
        intent = (response.get("intent") or "").strip().lower()
        intent_to_status = {
            "interested":     "interested",
            "meeting_booked": "meeting_booked",
            "not_interested": "not_interested",
        }
        new_status = intent_to_status.get(intent)
        current_status = getattr(contact.status, "value", contact.status) if contact else None
        if contact and new_status and current_status != new_status:
            logger.info(
                "process_reply: advancing contact %d status %s → %s (intent=%s)",
                contact.id_contact, contact.status, new_status, intent,
            )
            contact.status     = new_status
            contact.updated_at = datetime.now(timezone.utc)

        # Step 7a — LLM05 output scrubber: scan Agent 4 output for system-prompt
        # leakage, credentials, HTML, or excessive URLs BEFORE we persist it.
        scrub = scrub_outbound_email(
            response["subject"], response["body"], context="reply",
        )

        # Step 7b — persist the response email in AWAITING_APPROVAL (LLM06
        # human-in-the-loop). The admin must validate (and optionally edit)
        # the generated reply in the dashboard before it is sent. If the
        # scrubber blocked the message, persist it as REJECTED with a tag so
        # the admin can still see what the model produced but cannot approve
        # it without an explicit edit first.
        now = datetime.now(timezone.utc)
        initial_status = (
            EmailStatus.REJECTED if scrub.block_send else EmailStatus.AWAITING_APPROVAL
        )
        response_email = EmailModel(
            sequence_id=sequence_id,
            subject=scrub.subject,
            body=scrub.body,
            status=initial_status,
            delay_days=0,
            scheduled_at=None,  # send time is decided at approval
            in_reply_to_message_id=reply.thread_id,  # client's SMTP Message-ID
            created_at=now,
            updated_at=now,
        )
        db.add(response_email)
        db.commit()
        db.refresh(response_email)
        response_email_id = response_email.id

        audit(
            "reply_response_generated",
            reply_id=reply_id,
            sequence_id=sequence_id,
            response_email_id=response_email_id,
            intent=response.get("intent"),
            status=initial_status.value,
            scrub_issues=len(scrub.issues),
            scrub_blocked=scrub.block_send,
        )

        # NOTE: send_response_email_task is NO LONGER dispatched here. The admin
        # explicitly approves the reply via POST /api/v1/replies/{id}/approve,
        # which is the only path that may schedule the SMTP send.
        logger.info(
            "Response queued for approval — reply_id=%d → response_email_id=%d, "
            "intent=%s, status=%s, scrub_issues=%d",
            reply_id, response_email_id,
            response.get("intent"), initial_status.value, len(scrub.issues),
        )

        return {
            "ok": True,
            "reply_id": reply_id,
            "sequence_id": sequence_id,
            "response_email_id": response_email_id,
            "intent": response.get("intent"),
            "status": initial_status.value,
            "scrub_blocked": scrub.block_send,
            "scrub_issues": scrub.issues,
        }

    finally:
        db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# poll_imap_replies — Celery beat task (replaces Postmark inbound webhook)
# ═══════════════════════════════════════════════════════════════════════════════

@celery_app.task(name="sequence_sender2.poll_imap_replies")
def poll_imap_replies() -> dict:
    """
    Celery beat task — runs every IMAP_POLL_INTERVAL seconds.

    Fetches all UNSEEN messages from the configured mailbox, filters those
    that have an In-Reply-To header matching one of our sent emails, and runs
    the full 7-step reply pipeline for each.

    Messages without In-Reply-To (cold inbound, spam, newsletters) are silently
    skipped and marked SEEN so they don't block future polls.

    Returns a summary dict:
        {"total_fetched": N, "processed": M, "skipped": K, "errors": E}
    """
    messages = _fetch_unseen_messages()

    processed = 0
    skipped   = 0
    errors    = 0

    # Only truly benign outcomes are marked SEEN. agent4_failed used to be in
    # this set, which silently stranded replies (EmailReply was created but no
    # response email ever generated). Now treated as retryable: the message is
    # re-marked UNSEEN and process_reply's duplicate-recovery path re-runs
    # steps 6-7 on the next poll.
    _benign_errors = {"original_email_not_found", "no_in_reply_to", "duplicate"}

    for msg in messages:
        try:
            result = process_reply(msg)
            if result.get("ok"):
                processed += 1
            elif result.get("skipped") or result.get("error") in _benign_errors:
                skipped += 1
            else:
                errors += 1
                logger.error("process_reply error for from=%s: %s", msg.get("from_addr"), result.get("error"))
                # Re-mark UNSEEN so the next poll retries — prevents silent loss
                _reopen_as_unseen(msg["uid"])
        except Exception as exc:
            errors += 1
            logger.error("Unhandled exception processing reply from=%s: %s", msg.get("from_addr"), exc)
            _reopen_as_unseen(msg["uid"])

    logger.info(
        "IMAP poll complete — fetched=%d processed=%d skipped=%d errors=%d",
        len(messages), processed, skipped, errors,
    )
    return {
        "total_fetched": len(messages),
        "processed":     processed,
        "skipped":       skipped,
        "errors":        errors,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# cleanup_stuck_emails — Celery beat task (runs every 10 minutes)
# ═══════════════════════════════════════════════════════════════════════════════

_STUCK_THRESHOLD_MINUTES = 10

@celery_app.task(name="sequence_sender2.cleanup_stuck_emails")
def cleanup_stuck_emails() -> dict:
    """
    Reset is_processing=True rows that have been stuck for more than
    _STUCK_THRESHOLD_MINUTES minutes.

    This happens when a Celery worker crashes after acquiring the lock but
    before releasing it. Without cleanup, those emails stall permanently.

    Returns {"reset": N} where N is the number of rows unlocked.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=_STUCK_THRESHOLD_MINUTES)
    db = SessionLocal()
    try:
        stuck = (
            db.query(EmailModel)
            .filter(
                EmailModel.is_processing == True,  # noqa: E712
                EmailModel.last_attempt_at < cutoff,
            )
            .all()
        )
        for email in stuck:
            logger.warning(
                "Releasing stuck lock: email_id=%d (stuck since %s)",
                email.id, email.last_attempt_at,
            )
            email.is_processing = False
            email.updated_at    = datetime.now(timezone.utc)

        if stuck:
            db.commit()

        return {"reset": len(stuck)}

    finally:
        db.close()
