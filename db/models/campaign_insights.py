"""
Campaign Insights SQLAlchemy Model

Stores LLM-generated feedback (problems, insights, recommendations, top patterns)
derived from campaign_metrics + global metrics. Used by Agent 4 as a feedback loop.

id_campaign is NULLABLE:
    - NULL  -> global insight (across all launched campaigns)
    - VALUE -> per-campaign insight
"""

from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, JSON, ForeignKey
from sqlalchemy.orm import relationship
from db.database import Base


class CampaignInsights(Base):
    __tablename__ = "campaign_insights"

    id = Column(Integer, primary_key=True, autoincrement=True, index=True)

    id_campaign = Column(
        String(50),
        ForeignKey("campaigns.id_campaign", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )

    problems = Column(JSON, nullable=False, default=list)
    insights = Column(JSON, nullable=False, default=list)
    recommendations = Column(JSON, nullable=False, default=list)
    top_patterns = Column(JSON, nullable=False, default=dict)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)

    campaign = relationship(
        "Campaign",
        foreign_keys=[id_campaign],
        lazy="select",
    )

    def __repr__(self):
        scope = self.id_campaign or "GLOBAL"
        return f"<CampaignInsights(id={self.id}, scope={scope}, created_at={self.created_at})>"
