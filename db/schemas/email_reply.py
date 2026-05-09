"""
EmailReply Pydantic Schemas
"""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


class EmailReplyCreate(BaseModel):
    email_id:     int            = Field(description="FK → emails.id")
    sequence_id:  int            = Field(description="FK → sequences.id")
    from_address: str            = Field(description="Sender email address")
    subject:      Optional[str]  = Field(default=None)
    body:         Optional[str]  = Field(default=None)
    received_at:  Optional[datetime] = Field(default=None)
    thread_id:    Optional[str]  = Field(default=None, description="Postmark MessageID of the reply")


class EmailReply(BaseModel):
    id:           int
    email_id:     int
    sequence_id:  int
    from_address: str
    subject:      Optional[str]
    body:         Optional[str]
    received_at:  datetime
    thread_id:    Optional[str]

    class Config:
        from_attributes = True
