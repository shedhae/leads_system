"""
Company Pydantic Schemas

Validation schemas for API input/output and data validation.
"""

from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field


# ═══════════════════════════════════════════════════════════════════════════════
# COMPANY CREATE (Request Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class CompanyCreate(BaseModel):
    """Request schema for creating a company"""
    
    name: str = Field(description="Company name")
    domain: str = Field(description="Company website domain")
    country: Optional[str] = Field(default=None, description="Company country/region")
    linkedin_url: Optional[str] = Field(default=None, description="LinkedIn profile URL")
    industry: Optional[str] = Field(default=None, description="Industry classification")
    classification: Optional[str] = Field(default=None, description="Custom classification/category")
    icp_score: Optional[int] = Field(default=None, description="ICP score (1-10)")


# ═══════════════════════════════════════════════════════════════════════════════
# COMPANY UPDATE (Request Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class CompanyUpdate(BaseModel):
    """Request schema for updating a company"""
    
    name: Optional[str] = Field(default=None, description="Updated company name")
    domain: Optional[str] = Field(default=None, description="Updated domain")
    country: Optional[str] = Field(default=None, description="Updated country")
    linkedin_url: Optional[str] = Field(default=None, description="Updated LinkedIn URL")
    industry: Optional[str] = Field(default=None, description="Updated industry")
    classification: Optional[str] = Field(default=None, description="Updated classification")
    icp_score: Optional[int] = Field(default=None, description="Updated ICP score (1-10)")


# ═══════════════════════════════════════════════════════════════════════════════
# COMPANY RESPONSE (Output Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class Company(BaseModel):
    """Company response object"""
    
    id_company: int = Field(description="Unique company identifier")
    name: str = Field(description="Company name")
    domain: str = Field(description="Company website domain")
    country: Optional[str] = Field(default=None, description="Company country/region")
    linkedin_url: Optional[str] = Field(default=None, description="LinkedIn profile URL")
    industry: Optional[str] = Field(default=None, description="Industry classification")
    classification: Optional[str] = Field(default=None, description="Custom classification/category")
    icp_score: Optional[int] = Field(default=None, description="ICP score (1-10)")
    created_at: datetime = Field(description="Record creation timestamp")
    updated_at: datetime = Field(description="Last update timestamp")
    
    class Config:
        from_attributes = True


# ═══════════════════════════════════════════════════════════════════════════════
# COMPANY WITH CAMPAIGNS (Response Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class CompanyWithCampaigns(Company):
    """Company response with associated campaigns"""
    
    campaign_ids: List[str] = Field(
        default_factory=list,
        description="List of campaign IDs this company belongs to"
    )
