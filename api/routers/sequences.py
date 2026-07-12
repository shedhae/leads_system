"""
Sequence API Router

Endpoints:
  GET  /sequences/{id}          get sequence details + all emails
  POST /sequences/{id}/validate mark a draft sequence as validated (admin approval)
  POST /sequences/{id}/start    activate a validated sequence (begins sending)
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from api.dependencies import get_db
from services.rate_limit import SEQ_START_LIMIT, limiter

# Fail-fast input validation — sequence IDs are positive bigints.
SequenceIdT = Annotated[
    int,
    Path(gt=0, le=2**63 - 1, description="Sequence ID (positive int)"),
]
SequenceStatus = Literal["draft", "validated", "active", "completed", "interrupted"]
from db.models.sequence import Sequence as SequenceModel
from db.models.email import Email as EmailModel
from db.models.email_reply import EmailReply as EmailReplyModel
from db.models.contact import Contact as ContactModel
from services.sequence_sender2 import start_sequence

router = APIRouter()


# ═══════════════════════════════════════════════════════════════════════════════
# RESPONSE SCHEMAS
# ═══════════════════════════════════════════════════════════════════════════════

class InboundReply(BaseModel):
    """A reply received from the prospect on a sent email."""
    id:            int
    email_id:      int
    from_address:  str
    subject:       Optional[str]
    body:          Optional[str]
    received_at:   Optional[str]
    thread_id:     Optional[str]


class EmailDetail(BaseModel):
    id:                     int
    subject:                str
    body:                   str
    status:                 str
    delay_days:             int
    scheduled_at:           Optional[str]
    sent_at:                Optional[str]
    opened_at:              Optional[str]
    clicked_at:             Optional[str]
    replied_at:             Optional[str]
    updated_at:             Optional[str]    = None
    message_id:             Optional[str]    = None
    in_reply_to_message_id: Optional[str]    = None
    replies:                List[InboundReply] = []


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
        .order_by(EmailModel.delay_days.asc(), EmailModel.created_at.asc())
        .all()
    )

    # Pre-fetch all inbound replies for this sequence in one query, then bucket
    # them by email_id so we avoid N+1 lookups inside the list comprehension.
    replies_db = (
        db.query(EmailReplyModel)
        .filter(EmailReplyModel.sequence_id == sequence_id)
        .order_by(EmailReplyModel.received_at.asc())
        .all()
    )
    replies_by_email: dict[int, list[EmailReplyModel]] = {}
    for r in replies_db:
        replies_by_email.setdefault(r.email_id, []).append(r)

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
            updated_at=e.updated_at.isoformat() if e.updated_at else None,
            message_id=e.message_id,
            in_reply_to_message_id=e.in_reply_to_message_id,
            replies=[
                InboundReply(
                    id=r.id,
                    email_id=r.email_id,
                    from_address=r.from_address,
                    subject=r.subject,
                    body=r.body,
                    received_at=r.received_at.isoformat() if r.received_at else None,
                    thread_id=r.thread_id,
                )
                for r in replies_by_email.get(e.id, [])
            ],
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


@router.post("/{sequence_id}/validate", summary="Validate sequence")
def validate_sequence_endpoint(
    sequence_id: int,
    db: Session = Depends(get_db),
):
    """
    Admin approval step — mark a **draft** sequence as validated.

    A validated sequence has been reviewed and approved by the admin.
    Only validated sequences can be started.

    - Transitions: draft → validated
    """
    seq = db.query(SequenceModel).filter(SequenceModel.id == sequence_id).first()
    if not seq:
        raise HTTPException(status_code=404, detail="Sequence not found")
    if seq.status != "draft":
        raise HTTPException(
            status_code=400,
            detail=f"Only draft sequences can be validated. Current status: '{seq.status}'.",
        )

    seq.status = "validated"
    seq.updated_at = datetime.now(timezone.utc)
    db.commit()

    return {"ok": True, "sequence_id": sequence_id, "status": "validated"}


@router.post("/{sequence_id}/start", summary="Start sequence")
@limiter.limit(SEQ_START_LIMIT)  # triggers SMTP scheduling — strict per-user cap
def start_sequence_endpoint(
    request: Request,
    sequence_id: SequenceIdT,
    db: Session = Depends(get_db),
):
    """
    Activate a **validated** sequence — schedules emails and begins sending.

    - Requires sequence to be in 'validated' status (admin must approve first)
    - Sets sequence.status = "active"
    - Calculates scheduled_at for each email based on delay_days
    - Queues Celery tasks that send via SMTP at the scheduled time

    Returns the count of emails scheduled.
    """
    seq = db.query(SequenceModel).filter(SequenceModel.id == sequence_id).first()
    if not seq:
        raise HTTPException(status_code=404, detail="Sequence not found")
    if seq.status != "validated":
        raise HTTPException(
            status_code=400,
            detail=(
                f"Sequence must be validated before starting. Current status: '{seq.status}'. "
                "Use POST /validate to approve the sequence first."
            ),
        )

    result = start_sequence(sequence_id)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error", "Failed to start sequence"))

    return JSONResponse(
        status_code=200,
        content=jsonable_encoder(result),
    )
