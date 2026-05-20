"""
Notifications API Router

Endpoints:
  GET    /notifications                list recent notifications (newest first)
  GET    /notifications/unread-count   small payload — used by navbar polling
  POST   /notifications/{id}/read      mark a single notification as read
  POST   /notifications/read-all       mark every notification as read

Auth: protected by the global Bearer dependency wired in main.py.
"""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from api.dependencies import get_db
from db.Crud.notification import (
    count_unread,
    list_notifications,
    mark_all_read,
    mark_read,
)

router = APIRouter()


class NotificationOut(BaseModel):
    id:                  int
    kind:                str
    title:               str
    message:             str
    related_campaign_id: Optional[str] = None
    related_contact_id:  Optional[int] = None
    is_read:             bool
    created_at:          datetime

    class Config:
        from_attributes = True


class UnreadCount(BaseModel):
    unread: int


@router.get("", response_model=List[NotificationOut], summary="List notifications")
def get_notifications(
    limit: int = Query(default=30, ge=1, le=100),
    only_unread: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    return list_notifications(limit=limit, only_unread=only_unread, db=db)


@router.get("/unread-count", response_model=UnreadCount, summary="Unread count (cheap)")
def get_unread_count(db: Session = Depends(get_db)):
    return UnreadCount(unread=count_unread(db=db))


@router.post("/{notif_id}/read", summary="Mark one notification as read")
def post_mark_read(notif_id: int, db: Session = Depends(get_db)):
    if not mark_read(notif_id, db=db):
        raise HTTPException(status_code=404, detail="Notification not found")
    return {"ok": True}


@router.post("/read-all", summary="Mark all notifications as read")
def post_mark_all_read(db: Session = Depends(get_db)):
    updated = mark_all_read(db=db)
    return {"ok": True, "updated": updated}
