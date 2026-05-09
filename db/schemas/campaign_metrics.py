"""
Campaign Metrics Pydantic Schemas

Validation schemas for API input/output and data validation.
"""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


# ═══════════════════════════════════════════════════════════════════════════════
# CAMPAIGN METRICS BASE
# ═══════════════════════════════════════════════════════════════════════════════

class CampaignMetricsBase(BaseModel):
    """Base fields for campaign metrics"""
    
    total_companies: int = Field(default=0, description="Total number of companies targeted")
    total_contacts: int = Field(default=0, description="Total number of contacts targeted")
    total_sent: int = Field(default=0, description="Total number of emails sent")
    total_opened: int = Field(default=0, description="Total number of emails opened")
    total_clicked: int = Field(default=0, description="Total number of email links clicked")
    total_replied: int = Field(default=0, description="Total number of email replies")
    total_converted: int = Field(default=0, description="Total number of converted leads")
    open_rate: float = Field(default=0.0, ge=0.0, le=100.0, description="Email open rate percentage")
    click_rate: float = Field(default=0.0, ge=0.0, le=100.0, description="Email click rate percentage")
    reply_rate: float = Field(default=0.0, ge=0.0, le=100.0, description="Email reply rate percentage")
    conversion_rate: float = Field(default=0.0, ge=0.0, le=100.0, description="Lead conversion rate percentage")


# ═══════════════════════════════════════════════════════════════════════════════
# CAMPAIGN METRICS CREATE (Request Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class CampaignMetricsCreate(CampaignMetricsBase):
    """Request schema for creating campaign metrics"""
    
    id_campaign: str = Field(description="Campaign ID (foreign key)")


# ═══════════════════════════════════════════════════════════════════════════════
# CAMPAIGN METRICS UPDATE (Request Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class CampaignMetricsUpdate(BaseModel):
    """Request schema for updating campaign metrics"""
    
    total_companies: Optional[int] = Field(default=None, description="Total number of companies targeted")
    total_contacts: Optional[int] = Field(default=None, description="Total number of contacts targeted")
    total_sent: Optional[int] = Field(default=None, description="Total number of emails sent")
    total_opened: Optional[int] = Field(default=None, description="Total number of emails opened")
    total_clicked: Optional[int] = Field(default=None, description="Total number of email links clicked")
    total_replied: Optional[int] = Field(default=None, description="Total number of email replies")
    total_converted: Optional[int] = Field(default=None, description="Total number of converted leads")
    open_rate: Optional[float] = Field(default=None, ge=0.0, le=100.0, description="Email open rate percentage")
    click_rate: Optional[float] = Field(default=None, ge=0.0, le=100.0, description="Email click rate percentage")
    reply_rate: Optional[float] = Field(default=None, ge=0.0, le=100.0, description="Email reply rate percentage")
    conversion_rate: Optional[float] = Field(default=None, ge=0.0, le=100.0, description="Lead conversion rate percentage")


# ═══════════════════════════════════════════════════════════════════════════════
# CAMPAIGN METRICS RESPONSE (Output Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class CampaignMetrics(CampaignMetricsBase):
    """Campaign metrics response object"""
    
    id_campaign: str = Field(description="Campaign ID (foreign key)")
    updated_at: datetime = Field(description="Last update timestamp")
    
    class Config:
        from_attributes = True
