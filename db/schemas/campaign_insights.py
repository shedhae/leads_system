"""
Campaign Insights Pydantic Schemas

Strict validation for LLM-generated feedback. The LLM must return JSON that
parses cleanly into InsightsPayload — anything else is rejected.
"""

from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field


# ═══════════════════════════════════════════════════════════════════════════════
# TOP PATTERNS — best-performing subject + persona
# ═══════════════════════════════════════════════════════════════════════════════

class TopPatterns(BaseModel):
    best_subject: str = Field(default="", description="Best-performing subject line, copied verbatim from data")
    best_persona: str = Field(default="", description="Best-performing persona (one of: C-Suite, VP/Director, Manager, Individual Contributor)")


# ═══════════════════════════════════════════════════════════════════════════════
# INSIGHTS PAYLOAD — strict shape the LLM must produce
# ═══════════════════════════════════════════════════════════════════════════════

class InsightsPayload(BaseModel):
    """Exact JSON shape the analyzer LLM must return."""

    problems: List[str] = Field(default_factory=list, description="Short tag-style problem labels (e.g. low_open_rate)")
    insights: List[str] = Field(default_factory=list, description="Full-sentence observations from the data")
    recommendations: List[str] = Field(default_factory=list, description="Imperative action recommendations for Agent 4")
    top_patterns: TopPatterns = Field(default_factory=TopPatterns)


# ═══════════════════════════════════════════════════════════════════════════════
# RESPONSE SCHEMA
# ═══════════════════════════════════════════════════════════════════════════════

class CampaignInsights(InsightsPayload):
    id: int = Field(description="Insight row id")
    id_campaign: Optional[str] = Field(default=None, description="NULL for global insights")
    created_at: datetime = Field(description="Generation timestamp")

    class Config:
        from_attributes = True
