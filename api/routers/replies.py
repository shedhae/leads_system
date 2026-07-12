"""
Reply Approval Router — human-in-the-loop validation for Agent 4 responses.

OWASP LLM06 (Excessive Agency) mitigation
-----------------------------------------
Inbound prospect replies trigger Agent 4 to generate a response email. That
response USED to be sent automatically — a prompt-injected reply could
therefore extract behaviour from our LLM and ship the result over SMTP with
no human in the loop.

This router mirrors the validate-then-start flow already used for drip
sequences: the admin sees the generated reply in the dashboard, edits it if
desired, and then either approves (→ SMTP send) or rejects (terminal).

Endpoints
---------
  GET    /replies/awaiting-approval        list all responses waiting for admin
  GET    /replies/{id}                     fetch one response (with context)
  PATCH  /replies/{id}                     edit subject and/or body before approving
  POST   /replies/{id}/approve             validate → dispatch SMTP send
  POST   /replies/{id}/reject              discard (terminal)

State machine for response emails (those with in_reply_to_message_id IS NOT NULL)
  awaiting_approval ──approve──> pending ──(Celery)──> sent / failed
                   ╰──reject ──> rejected (terminal)
                   ╰──edit   ──> awaiting_approval (stays)
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Annotated, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from api.dependencies import get_db
from db.models.contact import Contact as ContactModel
from db.models.email import Email as EmailModel, EmailStatus
from db.models.email_reply import EmailReply as EmailReplyModel
from db.models.sequence import Sequence as SequenceModel
from services.audit_log import audit
from services.output_guard import scrub_outbound_email

logger = logging.getLogger(__name__)

router = APIRouter()


# Reuse the same id constraint as sequences
EmailIdT = Annotated[
    int,
    Path(gt=0, le=2**63 - 1, description="Email ID (positive int)"),
]


# ═══════════════════════════════════════════════════════════════════════════════
# SCHEMAS
# ═══════════════════════════════════════════════════════════════════════════════

class ReplyApprovalItem(BaseModel):
    """A generated reply response waiting for admin validation."""
    id: int
    sequence_id: int
    campaign_id: Optional[str] = None
    contact_name: Optional[str] = None
    contact_email: Optional[str] = None
    subject: str
    body: str
    status: str
    in_reply_to_message_id: Optional[str] = None
    created_at: Optional[str] = None
    # Context: the original inbound reply being responded to
    original_reply_subject: Optional[str] = None
    original_reply_body: Optional[str] = None
    original_reply_received_at: Optional[str] = None


class ReplyEditRequest(BaseModel):
    subject: Optional[str] = Field(default=None, max_length=300)
    body: Optional[str] = Field(default=None, max_length=10_000)


class ReplyApprovalResult(BaseModel):
    ok: bool
    email_id: int
    status: str
    detail: Optional[str] = None
    scrub_issues: int = 0


# ═══════════════════════════════════════════════════════════════════════════════
# INTERNAL HELPERS
# ═══════════════════════════════════════════════════════════════════════════════

def _is_reply_response(email: EmailModel) -> bool:
    """A reply response is an email row whose in_reply_to_message_id is set."""
    return bool(email.in_reply_to_message_id)


def _get_reply_email_or_404(email_id: int, db: Session) -> EmailModel:
    email = db.query(EmailModel).filter(EmailModel.id == email_id).first()
    if not email:
        raise HTTPException(status_code=404, detail="Reply response not found")
    if not _is_reply_response(email):
        # Refuse to operate on regular drip emails through this router —
        # they have their own validate/start flow at the sequence level.
        raise HTTPException(
            status_code=400,
            detail="This email is not a reply response (use /sequences/* endpoints).",
        )
    return email


def _build_context(email: EmailModel, db: Session) -> ReplyApprovalItem:
    seq = db.query(SequenceModel).filter(SequenceModel.id == email.sequence_id).first()
    contact = (
        db.query(ContactModel).filter(ContactModel.id_contact == seq.contact_id).first()
        if seq else None
    )
    # The most recent inbound reply on this sequence — the one we're replying to.
    original = (
        db.query(EmailReplyModel)
        .filter(EmailReplyModel.sequence_id == email.sequence_id)
        .order_by(EmailReplyModel.received_at.desc())
        .first()
        if seq else None
    )

    return ReplyApprovalItem(
        id=email.id,
        sequence_id=email.sequence_id,
        campaign_id=seq.campaign_id if seq else None,
        contact_name=contact.name if contact else None,
        contact_email=contact.mail_address if contact else None,
        subject=email.subject,
        body=email.body,
        status=email.status.value if hasattr(email.status, "value") else str(email.status),
        in_reply_to_message_id=email.in_reply_to_message_id,
        created_at=email.created_at.isoformat() if email.created_at else None,
        original_reply_subject=(original.subject if original else None),
        original_reply_body=(original.body if original else None),
        original_reply_received_at=(
            original.received_at.isoformat() if original and original.received_at else None
        ),
    )


# ═══════════════════════════════════════════════════════════════════════════════
# ENDPOINTS
# ═══════════════════════════════════════════════════════════════════════════════

@router.get(
    "/awaiting-approval",
    response_model=List[ReplyApprovalItem],
    summary="List reply responses waiting for admin validation",
)
def list_awaiting_approval(db: Session = Depends(get_db)):
    """
    Return all Agent-4-generated reply responses currently in the
    `awaiting_approval` state, newest first.
    """
    emails = (
        db.query(EmailModel)
        .filter(EmailModel.status == EmailStatus.AWAITING_APPROVAL)
        .filter(EmailModel.in_reply_to_message_id.isnot(None))
        .order_by(EmailModel.created_at.desc())
        .all()
    )
    return [_build_context(e, db) for e in emails]


@router.get(
    "/{email_id}",
    response_model=ReplyApprovalItem,
    summary="Get one reply response (with original inbound context)",
)
def get_reply_response(email_id: EmailIdT, db: Session = Depends(get_db)):
    email = _get_reply_email_or_404(email_id, db)
    return _build_context(email, db)


@router.patch(
    "/{email_id}",
    response_model=ReplyApprovalItem,
    summary="Edit a pending reply response before approval",
)
def edit_reply_response(
    email_id: EmailIdT,
    body: ReplyEditRequest,
    db: Session = Depends(get_db),
):
    """
    Edit subject and/or body of a reply response that's still
    `awaiting_approval`. Once approved or rejected, edits are refused.
    """
    email = _get_reply_email_or_404(email_id, db)
    if email.status != EmailStatus.AWAITING_APPROVAL:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Cannot edit a reply in status '{email.status.value}'. "
                "Only awaiting_approval reply responses are editable."
            ),
        )

    payload = body.model_dump(exclude_unset=True)
    if not payload:
        raise HTTPException(status_code=400, detail="No fields to update.")

    if "subject" in payload and payload["subject"] is not None:
        email.subject = payload["subject"]
    if "body" in payload and payload["body"] is not None:
        email.body = payload["body"]
    email.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(email)

    audit(
        "reply_response_edited",
        email_id=email_id,
        sequence_id=email.sequence_id,
        fields=list(payload.keys()),
    )
    return _build_context(email, db)


@router.post(
    "/{email_id}/approve",
    response_model=ReplyApprovalResult,
    summary="Approve a reply response and dispatch SMTP send",
)
def approve_reply_response(
    request: Request,
    email_id: EmailIdT,
    db: Session = Depends(get_db),
):
    """
    Admin validates the generated reply. We re-run the LLM05 output scrubber
    on the (possibly edited) content; if it blocks, the email stays in
    `awaiting_approval` so the admin must edit again. Otherwise we transition
    to `pending` and dispatch `send_response_email_task`.
    """
    email = _get_reply_email_or_404(email_id, db)
    if email.status != EmailStatus.AWAITING_APPROVAL:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot approve a reply in status '{email.status.value}'.",
        )

    # Re-scrub at the approval boundary — the admin may have edited the body.
    scrub = scrub_outbound_email(email.subject, email.body, context="reply_approve")
    if scrub.block_send:
        audit(
            "reply_response_approval_blocked",
            email_id=email_id,
            sequence_id=email.sequence_id,
            user_id=getattr(request.state, "user_id", None),
            issue_count=len(scrub.issues),
        )
        raise HTTPException(
            status_code=400,
            detail={
                "error": "blocked_by_output_scrubber",
                "issues": scrub.issues,
                "message": (
                    "Output scrubber blocked this reply. Edit the body to remove "
                    "the flagged content, then try approving again."
                ),
            },
        )

    # Persist any scrub-side cleanup (length truncation, etc.) and flip status.
    now = datetime.now(timezone.utc)
    email.subject     = scrub.subject
    email.body        = scrub.body
    email.status      = EmailStatus.PENDING
    email.scheduled_at = now
    email.updated_at  = now
    db.commit()

    # Dispatch the SMTP send via the existing Celery task.
    from services.sequence_sender2 import send_response_email_task
    send_response_email_task.apply_async(args=[email_id])

    audit(
        "reply_response_approved",
        email_id=email_id,
        sequence_id=email.sequence_id,
        user_id=getattr(request.state, "user_id", None),
        scrub_issues=len(scrub.issues),
    )

    return ReplyApprovalResult(
        ok=True,
        email_id=email_id,
        status=EmailStatus.PENDING.value,
        scrub_issues=len(scrub.issues),
    )


@router.post(
    "/{email_id}/reject",
    response_model=ReplyApprovalResult,
    summary="Reject a generated reply response (terminal — never sent)",
)
def reject_reply_response(
    request: Request,
    email_id: EmailIdT,
    db: Session = Depends(get_db),
):
    """
    Admin discards the generated reply. The email is moved to `rejected`
    and will NEVER be sent. Stored for audit/forensic purposes.
    """
    email = _get_reply_email_or_404(email_id, db)
    if email.status not in (EmailStatus.AWAITING_APPROVAL,):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot reject a reply in status '{email.status.value}'.",
        )

    email.status     = EmailStatus.REJECTED
    email.updated_at = datetime.now(timezone.utc)
    db.commit()

    audit(
        "reply_response_rejected",
        email_id=email_id,
        sequence_id=email.sequence_id,
        user_id=getattr(request.state, "user_id", None),
    )

    return ReplyApprovalResult(
        ok=True,
        email_id=email_id,
        status=EmailStatus.REJECTED.value,
    )
