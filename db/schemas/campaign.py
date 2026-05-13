"""
Campaign Pydantic Schemas

Validation schemas for API input/output and data validation.
"""

import uuid
from datetime import datetime
from typing import Optional, List

from pydantic import BaseModel, Field, field_validator

from services.security import sanitize_for_prompt, sanitize_list, LONG_FIELD_MAX_LEN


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
    """
    Request schema for creating a campaign.

    All free-text fields are sanitised here (the API boundary) so that the
    LLM-facing layers downstream never see raw, attacker-controlled input.
    See services.security.sanitize_for_prompt for the rules applied.
    """

    industries: List[str] = Field(description="Target industries", max_length=20)
    countries: List[str] = Field(description="Target countries", max_length=20)
    keywords: List[str] = Field(description="Search keywords", max_length=30)
    company_sizes: List[str] = Field(description="Target company sizes", max_length=10)
    service: str = Field(description="Service/product name", max_length=200)
    description: Optional[str] = Field(default=None, description="Optional campaign notes", max_length=LONG_FIELD_MAX_LEN)

    @field_validator("industries", "countries", "company_sizes")
    @classmethod
    def _sanitize_short_list(cls, v, info):
        return sanitize_list(v, max_items=30, max_len=100, field_name=info.field_name)

    @field_validator("keywords")
    @classmethod
    def _sanitize_keywords(cls, v, info):
        return sanitize_list(v, max_items=30, max_len=200, field_name="keywords")

    @field_validator("service")
    @classmethod
    def _sanitize_service(cls, v):
        return sanitize_for_prompt(v, max_len=200, field_name="service")

    @field_validator("description")
    @classmethod
    def _sanitize_description(cls, v):
        if v is None:
            return None
        return sanitize_for_prompt(v, max_len=LONG_FIELD_MAX_LEN, field_name="description")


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
