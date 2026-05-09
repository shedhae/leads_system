"""Database CRUD Operations"""

from .campaign import (
    create_campaign,
    get_campaign,
    list_campaigns,
    update_campaign,
    launch_campaign,
    delete_campaign,
)
from .campaign_metrics import (
    create_campaign_metrics,
    get_campaign_metrics,
    update_campaign_metrics,
)
from .campaign_insights import (
    create_insight,
    get_latest_global_insight,
    get_latest_campaign_insight,
)

__all__ = [
    "create_campaign",
    "get_campaign",
    "list_campaigns",
    "update_campaign",
    "launch_campaign",
    "delete_campaign",
    "create_campaign_metrics",
    "get_campaign_metrics",
    "update_campaign_metrics",
    "create_insight",
    "get_latest_global_insight",
    "get_latest_campaign_insight",
]
