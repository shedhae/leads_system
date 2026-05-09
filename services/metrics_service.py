"""
Metrics Service

Compute campaign and global engagement metrics from launched campaigns.
"""

from __future__ import annotations

import logging
from typing import Dict, List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from db.database import SessionLocal
from db.models.campaign import Campaign
from db.models.campaign_metrics import CampaignMetrics
from db.models.company import campaign_companies
from db.models.contact import Contact, ContactStatus
from db.models.email import Email, EmailStatus
from db.models.sequence import Sequence

logger = logging.getLogger(__name__)


SENT_STATUSES = {
    EmailStatus.SENT,
    EmailStatus.OPENED,
    EmailStatus.CLICKED,
    EmailStatus.REPLIED,
}

METRICS_CAMPAIGN_STATUSES = {"completed"}


def _safe_rate(numerator: int, denominator: int) -> float:
    if denominator == 0:
        return 0.0
    return float(numerator) / float(denominator)


def _sequence_scope_subquery(db: Session, campaign_id: Optional[str] = None):
    query = (
        db.query(
            Sequence.id.label("sequence_id"),
            Sequence.contact_id.label("contact_id"),
            Sequence.campaign_id.label("campaign_id"),
        )
        .join(Campaign, Sequence.campaign_id == Campaign.id_campaign)
        .filter(Campaign.status.in_(METRICS_CAMPAIGN_STATUSES))
    )
    if campaign_id:
        query = query.filter(Sequence.campaign_id == campaign_id)
    return query.subquery()


def _title_to_persona(title: str) -> str:
    text = (title or "").lower()
    if any(token in text for token in [
        "chief", "ceo", "cfo", "coo", "cto", "cmo", "cio", "cso",
        "founder", "president", "owner", "partner", "principal",
    ]):
        return "C-Suite"
    if any(token in text for token in ["vp", "vice president", "director", "head of"]):
        return "VP/Director"
    if any(token in text for token in ["manager", "lead", "supervisor"]):
        return "Manager"
    return "Individual Contributor"


def _campaign_company_ids(db: Session, campaign_id: str) -> List[int]:
    """Return all company IDs linked to a campaign via the campaign_companies table."""
    rows = (
        db.query(campaign_companies.c.id_company)
        .filter(campaign_companies.c.id_campaign == campaign_id)
        .all()
    )
    return [r[0] for r in rows]


def _launched_campaign_company_ids(db: Session) -> List[int]:
    """Return distinct company IDs across all completed campaigns."""
    rows = (
        db.query(campaign_companies.c.id_company)
        .join(Campaign, campaign_companies.c.id_campaign == Campaign.id_campaign)
        .filter(Campaign.status.in_(METRICS_CAMPAIGN_STATUSES))
        .distinct()
        .all()
    )
    return [r[0] for r in rows]


def compute_campaign_metrics(db: Session, campaign_id: str) -> Dict[str, float]:
    scope = _sequence_scope_subquery(db, campaign_id=campaign_id)

    # Contacts and companies come from the campaign→companies→contacts chain,
    # independent of whether sequences have been created yet.
    company_ids = _campaign_company_ids(db, campaign_id)
    total_companies = len(company_ids)
    total_contacts = (
        db.query(Contact.id_contact)
        .filter(Contact.id_company.in_(company_ids))
        .distinct()
        .count()
    ) if company_ids else 0

    total_sent = (
        db.query(Email.id)
        .join(scope, Email.sequence_id == scope.c.sequence_id)
        .filter(Email.status.in_(SENT_STATUSES))
        .count()
    )

    total_opened = (
        db.query(Email.id)
        .join(scope, Email.sequence_id == scope.c.sequence_id)
        .filter(Email.opened_at.isnot(None))
        .count()
    )

    total_clicked = (
        db.query(Email.id)
        .join(scope, Email.sequence_id == scope.c.sequence_id)
        .filter(Email.clicked_at.isnot(None))
        .count()
    )

    total_replied = (
        db.query(Email.id)
        .join(scope, Email.sequence_id == scope.c.sequence_id)
        .filter(Email.replied_at.isnot(None))
        .count()
    )

    total_converted = (
        db.query(Contact.id_contact)
        .join(scope, Contact.id_contact == scope.c.contact_id)
        .filter(Contact.status == ContactStatus.CONVERTED)
        .distinct()
        .count()
    )

    sent_contacts = (
        db.query(Contact.id_contact)
        .join(scope, Contact.id_contact == scope.c.contact_id)
        .join(Email, Email.sequence_id == scope.c.sequence_id)
        .filter(Email.status.in_(SENT_STATUSES))
        .distinct()
        .count()
    )

    opened_contacts = (
        db.query(Contact.id_contact)
        .join(scope, Contact.id_contact == scope.c.contact_id)
        .join(Email, Email.sequence_id == scope.c.sequence_id)
        .filter(Email.opened_at.isnot(None))
        .distinct()
        .count()
    )

    clicked_contacts = (
        db.query(Contact.id_contact)
        .join(scope, Contact.id_contact == scope.c.contact_id)
        .join(Email, Email.sequence_id == scope.c.sequence_id)
        .filter(Email.clicked_at.isnot(None))
        .distinct()
        .count()
    )

    replied_contacts = (
        db.query(Contact.id_contact)
        .join(scope, Contact.id_contact == scope.c.contact_id)
        .join(Email, Email.sequence_id == scope.c.sequence_id)
        .filter(Email.replied_at.isnot(None))
        .distinct()
        .count()
    )

    open_rate = _safe_rate(opened_contacts, sent_contacts)
    click_rate = _safe_rate(clicked_contacts, sent_contacts)
    reply_rate = _safe_rate(replied_contacts, sent_contacts)
    conversion_rate = _safe_rate(total_converted, sent_contacts)

    return {
        "total_companies": total_companies,
        "total_contacts": total_contacts,
        "total_sent": total_sent,
        "total_opened": total_opened,
        "total_clicked": total_clicked,
        "total_replied": total_replied,
        "total_converted": total_converted,
        "open_rate": open_rate,
        "click_rate": click_rate,
        "reply_rate": reply_rate,
        "conversion_rate": conversion_rate,
    }


def upsert_campaign_metrics(db: Session, campaign_id: str, metrics: Dict[str, float]) -> None:
    existing = db.query(CampaignMetrics).filter(
        CampaignMetrics.id_campaign == campaign_id
    ).first()
    if existing:
        for key, value in metrics.items():
            setattr(existing, key, value)
    else:
        db.add(CampaignMetrics(id_campaign=campaign_id, **metrics))
    db.commit()


def compute_global_metrics(db: Session) -> Dict[str, object]:
    scope = _sequence_scope_subquery(db)

    # Contacts and companies: use the campaign→companies→contacts chain
    # so they show correctly even when sequences haven't been created yet.
    company_ids = _launched_campaign_company_ids(db)
    total_companies = len(company_ids)
    total_contacts = (
        db.query(Contact.id_contact)
        .filter(Contact.id_company.in_(company_ids))
        .distinct()
        .count()
    ) if company_ids else 0

    total_sent = (
        db.query(Email.id)
        .join(scope, Email.sequence_id == scope.c.sequence_id)
        .filter(Email.status.in_(SENT_STATUSES))
        .count()
    )

    total_opened = (
        db.query(Email.id)
        .join(scope, Email.sequence_id == scope.c.sequence_id)
        .filter(Email.opened_at.isnot(None))
        .count()
    )

    total_clicked = (
        db.query(Email.id)
        .join(scope, Email.sequence_id == scope.c.sequence_id)
        .filter(Email.clicked_at.isnot(None))
        .count()
    )

    total_replied = (
        db.query(Email.id)
        .join(scope, Email.sequence_id == scope.c.sequence_id)
        .filter(Email.replied_at.isnot(None))
        .count()
    )

    total_converted = (
        db.query(Contact.id_contact)
        .join(scope, Contact.id_contact == scope.c.contact_id)
        .filter(Contact.status == ContactStatus.CONVERTED)
        .distinct()
        .count()
    )

    sent_contacts = (
        db.query(Contact.id_contact)
        .join(scope, Contact.id_contact == scope.c.contact_id)
        .join(Email, Email.sequence_id == scope.c.sequence_id)
        .filter(Email.status.in_(SENT_STATUSES))
        .distinct()
        .count()
    )

    opened_contacts = (
        db.query(Contact.id_contact)
        .join(scope, Contact.id_contact == scope.c.contact_id)
        .join(Email, Email.sequence_id == scope.c.sequence_id)
        .filter(Email.opened_at.isnot(None))
        .distinct()
        .count()
    )

    clicked_contacts = (
        db.query(Contact.id_contact)
        .join(scope, Contact.id_contact == scope.c.contact_id)
        .join(Email, Email.sequence_id == scope.c.sequence_id)
        .filter(Email.clicked_at.isnot(None))
        .distinct()
        .count()
    )

    replied_contacts = (
        db.query(Contact.id_contact)
        .join(scope, Contact.id_contact == scope.c.contact_id)
        .join(Email, Email.sequence_id == scope.c.sequence_id)
        .filter(Email.replied_at.isnot(None))
        .distinct()
        .count()
    )

    open_rate = _safe_rate(opened_contacts, sent_contacts)
    click_rate = _safe_rate(clicked_contacts, sent_contacts)
    reply_rate = _safe_rate(replied_contacts, sent_contacts)
    conversion_rate = _safe_rate(total_converted, sent_contacts)

    persona_counts = {
        "C-Suite": {"sent": 0, "replied": 0},
        "VP/Director": {"sent": 0, "replied": 0},
        "Manager": {"sent": 0, "replied": 0},
        "Individual Contributor": {"sent": 0, "replied": 0},
    }

    contact_rows = (
        db.query(Contact.id_contact, Contact.title)
        .join(scope, Contact.id_contact == scope.c.contact_id)
        .distinct()
        .all()
    )

    sent_contact_ids = {
        cid
        for (cid,) in (
            db.query(Contact.id_contact)
            .join(scope, Contact.id_contact == scope.c.contact_id)
            .join(Email, Email.sequence_id == scope.c.sequence_id)
            .filter(Email.status.in_(SENT_STATUSES))
            .distinct()
            .all()
        )
    }

    replied_contact_ids = {
        cid
        for (cid,) in (
            db.query(Contact.id_contact)
            .join(scope, Contact.id_contact == scope.c.contact_id)
            .join(Email, Email.sequence_id == scope.c.sequence_id)
            .filter(Email.replied_at.isnot(None))
            .distinct()
            .all()
        )
    }

    for contact_id, title in contact_rows:
        persona = _title_to_persona(title)
        if contact_id in sent_contact_ids:
            persona_counts[persona]["sent"] += 1
        if contact_id in replied_contact_ids:
            persona_counts[persona]["replied"] += 1

    persona_performance = {}
    for persona, values in persona_counts.items():
        sent = values["sent"]
        replied = values["replied"]
        persona_performance[persona] = {
            "sent": sent,
            "replied": replied,
            "reply_rate": _safe_rate(replied, sent),
        }

    sent_subjects = (
        db.query(Email.subject, func.count(Email.id))
        .join(scope, Email.sequence_id == scope.c.sequence_id)
        .filter(Email.status.in_(SENT_STATUSES))
        .group_by(Email.subject)
        .all()
    )
    replies_subjects = (
        db.query(Email.subject, func.count(Email.id))
        .join(scope, Email.sequence_id == scope.c.sequence_id)
        .filter(Email.replied_at.isnot(None))
        .group_by(Email.subject)
        .all()
    )

    sent_map = {subject: count for subject, count in sent_subjects}
    reply_map = {subject: count for subject, count in replies_subjects}

    top_subjects = []
    for subject, sent_count in sent_map.items():
        reply_count = reply_map.get(subject, 0)
        score = _safe_rate(reply_count, sent_count)
        top_subjects.append({
            "subject": subject,
            "sent": sent_count,
            "replied": reply_count,
            "score": score,
        })

    top_subjects.sort(key=lambda item: (item["replied"], item["score"]), reverse=True)
    top_subjects = top_subjects[:5]

    totals = {
        "total_companies": total_companies,
        "total_contacts": total_contacts,
        "total_sent": total_sent,
        "total_opened": total_opened,
        "total_clicked": total_clicked,
        "total_replied": total_replied,
        "total_converted": total_converted,
    }

    rates = {
        "open_rate": open_rate,
        "click_rate": click_rate,
        "reply_rate": reply_rate,
        "conversion_rate": conversion_rate,
    }

    funnel = {
        "sent": total_sent,
        "opened": total_opened,
        "clicked": total_clicked,
        "replied": total_replied,
        "converted": total_converted,
    }

    return {
        "totals": totals,
        "rates": rates,
        "funnel": funnel,
        "persona_performance": persona_performance,
        "top_subjects": top_subjects,
    }


def refresh_launched_campaign_metrics() -> Dict[str, object]:
    db = SessionLocal()
    try:
        launched_ids = [
            cid
            for (cid,) in db.query(Campaign.id_campaign)
            .filter(Campaign.status.in_(METRICS_CAMPAIGN_STATUSES))
            .all()
        ]
        for campaign_id in launched_ids:
            metrics = compute_campaign_metrics(db, campaign_id)
            upsert_campaign_metrics(db, campaign_id, metrics)

        return compute_global_metrics(db)
    finally:
        db.close()
