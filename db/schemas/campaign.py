"""
Campaign Pydantic Schemas

Validation schemas for API input/output and data validation.
"""

import uuid
from datetime import datetime
from typing import Optional, List

from pydantic import BaseModel, Field


# ═══════════════════════════════════════════════════════════════════════════════
# ICP CONFIGURATION
# ═══════════════════════════════════════════════════════════════════════════════

class ICPConfig(BaseModel):
    """Ideal Customer Profile Configuration"""
    
    industries: List[str] = Field(
        default_factory=list,
        description="Target industries (e.g., FinTech, Financial Services)"
    )
    countries: List[str] = Field(
        default_factory=list,
        description="Target countries/regions"
    )
    keywords: List[str] = Field(
        default_factory=list,
        description="Search keywords for lead identification"
    )
    company_sizes: List[str] = Field(
        default_factory=list,
        description="Target company sizes (Startup, SMB, Enterprise)"
    )


# ═══════════════════════════════════════════════════════════════════════════════
# CAMPAIGN BASE
# ═══════════════════════════════════════════════════════════════════════════════

class CampaignBase(BaseModel):
    """Base campaign fields"""
    
    icp: ICPConfig = Field(description="Ideal Customer Profile parameters")
    service: str = Field(description="Service/Product being offered (e.g., CloudCollab)")
    status: str = Field(
        default="pending",
        description="Campaign status: 'pending' (created) or 'launched' (executed)"
    )
    description: Optional[str] = Field(default=None, description="Campaign notes/description")


# ═══════════════════════════════════════════════════════════════════════════════
# CAMPAIGN CREATE (Request Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class CampaignCreate(BaseModel):
    """Request schema for creating a campaign"""
    
    industries: List[str] = Field(description="Target industries")
    countries: List[str] = Field(description="Target countries")
    keywords: List[str] = Field(description="Search keywords")
    company_sizes: List[str] = Field(description="Target company sizes")
    service: str = Field(description="Service/product name")
    description: Optional[str] = Field(default=None, description="Optional campaign notes")


# ═══════════════════════════════════════════════════════════════════════════════
# CAMPAIGN UPDATE (Request Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class CampaignUpdate(BaseModel):
    """Request schema for updating a campaign"""
    
    status: Optional[str] = Field(default=None, description="New status (pending, launched)")
    description: Optional[str] = Field(default=None, description="Updated description")
    industries: Optional[List[str]] = Field(default=None, description="Updated industries")
    countries: Optional[List[str]] = Field(default=None, description="Updated countries")
    keywords: Optional[List[str]] = Field(default=None, description="Updated keywords")
    company_sizes: Optional[List[str]] = Field(default=None, description="Updated company sizes")
    total_companies_found: Optional[int] = Field(
        default=None,
        description="Total companies discovered for this campaign"
    )
    total_contacts_found: Optional[int] = Field(
        default=None,
        description="Total contacts discovered for this campaign"
    )


# ═══════════════════════════════════════════════════════════════════════════════
# CAMPAIGN RESPONSE (Output Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class Campaign(BaseModel):
    """Campaign response object"""
    
    id: str = Field(description="Unique campaign identifier")
    icp: ICPConfig = Field(description="Ideal Customer Profile parameters")
    service: str = Field(description="Service/Product being offered")
    status: str = Field(description="Campaign status: pending or launched")
    total_companies_found: int = Field(description="Total companies discovered for this campaign")
    total_contacts_found: int = Field(description="Total contacts discovered for this campaign")
    created_at: datetime = Field(description="Campaign creation timestamp")
    updated_at: datetime = Field(description="Last update timestamp")
    launched_at: Optional[datetime] = Field(default=None, description="Timestamp when campaign was launched")
    description: Optional[str] = Field(default=None, description="Campaign description/notes")
    
    class Config:
        from_attributes = True  # Reads data from SQLAlchemy ORM objects
        json_schema_extra = {
            "example": {
                "id": "camp_abc123def456",
                "icp": {
                    "industries": ["Financial Services", "FinTech"],
                    "countries": ["France", "UK", "Germany"],
                    "keywords": ["collateral management", "liquidity optimization"],
                    "company_sizes": ["SMB", "Enterprise"]
                },
                "service": "CloudCollab",
                "status": "pending",
                "created_at": "2026-04-11T10:00:00",
                "updated_at": "2026-04-11T10:00:00",
                "launched_at": None,
                "description": "Q2 2026 financial services outreach"
            }
        }
