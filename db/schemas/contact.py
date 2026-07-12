"""
Contact Pydantic Schemas

Validation schemas for API input/output and data validation.
"""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, EmailStr


# ═══════════════════════════════════════════════════════════════════════════════
# CONTACT STATUS
# ═══════════════════════════════════════════════════════════════════════════════

class ContactStatus(str):
    """Contact status values"""
    PENDING = "pending"
    CONTACTED = "contacted"
    REPLIED = "replied"
    INTERESTED = "interested"
    NOT_INTERESTED = "not_interested"
    MEETING_BOOKED = "meeting_booked"
    CONVERTED = "converted"


# ═══════════════════════════════════════════════════════════════════════════════
# CONTACT CREATE (Request Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class ContactCreate(BaseModel):
    """Request schema for creating a contact"""
    
    id_company: int = Field(description="Company ID (foreign key)")
    name: str = Field(description="Contact full name")
    title: str = Field(description="Job title/position")
    mail_address: Optional[str] = Field(default=None, description="Email address")
    company_name: str = Field(description="Company name")
    linkedin_url: Optional[str] = Field(default=None, description="LinkedIn profile URL")
    email_confidence: Optional[int] = Field(
        default=None,
        description="Email reliability confidence 0-100 (NULL = not verified)",
    )
    status: str = Field(
        default="pending",
        description=(
            "Contact status: pending, contacted, replied, interested, "
            "not_interested, meeting_booked, converted"
        )
    )


# ═══════════════════════════════════════════════════════════════════════════════
# CONTACT UPDATE (Request Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class ContactUpdate(BaseModel):
    """Request schema for updating a contact"""
    
    name: Optional[str] = Field(default=None, description="Updated contact name")
    title: Optional[str] = Field(default=None, description="Updated job title")
    mail_address: Optional[str] = Field(default=None, description="Updated email address")
    linkedin_url: Optional[str] = Field(default=None, description="Updated LinkedIn URL")
    company_name: Optional[str] = Field(default=None, description="Updated company name")
    email_confidence: Optional[int] = Field(
        default=None, description="Updated email reliability confidence 0-100"
    )
    status: Optional[str] = Field(
        default=None,
        description=(
            "Updated status: pending, contacted, replied, interested, "
            "not_interested, meeting_booked, converted"
        ),
    )


# ═══════════════════════════════════════════════════════════════════════════════
# CONTACT RESPONSE (Output Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class Contact(BaseModel):
    """Contact response object"""
    
    id_contact: int = Field(description="Unique contact identifier")
    id_company: int = Field(description="Company ID (foreign key)")
    name: str = Field(description="Contact full name")
    title: str = Field(description="Job title/position")
    mail_address: Optional[str] = Field(default=None, description="Email address")
    company_name: str = Field(description="Company name")
    linkedin_url: Optional[str] = Field(default=None, description="LinkedIn profile URL")
    email_confidence: Optional[int] = Field(
        default=None,
        description="Email reliability confidence 0-100 (NULL = not verified)",
    )
    status: str = Field(
        description=(
            "Contact status: pending, contacted, replied, interested, "
            "not_interested, meeting_booked, converted"
        )
    )
    created_at: datetime = Field(description="Record creation timestamp")
    updated_at: datetime = Field(description="Last update timestamp")
    
    class Config:
        from_attributes = True


# ═══════════════════════════════════════════════════════════════════════════════
# CONTACT WITH COMPANY (Response Schema)
# ═══════════════════════════════════════════════════════════════════════════════

class ContactWithCompany(Contact):
    """Contact response with company information"""
    
    company_domain: Optional[str] = Field(
        default=None,
        description="Company website domain"
    )
    company_industry: Optional[str] = Field(
        default=None,
        description="Company industry"
    )
    company_country: Optional[str] = Field(
        default=None,
        description="Company country"
    )
