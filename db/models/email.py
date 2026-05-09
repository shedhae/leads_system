"""
Email SQLAlchemy Model

Database table definition for email sequences with status tracking.
"""

from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, Enum, Boolean
from sqlalchemy.orm import relationship
from db.database import Base
import enum


class EmailStatus(str, enum.Enum):
    """Email status enumeration"""
    PENDING = "pending"
    PROCESSING = "processing"
    SENT = "sent"
    OPENED = "opened"
    CLICKED = "clicked"
    REPLIED = "replied"
    FAILED = "failed"


class Email(Base):
    """
    Email table - stores email sequences and their status tracking.
    
    Fields:
        id: Primary key - unique email identifier (auto-increment)
        sequence_id: Foreign key - reference to email sequence
        subject: Email subject line
        body: Email body content
        message_id: SMTP Message-ID header for tracking replies
        status: Email status (pending, scheduled, processing, sent, delivered,
            opened, clicked, replied, failed)
        delay_days: Days to delay before sending (relative to sequence start)
        scheduled_at: When the email is scheduled to be sent
        created_at: Record creation timestamp
        updated_at: Last update timestamp
        sent_at: Timestamp when email was sent
        delivered_at: Timestamp when email was delivered
        opened_at: Timestamp when email was first opened
        clicked_at: Timestamp when email link was clicked
        replied_at: Timestamp when email was replied to
        attempts: Number of send attempts made
        max_attempts: Maximum number of send attempts allowed
        last_attempt_at: Timestamp of last send attempt
        is_processing: Whether a worker is currently sending the email
    """
    
    __tablename__ = "emails"

    # Primary Key
    id = Column(
        Integer,
        primary_key=True,
        autoincrement=True,
        index=True
    )
    
    # Foreign Key
    sequence_id = Column(
        Integer,
        ForeignKey('sequences.id', ondelete='CASCADE'),
        nullable=False,
        index=True
    )
    
    # Email Content
    subject = Column(String(500), nullable=False)
    body = Column(Text, nullable=False)
    message_id = Column(String(255), nullable=True, index=True)
    in_reply_to_message_id = Column(String(255), nullable=True, index=True)
    
    # Status & Tracking
    status = Column(
        Enum(EmailStatus),
        default=EmailStatus.PENDING,
        nullable=False,
        index=True
    )
    
    delay_days = Column(Integer, default=0, nullable=False)

    scheduled_at = Column(DateTime, nullable=True, index=True)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    sent_at = Column(DateTime, nullable=True, index=True)
    delivered_at = Column(DateTime, nullable=True)
    opened_at = Column(DateTime, nullable=True, index=True)
    clicked_at = Column(DateTime, nullable=True, index=True)
    replied_at = Column(DateTime, nullable=True, index=True)

    # Retry system
    attempts = Column(Integer, default=0, nullable=False)
    max_attempts = Column(Integer, default=3, nullable=False)
    last_attempt_at = Column(DateTime, nullable=True)

    # Safety
    is_processing = Column(Boolean, default=False, nullable=False, index=True)
    
    # Relationships
    sequence = relationship(
        "Sequence",
        back_populates="emails",
        foreign_keys=[sequence_id]
    )

    replies = relationship(
        "EmailReply",
        back_populates="email",
        cascade="all, delete-orphan",
        lazy="select"
    )
    
    def __repr__(self):
        return f"<Email(id={self.id}, sequence_id={self.sequence_id}, status={self.status})>"
