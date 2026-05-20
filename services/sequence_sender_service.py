"""
Sequence Sender Service — Postmark + Celery

Two entry points:
  start_sequence(sequence_id)      called by API when user clicks "Start Sequence"
  send_email_task(email_id)        Celery task — sends one email via Postmark

Reply handling (Postmark inbound webhook):
  handle_reply_webhook(payload)    saves reply, interrupts sequence, cancels pending emails
                                   Agent 4 response generation is triggered by the caller
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta
from typing import Optional

import requests
from celery import Celery

from config.config import settings
from db.database import SessionLocal
from db.models.email import Email as EmailModel, EmailStatus
from db.models.sequence import Sequence as SequenceModel
from db.models.contact import Contact as ContactModel, ContactStatus
from db.models.email_reply import EmailReply as EmailReplyModel
from db.models.company import Company as CompanyModel
from db.models.campaign import Campaign as CampaignModel
from db.Crud.email_reply import create_email_reply, reply_exists

logger = logging.getLogger(__name__)

# ═══════════════════════════════════════════════════════════════════════════════
# CELERY APP
# ═══════════════════════════════════════════════════════════════════════════════

celery_app = Celery(
    "sequence_sender",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
)

# ═══════════════════════════════════════════════════════════════════════════════
# POSTMARK
# ═══════════════════════════════════════════════════════════════════════════════

_POSTMARK_URL = "https://api.postmarkapp.com/email"


def _send_via_postmark(
    to: str,
    subject: str,
    body: str,
    message_id: str,
    sequence_id: int,
    email_id: int,
    in_reply_to: Optional[str] = None,
) -> bool:
    """
    POST a single email to the Postmark API.
    Sets Message-ID header (for reply tracking) and optionally In-Reply-To
    (for conversation threading when sending a generated response).
    Returns True on HTTP 200, False otherwise.
    """
    pm_headers = [{"Name": "Message-ID", "Value": message_id}]
    if in_reply_to:
        pm_headers.append({"Name": "In-Reply-To", "Value": in_reply_to})
        pm_headers.append({"Name": "References",   "Value": in_reply_to})

    payload = {
        "From": settings.SENDER_EMAIL,
        "To": to,
        "Subject": subject,
        "HtmlBody": body,
        "TextBody": body,
        "MessageStream": "outbound",
        "Headers": pm_headers,
        "Metadata": {
            "sequence_id": str(sequence_id),
            "email_id":    str(email_id),
        },
    }

    try:
        resp = requests.post(
            _POSTMARK_URL,
            json=payload,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "X-Postmark-Server-Token": settings.POSTMARK_API_TOKEN,
            },
            timeout=15,
        )
        if resp.status_code == 200:
            return True
        logger.error(
            "Postmark HTTP %d for email_id=%d: %s",
            resp.status_code, email_id, resp.text[:300],
        )
        return False

    except requests.RequestException as exc:
        logger.error("Postmark request failed for email_id=%d: %s", email_id, exc)
        return False


# ═══════════════════════════════════════════════════════════════════════════════
# start_sequence — called by API
# ═══════════════════════════════════════════════════════════════════════════════

def start_sequence(sequence_id: int) -> dict:
    """
    Activate a draft sequence and schedule its emails via Celery ETA tasks.

    Steps:
      1. Load sequence, validate it is in "draft" status.
      2. Load emails ordered by delay_days.
      3. Set sequence.status = "active", sequence.started_at = now.
      4. For each email: scheduled_at = now + delay_days, then commit.
      5. Schedule send_email_task.apply_async(eta=scheduled_at) for each email.

    Returns:
        {"ok": True,  "sequence_id": ..., "emails_scheduled": N}
        {"ok": False, "error": "<reason>"}
    """
    db = SessionLocal()
    try:
        seq = db.query(SequenceModel).filter(SequenceModel.id == sequence_id).first()
        if not seq:
            return {"ok": False, "error": "sequence_not_found"}
        if seq.status != "draft":
            return {"ok": False, "error": f"sequence_already_{seq.status}"}

        emails = (
            db.query(EmailModel)
            .filter(EmailModel.sequence_id == sequence_id)
            .order_by(EmailModel.delay_days.asc())
            .all()
        )
        if not emails:
            return {"ok": False, "error": "no_emails_in_sequence"}

        now = datetime.utcnow()

        # Activate sequence
        seq.status = "active"
        seq.started_at = now
        seq.updated_at = now

        # Set scheduled_at for every email
        for email in emails:
            email.scheduled_at = now + timedelta(days=email.delay_days)
            email.updated_at = now

        db.commit()

        # Schedule Celery tasks after commit so DB state is consistent
        for email in emails:
            send_email_task.apply_async(
                args=[email.id],
                eta=email.scheduled_at,
            )
            logger.info(
                "Queued email_id=%d (seq=%d) — ETA %s",
                email.id, sequence_id, email.scheduled_at.isoformat(),
            )

        return {
            "ok": True,
            "sequence_id": sequence_id,
            "emails_scheduled": len(emails),
        }

    finally:
        db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# send_email_task — Celery task
# ═══════════════════════════════════════════════════════════════════════════════

@celery_app.task(
    bind=True,
    max_retries=3,
    name="sequence_sender.send_email_task",
)
def send_email_task(self, email_id: int) -> dict:
    """
    Send a single email from a sequence via Postmark.

    Safety checks:
      - sequence must still be "active"
      - email must not already be processing (race condition guard)
      - previous email in sequence must be sent before this one fires

    On Postmark failure: exponential backoff retry (60s → 120s → 240s), max 3 attempts.
    On previous-email-not-yet-sent: retries every 30 min for up to 24 h.
    """
    db = SessionLocal()
    try:
        # ── Load records ──────────────────────────────────────────────────────
        email = db.query(EmailModel).filter(EmailModel.id == email_id).first()
        if not email:
            logger.error("send_email_task: email_id=%d not found", email_id)
            return {"ok": False, "error": "email_not_found"}

        seq = db.query(SequenceModel).filter(SequenceModel.id == email.sequence_id).first()
        if not seq:
            return {"ok": False, "error": "sequence_not_found"}

        contact = db.query(ContactModel).filter(
            ContactModel.id_contact == seq.contact_id
        ).first()
        if not contact or not contact.mail_address:
            logger.error(
                "send_email_task: no contact/email for seq_id=%d", seq.id
            )
            return {"ok": False, "error": "contact_email_missing"}

        # ── Safety: sequence must be active ───────────────────────────────────
        if seq.status != "active":
            logger.info(
                "Skipping email_id=%d — sequence %d is '%s'",
                email_id, seq.id, seq.status,
            )
            return {"ok": False, "skipped": True, "reason": f"sequence_{seq.status}"}

        # ── Safety: prevent duplicate processing ──────────────────────────────
        if email.is_processing:
            logger.warning("email_id=%d is already being processed", email_id)
            return {"ok": False, "skipped": True, "reason": "already_processing"}

        # ── Order enforcement: previous email must be sent first ──────────────
        all_emails = (
            db.query(EmailModel)
            .filter(EmailModel.sequence_id == seq.id)
            .order_by(EmailModel.delay_days.asc())
            .all()
        )
        my_index = next((i for i, e in enumerate(all_emails) if e.id == email_id), None)
        if my_index is None:
            logger.error("email_id=%d not found in sequence email list", email_id)
            return {"ok": False, "error": "email_index_error"}

        if my_index > 0:
            prev = all_emails[my_index - 1]
            sent_statuses = {"sent", "opened", "clicked", "replied"}
            if prev.status not in sent_statuses:
                logger.info(
                    "email_id=%d waiting — prev email_id=%d status='%s'",
                    email_id, prev.id, prev.status,
                )
                # Wait up to 24 h for previous email (48 retries × 30 min)
                raise self.retry(countdown=1800, max_retries=48)

        # ── Lock against duplicate send ───────────────────────────────────────
        now = datetime.utcnow()
        email.is_processing = True
        email.last_attempt_at = now
        email.attempts += 1
        email.updated_at = now
        db.commit()

        # ── Build message_id and in_reply_to ──────────────────────────────────
        sender_domain = settings.SENDER_EMAIL.split("@")[-1]
        message_id = f"<{uuid.uuid4().hex}@{sender_domain}>"

        # Threading: point to the previous sent email's message_id
        in_reply_to = all_emails[my_index - 1].message_id if my_index > 0 else None

        # ── Send via Postmark ─────────────────────────────────────────────────
        success = _send_via_postmark(
            to=contact.mail_address,
            subject=email.subject,
            body=email.body,
            message_id=message_id,
            sequence_id=seq.id,
            email_id=email_id,
            in_reply_to=in_reply_to,
        )

        now = datetime.utcnow()

        if success:
            email.status = "sent"
            email.sent_at = now
            email.message_id = message_id
            email.is_processing = False
            email.updated_at = now
            seq.updated_at = now

            sequence_completed = False
            # If this was the last email, complete the sequence
            if my_index == len(all_emails) - 1:
                seq.status = "completed"
                seq.completed_at = now
                sequence_completed = True
                logger.info("Sequence %d completed after last email", seq.id)

            db.commit()

            if sequence_completed:
                try:
                    from agents.agent5_analyzer import refresh_launched_campaign_metrics
                    refresh_launched_campaign_metrics()
                except Exception as exc:
                    logger.warning("Metrics refresh failed: %s", str(exc)[:200])
            logger.info(
                "Sent email_id=%d → %s (seq=%d, attempt=%d)",
                email_id, contact.mail_address, seq.id, email.attempts,
            )
            return {"ok": True, "email_id": email_id, "message_id": message_id}

        else:
            # Release lock before retry
            email.is_processing = False
            email.updated_at = now
            db.commit()

            if self.request.retries < self.max_retries:
                countdown = 60 * (2 ** self.request.retries)  # 60s, 120s, 240s
                raise self.retry(countdown=countdown)

            # Max retries exceeded — permanently fail
            email.status = "failed"
            email.updated_at = datetime.utcnow()
            db.commit()
            logger.error(
                "email_id=%d permanently failed after %d attempts",
                email_id, email.attempts,
            )
            return {"ok": False, "error": "max_retries_exceeded"}

    finally:
        db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# handle_reply_webhook — called by POST /webhook/postmark/inbound
# ═══════════════════════════════════════════════════════════════════════════════

def handle_reply_webhook(payload: dict) -> dict:
    """
    Process an inbound reply delivered by Postmark webhook.

    Steps:
      1. Extract In-Reply-To header → find the original sent email.
      2. Deduplicate via thread_id (Postmark MessageID of the inbound message).
      3. Save reply to email_replies.
      4. Mark original email as "replied".
      5. Set sequence.status = "interrupted".
      6. Cancel all remaining pending emails in the sequence (status → "failed").

    Agent 4 response generation is NOT triggered here — the caller (API endpoint)
    is responsible for dispatching that separately.

    Returns:
        {"ok": True,  "reply_id": ..., "sequence_id": ..., "original_email_id": ...}
        {"ok": False, "error": "<reason>"}
    """
    # Extract headers — we need both In-Reply-To (to find OUR original email)
    # and the client's SMTP Message-ID (to thread our future response correctly)
    in_reply_to = None
    client_smtp_message_id = None
    for header in payload.get("Headers", []):
        name = header.get("Name", "")
        if name == "In-Reply-To":
            in_reply_to = header.get("Value", "").strip()
        elif name == "Message-ID":
            client_smtp_message_id = header.get("Value", "").strip()

    from_address = payload.get("From", "")
    subject      = payload.get("Subject", "")
    body         = payload.get("TextBody") or payload.get("StrippedTextReply", "")
    # Use the client's real SMTP Message-ID for threading; fall back to Postmark's ID
    thread_id    = client_smtp_message_id or payload.get("MessageID", "")

    if not in_reply_to:
        logger.warning("Inbound webhook missing In-Reply-To — ignoring")
        return {"ok": False, "error": "no_in_reply_to_header"}

    # Deduplicate
    if thread_id and reply_exists(thread_id):
        logger.info("Duplicate inbound reply %s — skipping", thread_id)
        return {"ok": False, "skipped": True, "reason": "duplicate"}

    db = SessionLocal()
    try:
        # Find the sent email that was replied to
        original_email = (
            db.query(EmailModel)
            .filter(EmailModel.message_id == in_reply_to)
            .first()
        )
        if not original_email:
            logger.warning("No sent email found with message_id=%s", in_reply_to)
            return {"ok": False, "error": "original_email_not_found"}

        seq = db.query(SequenceModel).filter(
            SequenceModel.id == original_email.sequence_id
        ).first()
        if not seq:
            return {"ok": False, "error": "sequence_not_found"}

        now = datetime.utcnow()

        # Save the reply
        reply = create_email_reply(
            email_id=original_email.id,
            sequence_id=seq.id,
            from_address=from_address,
            subject=subject,
            body=body,
            received_at=now,
            thread_id=thread_id,
            db=db,
        )

        # Mark original email as replied
        original_email.status = "replied"
        original_email.replied_at = now
        original_email.updated_at = now

        # Interrupt the sequence
        seq.status = "interrupted"
        seq.updated_at = now

        # Cancel all still-pending emails in this sequence
        cancelled = (
            db.query(EmailModel)
            .filter(
                EmailModel.sequence_id == seq.id,
                EmailModel.status == "pending",
            )
            .all()
        )
        for pending_email in cancelled:
            pending_email.status = "failed"
            pending_email.updated_at = now

        db.commit()

        logger.info(
            "Reply saved (reply_id=%d) — sequence %d interrupted, %d emails cancelled",
            reply.id, seq.id, len(cancelled),
        )

        # ── Fire admin notification (best-effort, never fails the webhook) ────
        try:
            from db.Crud.notification import create_notification

            contact_row = (
                db.query(ContactModel)
                  .filter(ContactModel.id_contact == seq.contact_id)
                  .first()
            )
            who = (contact_row.name if contact_row and contact_row.name
                   else from_address or "A prospect")
            preview = (body or "").strip().replace("\n", " ")
            if len(preview) > 140:
                preview = preview[:140] + "…"

            create_notification(
                kind="reply_received",
                title=f"{who} replied",
                message=preview or f"Subject: {subject or '(no subject)'}",
                related_campaign_id=str(seq.campaign_id) if seq.campaign_id else None,
                related_contact_id=seq.contact_id,
                db=db,
            )
        except Exception as exc:
            logger.warning("Reply notification failed: %s", str(exc)[:200])

        return {
            "ok": True,
            "reply_id": reply.id,
            "sequence_id": seq.id,
            "original_email_id": original_email.id,
        }

    finally:
        db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# send_response_email_task — Celery task for generated reply responses
# ═══════════════════════════════════════════════════════════════════════════════

@celery_app.task(
    bind=True,
    max_retries=3,
    name="sequence_sender.send_response_email_task",
)
def send_response_email_task(self, email_id: int) -> dict:
    """
    Send a generated response email via Postmark.

    Unlike send_email_task, this bypasses sequence-status and email-order checks
    because response emails sit OUTSIDE the original drip schedule:
      - the sequence is "interrupted" (the regular task would skip it)
      - the email has no place in the delay_days ordering
      - it threads to a client reply, not to the previous outbound email

    Threading: uses email.in_reply_to_message_id (the client's SMTP Message-ID
    captured from the inbound webhook) so email clients group the conversation.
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

        # Lock against duplicate sends
        now = datetime.utcnow()
        email.is_processing = True
        email.last_attempt_at = now
        email.attempts += 1
        email.updated_at = now
        db.commit()

        # Generate our outbound Message-ID
        sender_domain = settings.SENDER_EMAIL.split("@")[-1]
        message_id = f"<{uuid.uuid4().hex}@{sender_domain}>"

        # Send with threading to the client's reply
        success = _send_via_postmark(
            to=contact.mail_address,
            subject=email.subject,
            body=email.body,
            message_id=message_id,
            sequence_id=seq.id,
            email_id=email_id,
            in_reply_to=email.in_reply_to_message_id,
        )

        now = datetime.utcnow()

        if success:
            email.status = "sent"
            email.sent_at = now
            email.message_id = message_id
            email.is_processing = False
            email.updated_at = now
            db.commit()
            logger.info(
                "Response sent — email_id=%d → %s (seq=%d, in_reply_to=%s)",
                email_id, contact.mail_address, seq.id,
                email.in_reply_to_message_id,
            )
            return {"ok": True, "email_id": email_id, "message_id": message_id}

        # Failure path
        email.is_processing = False
        email.updated_at = now
        db.commit()

        if self.request.retries < self.max_retries:
            countdown = 60 * (2 ** self.request.retries)
            raise self.retry(countdown=countdown)

        email.status = "failed"
        email.updated_at = datetime.utcnow()
        db.commit()
        logger.error(
            "Response email_id=%d permanently failed after %d attempts",
            email_id, email.attempts,
        )
        return {"ok": False, "error": "max_retries_exceeded"}

    finally:
        db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# process_reply_and_respond — full webhook → response pipeline
# ═══════════════════════════════════════════════════════════════════════════════

_INTENT_TO_STATUS = {
    "interested":     ContactStatus.INTERESTED,
    "need_more_info": ContactStatus.INTERESTED,
    "question":       ContactStatus.INTERESTED,
    "meeting_booked": ContactStatus.MEETING_BOOKED,
    "not_interested": ContactStatus.NOT_INTERESTED,
    "wrong_person":   ContactStatus.NOT_INTERESTED,
}

# A "terminal" outcome should not be downgraded by a later softer reply.
_STATUS_RANK = {
    ContactStatus.PENDING:        0,
    ContactStatus.CONTACTED:      1,
    ContactStatus.REPLIED:        2,
    ContactStatus.NOT_INTERESTED: 3,
    ContactStatus.INTERESTED:     4,
    ContactStatus.MEETING_BOOKED: 5,
    ContactStatus.CONVERTED:      6,
}


def _contact_status_from_intent(
    intent: str, current: ContactStatus | None
) -> ContactStatus | None:
    """
    Map an Agent 4 intent label onto a ContactStatus. Returns None if no change
    is warranted (unmapped intent, or current status already higher in the
    funnel). CONVERTED is a terminal manual state — never overwritten.
    """
    if current == ContactStatus.CONVERTED:
        return None

    target = _INTENT_TO_STATUS.get(intent, ContactStatus.REPLIED)

    cur_rank = _STATUS_RANK.get(current, 0) if current is not None else 0
    new_rank = _STATUS_RANK.get(target, 0)
    if new_rank <= cur_rank:
        return None
    return target


def process_reply_and_respond(payload: dict) -> dict:
    """
    Top-level entry point for the Postmark inbound webhook endpoint.

    Pipeline:
      1. handle_reply_webhook(payload)      save reply, interrupt sequence
      2. Load full conversation context     contact, company, campaign, prior thread
      3. Agent 4 generate_reply_response()  LLM produces subject + body + intent
      4. Create new "response" email row    in_reply_to_message_id = client's SMTP id
      5. Dispatch send_response_email_task  sends immediately via Postmark

    Returns:
        {"ok": True, "reply_id": ..., "response_email_id": ..., "intent": ...}
        {"ok": False, "error": "<reason>"}  on any upstream failure
    """
    # ── Step 1: save reply + interrupt sequence ───────────────────────────────
    reply_result = handle_reply_webhook(payload)
    if not reply_result.get("ok"):
        return reply_result

    reply_id = reply_result["reply_id"]
    sequence_id = reply_result["sequence_id"]

    # ── Step 2: load conversation context ─────────────────────────────────────
    db = SessionLocal()
    try:
        reply = db.query(EmailReplyModel).filter(
            EmailReplyModel.id == reply_id
        ).first()
        seq = db.query(SequenceModel).filter(
            SequenceModel.id == sequence_id
        ).first()
        contact = db.query(ContactModel).filter(
            ContactModel.id_contact == seq.contact_id
        ).first()
        company = db.query(CompanyModel).filter(
            CompanyModel.id_company == contact.id_company
        ).first()
        campaign = db.query(CampaignModel).filter(
            CampaignModel.id_campaign == seq.campaign_id
        ).first()

        if not reply or not reply.thread_id:
            logger.error(
                "process_reply_and_respond: reply %s missing client SMTP Message-ID — "
                "cannot thread response", reply_id,
            )
            return {"ok": False, "error": "missing_client_message_id"}

        # Build the chronological thread (only sent outbound emails + prior replies)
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
                EmailReplyModel.id != reply_id,  # exclude the current one
            )
            .order_by(EmailReplyModel.received_at.asc())
            .all()
        )

        thread: list[dict] = []
        for e in prior_emails:
            thread.append({
                "direction": "outbound",
                "subject": e.subject,
                "body": e.body,
                "ts": e.sent_at,
            })
        for r in prior_replies:
            thread.append({
                "direction": "inbound",
                "subject": r.subject or "",
                "body": r.body or "",
                "ts": r.received_at,
            })
        thread.sort(key=lambda m: m["ts"] or datetime.min)

        # ── Step 3: ask Agent 4 for a response ────────────────────────────────
        from agents.agent4_copywriter import generate_reply_response

        response = generate_reply_response(
            service=campaign.service if campaign else "",
            contact_name=contact.name or "",
            contact_title=contact.title or "",
            company_name=company.name if company else "",
            reply_subject=reply.subject or "",
            reply_body=reply.body or "",
            thread=thread,
        )

        # ── Step 4: create the response email row ─────────────────────────────
        now = datetime.utcnow()
        response_email = EmailModel(
            sequence_id=sequence_id,
            subject=response["subject"],
            body=response["body"],
            status="pending",
            delay_days=0,
            scheduled_at=now,
            in_reply_to_message_id=reply.thread_id,  # client's SMTP Message-ID
            created_at=now,
            updated_at=now,
        )
        db.add(response_email)
        db.commit()
        db.refresh(response_email)

        response_email_id = response_email.id

        # ── Step 4b: persist detected intent on the contact ───────────────────
        intent = (response.get("intent") or "").strip().lower()
        new_status = _contact_status_from_intent(intent, contact.status)
        if new_status is not None and new_status != contact.status:
            logger.info(
                "Contact %s status %s → %s (intent=%s)",
                contact.id_contact, contact.status, new_status, intent,
            )
            contact.status = new_status
            contact.updated_at = now
            db.commit()

        # ── Step 5: dispatch immediate send ───────────────────────────────────
        send_response_email_task.apply_async(args=[response_email_id])

        logger.info(
            "Response orchestrated — reply_id=%d → response_email_id=%d, intent=%s",
            reply_id, response_email_id, response.get("intent"),
        )

        return {
            "ok": True,
            "reply_id": reply_id,
            "sequence_id": sequence_id,
            "response_email_id": response_email_id,
            "intent": response.get("intent"),
        }

    finally:
        db.close()
