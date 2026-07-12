"""
Sequence Pydantic Schemas

Validation schemas for API input/output and data validation.
"""

from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field


# ═══════════════════════════════════════════════════════════════════════════════
# SEQUENCE STATUS ENUM
# ═══════════════════════════════════════════════════════════════════════════════

class SequenceStatus:
    """Valid sequence status values"""
    DRAFT = "draft"
    VALIDATED = "validated"
    ACTIVE = "active"
    COMPLETED = "completed"
    INTERRUPTED = "interrupted"

    VALID_STATUSES = [DRAFT, VALIDATED, ACTIVE, COMPLETED, INTERRUPTED]


# ═══════════════════════════════════════════════════════════════════════════════
# SEQUENCE CREATE (Request Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class SequenceCreate(BaseModel):
    """Request schema for creating a sequence"""
    
    contact_id: int = Field(description="Contact ID (foreign key) - Required")
    campaign_id: str = Field(description="Campaign ID (foreign key) - Required")
    quality_score: Optional[int] = Field(default=None, description="Quality score (0-100) - Optional")
    status: str = Field(
        default=SequenceStatus.DRAFT,
        description="Sequence status (draft, validated, active, completed, interrupted) - Default: draft"
    )


# ═══════════════════════════════════════════════════════════════════════════════
# SEQUENCE UPDATE (Request Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class SequenceUpdate(BaseModel):
    """Request schema for updating a sequence"""
    
    status: Optional[str] = Field(
        default=None,
        description="Updated status (draft, validated, active, completed, interrupted) - Optional"
    )
    quality_score: Optional[int] = Field(default=None, description="Updated quality score (0-100) - Optional")


# ═══════════════════════════════════════════════════════════════════════════════
# SEQUENCE RESPONSE (Output Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class Sequence(BaseModel):
    """Sequence response object"""
    
    id: int = Field(description="Unique sequence identifier (auto-increment)")
    contact_id: int = Field(description="Contact ID (foreign key) - Reference to contacts.id_contact")
    campaign_id: str = Field(description="Campaign ID (foreign key) - Reference to campaigns.id_campaign")
    status: str = Field(
        description="Sequence status: draft, validated, active, completed, or interrupted"
    )
    quality_score: Optional[int] = Field(default=None, description="Quality score (0-100)")
    created_at: datetime = Field(description="Record creation timestamp")
    updated_at: datetime = Field(description="Last update timestamp")
    started_at: Optional[datetime] = Field(default=None, description="When sequence was activated/started")
    completed_at: Optional[datetime] = Field(default=None, description="When sequence was completed")
    
    class Config:
        from_attributes = True


# ═══════════════════════════════════════════════════════════════════════════════
# SEQUENCE WITH EMAILS (Response Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class SequenceWithEmails(Sequence):
    """Sequence response with associated emails"""
    
    email_count: int = Field(default=0, description="Number of emails in sequence")
    emails: List[dict] = Field(default_factory=list, description="Email details")
