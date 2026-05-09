"""
Metrics API Router

Endpoints:
  GET  /metrics/global   Global aggregated metrics across all launched campaigns
  POST /metrics/refresh  Recompute and persist metrics for all launched campaigns
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from api.dependencies import get_db
from services.metrics_service import compute_global_metrics, refresh_launched_campaign_metrics

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/global", summary="Global aggregated metrics")
def get_global_metrics(db: Session = Depends(get_db)):
    """
    Return aggregated engagement metrics across ALL launched campaigns.

    Shape:
    {
        "totals":   { total_companies, total_contacts, total_sent, total_opened,
                      total_clicked, total_replied, total_converted },
        "rates":    { open_rate, click_rate, reply_rate, conversion_rate },
        "funnel":   { sent, opened, clicked, replied, converted },
        "persona_performance": {
            "C-Suite": { sent, replied, reply_rate },
            "VP/Director": ...,
            "Manager": ...,
            "Individual Contributor": ...
        },
        "top_subjects": [
            { subject, sent, replied, score }, ...
        ]
    }

    All rates are 0.0-1.0 fractions.
    """
    try:
        return compute_global_metrics(db)
    except Exception as exc:
        logger.error("compute_global_metrics failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Metrics computation failed: {exc}")


@router.post("/refresh", summary="Recompute metrics for all launched campaigns")
def refresh_metrics():
    """
    Recompute and persist engagement metrics for every launched campaign, then
    return the aggregated global view.  Call this after sending sequences or
    whenever the dashboard looks stale.
    """
    try:
        return refresh_launched_campaign_metrics()
    except Exception as exc:
        logger.error("refresh_launched_campaign_metrics failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Metrics refresh failed: {exc}")
