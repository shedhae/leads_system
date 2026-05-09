"""
EmailReply SQLAlchemy Model

Stores inbound replies from prospects received via Postmark webhook.
Each row links a client reply to the specific sent email that triggered it.
"""

from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from db.database import Base


class EmailReply(Base):
    __tablename__ = "email_replies"

    id = Column(Integer, primary_key=True, autoincrement=True, index=True)

    # Which sent email got the reply
    email_id = Column(
        Integer,
        ForeignKey("emails.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Denormalized — avoids joining through emails every time
    sequence_id = Column(
        Integer,
        ForeignKey("sequences.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    from_address = Column(String(255), nullable=False)
    subject      = Column(String(500), nullable=True)
    body         = Column(Text, nullable=True)
    received_at  = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    # Postmark MessageID of the inbound reply — used for deduplication / threading
    thread_id = Column(String(255), nullable=True, index=True)

    # Relationships
    email    = relationship("Email",     back_populates="replies", foreign_keys=[email_id])
    sequence = relationship("Sequence",  back_populates="replies", foreign_keys=[sequence_id])

    def __repr__(self):
        return f"<EmailReply(id={self.id}, email_id={self.email_id}, from={self.from_address})>"
