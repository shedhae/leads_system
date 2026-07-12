"""
Email API Router

Endpoint:
  PATCH /emails/{id}   update subject/body/delay_days of an email — only if
                       its parent sequence is still in "draft" status
                       (you cannot edit an email after sending has started).
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from api.dependencies import get_db
from db.Crud.email import update_email
from db.models.email import Email as EmailModel
from db.models.sequence import Sequence as SequenceModel
from db.schemas.email import Email, EmailUpdate

router = APIRouter()


class EmailEditRequest(BaseModel):
    """Fields a user can edit on a draft email."""
    subject:    Optional[str] = None
    body:       Optional[str] = None
    delay_days: Optional[int] = None


@router.patch("/{email_id}", response_model=Email, summary="Edit a draft email")
def update_email_endpoint(
    email_id: int,
    body: EmailEditRequest,
    db: Session = Depends(get_db),
):
    """
    Edit subject, body, and/or delay_days of an email.

    Allowed only when the parent sequence is in **draft** status.
    Once the sequence is started, emails are locked from manual edits.
    """
    email_db = db.query(EmailModel).filter(EmailModel.id == email_id).first()
    if not email_db:
        raise HTTPException(status_code=404, detail="Email not found")

    sequence = db.query(SequenceModel).filter(
        SequenceModel.id == email_db.sequence_id
    ).first()
    if not sequence:
        raise HTTPException(status_code=404, detail="Parent sequence not found")

    if sequence.status not in ("draft", "validated"):
        raise HTTPException(
            status_code=400,
            detail=(
                f"Cannot edit emails in a '{sequence.status}' sequence. "
                "Only draft or validated sequences are editable."
            ),
        )

    update_payload = EmailUpdate(**body.model_dump(exclude_unset=True))

    updated = update_email(email_id, update_payload, db=db)
    if not updated:
        raise HTTPException(status_code=404, detail="Email not found")

    return updated
