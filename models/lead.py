import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class Lead(BaseModel):
    """
    Represents a lead in the engagement system.
    """
    # Required fields
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    full_name: str
    email: str
    company_name: str
    lead_source: str = "WEB"  # CRM or WEB

    # Optional fields
    job_title: Optional[str] = None
    industry: Optional[str] = None
    company_size: Optional[str] = None
    country: Optional[str] = None
    company_website: Optional[str] = None
    linkedin_url: Optional[str] = None
    phone: Optional[str] = None
    description: Optional[str] = None
    recent_news: Optional[str] = None
    buying_signal: Optional[str] = None

    # Qualification fields
    score: int = 0
    segment: str = "COLD"

    # Status field
    status: str = "collected"

    # Timestamps and source
    source_url: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)

    class Config:
        orm_mode = True
