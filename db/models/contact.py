"""
Contact SQLAlchemy Model

Database table definition for contacts with relationship to companies.
"""

from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Enum
from sqlalchemy.orm import relationship
from db.database import Base
import enum


class ContactStatus(str, enum.Enum):
    """Contact status enumeration"""
    PENDING = "pending"
    CONTACTED = "contacted"
    REPLIED = "replied"
    INTERESTED = "interested"
    NOT_INTERESTED = "not_interested"
    MEETING_BOOKED = "meeting_booked"
    CONVERTED = "converted"


class Contact(Base):
    """
    Contact table - stores decision-maker contacts at companies.
    
    Fields:
        id_contact: Primary key - unique contact identifier (auto-increment)
        id_company: Foreign key - reference to company
        name: Contact full name
        title: Job title/position
        linkedin_url: LinkedIn profile URL
        mail_address: Email address
        company_name: Company name (denormalized for quick access)
        status: Contact status (pending, contacted, replied, interested,
            not_interested, meeting_booked, converted)
        created_at: Record creation timestamp
        updated_at: Last update timestamp
    """
    
    __tablename__ = "contacts"

    # Primary Key
    id_contact = Column(
        Integer,
        primary_key=True,
        autoincrement=True,
        index=True
    )
    
    # Foreign Key
    id_company = Column(
        Integer,
        ForeignKey('companies.id_company', ondelete='CASCADE'),
        nullable=False,
        index=True
    )
    
    # Contact Information
    name = Column(String(255), nullable=False, index=True)
    title = Column(String(255), nullable=False, index=True)
    linkedin_url = Column(String(500), nullable=True, unique=True)
    mail_address = Column(String(255), nullable=True, unique=True, index=True)
    company_name = Column(String(255), nullable=False, index=True)

    # Email reliability confidence (0-100) from verification (Abstract API or
    # SMTP fallback). NULL = not yet verified. Reliability bands:
    #   90-100 highly reliable | 70-89 probably valid | 40-69 uncertain | <40 avoid sending
    email_confidence = Column(Integer, nullable=True)
    
    # Status
    status = Column(
        Enum(ContactStatus),
        default=ContactStatus.PENDING,
        nullable=False,
        index=True
    )
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    
    # Relationships
    company = relationship(
        "Company",
        backref="contacts",
        foreign_keys=[id_company]
    )
    
    def __repr__(self):
        return f"<Contact(id={self.id_contact}, name={self.name}, company={self.company_name}, status={self.status})>"
