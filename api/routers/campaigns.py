"""
Campaign API Router

Endpoints:
  GET    /campaigns                   list all campaigns (filter by status)
  POST   /campaigns                   create a new campaign
  GET    /campaigns/{id}              get campaign details
  PATCH  /campaigns/{id}              update a pending campaign (ICP + service + description)
  DELETE /campaigns/{id}              delete a campaign (cascades companies/contacts/sequences/emails)
  POST   /campaigns/{id}/launch       launch → runs agent pipeline in background
  GET    /campaigns/{id}/stats        engagement statistics
  GET    /campaigns/{id}/metrics      pre-computed metrics from campaign_metrics table
  GET    /campaigns/{id}/sequences    sequences belonging to this campaign
"""

from __future__ import annotations

import logging
from typing import Annotated, Optional, List, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

# Fail-fast input validation — reject obviously malformed IDs and statuses at
# the FastAPI layer so they never reach the ORM. ORM queries are already
# parameterised (no SQLi); this is defense-in-depth against bogus traffic.
CampaignIdT = Annotated[
    str,
    Path(pattern=r"^camp_[a-f0-9]{6,32}$", description="Campaign ID (camp_<hex>)"),
]
CampaignStatus = Literal["pending", "launched"]

from api.dependencies import get_db
from services.rate_limit import LAUNCH_LIMIT, limiter
from db.Crud.campaign import (
    create_campaign,
    get_campaign,
    list_campaigns,
    update_campaign,
    launch_campaign,
    delete_campaign,
)
from db.models.sequence import Sequence as SequenceModel
from db.models.email import Email as EmailModel
from db.models.contact import Contact as ContactModel
from db.models.company import Company as CompanyModel
from db.models.campaign import Campaign as CampaignModel
from db.models.campaign_metrics import CampaignMetrics as CampaignMetricsModel
from db.schemas.campaign import Campaign, CampaignCreate

logger = logging.getLogger(__name__)

router = APIRouter()


def _get_live_campaign_counts(db: Session, campaign_id: str) -> tuple[int, int]:
    """Return live (companies, contacts) counts from relational tables."""
    campaign_db = (
        db.query(CampaignModel)
        .filter(CampaignModel.id_campaign == campaign_id)
        .first()
    )
    if not campaign_db:
        return 0, 0

    companies_db = list(campaign_db.companies)
    total_companies = len(companies_db)
    if total_companies == 0:
        return 0, 0

    company_ids = [c.id_company for c in companies_db]
    total_contacts = (
        db.query(ContactModel)
        .filter(ContactModel.id_company.in_(company_ids))
        .count()
    )

    return total_companies, total_contacts


# ═══════════════════════════════════════════════════════════════════════════════
# REQUEST SCHEMAS (defined here to keep schemas/campaign.py unchanged)
# ═══════════════════════════════════════════════════════════════════════════════

class CampaignPatchRequest(BaseModel):
    """Fields the user can update on a pending campaign."""
    service:       Optional[str]       = None
    description:   Optional[str]       = None
    industries:    Optional[List[str]] = None
    countries:     Optional[List[str]] = None
    keywords:      Optional[List[str]] = None
    company_sizes: Optional[List[str]] = None


# ═══════════════════════════════════════════════════════════════════════════════
# RESPONSE SCHEMAS
# ═══════════════════════════════════════════════════════════════════════════════

class SequenceSummary(BaseModel):
    id:            int
    status:        str
    quality_score: Optional[int] = None
    contact_name:  Optional[str] = None
    contact_email: Optional[str] = None
    contact_title: Optional[str] = None
    emails_total:  int
    emails_sent:   int
    created_at:    Optional[str] = None


class ContactSummary(BaseModel):
    """A contact within a company (response shape for companies endpoint)."""
    id:               int
    name:             str
    title:            Optional[str] = None
    email:            Optional[str] = None
    linkedin_url:     Optional[str] = None
    email_confidence: Optional[int] = None  # 0-100 reliability (NULL = not verified)
    status:           str
    sequence_id:      Optional[int] = None  # the sequence for this contact in THIS campaign


class CompanyWithContacts(BaseModel):
    """A company plus all its contacts (response shape for companies endpoint)."""
    id:             int
    name:           str
    domain:         str
    country:        Optional[str] = None
    industry:       Optional[str] = None
    classification: Optional[str] = None
    icp_score:      Optional[int] = None
    linkedin_url:   Optional[str] = None
    contacts:       List[ContactSummary] = []


class CampaignStats(BaseModel):
    campaign_id:      str
    total_companies:  int
    total_contacts:   int
    sequences_total:  int
    sequences_draft:  int
    sequences_active: int
    sequences_completed: int
    sequences_interrupted: int
    emails_total:     int
    emails_sent:      int
    emails_opened:    int
    emails_clicked:   int
    emails_replied:   int
    emails_failed:    int
    reply_rate:       float


class CampaignMetricsResponse(BaseModel):
    """Pre-computed metrics from the campaign_metrics table (written by Agent 5)."""
    id_campaign:      str
    total_companies:  int
    total_contacts:   int
    total_sent:       int
    total_opened:     int
    total_clicked:    int
    total_replied:    int
    total_converted:  int
    open_rate:        float
    click_rate:       float
    reply_rate:       float
    conversion_rate:  float


# ═══════════════════════════════════════════════════════════════════════════════
# BACKGROUND: run agent pipeline after launch
# ═══════════════════════════════════════════════════════════════════════════════

def _run_pipeline_background(campaign_id: str) -> None:
    """Runs the 4-agent pipeline in a FastAPI background task."""
    try:
        from core.orchestrator import run_pipeline
        run_pipeline(campaign_id=campaign_id)
        logger.info("Pipeline completed for campaign %s", campaign_id)
    except Exception as exc:
        logger.error("Pipeline failed for campaign %s: %s", campaign_id, exc)


# ═══════════════════════════════════════════════════════════════════════════════
# ENDPOINTS
# ═══════════════════════════════════════════════════════════════════════════════

@router.get("", response_model=List[Campaign], summary="List campaigns")
def list_campaigns_endpoint(
    status: Optional[CampaignStatus] = Query(
        default=None,
        description="Filter by status: pending | launched",
    ),
    db: Session = Depends(get_db),
):
    """
    Return all campaigns, optionally filtered by status.

    - **pending** — created but not launched yet (editable)
    - **launched** — pipeline is running or has run
    """
    campaigns = list_campaigns(status=status, db=db)
    hydrated: list[Campaign] = []
    for campaign in campaigns:
        total_companies, total_contacts = _get_live_campaign_counts(db, campaign.id)
        hydrated.append(
            campaign.model_copy(
                update={
                    "total_companies_found": total_companies,
                    "total_contacts_found": total_contacts,
                }
            )
        )

    return hydrated


@router.post("", response_model=Campaign, status_code=201, summary="Create campaign")
def create_campaign_endpoint(
    body: CampaignCreate,
    db: Session = Depends(get_db),
):
    """
    Create a new campaign with ICP parameters.
    Status starts as **pending** — ready to be edited and launched.
    """
    return create_campaign(
        industries=body.industries,
        countries=body.countries,
        keywords=body.keywords,
        company_sizes=body.company_sizes,
        service=body.service,
        description=body.description,
        db=db,
    )


@router.get("/{campaign_id}", response_model=Campaign, summary="Get campaign")
def get_campaign_endpoint(
    campaign_id: str,
    db: Session = Depends(get_db),
):
    """Get a single campaign by ID."""
    campaign = get_campaign(campaign_id, db=db)
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    total_companies, total_contacts = _get_live_campaign_counts(db, campaign.id)
    return campaign.model_copy(
        update={
            "total_companies_found": total_companies,
            "total_contacts_found": total_contacts,
        }
    )


@router.patch("/{campaign_id}", response_model=Campaign, summary="Update campaign")
def update_campaign_endpoint(
    campaign_id: str,
    body: CampaignPatchRequest,
    db: Session = Depends(get_db),
):
    """
    Update a **pending** campaign's ICP configuration, service name, or description.
    Returns 400 if the campaign is already launched.
    """
    existing = get_campaign(campaign_id, db=db)
    if not existing:
        raise HTTPException(status_code=404, detail="Campaign not found")
    if existing.status != "pending":
        raise HTTPException(
            status_code=400,
            detail=f"Cannot edit a campaign with status '{existing.status}'. Only pending campaigns can be updated.",
        )

    updated = update_campaign(
        campaign_id=campaign_id,
        service=body.service,
        description=body.description,
        industries=body.industries,
        countries=body.countries,
        keywords=body.keywords,
        company_sizes=body.company_sizes,
        db=db,
    )
    return updated


@router.delete("/{campaign_id}", status_code=204, summary="Delete campaign")
def delete_campaign_endpoint(
    campaign_id: str,
    db: Session = Depends(get_db),
):
    """
    Delete a campaign regardless of its status.

    This is an admin action: the campaign and everything it owns is removed —
    its sequences, emails and replies, plus the companies discovered for it
    (when not shared with another campaign) and those companies' contacts.
    """
    existing = get_campaign(campaign_id, db=db)
    if not existing:
        raise HTTPException(status_code=404, detail="Campaign not found")

    delete_campaign(campaign_id, db=db)


@router.post("/{campaign_id}/launch", response_model=Campaign, summary="Launch campaign")
@limiter.limit(LAUNCH_LIMIT)  # expensive op (spawns 4-agent pipeline) — strict cap
def launch_campaign_endpoint(
    request: Request,
    campaign_id: CampaignIdT,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """
    Launch a pending campaign.

    1. Sets campaign status to **launched**.
    2. Triggers the 4-agent pipeline in the background:
       Agent 1 → discovers companies
       Agent 2 → classifies leads
       Agent 3 → enriches contacts + saves to DB
       Agent 4 → generates email sequences + saves to DB
    3. Returns immediately — the pipeline runs asynchronously.
    """
    existing = get_campaign(campaign_id, db=db)
    if not existing:
        raise HTTPException(status_code=404, detail="Campaign not found")
    if existing.status != "pending":
        raise HTTPException(
            status_code=400,
            detail=f"Campaign is already '{existing.status}'. Only pending campaigns can be launched.",
        )

    launched = launch_campaign(campaign_id, db=db)
    background_tasks.add_task(_run_pipeline_background, campaign_id)

    return JSONResponse(
        status_code=200,
        content=jsonable_encoder(launched),
    )


@router.get("/{campaign_id}/stats", response_model=CampaignStats, summary="Campaign statistics")
def get_campaign_stats(
    campaign_id: str,
    db: Session = Depends(get_db),
):
    """
    Return engagement statistics for a campaign:
    sequences by status, emails by status, reply rate.
    """
    campaign = get_campaign(campaign_id, db=db)
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")

    sequences = (
        db.query(SequenceModel)
        .filter(SequenceModel.campaign_id == campaign_id)
        .all()
    )
    seq_ids = [s.id for s in sequences]

    emails = (
        db.query(EmailModel)
        .filter(EmailModel.sequence_id.in_(seq_ids))
        .all()
        if seq_ids else []
    )

    def count_seq(status: str) -> int:
        return sum(1 for s in sequences if s.status == status)

    def count_email(status: str) -> int:
        return sum(1 for e in emails if e.status == status)

    emails_sent    = count_email("sent") + count_email("opened") + count_email("clicked") + count_email("replied")
    emails_replied = count_email("replied")
    reply_rate     = round((emails_replied / emails_sent * 100) if emails_sent else 0.0, 1)

    total_companies, total_contacts = _get_live_campaign_counts(db, campaign_id)

    return CampaignStats(
        campaign_id=campaign_id,
        total_companies=total_companies,
        total_contacts=total_contacts,
        sequences_total=len(sequences),
        sequences_draft=count_seq("draft"),
        sequences_active=count_seq("active"),
        sequences_completed=count_seq("completed"),
        sequences_interrupted=count_seq("interrupted"),
        emails_total=len(emails),
        emails_sent=emails_sent,
        emails_opened=count_email("opened"),
        emails_clicked=count_email("clicked"),
        emails_replied=emails_replied,
        emails_failed=count_email("failed"),
        reply_rate=reply_rate,
    )


@router.get("/{campaign_id}/sequences", response_model=List[SequenceSummary], summary="Campaign sequences")
def get_campaign_sequences(
    campaign_id: str,
    status: Optional[Literal["draft", "validated", "active", "completed", "interrupted"]] = Query(
        default=None,
        description="Filter sequence status",
    ),
    db: Session = Depends(get_db),
):
    """
    List all sequences for a campaign with contact info and email counts.
    Optionally filter by sequence status.
    """
    campaign = get_campaign(campaign_id, db=db)
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")

    query = db.query(SequenceModel).filter(SequenceModel.campaign_id == campaign_id)
    if status:
        query = query.filter(SequenceModel.status == status)
    sequences = query.order_by(SequenceModel.created_at.desc()).all()

    result = []
    for seq in sequences:
        contact = db.query(ContactModel).filter(
            ContactModel.id_contact == seq.contact_id
        ).first()

        emails = db.query(EmailModel).filter(EmailModel.sequence_id == seq.id).all()
        emails_sent = sum(
            1 for e in emails
            if e.status in ("sent", "opened", "clicked", "replied")
        )

        result.append(SequenceSummary(
            id=seq.id,
            status=seq.status,
            quality_score=seq.quality_score,
            contact_name=contact.name if contact else None,
            contact_email=contact.mail_address if contact else None,
            contact_title=contact.title if contact else None,
            emails_total=len(emails),
            emails_sent=emails_sent,
            created_at=seq.created_at.isoformat() if seq.created_at else None,
        ))

    return result


@router.get(
    "/{campaign_id}/companies",
    response_model=List[CompanyWithContacts],
    summary="Companies discovered for a campaign (with nested contacts)",
)
def get_campaign_companies(
    campaign_id: str,
    db: Session = Depends(get_db),
):
    """
    Return all companies linked to this campaign, each with its contacts.
    For every contact we also include the **sequence_id** for THIS campaign,
    so the frontend can deep-link from a contact directly to its sequence.
    """
    campaign_db = (
        db.query(CampaignModel)
        .filter(CampaignModel.id_campaign == campaign_id)
        .first()
    )
    if not campaign_db:
        raise HTTPException(status_code=404, detail="Campaign not found")

    # Companies via the many-to-many relationship
    companies_db = list(campaign_db.companies)
    if not companies_db:
        return []

    company_ids = [c.id_company for c in companies_db]

    # Pull all contacts for these companies in a single query
    contacts_db = (
        db.query(ContactModel)
        .filter(ContactModel.id_company.in_(company_ids))
        .all()
    )
    contacts_by_company: dict[int, list[ContactModel]] = {}
    for contact in contacts_db:
        contacts_by_company.setdefault(contact.id_company, []).append(contact)

    # Pull all sequences for THIS campaign in a single query, indexed by contact_id
    contact_ids = [c.id_contact for c in contacts_db]
    sequences_db = (
        db.query(SequenceModel)
        .filter(
            SequenceModel.campaign_id == campaign_id,
            SequenceModel.contact_id.in_(contact_ids),
        )
        .all()
        if contact_ids else []
    )
    sequence_by_contact: dict[int, int] = {
        seq.contact_id: seq.id for seq in sequences_db
    }

    result: list[CompanyWithContacts] = []
    for company in companies_db:
        company_contacts = contacts_by_company.get(company.id_company, [])
        contact_summaries = [
            ContactSummary(
                id=c.id_contact,
                name=c.name,
                title=c.title,
                email=c.mail_address,
                linkedin_url=c.linkedin_url,
                email_confidence=c.email_confidence,
                status=c.status.value if hasattr(c.status, "value") else (c.status or "pending"),
                sequence_id=sequence_by_contact.get(c.id_contact),
            )
            for c in company_contacts
        ]
        result.append(
            CompanyWithContacts(
                id=company.id_company,
                name=company.name,
                domain=company.domain,
                country=company.country,
                industry=company.industry,
                classification=company.classification,
                icp_score=company.icp_score,
                linkedin_url=company.linkedin_url,
                contacts=contact_summaries,
            )
        )

    return result


@router.get(
    "/{campaign_id}/metrics",
    response_model=CampaignMetricsResponse,
    summary="Pre-computed campaign metrics",
)
def get_campaign_metrics_endpoint(
    campaign_id: str,
    db: Session = Depends(get_db),
):
    """
    Return pre-computed engagement metrics for a campaign from the
    campaign_metrics table (written by Agent 5 — no recomputation on request).

    Returns 404 if the campaign doesn't exist or if Agent 5 hasn't run yet
    for this campaign.
    """
    campaign = get_campaign(campaign_id, db=db)
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")

    row = db.query(CampaignMetricsModel).filter(
        CampaignMetricsModel.id_campaign == campaign_id
    ).first()
    if not row:
        raise HTTPException(
            status_code=404,
            detail="No metrics available yet for this campaign. Launch the campaign and wait for Agent 5 to run.",
        )

    return CampaignMetricsResponse(
        id_campaign=row.id_campaign,
        total_companies=row.total_companies,
        total_contacts=row.total_contacts,
        total_sent=row.total_sent,
        total_opened=row.total_opened,
        total_clicked=row.total_clicked,
        total_replied=row.total_replied,
        total_converted=row.total_converted,
        open_rate=row.open_rate,
        click_rate=row.click_rate,
        reply_rate=row.reply_rate,
        conversion_rate=row.conversion_rate,
    )
