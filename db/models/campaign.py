"""
Campaign SQLAlchemy Model

Database table definition for campaigns with ICP parameters.
"""

import uuid
from datetime import datetime
from sqlalchemy import Column, String, Text, DateTime, JSON, Integer
from sqlalchemy.orm import relationship
from db.database import Base


class Campaign(Base):
    """
    Campaign table - stores lead engagement campaigns with ICP parameters.
    
    Fields:
        id_campaign: Primary key - unique campaign identifier (camp_xxx)
        service: Service/product name (CloudCollab, etc.)
        description: Campaign description/notes
        industries: JSON array of target industries
        countries: JSON array of target countries/regions
        keywords: JSON array of search keywords
        company_sizes: JSON array of target company sizes
        total_companies_found: Total companies discovered for this campaign
        total_contacts_found: Total contacts discovered for this campaign
        status: Campaign status (pending, launched)
        created_at: Campaign creation timestamp
        updated_at: Last update timestamp
        launched_at: Timestamp when campaign was launched (NULL until launched)
    """
    
    __tablename__ = "campaigns"

    # Primary Key
    id_campaign = Column(
        String(50),
        primary_key=True,
        default=lambda: f"camp_{uuid.uuid4().hex[:12]}",
        index=True
    )
    
    # Service Configuration
    service = Column(String(255), nullable=False, index=True)
    description = Column(Text, nullable=True)
    
    # ICP Parameters (stored as JSON arrays)
    industries = Column(JSON, nullable=False, default=list)
    countries = Column(JSON, nullable=False, default=list)
    keywords = Column(JSON, nullable=False, default=list)
    company_sizes = Column(JSON, nullable=False, default=list)

    # Rollup metrics
    total_companies_found = Column(Integer, nullable=False, default=0)
    total_contacts_found = Column(Integer, nullable=False, default=0)
    
    # Campaign Status
    status = Column(String(20), nullable=False, default="pending", index=True)
    
    # Timestamps
    created_at = Column(DateTime, nullable=False, default=datetime.now, index=True)
    updated_at = Column(DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)
    launched_at = Column(DateTime, nullable=True, index=True)
    
    # Relationships
    companies = relationship(
        "Company",
        secondary="campaign_companies",
        back_populates="campaigns",
        lazy="select"
    )    
    sequences = relationship(
        "Sequence",
        back_populates="campaign",
        cascade="all, delete-orphan",
        lazy="select"
    )    
    def __repr__(self):
        return f"<Campaign(id='{self.id_campaign}', service='{self.service}', status='{self.status}')>"
