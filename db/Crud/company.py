"""
Company CRUD Operations

Database operations using SQLAlchemy ORM models and Pydantic schemas.
"""

from datetime import datetime
from typing import Optional, List
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from db.models.company import Company as CompanyModel
from db.schemas.company import Company, CompanyCreate, CompanyUpdate, CompanyWithCampaigns
from db.database import SessionLocal


# ═══════════════════════════════════════════════════════════════════════════════
# CREATE
# ═══════════════════════════════════════════════════════════════════════════════

def create_company(
    name: str,
    domain: str,
    country: Optional[str] = None,
    industry: Optional[str] = None,
    linkedin_url: Optional[str] = None,
    classification: Optional[str] = None,
    icp_score: Optional[int] = None,
    db: Optional[Session] = None,
) -> Company:
    """
    Create a new company.
    
    Args:
        name: Company name
        domain: Company website domain (must be unique)
        country: Company country/region
        industry: Industry classification
        linkedin_url: Optional LinkedIn profile URL
        classification: Optional custom classification
        icp_score: Optional ICP score (1-10)
        db: Database session (auto-created if not provided)
    
    Returns:
        Company object
    
    Raises:
        ValueError: If domain already exists
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        db_company = CompanyModel(
            name=name,
            domain=domain,
            country=country,
            linkedin_url=linkedin_url,
            industry=industry,
            classification=classification,
            icp_score=icp_score,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        
        db.add(db_company)
        db.commit()
        db.refresh(db_company)
        
        return _db_to_schema(db_company)
    
    except IntegrityError as e:
        db.rollback()
        if "domain" in str(e):
            raise ValueError(f"Company with domain '{domain}' already exists")
        if "linkedin_url" in str(e):
            raise ValueError(f"Company with this LinkedIn URL already exists")
        raise
    
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# READ
# ═══════════════════════════════════════════════════════════════════════════════

def get_company(company_id: int, db: Optional[Session] = None) -> Optional[Company]:
    """
    Retrieve a company by ID.
    
    Args:
        company_id: Company ID
        db: Database session (auto-created if not provided)
    
    Returns:
        Company object or None if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        company_db = db.query(CompanyModel).filter(
            CompanyModel.id_company == company_id
        ).first()
        
        if not company_db:
            return None
        
        return _db_to_schema(company_db)
    
    finally:
        if should_close:
            db.close()


def get_company_by_domain(domain: str, db: Optional[Session] = None) -> Optional[Company]:
    """
    Retrieve a company by domain.
    
    Args:
        domain: Company domain
        db: Database session (auto-created if not provided)
    
    Returns:
        Company object or None if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        company_db = db.query(CompanyModel).filter(
            CompanyModel.domain == domain
        ).first()
        
        if not company_db:
            return None
        
        return _db_to_schema(company_db)
    
    finally:
        if should_close:
            db.close()


def list_companies(
    country: Optional[str] = None,
    industry: Optional[str] = None,
    classification: Optional[str] = None,
    campaign_id: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
    db: Optional[Session] = None,
) -> List[Company]:
    """
    List companies with optional filtering.
    
    Args:
        country: Filter by country
        industry: Filter by industry
        classification: Filter by classification
        campaign_id: Filter companies belonging to a campaign
        limit: Maximum number of results
        offset: Number of results to skip
        db: Database session (auto-created if not provided)
    
    Returns:
        List of Company objects
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        query = db.query(CompanyModel)
        
        if country:
            query = query.filter(CompanyModel.country == country)
        
        if industry:
            query = query.filter(CompanyModel.industry == industry)
        
        if classification:
            query = query.filter(CompanyModel.classification == classification)
        
        if campaign_id:
            query = query.filter(
                CompanyModel.campaigns.any(id_campaign=campaign_id)
            )
        
        companies_db = query.offset(offset).limit(limit).all()
        
        return [_db_to_schema(company) for company in companies_db]
    
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# UPDATE
# ═══════════════════════════════════════════════════════════════════════════════

def update_company(
    company_id: int,
    update_data: CompanyUpdate,
    db: Optional[Session] = None,
) -> Optional[Company]:
    """
    Update a company.
    
    Args:
        company_id: Company ID
        update_data: Update schema with new values
        db: Database session (auto-created if not provided)
    
    Returns:
        Updated Company object or None if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        company_db = db.query(CompanyModel).filter(
            CompanyModel.id_company == company_id
        ).first()
        
        if not company_db:
            return None
        
        # Update only provided fields
        update_dict = update_data.model_dump(exclude_unset=True)
        update_dict['updated_at'] = datetime.utcnow()
        
        for key, value in update_dict.items():
            setattr(company_db, key, value)
        
        db.commit()
        db.refresh(company_db)
        
        return _db_to_schema(company_db)
    
    except IntegrityError as e:
        db.rollback()
        if "domain" in str(e):
            raise ValueError(f"Domain already exists")
        if "linkedin_url" in str(e):
            raise ValueError(f"LinkedIn URL already exists")
        raise
    
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# DELETE
# ═══════════════════════════════════════════════════════════════════════════════

def delete_company(company_id: int, db: Optional[Session] = None) -> bool:
    """
    Delete a company.
    
    Args:
        company_id: Company ID
        db: Database session (auto-created if not provided)
    
    Returns:
        True if deleted, False if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        company_db = db.query(CompanyModel).filter(
            CompanyModel.id_company == company_id
        ).first()
        
        if not company_db:
            return False
        
        db.delete(company_db)
        db.commit()
        
        return True
    
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# CAMPAIGN-COMPANY RELATIONSHIP OPERATIONS
# ═══════════════════════════════════════════════════════════════════════════════

def add_company_to_campaign(
    company_id: int,
    campaign_id: str,
    db: Optional[Session] = None,
) -> bool:
    """
    Add a company to a campaign (many-to-many relationship).
    
    Args:
        company_id: Company ID
        campaign_id: Campaign ID
        db: Database session (auto-created if not provided)
    
    Returns:
        True if successful, False otherwise
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        company_db = db.query(CompanyModel).filter(
            CompanyModel.id_company == company_id
        ).first()
        
        if not company_db:
            return False
        
        # Import Campaign here to avoid circular imports
        from db.models.campaign import Campaign as CampaignModel
        
        campaign_db = db.query(CampaignModel).filter(
            CampaignModel.id_campaign == campaign_id
        ).first()
        
        if not campaign_db:
            return False
        
        # Check if already associated
        if campaign_db not in company_db.campaigns:
            company_db.campaigns.append(campaign_db)
            db.commit()
        
        return True
    
    finally:
        if should_close:
            db.close()


def remove_company_from_campaign(
    company_id: int,
    campaign_id: str,
    db: Optional[Session] = None,
) -> bool:
    """
    Remove a company from a campaign.
    
    Args:
        company_id: Company ID
        campaign_id: Campaign ID
        db: Database session (auto-created if not provided)
    
    Returns:
        True if successful, False otherwise
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        company_db = db.query(CompanyModel).filter(
            CompanyModel.id_company == company_id
        ).first()
        
        if not company_db:
            return False
        
        # Import Campaign here to avoid circular imports
        from db.models.campaign import Campaign as CampaignModel
        
        campaign_db = db.query(CampaignModel).filter(
            CampaignModel.id_campaign == campaign_id
        ).first()
        
        if not campaign_db:
            return False
        
        if campaign_db in company_db.campaigns:
            company_db.campaigns.remove(campaign_db)
            db.commit()
        
        return True
    
    finally:
        if should_close:
            db.close()


def get_company_campaigns(
    company_id: int,
    db: Optional[Session] = None,
) -> List[str]:
    """
    Get all campaigns a company belongs to.
    
    Args:
        company_id: Company ID
        db: Database session (auto-created if not provided)
    
    Returns:
        List of campaign IDs
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        company_db = db.query(CompanyModel).filter(
            CompanyModel.id_company == company_id
        ).first()
        
        if not company_db:
            return []
        
        return [campaign.id_campaign for campaign in company_db.campaigns]
    
    finally:
        if should_close:
            db.close()


def get_company_with_campaigns(
    company_id: int,
    db: Optional[Session] = None,
) -> Optional[CompanyWithCampaigns]:
    """
    Get a company with all associated campaign IDs.
    
    Args:
        company_id: Company ID
        db: Database session (auto-created if not provided)
    
    Returns:
        CompanyWithCampaigns object or None if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        company_db = db.query(CompanyModel).filter(
            CompanyModel.id_company == company_id
        ).first()
        
        if not company_db:
            return None
        
        company_schema = _db_to_schema(company_db)
        campaign_ids = [campaign.id_campaign for campaign in company_db.campaigns]
        
        return CompanyWithCampaigns(
            **company_schema.model_dump(),
            campaign_ids=campaign_ids
        )
    
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# HELPER FUNCTIONS
# ═══════════════════════════════════════════════════════════════════════════════

def _db_to_schema(company_db: CompanyModel) -> Company:
    """Convert SQLAlchemy model to Pydantic schema"""
    return Company(
        id_company=company_db.id_company,
        name=company_db.name,
        domain=company_db.domain,
        country=company_db.country,
        linkedin_url=company_db.linkedin_url,
        industry=company_db.industry,
        classification=company_db.classification,
        created_at=company_db.created_at,
        updated_at=company_db.updated_at,
    )
