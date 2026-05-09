"""
Campaign Insights CRUD Operations

Three operations only:
  - create_insight        : persist a new insight row (validated by Pydantic upstream)
  - get_latest_global     : latest global insight (id_campaign IS NULL)
  - get_latest_for_campaign: latest insight for a specific campaign
"""

from typing import Optional
from sqlalchemy.orm import Session

from db.models.campaign_insights import CampaignInsights as CampaignInsightsModel
from db.schemas.campaign_insights import CampaignInsights, InsightsPayload
from db.database import SessionLocal


def create_insight(
    payload: InsightsPayload,
    id_campaign: Optional[str] = None,
    db: Optional[Session] = None,
) -> CampaignInsights:
    """
    Persist a new insight row. id_campaign=None means a global insight.
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True

    try:
        row = CampaignInsightsModel(
            id_campaign=id_campaign,
            problems=payload.problems,
            insights=payload.insights,
            recommendations=payload.recommendations,
            top_patterns=payload.top_patterns.model_dump(),
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return _db_to_schema(row)
    finally:
        if should_close:
            db.close()


def get_latest_global_insight(db: Optional[Session] = None) -> Optional[CampaignInsights]:
    """Return the most recently generated GLOBAL insight, or None."""
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True

    try:
        row = (
            db.query(CampaignInsightsModel)
            .filter(CampaignInsightsModel.id_campaign.is_(None))
            .order_by(CampaignInsightsModel.created_at.desc())
            .first()
        )
        return _db_to_schema(row) if row else None
    finally:
        if should_close:
            db.close()


def get_latest_campaign_insight(
    campaign_id: str,
    db: Optional[Session] = None,
) -> Optional[CampaignInsights]:
    """Return the most recently generated insight for a specific campaign, or None."""
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True

    try:
        row = (
            db.query(CampaignInsightsModel)
            .filter(CampaignInsightsModel.id_campaign == campaign_id)
            .order_by(CampaignInsightsModel.created_at.desc())
            .first()
        )
        return _db_to_schema(row) if row else None
    finally:
        if should_close:
            db.close()


def _db_to_schema(row: CampaignInsightsModel) -> CampaignInsights:
    return CampaignInsights(
        id=row.id,
        id_campaign=row.id_campaign,
        problems=row.problems or [],
        insights=row.insights or [],
        recommendations=row.recommendations or [],
        top_patterns=row.top_patterns or {},
        created_at=row.created_at,
    )
