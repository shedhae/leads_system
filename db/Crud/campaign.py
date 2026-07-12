"""
Campaign CRUD Operations

Database operations using SQLAlchemy ORM models and Pydantic schemas.
"""

from datetime import datetime
from typing import Optional, List
from sqlalchemy.orm import Session

from db.models.campaign import Campaign as CampaignModel
from db.models.company import Company as CompanyModel
from db.models.contact import Contact as ContactModel
from db.models.sequence import Sequence as SequenceModel
from db.schemas.campaign import Campaign, CampaignCreate, CampaignUpdate, ICPConfig
from db.database import SessionLocal


# ═══════════════════════════════════════════════════════════════════════════════
# CREATE
# ═══════════════════════════════════════════════════════════════════════════════

def create_campaign(
    industries: List[str],
    countries: List[str],
    keywords: List[str],
    company_sizes: List[str],
    service: str,
    description: Optional[str] = None,
    db: Optional[Session] = None,
) -> Campaign:
    """
    Create a new campaign with ICP parameters.
    
    Args:
        industries: List of target industries
        countries: List of target countries
        keywords: List of search keywords
        company_sizes: List of target company sizes
        service: Service/product name
        description: Optional campaign description
        db: Database session (auto-created if not provided)
    
    Returns:
        Campaign object with status="pending"
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        db_campaign = CampaignModel(
            service=service,
            industries=industries,
            countries=countries,
            keywords=keywords,
            company_sizes=company_sizes,
            status="pending",
            description=description,
            created_at=datetime.now(),
            updated_at=datetime.now(),
            launched_at=None,
        )
        
        db.add(db_campaign)
        db.commit()
        db.refresh(db_campaign)
        
        return _db_to_schema(db_campaign)
    
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# READ
# ═══════════════════════════════════════════════════════════════════════════════

def get_campaign(campaign_id: str, db: Optional[Session] = None) -> Optional[Campaign]:
    """
    Retrieve a campaign by ID.
    
    Args:
        campaign_id: Campaign ID
        db: Database session (auto-created if not provided)
    
    Returns:
        Campaign object or None if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        campaign_db = db.query(CampaignModel).filter(
            CampaignModel.id_campaign == campaign_id
        ).first()
        
        if not campaign_db:
            return None
        
        return _db_to_schema(campaign_db)
    
    finally:
        if should_close:
            db.close()


def list_campaigns(
    status: Optional[str] = None,
    service: Optional[str] = None,
    db: Optional[Session] = None,
) -> List[Campaign]:
    """
    List campaigns with optional filtering.
    
    Args:
        status: Filter by status (pending, launched)
        service: Filter by service name
        db: Database session (auto-created if not provided)
    
    Returns:
        List of Campaign objects
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        query = db.query(CampaignModel)
        
        if status is not None:
            query = query.filter(CampaignModel.status == status)
        
        if service is not None:
            query = query.filter(CampaignModel.service == service)
        
        campaigns_db = query.order_by(CampaignModel.created_at.desc()).all()
        
        return [_db_to_schema(c) for c in campaigns_db]
    
    finally:
        if should_close:
            db.close()


def get_campaigns_by_status(status: str, db: Optional[Session] = None) -> List[Campaign]:
    """
    Backward-compatible alias for listing campaigns by status.

    Older agent code imports this helper directly, so keep it as a thin wrapper
    around list_campaigns() while the workflow transitions to the state-based API.
    """
    return list_campaigns(status=status, db=db)


# ═══════════════════════════════════════════════════════════════════════════════
# UPDATE
# ═══════════════════════════════════════════════════════════════════════════════

def update_campaign(
    campaign_id: str,
    status: Optional[str] = None,
    description: Optional[str] = None,
    industries: Optional[List[str]] = None,
    countries: Optional[List[str]] = None,
    keywords: Optional[List[str]] = None,
    company_sizes: Optional[List[str]] = None,
    total_companies_found: Optional[int] = None,
    total_contacts_found: Optional[int] = None,
    db: Optional[Session] = None,
) -> Optional[Campaign]:
    """
    Update campaign attributes.
    
    Args:
        campaign_id: Campaign ID to update
        status: New status (pending, launched)
        description: New description
        industries: New industries list
        countries: New countries list
        keywords: New keywords list
        company_sizes: New company sizes list
        total_companies_found: New total companies discovered
        total_contacts_found: New total contacts discovered
        db: Database session (auto-created if not provided)
    
    Returns:
        Updated Campaign object or None if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        campaign_db = db.query(CampaignModel).filter(
            CampaignModel.id_campaign == campaign_id
        ).first()
        
        if not campaign_db:
            return None
        
        # Update fields
        previous_status = campaign_db.status
        if status is not None:
            campaign_db.status = status
            # Set launched_at when status changes to launched
            if status == "launched":
                campaign_db.launched_at = datetime.now()
        
        if description is not None:
            campaign_db.description = description
        
        if industries is not None:
            campaign_db.industries = industries
        
        if countries is not None:
            campaign_db.countries = countries
        
        if keywords is not None:
            campaign_db.keywords = keywords
        
        if company_sizes is not None:
            campaign_db.company_sizes = company_sizes

        if total_companies_found is not None:
            campaign_db.total_companies_found = total_companies_found

        if total_contacts_found is not None:
            campaign_db.total_contacts_found = total_contacts_found
        
        campaign_db.updated_at = datetime.now()
        
        db.commit()
        db.refresh(campaign_db)

        # ── Fire admin notification on launched → completed transition ────────
        if (
            status == "completed"
            and previous_status != "completed"
        ):
            try:
                from db.Crud.notification import create_notification
                create_notification(
                    kind="campaign_completed",
                    title="Campaign completed",
                    message=(
                        f"Campaign for service '{campaign_db.service}' "
                        f"(id {campaign_db.id_campaign}) has finished "
                        f"and is now marked completed."
                    ),
                    related_campaign_id=str(campaign_db.id_campaign),
                    db=db,
                )
            except Exception:
                pass  # never block status update on a notification failure

        return _db_to_schema(campaign_db)
    
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# LAUNCH CAMPAIGN
# ═══════════════════════════════════════════════════════════════════════════════

def launch_campaign(campaign_id: str, db: Optional[Session] = None) -> Optional[Campaign]:
    """
    Launch a campaign (change status from pending to launched).
    
    Called when end user executes the workflow.
    
    Args:
        campaign_id: Campaign ID to launch
        db: Database session (auto-created if not provided)
    
    Returns:
        Updated Campaign object with status="launched" or None if not found
    """
    return update_campaign(campaign_id, status="launched", db=db)


# ═══════════════════════════════════════════════════════════════════════════════
# DELETE
# ═══════════════════════════════════════════════════════════════════════════════

def delete_campaign(campaign_id: str, db: Optional[Session] = None) -> bool:
    """
    Delete a campaign and everything it owns.

    Cascade:
        - The campaign's sequences, their emails and replies are removed via the
          ORM relationship cascade on Campaign.sequences.
        - campaign_metrics / campaign_insights rows are removed via their FK cascade.
        - Companies discovered for this campaign are deleted ONLY when they are
          not shared with another campaign; their contacts (and any remaining
          sequences for those contacts) are deleted alongside them.

    Args:
        campaign_id: Campaign ID to delete
        db: Database session (auto-created if not provided)

    Returns:
        True if deleted, False if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True

    try:
        campaign_db = db.query(CampaignModel).filter(
            CampaignModel.id_campaign == campaign_id
        ).first()

        if not campaign_db:
            return False

        # Companies linked to this campaign that are NOT shared with any other
        # campaign — those are safe to delete entirely.
        exclusive_company_ids = [
            company.id_company
            for company in campaign_db.companies
            if all(c.id_campaign == campaign_id for c in company.campaigns)
        ]

        # Delete the campaign first: ORM cascade removes its sequences → emails →
        # replies, and clears the campaign_companies association rows.
        db.delete(campaign_db)
        db.flush()

        if exclusive_company_ids:
            contact_ids = [
                row.id_contact
                for row in db.query(ContactModel.id_contact)
                .filter(ContactModel.id_company.in_(exclusive_company_ids))
                .all()
            ]
            if contact_ids:
                # Remove any sequences still referencing these contacts
                # (cascades their emails + replies), then the contacts.
                orphan_sequences = (
                    db.query(SequenceModel)
                    .filter(SequenceModel.contact_id.in_(contact_ids))
                    .all()
                )
                for sequence in orphan_sequences:
                    db.delete(sequence)
                db.flush()

                db.query(ContactModel).filter(
                    ContactModel.id_company.in_(exclusive_company_ids)
                ).delete(synchronize_session=False)

            db.query(CompanyModel).filter(
                CompanyModel.id_company.in_(exclusive_company_ids)
            ).delete(synchronize_session=False)

        db.commit()
        return True

    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# HELPER FUNCTIONS
# ═══════════════════════════════════════════════════════════════════════════════

def _db_to_schema(campaign_db: CampaignModel) -> Campaign:
    """Convert SQLAlchemy model to Pydantic schema"""
    return Campaign(
        id=campaign_db.id_campaign,
        icp=ICPConfig(
            industries=campaign_db.industries or [],
            countries=campaign_db.countries or [],
            keywords=campaign_db.keywords or [],
            company_sizes=campaign_db.company_sizes or [],
        ),
        service=campaign_db.service,
        status=campaign_db.status,
        total_companies_found=campaign_db.total_companies_found,
        total_contacts_found=campaign_db.total_contacts_found,
        created_at=campaign_db.created_at,
        updated_at=campaign_db.updated_at,
        launched_at=campaign_db.launched_at,
        description=campaign_db.description,
    )
