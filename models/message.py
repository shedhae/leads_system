import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class Message(BaseModel):
    """
    Represents a message in the engagement system.
    """
    # Required fields
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    lead_id: str
    subject: str = ""
    body: str = ""

    # Quality fields
    quality_score: int = 0
    personalization_score: int = 0
    spam_score: int = 0
    angle: Optional[str] = None
    rag_used: bool = False
    regeneration_count: int = 0

    # Approval fields
    approved: bool = False
    approved_by: Optional[str] = None
    approved_at: Optional[datetime] = None
    edited_by_human: bool = False

    # Sending fields
    sent_at: Optional[datetime] = None
    opened_at: Optional[datetime] = None
    clicked_at: Optional[datetime] = None
    replied_at: Optional[datetime] = None

    # Sequence fields
    sequence_step: int = 0
    sequence_stopped: bool = False

    # Status field
    status: str = "draft"

    # Timestamp
    created_at: datetime = Field(default_factory=datetime.now)

    class Config:
        orm_mode = True
