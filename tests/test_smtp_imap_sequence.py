"""
Integration test — SMTP sequence sender (no Celery needed).

Two scenarios:

  Scenario 1 — Full 3-email sequence
      Loads an existing sequence from DB, activates it, and sends all emails
      via SMTP with a configurable delay between each.

      Ordering guarantee:
        - Emails that are already sent (sent/opened/clicked/replied) are skipped.
        - Emails that previously failed are RETRIED from where we left off.
        - If an email fails again, the loop stops immediately — email N+1 is
          never sent unless email N is confirmed sent.

  Scenario 2 — Client replies to email 1
      Sends email 1, then simulates an IMAP reply (as if the contact replied),
      triggers the full 7-step reply pipeline (handle_imap_reply + process_reply),
      and sends the Agent 4 response via SMTP.

Usage:
    python tests/test_smtp_imap_sequence.py --scenario 1 --sequence-id 6 --delay 5
    python tests/test_smtp_imap_sequence.py --scenario 2 --sequence-id 6 --delay 1

Required .env keys:
    SENDER_EMAIL, SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS, SMTP_USE_STARTTLS
    DATABASE_URL
    (Scenario 2 also needs the LLM key for Agent 4)
"""

from __future__ import annotations

import argparse
import sys
import time
import uuid
from datetime import datetime

import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import timezone

from config.config import settings
from db.database import SessionLocal
from db.models.contact import Contact as ContactModel
from db.models.email import Email as EmailModel, EmailStatus
from db.models.email_reply import EmailReply as EmailReplyModel
from db.models.sequence import Sequence as SequenceModel
from services.sequence_sender2 import _send_via_smtp, handle_imap_reply, process_reply

# ──────────────────────────────────────────────────────────────────────────────
# PRINT HELPERS
# ──────────────────────────────────────────────────────────────────────────────

SENT_STATUSES = {"sent", "opened", "clicked", "replied"}

def _ts() -> str:
    return datetime.now(timezone.utc).strftime("%H:%M:%S UTC")

def _banner(text: str) -> None:
    print(f"\n{'═' * 62}")
    print(f"  {text}")
    print(f"{'═' * 62}")

def _ok(msg: str)   -> None: print(f"  [{_ts()}]  OK  {msg}")
def _info(msg: str) -> None: print(f"  [{_ts()}]  --  {msg}")
def _warn(msg: str) -> None: print(f"  [{_ts()}]  ??  {msg}")
def _err(msg: str)  -> None: print(f"  [{_ts()}]  !!  {msg}", file=sys.stderr)

def _countdown(minutes: int) -> None:
    total = minutes * 60
    print()
    for remaining in range(total, 0, -30):
        m, s = divmod(remaining, 60)
        print(f"\r  [{_ts()}]  ⏳  Next email in {m:02d}:{s:02d} ...", end="", flush=True)
        time.sleep(min(30, remaining))
    print()


# ──────────────────────────────────────────────────────────────────────────────
# SEND ONE EMAIL — inline, no Celery
# ──────────────────────────────────────────────────────────────────────────────

def send_one(
    email: EmailModel,
    contact: ContactModel,
    seq: SequenceModel,
    is_first: bool,
    db,
) -> str | None:
    """
    Send a single sequence email via SMTP and persist the result.

    Drip emails are independent outbound messages — In-Reply-To is NOT set.
    In-Reply-To is only used in Agent 4 response emails (scenario 2).

    Updates contact.status to 'contacted' when the first email in the sequence
    is sent successfully.

    Returns the SMTP Message-ID on success, None on failure.
    """
    sender_domain = settings.SENDER_EMAIL.split("@")[-1]
    message_id    = f"<{uuid.uuid4().hex}@{sender_domain}>"

    now = datetime.now(timezone.utc)
    email.is_processing   = True
    email.last_attempt_at = now
    email.attempts       += 1
    email.updated_at      = now
    db.commit()

    success = _send_via_smtp(
        to=contact.mail_address,
        subject=email.subject,
        body=email.body,
        message_id=message_id,
        in_reply_to=None,
    )

    now = datetime.now(timezone.utc)

    if success:
        email.status        = "sent"
        email.sent_at       = now
        email.message_id    = message_id
        email.is_processing = False
        email.updated_at    = now

        # Contact status: move to "contacted" on first sent email
        if is_first and contact.status == "pending":
            contact.status     = "contacted"
            contact.updated_at = now
            _ok(f"Contact status → contacted")

        db.commit()
        return message_id

    # Failure — release the processing lock, keep status as "failed" so next
    # run will retry from this email (not skip ahead to the next one).
    email.is_processing = False
    email.status        = "failed"
    email.updated_at    = now
    db.commit()
    return None


# ──────────────────────────────────────────────────────────────────────────────
# SHARED: load and validate sequence + contact
# ──────────────────────────────────────────────────────────────────────────────

def load_sequence(sequence_id: int, db):
    """
    Load sequence, contact, and ordered emails.
    Returns (seq, contact, emails_ordered) or prints error and returns None.
    """
    seq = db.query(SequenceModel).filter(SequenceModel.id == sequence_id).first()
    if seq is None:
        _err(f"Sequence id={sequence_id} not found in DB.")
        return None

    if seq.status not in ("draft", "active"):
        _err(f"Sequence status is '{seq.status}'. Only draft/active can be sent.")
        return None

    contact = db.query(ContactModel).filter(
        ContactModel.id_contact == seq.contact_id
    ).first()
    if contact is None or not contact.mail_address:
        _err(f"Contact id={seq.contact_id} missing or has no email address.")
        return None

    emails = (
        db.query(EmailModel)
        .filter(EmailModel.sequence_id == sequence_id)
        .order_by(EmailModel.delay_days.asc(), EmailModel.id.asc())
        .all()
    )
    if not emails:
        _err(f"No emails found for sequence {sequence_id}.")
        return None

    return seq, contact, emails


# ──────────────────────────────────────────────────────────────────────────────
# SCENARIO 1 — Full sequence send
# ──────────────────────────────────────────────────────────────────────────────

def scenario_1(sequence_id: int, delay_minutes: int) -> None:
    _banner(f"Scenario 1 — Full sequence  (sequence_id={sequence_id})")
    _info(f"SMTP: {settings.SENDER_EMAIL} → {settings.SMTP_HOST}:{settings.SMTP_PORT}")
    _info(f"Delay between emails: {delay_minutes} min")

    db = SessionLocal()
    try:
        result = load_sequence(sequence_id, db)
        if result is None:
            return
        seq, contact, emails = result

        _banner("Sequence overview")
        _ok(f"Sequence   : id={seq.id}  status={seq.status}  campaign={seq.campaign_id}")
        _ok(f"Contact    : {contact.name} ({contact.title})  status={contact.status}")
        _ok(f"Send to    : {contact.mail_address}")
        _ok(f"Emails     : {len(emails)} total")
        for i, e in enumerate(emails):
            _info(f"  [{i+1}] id={e.id}  status={e.status}  subject={e.subject[:52]}")

        # Activate if still draft
        if seq.status == "draft":
            _banner("Activating sequence  (draft → active)")
            seq.status     = "active"
            seq.started_at = datetime.now(timezone.utc)
            seq.updated_at = datetime.now(timezone.utc)
            db.commit()
            _ok("Sequence is now ACTIVE.")

        # ── Send loop ────────────────────────────────────────────────────────
        # Process every email in order:
        #   - already sent  → skip (don't resend)
        #   - pending/failed → send (retry if previously failed)
        #   - if send fails  → stop immediately (never advance to next email)
        sent_this_run = 0
        for idx, email in enumerate(emails):
            is_first = (idx == 0)
            is_last  = (idx == len(emails) - 1)

            if email.status in SENT_STATUSES:
                _info(f"Email {idx+1} (id={email.id}) already {email.status} — skipping.")
                continue

            _banner(f"Sending email {idx + 1} / {len(emails)}  (email_id={email.id})")
            _info(f"Subject : {email.subject}")
            _info(f"Status  : {email.status} → sending now ...")

            msg_id = send_one(email, contact, seq, is_first, db)

            if msg_id:
                sent_this_run += 1
                db.expire(email)
                email = db.query(EmailModel).filter(EmailModel.id == email.id).first()
                _ok(f"Sent!  message_id={msg_id}")
                _ok(f"DB status: {email.status}  sent_at={email.sent_at}")

                # Wait before next email (not after the last one)
                if not is_last:
                    _info(f"Waiting {delay_minutes} min before next email …")
                    _countdown(delay_minutes)
            else:
                _err(f"SMTP FAILED for email_id={email.id} — stopping.")
                _err("Fix the SMTP issue and re-run; the script will retry from this email.")
                _err("Emails further in the sequence have NOT been sent.")
                return

        # ── Mark sequence completed if all emails are now sent ───────────────
        db.expire_all()
        all_emails_fresh = (
            db.query(EmailModel)
            .filter(EmailModel.sequence_id == sequence_id)
            .all()
        )
        all_done = all(e.status in SENT_STATUSES for e in all_emails_fresh)

        if all_done:
            seq = db.query(SequenceModel).filter(SequenceModel.id == sequence_id).first()
            now = datetime.now(timezone.utc)
            seq.status       = "completed"
            seq.completed_at = now
            seq.updated_at   = now
            db.commit()
            _ok("Sequence status → completed")

        # ── Final summary ────────────────────────────────────────────────────
        _banner("Final DB state")
        db.expire_all()
        seq     = db.query(SequenceModel).filter(SequenceModel.id == sequence_id).first()
        contact = db.query(ContactModel).filter(ContactModel.id_contact == seq.contact_id).first()

        _ok(f"Sequence : status={seq.status}  started={seq.started_at}  completed={seq.completed_at}")
        _ok(f"Contact  : status={contact.status}")
        for e in (
            db.query(EmailModel)
            .filter(EmailModel.sequence_id == sequence_id)
            .order_by(EmailModel.id)
            .all()
        ):
            _ok(f"  email_id={e.id}  status={e.status}  message_id={e.message_id}")

        print()
        if sent_this_run > 0:
            _ok(f"Done. Sent {sent_this_run} email(s) this run. Check the inbox.")
        else:
            _info("No new emails were sent (all were already sent in a previous run).")

    finally:
        db.close()


# ──────────────────────────────────────────────────────────────────────────────
# SCENARIO 2 — Client replies to email 1
# ──────────────────────────────────────────────────────────────────────────────

def _poll_for_reply(expected_in_reply_to: str, poll_interval: int, timeout_minutes: int) -> dict | None:
    """
    Poll IMAP inbox every `poll_interval` seconds looking for a message whose
    In-Reply-To header matches `expected_in_reply_to`.

    Returns the imap_msg dict on success, None on timeout.
    Messages that don't match are re-marked UNSEEN so they aren't lost.
    """
    from services.sequence_sender2 import _fetch_unseen_messages, _open_imap

    deadline = time.time() + timeout_minutes * 60
    attempt  = 0

    while time.time() < deadline:
        attempt += 1
        remaining_min = int((deadline - time.time()) / 60)
        print(
            f"\r  [{_ts()}]  🔍  Poll #{attempt} — checking IMAP "
            f"(timeout in {remaining_min} min) ...",
            end="",
            flush=True,
        )

        messages = _fetch_unseen_messages()

        for msg in messages:
            if msg.get("in_reply_to", "").strip() == expected_in_reply_to:
                print()  # newline after the \r line
                return msg
            else:
                # Not our reply — re-mark UNSEEN so we don't lose it
                try:
                    mail = _open_imap()
                    mail.store(msg["uid"], "-FLAGS", "\\Seen")
                    mail.logout()
                except Exception:
                    pass

        time.sleep(poll_interval)

    print()
    return None


def scenario_2(sequence_id: int, timeout_minutes: int, poll_interval: int = 30) -> None:
    _banner(f"Scenario 2 — Real IMAP reply detection  (sequence_id={sequence_id})")
    _info(f"SMTP : {settings.SENDER_EMAIL} → {settings.SMTP_HOST}:{settings.SMTP_PORT}")
    _info(f"IMAP : {settings.IMAP_USER} @ {settings.IMAP_HOST}:{settings.IMAP_PORT}")
    _info(f"Waiting up to {timeout_minutes} min for your reply (polling every {poll_interval}s)")

    if not settings.IMAP_HOST:
        _err("IMAP_HOST is not set in .env — cannot poll for replies.")
        _err("Add: IMAP_HOST, IMAP_PORT, IMAP_USER, IMAP_PASS to your .env")
        return

    db = SessionLocal()
    try:
        result = load_sequence(sequence_id, db)
        if result is None:
            return
        seq, contact, emails = result

        _banner("Sequence overview")
        _ok(f"Sequence : id={seq.id}  status={seq.status}")
        _ok(f"Contact  : {contact.name} ({contact.title})  status={contact.status}")
        _ok(f"Send to  : {contact.mail_address}")

        # Activate if draft
        if seq.status == "draft":
            seq.status     = "active"
            seq.started_at = datetime.now(timezone.utc)
            seq.updated_at = datetime.now(timezone.utc)
            db.commit()
            _ok("Sequence activated (draft → active).")

        # ── Step 1: send email 1 ─────────────────────────────────────────────
        email1 = emails[0]

        if email1.status in SENT_STATUSES and email1.message_id:
            _info(f"Email 1 already {email1.status} — reusing its Message-ID.")
            msg_id_1 = email1.message_id
        else:
            _banner("Sending email 1 via SMTP")
            _info(f"Subject : {email1.subject}")
            _info(f"To      : {contact.mail_address}")
            msg_id_1 = send_one(email1, contact, seq, is_first=True, db=db)
            if not msg_id_1:
                _err("SMTP failed for email 1 — aborting.")
                return
            _ok(f"Email 1 sent!")
            _ok(f"Message-ID : {msg_id_1}")

        # ── Step 2: wait for real reply via IMAP ─────────────────────────────
        _banner("Waiting for your reply …")
        print(f"\n  Please reply to the email you just received.")
        print(f"  Subject was : {email1.subject}")
        print(f"  Sent to     : {contact.mail_address}")
        print(f"  From        : {settings.SENDER_EMAIL}")
        print(f"\n  The script is polling {settings.IMAP_HOST} for an incoming reply.")
        print(f"  Timeout: {timeout_minutes} minutes.\n")

        imap_reply = _poll_for_reply(
            expected_in_reply_to=msg_id_1,
            poll_interval=poll_interval,
            timeout_minutes=timeout_minutes,
        )

        if imap_reply is None:
            _err(f"No reply received within {timeout_minutes} minutes — aborting.")
            _err("Re-run the script; if email 1 is already sent it will skip straight to polling.")
            return

        _banner("Reply detected!")
        _ok(f"From        : {imap_reply['from_addr']}")
        _ok(f"Subject     : {imap_reply['subject']}")
        _ok(f"In-Reply-To : {imap_reply['in_reply_to']}")
        _ok(f"Body preview: {imap_reply['body'][:120].strip()} …")

        # ── Steps 1–7: full reply pipeline ───────────────────────────────────
        # process_reply handles everything in one call:
        #   1-5: save reply, interrupt sequence, cancel pending emails
        #   6-7: Agent 4 generates response, sends via SMTP
        _banner("Running full 7-step reply pipeline via process_reply()")
        _info("Agent 4 is generating a personalized response … (LLM call)")

        pr_result = process_reply(imap_reply)

        if pr_result.get("ok"):
            _ok(f"Reply saved            : reply_id={pr_result.get('reply_id')}")
            _ok(f"Response email created : email_id={pr_result.get('response_email_id')}")
            _ok(f"Detected intent        : {pr_result.get('intent')}")
            _ok("Agent 4 response dispatched via SMTP — check the contact's inbox.")
        else:
            _err(f"process_reply failed: {pr_result}")

        # ── Final DB state ────────────────────────────────────────────────────
        _banner("Final DB state")
        db.expire_all()
        seq     = db.query(SequenceModel).filter(SequenceModel.id == sequence_id).first()
        contact = db.query(ContactModel).filter(ContactModel.id_contact == seq.contact_id).first()
        _ok(f"Sequence : status={seq.status}")
        _ok(f"Contact  : status={contact.status}")

        for e in (
            db.query(EmailModel)
            .filter(EmailModel.sequence_id == sequence_id)
            .order_by(EmailModel.id)
            .all()
        ):
            _ok(f"  email_id={e.id}  status={e.status}  message_id={e.message_id}")

        replies = (
            db.query(EmailReplyModel)
            .filter(EmailReplyModel.sequence_id == sequence_id)
            .all()
        )
        _ok(f"Replies in DB : {len(replies)}")
        for r in replies:
            _ok(f"  reply_id={r.id}  from={r.from_address}")

        print()
        _ok("Scenario 2 complete.")

    finally:
        db.close()


# ──────────────────────────────────────────────────────────────────────────────
# ENTRYPOINT
# ──────────────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="SMTP/IMAP sequence sender — integration test (no Celery needed)",
    )
    parser.add_argument(
        "--scenario", type=int, choices=[1, 2], required=True,
        help="1 = full sequence, 2 = client replies after email 1",
    )
    parser.add_argument(
        "--sequence-id", type=int, default=6,
        metavar="ID",
        help="DB id of the Sequence row (default: 6)",
    )
    parser.add_argument(
        "--delay", type=int, default=5,
        metavar="MINUTES",
        help="Scenario 1: minutes between emails (default: 5)",
    )
    parser.add_argument(
        "--timeout", type=int, default=30,
        metavar="MINUTES",
        help="Scenario 2: minutes to wait for your real reply before giving up (default: 30)",
    )
    parser.add_argument(
        "--poll", type=int, default=30,
        metavar="SECONDS",
        help="Scenario 2: IMAP poll interval in seconds (default: 30)",
    )
    args = parser.parse_args()

    print()
    print("=" * 62)
    print("  SMTP Sequence Sender — Integration Test")
    print("=" * 62)
    _info(f"Scenario    : {args.scenario}")
    _info(f"Sequence ID : {args.sequence_id}")

    if args.scenario == 1:
        _info(f"Delay       : {args.delay} min")
        scenario_1(args.sequence_id, args.delay)
    else:
        _info(f"Timeout     : {args.timeout} min  (poll every {args.poll}s)")
        scenario_2(args.sequence_id, args.timeout, args.poll)


if __name__ == "__main__":
    main()
