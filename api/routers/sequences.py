"""
Sequence API Router

Endpoints:
  GET  /sequences/{id}        get sequence details + all emails
  POST /sequences/{id}/start  activate a draft sequence (begins sending)
"""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from api.dependencies import get_db
from db.models.sequence import Sequence as SequenceModel
from db.models.email import Email as EmailModel
from db.models.contact import Contact as ContactModel
from services.sequence_sender2 import start_sequence

router = APIRouter()


# ═══════════════════════════════════════════════════════════════════════════════
# RESPONSE SCHEMAS
# ═══════════════════════════════════════════════════════════════════════════════

class EmailDetail(BaseModel):
    id:           int
    subject:      str
    body:         str
    status:       str
    delay_days:   int
    scheduled_at: Optional[str]
    sent_at:      Optional[str]
    opened_at:    Optional[str]
    clicked_at:   Optional[str]
    replied_at:   Optional[str]


class SequenceDetail(BaseModel):
    id:            int
    campaign_id:   str
    status:        str
    quality_score: Optional[int]
    contact_name:  Optional[str]
    contact_email: Optional[str]
    contact_title: Optional[str]
    created_at:    Optional[str]
    started_at:    Optional[str]
    completed_at:  Optional[str]
    emails:        List[EmailDetail]


# ═══════════════════════════════════════════════════════════════════════════════
# ENDPOINTS
# ═══════════════════════════════════════════════════════════════════════════════

@router.get("/{sequence_id}", response_model=SequenceDetail, summary="Get sequence")
def get_sequence_endpoint(
    sequence_id: int,
    db: Session = Depends(get_db),
):
    """Get full sequence details including all emails and their send status."""
    seq = db.query(SequenceModel).filter(SequenceModel.id == sequence_id).first()
    if not seq:
        raise HTTPException(status_code=404, detail="Sequence not found")

    contact = db.query(ContactModel).filter(
        ContactModel.id_contact == seq.contact_id
    ).first()

    emails_db = (
        db.query(EmailModel)
        .filter(EmailModel.sequence_id == sequence_id)
        .order_by(EmailModel.delay_days.asc())
        .all()
    )

    emails = [
        EmailDetail(
            id=e.id,
            subject=e.subject,
            body=e.body,
            status=e.status.value if hasattr(e.status, "value") else e.status,
            delay_days=e.delay_days,
            scheduled_at=e.scheduled_at.isoformat() if e.scheduled_at else None,
            sent_at=e.sent_at.isoformat() if e.sent_at else None,
            opened_at=e.opened_at.isoformat() if e.opened_at else None,
            clicked_at=e.clicked_at.isoformat() if e.clicked_at else None,
            replied_at=e.replied_at.isoformat() if e.replied_at else None,
        )
        for e in emails_db
    ]

    return SequenceDetail(
        id=seq.id,
        campaign_id=seq.campaign_id,
        status=seq.status,
        quality_score=seq.quality_score,
        contact_name=contact.name if contact else None,
        contact_email=contact.mail_address if contact else None,
        contact_title=contact.title if contact else None,
        created_at=seq.created_at.isoformat() if seq.created_at else None,
        started_at=seq.started_at.isoformat() if seq.started_at else None,
        completed_at=seq.completed_at.isoformat() if seq.completed_at else None,
        emails=emails,
    )


@router.post("/{sequence_id}/start", summary="Start sequence")
def start_sequence_endpoint(
    sequence_id: int,
    db: Session = Depends(get_db),
):
    """
    Activate a **draft** sequence — schedules emails and begins sending.

    - Sets sequence.status = "active"
    - Calculates scheduled_at for each email based on delay_days
    - Queues Celery tasks that send via Postmark at the right time

    Returns the count of emails scheduled.
    """
    seq = db.query(SequenceModel).filter(SequenceModel.id == sequence_id).first()
    if not seq:
        raise HTTPException(status_code=404, detail="Sequence not found")
    if seq.status != "draft":
        raise HTTPException(
            status_code=400,
            detail=f"Sequence is already '{seq.status}'. Only draft sequences can be started.",
        )

    result = start_sequence(sequence_id)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error", "Failed to start sequence"))

    return result
