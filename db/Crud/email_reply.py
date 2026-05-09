"""
EmailReply CRUD Operations
"""

from datetime import datetime
from typing import Optional, List
from sqlalchemy.orm import Session

from db.models.email_reply import EmailReply as EmailReplyModel
from db.schemas.email_reply import EmailReply, EmailReplyCreate
from db.database import SessionLocal


# ═══════════════════════════════════════════════════════════════════════════════
# CREATE
# ═══════════════════════════════════════════════════════════════════════════════

def create_email_reply(
    email_id:     int,
    sequence_id:  int,
    from_address: str,
    subject:      Optional[str] = None,
    body:         Optional[str] = None,
    received_at:  Optional[datetime] = None,
    thread_id:    Optional[str] = None,
    db:           Optional[Session] = None,
) -> EmailReply:
    """
    Save an inbound reply received from Postmark webhook.

    Args:
        email_id:     ID of the sent email that was replied to
        sequence_id:  ID of the parent sequence (denormalized for fast queries)
        from_address: Client's email address
        subject:      Reply subject line
        body:         Reply body text
        received_at:  When the reply arrived (defaults to now)
        thread_id:    Postmark MessageID of the reply for deduplication
        db:           Optional DB session (auto-created if not provided)

    Returns:
        EmailReply schema object
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True

    try:
        db_reply = EmailReplyModel(
            email_id=email_id,
            sequence_id=sequence_id,
            from_address=from_address,
            subject=subject,
            body=body,
            received_at=received_at or datetime.utcnow(),
            thread_id=thread_id,
        )
        db.add(db_reply)
        db.commit()
        db.refresh(db_reply)
        return _to_schema(db_reply)

    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# READ
# ═══════════════════════════════════════════════════════════════════════════════

def get_reply(reply_id: int, db: Optional[Session] = None) -> Optional[EmailReply]:
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    try:
        row = db.query(EmailReplyModel).filter(EmailReplyModel.id == reply_id).first()
        return _to_schema(row) if row else None
    finally:
        if should_close:
            db.close()


def get_replies_for_email(email_id: int, db: Optional[Session] = None) -> List[EmailReply]:
    """All replies received for a specific sent email."""
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    try:
        rows = (
            db.query(EmailReplyModel)
            .filter(EmailReplyModel.email_id == email_id)
            .order_by(EmailReplyModel.received_at.asc())
            .all()
        )
        return [_to_schema(r) for r in rows]
    finally:
        if should_close:
            db.close()


def get_replies_for_sequence(sequence_id: int, db: Optional[Session] = None) -> List[EmailReply]:
    """All replies for a sequence — used by Agent 4 when generating a response."""
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    try:
        rows = (
            db.query(EmailReplyModel)
            .filter(EmailReplyModel.sequence_id == sequence_id)
            .order_by(EmailReplyModel.received_at.asc())
            .all()
        )
        return [_to_schema(r) for r in rows]
    finally:
        if should_close:
            db.close()


def reply_exists(thread_id: str, db: Optional[Session] = None) -> bool:
    """Check if a reply with this Postmark MessageID was already saved (deduplication)."""
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    try:
        return (
            db.query(EmailReplyModel)
            .filter(EmailReplyModel.thread_id == thread_id)
            .first()
        ) is not None
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# HELPER
# ═══════════════════════════════════════════════════════════════════════════════

def _to_schema(row: EmailReplyModel) -> EmailReply:
    return EmailReply(
        id=row.id,
        email_id=row.email_id,
        sequence_id=row.sequence_id,
        from_address=row.from_address,
        subject=row.subject,
        body=row.body,
        received_at=row.received_at,
        thread_id=row.thread_id,
    )
