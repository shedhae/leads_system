"""
Campaign Metrics CRUD Operations

Database operations using SQLAlchemy ORM models and Pydantic schemas.
"""

from datetime import datetime
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from db.models.campaign_metrics import CampaignMetrics as CampaignMetricsModel
from db.schemas.campaign_metrics import (
    CampaignMetrics,
    CampaignMetricsCreate,
    CampaignMetricsUpdate,
)
from db.database import SessionLocal


# ═══════════════════════════════════════════════════════════════════════════════
# CREATE
# ═══════════════════════════════════════════════════════════════════════════════

def create_campaign_metrics(
    metrics: CampaignMetricsCreate,
    db: Optional[Session] = None,
) -> CampaignMetrics:
    """
    Create campaign metrics for a campaign.
    
    Args:
        metrics: Campaign metrics payload
        db: Database session (auto-created if not provided)
    
    Returns:
        CampaignMetrics object
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        db_metrics = CampaignMetricsModel(
            id_campaign=metrics.id_campaign,
            total_companies=metrics.total_companies,
            total_contacts=metrics.total_contacts,
            total_sent=metrics.total_sent,
            total_opened=metrics.total_opened,
            total_clicked=metrics.total_clicked,
            total_replied=metrics.total_replied,
            total_converted=metrics.total_converted,
            open_rate=metrics.open_rate,
            click_rate=metrics.click_rate,
            reply_rate=metrics.reply_rate,
            conversion_rate=metrics.conversion_rate,
            updated_at=datetime.utcnow(),
        )
        
        db.add(db_metrics)
        db.commit()
        db.refresh(db_metrics)
        
        return _db_to_schema(db_metrics)
    
    except IntegrityError as e:
        db.rollback()
        if "campaigns" in str(e):
            raise ValueError("Campaign not found for campaign metrics")
        if "campaign_metrics_pkey" in str(e):
            raise ValueError("Campaign metrics already exist for this campaign")
        raise
    
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# READ
# ═══════════════════════════════════════════════════════════════════════════════

def get_campaign_metrics(
    campaign_id: str,
    db: Optional[Session] = None,
) -> Optional[CampaignMetrics]:
    """
    Retrieve campaign metrics by campaign ID.
    
    Args:
        campaign_id: Campaign ID
        db: Database session (auto-created if not provided)
    
    Returns:
        CampaignMetrics object or None if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        metrics_db = db.query(CampaignMetricsModel).filter(
            CampaignMetricsModel.id_campaign == campaign_id
        ).first()
        
        if not metrics_db:
            return None
        
        return _db_to_schema(metrics_db)
    
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# UPDATE
# ═══════════════════════════════════════════════════════════════════════════════

def update_campaign_metrics(
    campaign_id: str,
    update_data: CampaignMetricsUpdate,
    db: Optional[Session] = None,
) -> Optional[CampaignMetrics]:
    """
    Update campaign metrics by campaign ID.
    
    Args:
        campaign_id: Campaign ID
        update_data: Update schema with new values
        db: Database session (auto-created if not provided)
    
    Returns:
        Updated CampaignMetrics object or None if not found
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True
    
    try:
        metrics_db = db.query(CampaignMetricsModel).filter(
            CampaignMetricsModel.id_campaign == campaign_id
        ).first()
        
        if not metrics_db:
            return None
        
        update_dict = update_data.model_dump(exclude_unset=True)
        update_dict["updated_at"] = datetime.utcnow()
        
        for key, value in update_dict.items():
            setattr(metrics_db, key, value)
        
        db.commit()
        db.refresh(metrics_db)
        
        return _db_to_schema(metrics_db)
    
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# HELPER FUNCTIONS
# ═══════════════════════════════════════════════════════════════════════════════

def _db_to_schema(metrics_db: CampaignMetricsModel) -> CampaignMetrics:
    """Convert SQLAlchemy model to Pydantic schema"""
    return CampaignMetrics(
        id_campaign=metrics_db.id_campaign,
        total_companies=metrics_db.total_companies,
        total_contacts=metrics_db.total_contacts,
        total_sent=metrics_db.total_sent,
        total_opened=metrics_db.total_opened,
        total_clicked=metrics_db.total_clicked,
        total_replied=metrics_db.total_replied,
        total_converted=metrics_db.total_converted,
        open_rate=metrics_db.open_rate,
        click_rate=metrics_db.click_rate,
        reply_rate=metrics_db.reply_rate,
        conversion_rate=metrics_db.conversion_rate,
        updated_at=metrics_db.updated_at,
    )
