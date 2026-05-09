"""
Shared workflow state for the lead engagement pipeline.

Agents should read from this dictionary-like state, enrich it, and return a new
state object for the next node in the graph.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypedDict


class PersonalizationState(TypedDict, total=False):
    """Signals extracted from company news/posts by Agent 3 for email personalisation."""
    recent_signals:    list[str]   # recent announcements, launches, funding rounds
    strategic_focus:   list[str]   # business priorities and themes
    use_cases:         list[str]   # potential use cases for our service
    partners_mentioned: list[str]  # tech partners / integrations mentioned
    hiring_signals:    list[str]   # hiring posts → growth indicators
    pain_points:       list[str]   # inferred challenges
    email_angles:      list[str]   # concrete outreach angles
    best_hook:         str         # single best opening line for a cold email
    signals_source:    str         # "apify" | "tavily" | "none"


class ContactState(TypedDict, total=False):
    """A single decision-maker contact discovered by Agent 3."""
    company_id:   str   # domain of the parent company — lets Agent 4 link contact → company
    name:         str
    title:        str
    email:        str
    email_status: str   # "verified" | "likely" | "generated" | "none"
    linkedin_url: str
    source:       str   # "tavily" | "apify" | "website" | "pattern"


class CampaignICPState(TypedDict, total=False):
    industries: list[str]
    countries: list[str]
    keywords: list[str]
    company_sizes: list[str]


class CampaignState(TypedDict, total=False):
    campaign_id: str
    service: str
    description: str
    status: str
    icp: CampaignICPState


class CompanyState(TypedDict, total=False):
    # ── Campaign reference ────────────────────────────────────────────────────
    campaign_id: str
    service: str              # mirrors campaigns.service — product/service description
    # ── Company fields ───────────────────────────────────────────────────────
    name: str
    domain: str
    website: str
    linkedin_url: str
    country: str
    industry: str
    description: str          # company description extracted from homepage scraping
    # ── Scoring / classification (populated by Agent 2) ──────────────────────
    classification:  str
    icp_score:       int
    confidence:      int
    company_type:    str
    reasoning:       str
    suggested_angle: str
    company_score:   float
    vendor_confidence: float
    target_type:     str
    # ── Enrichment (populated by Agent 3) ────────────────────────────────────
    personalization: PersonalizationState   # signals for email personalisation
    contacts:        list[ContactState]     # decision-maker contacts


class GraphState(TypedDict, total=False):
    # ── Input / routing ──────────────────────────────────────────────────────
    campaign_id: str

    # ── Agent 1 output ───────────────────────────────────────────────────────
    campaigns: list[CampaignState]                    # launched campaigns read from DB
    campaign_runs: list[dict[str, Any]]               # per-campaign run details
    companies: list[CompanyState]                     # collected companies (name/domain/industry/description/linkedin_url)
    processed_campaigns: list[dict[str, Any]]         # summary per campaign
    total_campaigns: int
    total_companies_collected: int

    # ── Agent 2 output ───────────────────────────────────────────────────────
    classified_companies: list[CompanyState]          # companies after scraping + classification

    # ── Agent 3 output ───────────────────────────────────────────────────────
    enriched_companies: list[CompanyState]            # leads/partners with personalization + contacts

    # ── Agent 4 output ───────────────────────────────────────────────────────
    sequences: list[dict]                             # generated email sequences per contact

    # ── Control flow ─────────────────────────────────────────────────────────
    next_agent: str
    error: str
    message: str


def build_graph_state(campaign_id: str | None = None) -> GraphState:
    """Create a fresh workflow state with the keys downstream agents expect."""
    state: GraphState = {
        "campaigns": [],
        "campaign_runs": [],
        "companies": [],
        "processed_campaigns": [],
        "total_campaigns": 0,
        "total_companies_collected": 0,
        "next_agent": "agent1",
    }
    if campaign_id:
        state["campaign_id"] = campaign_id
    return state


def _get_value(source: Any, key: str, default: Any = None) -> Any:
    if isinstance(source, Mapping):
        return source.get(key, default)
    return getattr(source, key, default)


def campaign_to_state(campaign: Any) -> CampaignState:
    """Normalize a campaign ORM/Pydantic object into a plain state payload."""
    icp = _get_value(campaign, "icp", {}) or {}
    return {
        "campaign_id": _get_value(campaign, "id", _get_value(campaign, "id_campaign", "")),
        "service": _get_value(campaign, "service", ""),
        "description": _get_value(campaign, "description", "") or "",
        "status": _get_value(campaign, "status", ""),
        "icp": {
            "industries": list(_get_value(icp, "industries", []) or []),
            "countries": list(_get_value(icp, "countries", []) or []),
            "keywords": list(_get_value(icp, "keywords", []) or []),
            "company_sizes": list(_get_value(icp, "company_sizes", []) or []),
        },
    }


def company_to_state(
    company: Mapping[str, Any],
    *,
    campaign_id: str,
    service: str,               # campaigns.service — passed through so Agent 2 can read it
) -> CompanyState:
    """
    Normalise a collected company dict into a CompanyState.

    Fields guaranteed after Agent 1:
        campaign_id, service, name, domain, website,
        linkedin_url, country, industry, description
    Fields added by Agent 2:
        classification, icp_score, confidence, company_type,
        reasoning, suggested_angle, company_score, vendor_confidence, target_type
    """
    domain       = company.get("domain") or company.get("website") or ""
    linkedin_url = company.get("linkedin_url") or ""

    return {
        # Campaign reference
        "campaign_id": campaign_id,
        "service":     service,                     # campaigns.service
        # Company identity
        "name":        company.get("name", ""),
        "domain":      domain,
        "website":     domain,
        "linkedin_url": linkedin_url,
        "country":     company.get("country", "") or company.get("headquarters_country", "") or "",
        "industry":    company.get("industry", "") or "",
        "description": company.get("description", "") or "",
    }
