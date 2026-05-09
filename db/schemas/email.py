"""
Email Pydantic Schemas

Validation schemas for API input/output and data validation.
"""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


# ═══════════════════════════════════════════════════════════════════════════════
# EMAIL STATUS
# ═══════════════════════════════════════════════════════════════════════════════

class EmailStatus(str):
    """Email status values"""
    PENDING = "pending"
    SCHEDULED = "scheduled"
    PROCESSING = "processing"
    SENT = "sent"
    DELIVERED = "delivered"
    OPENED = "opened"
    CLICKED = "clicked"
    REPLIED = "replied"
    FAILED = "failed"


# ═══════════════════════════════════════════════════════════════════════════════
# EMAIL CREATE (Request Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class EmailCreate(BaseModel):
    """Request schema for creating an email"""
    
    sequence_id: int = Field(description="Sequence ID (foreign key)")
    subject: str = Field(description="Email subject line")
    body: str = Field(description="Email body content")
    message_id: Optional[str] = Field(default=None, description="SMTP Message-ID header for reply tracking")
    delay_days: int = Field(default=0, description="Days to delay before sending")
    scheduled_at: Optional[datetime] = Field(default=None, description="When email is scheduled to be sent")
    attempts: int = Field(default=0, description="Number of send attempts made")
    max_attempts: int = Field(default=3, description="Maximum number of send attempts allowed")
    last_attempt_at: Optional[datetime] = Field(default=None, description="Timestamp of last send attempt")
    is_processing: Optional[bool] = Field(default=None, description="Whether a worker is sending this email")
    status: str = Field(
        default="pending",
        description=(
            "Email status: pending, scheduled, processing, sent, delivered, "
            "opened, clicked, replied, or failed"
        )
    )


# ═══════════════════════════════════════════════════════════════════════════════
# EMAIL UPDATE (Request Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class EmailUpdate(BaseModel):
    """Request schema for updating an email"""
    
    subject: Optional[str] = Field(default=None, description="Updated subject line")
    body: Optional[str] = Field(default=None, description="Updated body content")
    message_id: Optional[str] = Field(default=None, description="Updated SMTP Message-ID header")
    delay_days: Optional[int] = Field(default=None, description="Updated delay days")
    status: Optional[str] = Field(default=None, description="Updated status")
    scheduled_at: Optional[datetime] = Field(default=None, description="Updated scheduled time")
    attempts: Optional[int] = Field(default=None, description="Updated attempts count")
    max_attempts: Optional[int] = Field(default=None, description="Updated max attempts")
    last_attempt_at: Optional[datetime] = Field(default=None, description="Updated last attempt time")
    is_processing: Optional[bool] = Field(default=None, description="Updated processing flag")


# ═══════════════════════════════════════════════════════════════════════════════
# EMAIL RESPONSE (Output Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class Email(BaseModel):
    """Email response object"""
    
    id: int = Field(description="Unique email identifier")
    sequence_id: int = Field(description="Sequence ID (foreign key)")
    subject: str = Field(description="Email subject line")
    body: str = Field(description="Email body content")
    message_id: Optional[str] = Field(default=None, description="SMTP Message-ID header for reply tracking")
    status: str = Field(description="Email status")
    delay_days: int = Field(description="Days to delay before sending")
    scheduled_at: Optional[datetime] = Field(default=None, description="When email is scheduled to be sent")
    created_at: datetime = Field(description="Record creation timestamp")
    updated_at: datetime = Field(description="Last update timestamp")
    sent_at: Optional[datetime] = Field(default=None, description="When email was sent")
    delivered_at: Optional[datetime] = Field(default=None, description="When email was delivered")
    opened_at: Optional[datetime] = Field(default=None, description="When email was first opened")
    clicked_at: Optional[datetime] = Field(default=None, description="When email link was clicked")
    replied_at: Optional[datetime] = Field(default=None, description="When email was replied to")
    attempts: int = Field(default=0, description="Number of send attempts made")
    max_attempts: int = Field(default=3, description="Maximum number of send attempts allowed")
    last_attempt_at: Optional[datetime] = Field(default=None, description="Timestamp of last send attempt")
    is_processing: Optional[bool] = Field(default=None, description="Whether a worker is sending this email")
    
    class Config:
        from_attributes = True


# ═══════════════════════════════════════════════════════════════════════════════
# EMAIL WITH ENGAGEMENT METRICS (Response Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class EmailWithMetrics(Email):
    """Email response with engagement metrics"""
    
    is_delivered: bool = Field(default=False, description="Whether email was delivered")
    is_opened: bool = Field(default=False, description="Whether email was opened")
    is_clicked: bool = Field(default=False, description="Whether email was clicked")
    is_replied: bool = Field(default=False, description="Whether email was replied to")
    is_failed: bool = Field(default=False, description="Whether email failed to send")
    days_since_sent: Optional[int] = Field(default=None, description="Days since email was sent")


# ═══════════════════════════════════════════════════════════════════════════════
# EMAIL STATUS UPDATE (Request Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class EmailStatusUpdate(BaseModel):
    """Request schema for updating email status only"""
    
    status: str = Field(description="New status")
    timestamp_field: Optional[str] = Field(
        default=None,
        description="Which timestamp to update (sent_at, delivered_at, opened_at, clicked_at, replied_at)"
    )
