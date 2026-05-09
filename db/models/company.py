"""
Company SQLAlchemy Model

Database table definition for companies with many-to-many relationship to campaigns.
"""

import uuid
from datetime import datetime
from sqlalchemy import Column, String, DateTime, Integer, ForeignKey, Table
from sqlalchemy.orm import relationship
from db.database import Base


# ═══════════════════════════════════════════════════════════════════════════════
# ASSOCIATION TABLE FOR MANY-TO-MANY RELATIONSHIP
# ═══════════════════════════════════════════════════════════════════════════════

campaign_companies = Table(
    'campaign_companies',
    Base.metadata,
    Column('id_campaign', String(50), ForeignKey('campaigns.id_campaign'), primary_key=True),
    Column('id_company', Integer, ForeignKey('companies.id_company'), primary_key=True)
)


# ═══════════════════════════════════════════════════════════════════════════════
# COMPANY MODEL
# ═══════════════════════════════════════════════════════════════════════════════

class Company(Base):
    """
    Company table - stores company information with relationship to campaigns.
    
    Many-to-Many Relationship:
        - A company can belong to 0 or more campaigns
        - A campaign can have 0 or more companies
    
    Fields:
        id_company: Primary key - unique company identifier (auto-increment)
        name: Company name
        domain: Company website domain
        country: Company country/region
        linkedin_url: LinkedIn profile URL
        industry: Industry classification
        classification: Custom classification/category
        icp_score: ICP score (1-10)
        created_at: Record creation timestamp
        updated_at: Last update timestamp
        campaigns: Relationship to associated campaigns (many-to-many)
    """
    
    __tablename__ = "companies"

    # Primary Key
    id_company = Column(
        Integer,
        primary_key=True,
        autoincrement=True,
        index=True
    )
    
    # Company Information
    name = Column(String(255), nullable=False, index=True)
    domain = Column(String(255), nullable=False, unique=True, index=True)
    country = Column(String(100), nullable=True, index=True)
    linkedin_url = Column(String(500), nullable=True, unique=True)
    industry = Column(String(100), nullable=True, index=True)
    classification = Column(String(100), nullable=True, index=True)
    icp_score = Column(Integer, nullable=True, index=True)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    
    # Relationships
    campaigns = relationship(
        "Campaign",
        secondary=campaign_companies,
        back_populates="companies",
        lazy="select"
    )
    
    def __repr__(self):
        return f"<Company(id={self.id_company}, name={self.name}, domain={self.domain})>"
