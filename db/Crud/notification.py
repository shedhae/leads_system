"""
Notification CRUD helpers.

Keep the surface tiny — the only writer is `create_notification`, called from
event sites (reply webhook, campaign-completion). Readers are the navbar
polling endpoint and the mark-read mutations.
"""

from __future__ import annotations

import logging
from typing import List, Optional

from sqlalchemy.orm import Session

from db.database import SessionLocal
from db.models.notification import Notification

logger = logging.getLogger(__name__)


def create_notification(
    *,
    kind: str,
    title: str,
    message: str,
    related_campaign_id: Optional[str] = None,
    related_contact_id: Optional[int] = None,
    db: Optional[Session] = None,
) -> Optional[Notification]:
    """
    Persist a new notification. Never raises — notification failures must not
    take down the calling event handler (reply webhook, campaign completion).
    Returns the created row, or None if the insert failed.
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True

    try:
        notif = Notification(
            kind=kind,
            title=title,
            message=message,
            related_campaign_id=related_campaign_id,
            related_contact_id=related_contact_id,
        )
        db.add(notif)
        db.commit()
        db.refresh(notif)
        return notif
    except Exception as exc:
        logger.warning("create_notification failed: %s", str(exc)[:200])
        try:
            db.rollback()
        except Exception:
            pass
        return None
    finally:
        if should_close:
            db.close()


def list_notifications(
    *, limit: int = 30, only_unread: bool = False, db: Optional[Session] = None
) -> List[Notification]:
    """Most recent first."""
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True

    try:
        query = db.query(Notification)
        if only_unread:
            query = query.filter(Notification.is_read.is_(False))
        return (
            query.order_by(Notification.created_at.desc())
                 .limit(limit)
                 .all()
        )
    finally:
        if should_close:
            db.close()


def count_unread(db: Optional[Session] = None) -> int:
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    try:
        return (
            db.query(Notification)
              .filter(Notification.is_read.is_(False))
              .count()
        )
    finally:
        if should_close:
            db.close()


def mark_read(notif_id: int, db: Optional[Session] = None) -> bool:
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    try:
        row = db.query(Notification).filter(Notification.id == notif_id).first()
        if not row:
            return False
        if not row.is_read:
            row.is_read = True
            db.commit()
        return True
    finally:
        if should_close:
            db.close()


def mark_all_read(db: Optional[Session] = None) -> int:
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    try:
        updated = (
            db.query(Notification)
              .filter(Notification.is_read.is_(False))
              .update({Notification.is_read: True}, synchronize_session=False)
        )
        db.commit()
        return int(updated or 0)
    finally:
        if should_close:
            db.close()
