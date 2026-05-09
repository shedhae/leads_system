"""
End-to-End Production Test — Full System (API → Celery → SMTP → IMAP → Reply)

Prerequisites (must all be running before you start this script):
  1. PostgreSQL accessible via DATABASE_URL in .env
  2. Redis running on REDIS_URL
  3. FastAPI:      uvicorn main:app --port 8000
  4. Celery worker: celery -A services.sequence_sender2 worker --loglevel=info
  5. Celery beat:   celery -A services.sequence_sender2 beat --loglevel=info
  6. SMTP / IMAP credentials set in .env

This test does NOT call any service function directly.
It drives the system exclusively through the HTTP API and observes the DB.

Two scenarios:

  Scenario 1 — Full sequence (no reply)
      Starts the sequence via API, then polls the DB until every email reaches
      "sent" status and the sequence reaches "completed".

  Scenario 2 — You reply to email 1
      Starts the sequence, waits for email 1 to land in your inbox, then
      pauses and asks YOU to reply manually. Once you reply, the Celery beat
      task (poll_imap_replies) detects it automatically. The test then polls
      the DB until it sees the reply row, the Agent 4 response email, and the
      final "interrupted" state — all without the test touching IMAP itself.

Usage:
    # Full send — all emails go through the real Celery pipeline
    python tests/test_e2e_production.py --scenario 1 --sequence-id 6

    # Reply scenario — you reply manually after email 1 arrives
    python tests/test_e2e_production.py --scenario 2 --sequence-id 7

Optional flags:
    --api-url       Base URL of the FastAPI server (default: http://localhost:8000)
    --poll          DB poll interval in seconds (default: 5)
    --timeout       Seconds to wait for each step (default: 120)
    --reply-timeout Minutes to wait for you to reply in scenario 2 (default: 15)
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timezone

import os
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.database import SessionLocal
from db.models.contact import Contact as ContactModel
from db.models.email import Email as EmailModel
from db.models.email_reply import EmailReply as EmailReplyModel
from db.models.sequence import Sequence as SequenceModel


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _ts() -> str:
    return datetime.now(timezone.utc).strftime("%H:%M:%S UTC")

def _ok(msg: str)   -> None: print(f"  [{_ts()}]  OK  {msg}")
def _info(msg: str) -> None: print(f"  [{_ts()}]  --  {msg}")
def _warn(msg: str) -> None: print(f"  [{_ts()}]  ??  {msg}")
def _err(msg: str)  -> None: print(f"  [{_ts()}]  !!  {msg}", file=sys.stderr)

def _banner(text: str) -> None:
    print(f"\n{'═' * 64}")
    print(f"  {text}")
    print(f"{'═' * 64}")


def wait_for(condition_fn, timeout: int, poll: int, label: str) -> bool:
    """
    Poll `condition_fn(db)` every `poll` seconds until it returns True or
    `timeout` seconds elapse.

    Returns True on success, False on timeout.
    The condition receives a fresh DB session each call and must not close it.
    """
    deadline = time.time() + timeout
    attempt  = 0
    while time.time() < deadline:
        attempt += 1
        remaining = int(deadline - time.time())
        print(
            f"\r  [{_ts()}]  ⏳  Waiting for: {label} "
            f"(attempt {attempt}, {remaining}s left) ...",
            end="",
            flush=True,
        )
        db = SessionLocal()
        try:
            if condition_fn(db):
                print()  # newline after \r
                return True
        finally:
            db.close()
        time.sleep(poll)
    print()
    return False


# ─── API helpers ──────────────────────────────────────────────────────────────

def api_start_sequence(api_url: str, sequence_id: int) -> dict:
    """POST /api/v1/sequences/{id}/start and return the JSON response."""
    url = f"{api_url}/api/v1/sequences/{sequence_id}/start"
    _info(f"POST {url}")
    resp = requests.post(url, timeout=15)
    resp.raise_for_status()
    return resp.json()


# ─── Shared: load sequence info for display ───────────────────────────────────

def _print_sequence_overview(sequence_id: int) -> tuple | None:
    db = SessionLocal()
    try:
        seq = db.query(SequenceModel).filter(SequenceModel.id == sequence_id).first()
        if not seq:
            _err(f"Sequence id={sequence_id} not found in DB.")
            return None
        contact = db.query(ContactModel).filter(
            ContactModel.id_contact == seq.contact_id
        ).first()
        emails = (
            db.query(EmailModel)
            .filter(EmailModel.sequence_id == sequence_id)
            .order_by(EmailModel.delay_days.asc())
            .all()
        )
        _ok(f"Sequence  : id={seq.id}  status={seq.status}  campaign={seq.campaign_id}")
        _ok(f"Contact   : {contact.name if contact else '?'} ({contact.title if contact else '?'})")
        _ok(f"Send to   : {contact.mail_address if contact else '?'}")
        _ok(f"Emails    : {len(emails)} total")
        for i, e in enumerate(emails):
            _info(f"  [{i+1}] id={e.id}  delay_days={e.delay_days}  status={e.status}  subject={e.subject[:50]}")
        return seq, contact, emails
    finally:
        db.close()


def _print_final_state(sequence_id: int) -> None:
    db = SessionLocal()
    try:
        seq = db.query(SequenceModel).filter(SequenceModel.id == sequence_id).first()
        contact = db.query(ContactModel).filter(
            ContactModel.id_contact == seq.contact_id
        ).first()
        emails = (
            db.query(EmailModel)
            .filter(EmailModel.sequence_id == sequence_id)
            .order_by(EmailModel.id)
            .all()
        )
        replies = (
            db.query(EmailReplyModel)
            .filter(EmailReplyModel.sequence_id == sequence_id)
            .all()
        )
        _ok(f"Sequence : status={seq.status}  started={seq.started_at}  completed={seq.completed_at}")
        _ok(f"Contact  : status={contact.status if contact else '?'}")
        for e in emails:
            _ok(f"  email_id={e.id}  status={e.status}  message_id={e.message_id}")
        _ok(f"Replies  : {len(replies)}")
        for r in replies:
            _ok(f"  reply_id={r.id}  from={r.from_address}  thread_id={r.thread_id}")
    finally:
        db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# SCENARIO 1 — Full sequence send (no reply)
# ═══════════════════════════════════════════════════════════════════════════════

def scenario_1(sequence_id: int, api_url: str, poll: int, timeout: int) -> None:
    _banner(f"Scenario 1 — Full sequence via real Celery pipeline  (seq_id={sequence_id})")

    result = _print_sequence_overview(sequence_id)
    if result is None:
        return
    seq, contact, emails = result
    email_count = len(emails)

    # ── Step 1: start via API ─────────────────────────────────────────────────
    _banner("Step 1 — Start sequence via POST /api/v1/sequences/{id}/start")
    try:
        data = api_start_sequence(api_url, sequence_id)
        _ok(f"API response: {data}")
    except requests.HTTPError as exc:
        _err(f"API returned {exc.response.status_code}: {exc.response.text}")
        return
    except requests.ConnectionError:
        _err(f"Cannot reach {api_url} — is the FastAPI server running?")
        return

    # ── Step 2: sequence.status == "active" ──────────────────────────────────
    _banner("Step 2 — Waiting for sequence to become active in DB")
    ok = wait_for(
        lambda db: db.query(SequenceModel).filter(
            SequenceModel.id == sequence_id,
            SequenceModel.status == "active",
        ).first() is not None,
        timeout=timeout,
        poll=poll,
        label="sequence.status == active",
    )
    if not ok:
        _err("Timed out — sequence never became active. Check the API logs.")
        return
    _ok("Sequence is active.")

    # ── Step 3: all emails reach "sent" (delay_days=0 only for immediate) ────
    _banner(f"Step 3 — Waiting for all {email_count} email(s) to be sent by Celery worker")
    _info("Note: emails with delay_days > 0 are scheduled for future dates.")
    _info("      If delay_days > 0 is used, increase --timeout accordingly.")

    sent_statuses = {"sent", "opened", "clicked", "replied"}

    for idx in range(email_count):
        email_obj = emails[idx]
        step_label = f"email {idx+1}/{email_count} (id={email_obj.id}) sent"
        ok = wait_for(
            lambda db, eid=email_obj.id: (
                db.query(EmailModel)
                .filter(EmailModel.id == eid)
                .first()
                .status in sent_statuses
            ),
            timeout=timeout,
            poll=poll,
            label=step_label,
        )
        if not ok:
            _err(f"Timed out waiting for email_id={email_obj.id} to be sent.")
            _err("Check: celery worker is running, SMTP credentials in .env are correct.")
            _print_final_state(sequence_id)
            return
        _ok(f"Email {idx+1} sent (id={email_obj.id}).")

    # ── Step 4: sequence.status == "completed" ───────────────────────────────
    _banner("Step 4 — Waiting for sequence.status == completed")
    ok = wait_for(
        lambda db: db.query(SequenceModel).filter(
            SequenceModel.id == sequence_id,
            SequenceModel.status == "completed",
        ).first() is not None,
        timeout=timeout,
        poll=poll,
        label="sequence.status == completed",
    )
    if not ok:
        _err("Sequence never reached 'completed'. May still be in-progress.")

    # ── Step 5: contact.status == "contacted" ────────────────────────────────
    _banner("Step 5 — Asserting final state")
    db = SessionLocal()
    try:
        contact_fresh = db.query(ContactModel).filter(
            ContactModel.id_contact == contact.id_contact
        ).first()
        if contact_fresh and contact_fresh.status in ("contacted", "replied"):
            _ok(f"contact.status = {contact_fresh.status}  ✓")
        else:
            _warn(f"contact.status = {contact_fresh.status if contact_fresh else '?'}  (expected contacted)")
    finally:
        db.close()

    _banner("Final DB state")
    _print_final_state(sequence_id)
    _ok("Scenario 1 complete.")


# ═══════════════════════════════════════════════════════════════════════════════
# SCENARIO 2 — You reply manually; Celery beat detects it
# ═══════════════════════════════════════════════════════════════════════════════

def scenario_2(
    sequence_id: int,
    api_url: str,
    poll: int,
    timeout: int,
    reply_timeout_minutes: int,
) -> None:
    _banner(f"Scenario 2 — Real reply detection via Celery beat  (seq_id={sequence_id})")

    result = _print_sequence_overview(sequence_id)
    if result is None:
        return
    seq, contact, emails = result

    if not emails:
        _err("No emails in this sequence.")
        return

    email1 = emails[0]
    sent_statuses = {"sent", "opened", "clicked", "replied"}

    # ── Step 1: start via API ─────────────────────────────────────────────────
    _banner("Step 1 — Start sequence via POST /api/v1/sequences/{id}/start")
    try:
        data = api_start_sequence(api_url, sequence_id)
        _ok(f"API response: {data}")
    except requests.HTTPError as exc:
        _err(f"API returned {exc.response.status_code}: {exc.response.text}")
        return
    except requests.ConnectionError:
        _err(f"Cannot reach {api_url} — is the FastAPI server running?")
        return

    # ── Step 2: wait for email 1 to be sent by Celery worker ─────────────────
    _banner("Step 2 — Waiting for email 1 to be sent by Celery worker")
    ok = wait_for(
        lambda db, eid=email1.id: (
            db.query(EmailModel)
            .filter(EmailModel.id == eid)
            .first()
            .status in sent_statuses
        ),
        timeout=timeout,
        poll=poll,
        label=f"email 1 (id={email1.id}) sent",
    )
    if not ok:
        _err("Timed out waiting for email 1. Check the Celery worker and SMTP config.")
        return

    db = SessionLocal()
    try:
        email1_fresh = db.query(EmailModel).filter(EmailModel.id == email1.id).first()
        _ok(f"Email 1 sent!  message_id={email1_fresh.message_id}")
        sent_to = contact.mail_address if contact else "?"
    finally:
        db.close()

    # ── Step 3: YOU reply to the email ───────────────────────────────────────
    _banner("Step 3 — YOUR ACTION REQUIRED")
    print()
    print(f"  An email was sent to : {sent_to}")
    print(f"  Subject              : {email1.subject}")
    print(f"  From                 : (configured SENDER_EMAIL in .env)")
    print()
    print("  ► Open your inbox and reply to that email NOW.")
    print("  ► Any reply text is fine — the system just needs the In-Reply-To header.")
    print()
    print(f"  The test will poll the DB every {poll}s for up to {reply_timeout_minutes} minutes.")
    print(f"  Celery beat (poll_imap_replies) will detect your reply automatically.")
    print(f"  You do NOT need to run anything — just reply and wait.")
    print()
    input("  Press ENTER when you have sent the reply (or just wait) ... ")

    # ── Step 4: wait for email_reply row in DB (Celery beat does the IMAP poll) ─
    _banner("Step 4 — Waiting for Celery beat to detect reply (email_reply row in DB)")
    reply_timeout_sec = reply_timeout_minutes * 60
    ok = wait_for(
        lambda db: db.query(EmailReplyModel).filter(
            EmailReplyModel.sequence_id == sequence_id,
        ).first() is not None,
        timeout=reply_timeout_sec,
        poll=poll,
        label="email_reply row in DB",
    )
    if not ok:
        _err(f"No reply detected after {reply_timeout_minutes} min.")
        _err("Check: Celery beat is running, IMAP credentials in .env are correct.")
        _err(f"       IMAP_POLL_INTERVAL is set to {os.environ.get('IMAP_POLL_INTERVAL', '120')}s")
        _print_final_state(sequence_id)
        return
    _ok("Reply detected by Celery beat!")

    # ── Step 5: sequence.status == "interrupted" ──────────────────────────────
    _banner("Step 5 — Waiting for sequence to be marked interrupted")
    ok = wait_for(
        lambda db: db.query(SequenceModel).filter(
            SequenceModel.id == sequence_id,
            SequenceModel.status == "interrupted",
        ).first() is not None,
        timeout=timeout,
        poll=poll,
        label="sequence.status == interrupted",
    )
    if not ok:
        _warn("Sequence not yet 'interrupted' — may still be processing.")

    # ── Step 6: Agent 4 response email sent ───────────────────────────────────
    _banner("Step 6 — Waiting for Agent 4 response email to be sent")
    _info("Agent 4 generates a personalized response (LLM call ~10-30s) then sends via SMTP.")
    ok = wait_for(
        lambda db: db.query(EmailModel).filter(
            EmailModel.sequence_id == sequence_id,
            EmailModel.in_reply_to_message_id.isnot(None),
            EmailModel.status == "sent",
        ).first() is not None,
        timeout=120,  # allow extra time for LLM
        poll=poll,
        label="Agent 4 response email sent",
    )
    if not ok:
        _warn("Response email not yet sent — Agent 4 or SMTP may still be processing.")

    # ── Step 7: assertions ────────────────────────────────────────────────────
    _banner("Step 7 — Final assertions")
    db = SessionLocal()
    try:
        seq_final     = db.query(SequenceModel).filter(SequenceModel.id == sequence_id).first()
        contact_final = db.query(ContactModel).filter(
            ContactModel.id_contact == seq.contact_id
        ).first()
        reply_count   = db.query(EmailReplyModel).filter(
            EmailReplyModel.sequence_id == sequence_id
        ).count()
        response_email = db.query(EmailModel).filter(
            EmailModel.sequence_id == sequence_id,
            EmailModel.in_reply_to_message_id.isnot(None),
        ).first()

        checks = [
            ("sequence.status == interrupted", seq_final and seq_final.status == "interrupted"),
            ("contact.status == replied",       contact_final and contact_final.status == "replied"),
            ("email_reply row exists",          reply_count > 0),
            ("response email exists",           response_email is not None),
            ("response email sent",             response_email and response_email.status == "sent"),
        ]

        all_passed = True
        for label, passed in checks:
            if passed:
                _ok(f"✓  {label}")
            else:
                _warn(f"✗  {label}")
                all_passed = False

        if all_passed:
            _ok("All assertions passed.")
        else:
            _warn("Some assertions failed — see above. The system may still be processing.")
    finally:
        db.close()

    _banner("Final DB state")
    _print_final_state(sequence_id)
    _ok("Scenario 2 complete.")


# ─── Entrypoint ───────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="E2E production test — drives the full system via API + Celery",
    )
    parser.add_argument("--scenario",       type=int, choices=[1, 2], required=True)
    parser.add_argument("--sequence-id",    type=int, default=6, metavar="ID")
    parser.add_argument("--api-url",        type=str, default="http://localhost:8000", metavar="URL")
    parser.add_argument("--poll",           type=int, default=5,   metavar="SECONDS",
                        help="DB poll interval in seconds (default: 5)")
    parser.add_argument("--timeout",        type=int, default=120, metavar="SECONDS",
                        help="Seconds to wait for each step (default: 120)")
    parser.add_argument("--reply-timeout",  type=int, default=15,  metavar="MINUTES",
                        help="Scenario 2: minutes to wait for your reply (default: 15)")
    args = parser.parse_args()

    print()
    print("=" * 64)
    print("  E2E Production Test — Full System (API → Celery → SMTP → IMAP)")
    print("=" * 64)
    _info(f"Scenario    : {args.scenario}")
    _info(f"Sequence ID : {args.sequence_id}")
    _info(f"API URL     : {args.api_url}")
    _info(f"Poll        : every {args.poll}s")
    _info(f"Step timeout: {args.timeout}s per step")
    print()
    _info("Prerequisites:")
    _info("  FastAPI:       uvicorn main:app --port 8000")
    _info("  Celery worker: celery -A services.sequence_sender2 worker --loglevel=info")
    _info("  Celery beat:   celery -A services.sequence_sender2 beat --loglevel=info")
    _info("  Redis:         running on REDIS_URL from .env")
    print()

    if args.scenario == 1:
        scenario_1(args.sequence_id, args.api_url, args.poll, args.timeout)
    else:
        scenario_2(args.sequence_id, args.api_url, args.poll, args.timeout, args.reply_timeout)


if __name__ == "__main__":
    main()
