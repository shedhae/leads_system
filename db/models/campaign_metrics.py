"""
Campaign Metrics SQLAlchemy Model

Database table definition for campaign performance metrics.
"""

from datetime import datetime
from sqlalchemy import Column, String, Integer, Float, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from db.database import Base


class CampaignMetrics(Base):
    """
    Campaign Metrics table - stores performance metrics for each campaign.
    
    Fields:
        id_campaign: Foreign key reference to campaigns table
        total_companies: Total number of companies targeted in campaign
        total_contacts: Total number of contacts targeted in campaign
        total_sent: Total number of emails sent
        total_opened: Total number of emails opened
        total_clicked: Total number of email links clicked
        total_replied: Total number of email replies received
        total_converted: Total number of converted leads
        open_rate: Percentage of emails opened (0-100)
        click_rate: Percentage of emails clicked (0-100)
        reply_rate: Percentage of emails replied (0-100)
        conversion_rate: Percentage of converted leads (0-100)
        updated_at: Last update timestamp
    """
    
    __tablename__ = "campaign_metrics"

    # Foreign Key
    id_campaign = Column(
        String(50),
        ForeignKey("campaigns.id_campaign", ondelete="CASCADE"),
        primary_key=True,
        index=True
    )
    
    # Absolute Metrics
    total_companies = Column(Integer, nullable=False, default=0)
    total_contacts = Column(Integer, nullable=False, default=0)
    total_sent = Column(Integer, nullable=False, default=0)
    total_opened = Column(Integer, nullable=True, default=0)
    total_clicked = Column(Integer, nullable=True, default=0)
    total_replied = Column(Integer, nullable=False, default=0)
    total_converted = Column(Integer, nullable=False, default=0)
    
    # Rate Metrics (percentage)
    open_rate = Column(Float, nullable=False, default=0.0)  # 0-100
    click_rate = Column(Float, nullable=False, default=0.0)  # 0-100
    reply_rate = Column(Float, nullable=False, default=0.0)  # 0-100
    conversion_rate = Column(Float, nullable=False, default=0.0)  # 0-100
    
    # Timestamps
    updated_at = Column(DateTime, nullable=False, default=datetime.now, onupdate=datetime.now, index=True)
    
    # Relationships
    campaign = relationship(
        "Campaign",
        foreign_keys=[id_campaign],
        lazy="select"
    )
    
    def __repr__(self):
        return f"<CampaignMetrics(id_campaign='{self.id_campaign}', conversion_rate={self.conversion_rate}%)>"
