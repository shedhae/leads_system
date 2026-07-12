"""
Sequence SQLAlchemy Model

Database table definition for email sequences (1 sequence = 3 emails).
"""

from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from db.database import Base
import enum


class SequenceStatus(str, enum.Enum):
    """Sequence status enumeration"""
    DRAFT = "draft"
    VALIDATED = "validated"
    ACTIVE = "active"
    COMPLETED = "completed"
    INTERRUPTED = "interrupted"


class Sequence(Base):
    """
    Sequence table - stores email sequences linked to contacts in campaigns.
    
    Each sequence represents a 3-email outreach sequence to a single contact.
    
    Relationships:
        - A contact (1) has many sequences (0..*)
        - A campaign (1) has many sequences (0..*)
        - A sequence (1) has many emails (0..*)
    
    Fields:
        id: Primary key - unique sequence identifier (auto-increment)
        contact_id: Foreign key - reference to contact (1..1)
        campaign_id: Foreign key - reference to campaign (1..1)
        status: Sequence status (draft, validated, active, completed, interrupted)
        quality_score: Quality score of the sequence (0-100)
        created_at: Record creation timestamp
        updated_at: Last update timestamp
        started_at: When sequence sending started
        completed_at: When sequence completed
        emails: Relationship to associated emails (1 sequence = 0..* emails)
    """
    
    
    __tablename__ = "sequences"

    # Primary Key
    id = Column(
        Integer,
        primary_key=True,
        autoincrement=True,
        index=True
    )
    
    # Foreign Keys
    contact_id = Column(
        Integer,
        ForeignKey('contacts.id_contact', ondelete='CASCADE'),
        nullable=False,
        index=True
    )
    
    campaign_id = Column(
        String(50),
        ForeignKey('campaigns.id_campaign', ondelete='CASCADE'),
        nullable=False,
        index=True
    )
    
    # Sequence Status
    status = Column(
        String(20),
        default=SequenceStatus.DRAFT.value,
        nullable=False,
        index=True
    )
    
    # Quality Score
    quality_score = Column(Integer, nullable=True)  # 0-100
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    started_at = Column(DateTime, nullable=True, index=True)
    completed_at = Column(DateTime, nullable=True, index=True)
    
    # Relationships
    contact = relationship(
        "Contact",
        backref="sequences",
        foreign_keys=[contact_id]
    )
    
    campaign = relationship(
        "Campaign",
        back_populates="sequences",
        foreign_keys=[campaign_id]
    )
    
    emails = relationship(
        "Email",
        back_populates="sequence",
        cascade="all, delete-orphan",
        lazy="select"
    )

    replies = relationship(
        "EmailReply",
        back_populates="sequence",
        cascade="all, delete-orphan",
        lazy="select"
    )
    
    def __repr__(self):
        return f"<Sequence(id={self.id}, contact_id={self.contact_id}, campaign_id={self.campaign_id}, status={self.status}, quality_score={self.quality_score})>"
