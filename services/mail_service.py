"""
mail_service.py — Email Sequence Service Layer

Handles:
  1. build_sequences()       — orchestrate generation across all companies/contacts
  2. create_sequence_object() — build a sequence tracking record
  3. create_email_objects()   — build individual email records
  4. validate_email_content() — content quality gate
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from agent4 import generate_email_sequence

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")


# ═══════════════════════════════════════════════════════════════════════════════
# SPAM / VALIDATION CONSTANTS
# ═══════════════════════════════════════════════════════════════════════════════

_SPAM_WORDS: set[str] = {
    "guarantee", "guaranteed", "best solution", "act now", "exclusive offer",
    "limited time", "100%", "free trial", "click here", "buy now",
    "no obligation", "risk-free", "once in a lifetime", "congratulations",
    "winner", "urgent", "apply now", "order now",
}

_MAX_BODY_WORDS = 150


# ═══════════════════════════════════════════════════════════════════════════════
# 1. BUILD SEQUENCES
# ═══════════════════════════════════════════════════════════════════════════════

def build_sequences(
    companies: list[dict],
    product_description: str,
    campaign_id: str | None = None,
) -> dict:
    """
    Loop through all companies and contacts, generate email sequences,
    and return aggregated results.

    Args:
        companies: enriched company list from Agent 3
        product_description: description of our product/service
        campaign_id: optional campaign ID (auto-generated if missing)

    Returns:
        {
            "campaign_id": str,
            "sequences": [...],     # full sequence results from agent4
            "tracking": [...],      # sequence + email objects for CRM
            "stats": {
                "total_companies": int,
                "total_contacts": int,
                "contacts_skipped": int,
                "sequences_generated": int,
                "quality_good": int,
                "quality_weak": int,
            }
        }
    """
    if not campaign_id:
        campaign_id = f"camp_{uuid.uuid4().hex[:12]}"

    sequences: list[dict] = []
    tracking: list[dict] = []
    stats = {
        "total_companies": len(companies),
        "total_contacts": 0,
        "contacts_skipped": 0,
        "sequences_generated": 0,
        "quality_good": 0,
        "quality_weak": 0,
    }

    for entry in companies:
        company = entry.get("company", {})
        personalization = entry.get("personalization", {})
        contacts = entry.get("contacts", [])
        company_name = company.get("name", "Unknown")

        if not contacts:
            logger.info("No contacts for %s — skipping", company_name)
            continue

        for contact in contacts:
            stats["total_contacts"] += 1
            email = (contact.get("email") or "").strip()

            # Skip contacts without usable emails
            if not email or "@" not in email:
                stats["contacts_skipped"] += 1
                logger.info(
                    "Skipped %s @ %s — no valid email",
                    contact.get("name", "?"), company_name,
                )
                continue

            # Generate sequence via Agent 4
            try:
                result = generate_email_sequence(
                    company=company,
                    contact=contact,
                    personalization=personalization,
                    product_description=product_description,
                )
            except Exception as e:
                logger.error(
                    "Sequence generation failed for %s @ %s: %s",
                    contact.get("name", "?"), company_name, str(e)[:120],
                )
                stats["contacts_skipped"] += 1
                continue

            # Validate each email in the sequence
            validated_sequence = []
            for email_obj in result.get("sequence", []):
                if validate_email_content(email_obj):
                    validated_sequence.append(email_obj)
                else:
                    logger.warning(
                        "Email step %d failed validation for %s @ %s",
                        email_obj.get("step", "?"),
                        contact.get("name", "?"),
                        company_name,
                    )
                    validated_sequence.append(email_obj)  # keep but flag

            result["sequence"] = validated_sequence
            sequences.append(result)

            # Build tracking objects
            seq_obj = create_sequence_object(contact, campaign_id)
            email_objs = create_email_objects(seq_obj["sequence_id"], validated_sequence)
            tracking.append({
                "sequence": seq_obj,
                "emails": email_objs,
            })

            # Stats
            stats["sequences_generated"] += 1
            if result.get("email_quality") == "good":
                stats["quality_good"] += 1
            else:
                stats["quality_weak"] += 1

    logger.info(
        "Campaign %s: %d sequences generated, %d skipped, %d good / %d weak",
        campaign_id,
        stats["sequences_generated"],
        stats["contacts_skipped"],
        stats["quality_good"],
        stats["quality_weak"],
    )

    return {
        "campaign_id": campaign_id,
        "sequences": sequences,
        "tracking": tracking,
        "stats": stats,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# 2. CREATE SEQUENCE OBJECT
# ═══════════════════════════════════════════════════════════════════════════════

def create_sequence_object(contact: dict, campaign_id: str) -> dict:
    """
    Create a sequence tracking record for a contact.

    Returns:
        {
            "sequence_id": str,
            "contact_email": str,
            "contact_name": str,
            "status": "pending_review",
            "campaign_id": str
        }
    """
    return {
        "sequence_id": f"seq_{uuid.uuid4().hex[:12]}",
        "contact_email": contact.get("email", ""),
        "contact_name": contact.get("name", ""),
        "status": "pending_review",
        "campaign_id": campaign_id,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# 3. CREATE EMAIL OBJECTS
# ═══════════════════════════════════════════════════════════════════════════════

def create_email_objects(sequence_id: str, emails: list[dict]) -> list[dict]:
    """
    Convert raw email dicts into structured email records tied to a sequence.

    Returns list of:
        {
            "email_id": str,
            "sequence_id": str,
            "step": int,
            "subject": str,
            "body": str,
            "delay_days": int,
            "valid": bool
        }
    """
    result = []
    for email in emails:
        is_valid = validate_email_content(email)
        result.append({
            "email_id": f"eml_{uuid.uuid4().hex[:10]}",
            "sequence_id": sequence_id,
            "step": email.get("step", 0),
            "subject": email.get("subject", ""),
            "body": email.get("body", ""),
            "delay_days": email.get("delay_days", 0),
            "valid": is_valid,
        })
    return result


# ═══════════════════════════════════════════════════════════════════════════════
# 4. VALIDATE EMAIL CONTENT
# ═══════════════════════════════════════════════════════════════════════════════

def validate_email_content(email: dict) -> bool:
    """
    Validate a single email dict.

    Checks:
      - subject is non-empty
      - body is non-empty
      - body word count <= 150 (with tolerance to 180)
      - no spam words in body

    Returns True if all checks pass, False otherwise.
    """
    subject = (email.get("subject") or "").strip()
    body = (email.get("body") or "").strip()

    if not subject:
        logger.debug("Validation fail: empty subject")
        return False

    if not body:
        logger.debug("Validation fail: empty body")
        return False

    word_count = len(body.split())
    if word_count > 180:  # hard ceiling (150 target + 30 tolerance)
        logger.debug("Validation fail: body too long (%d words)", word_count)
        return False

    body_lower = body.lower()
    for spam in _SPAM_WORDS:
        if spam in body_lower:
            logger.debug("Validation fail: spam word '%s'", spam)
            return False

    return True


# ═══════════════════════════════════════════════════════════════════════════════
# LANGGRAPH-COMPATIBLE NODE (optional integration)
# ═══════════════════════════════════════════════════════════════════════════════

def agent4_node(state: dict) -> dict:
    """
    LangGraph node entry point.

    Expects:
        state["enriched_companies"] — list from Agent 3
        state["product_description"] — string describing our product/service

    Writes:
        state["email_sequences"] — output from build_sequences()
    """
    companies = state.get("enriched_companies", [])
    product = state.get("product_description", "")
    campaign_id = state.get("campaign_id")

    if not product:
        logger.warning("No product_description in state — emails will be generic")

    result = build_sequences(companies, product, campaign_id)
    return {**state, "email_sequences": result}


# ═══════════════════════════════════════════════════════════════════════════════
# CLI / STANDALONE TEST
# ═══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import json

    test_companies = [
        {
            "company": {
                "name": "Datadog",
                "domain": "datadoghq.com",
                "country": "United States",
                "linkedin_url": "https://www.linkedin.com/company/datadog",
                "classification": "lead",
            },
            "personalization": {
                "recent_signals": ["Launched new AI observability product line"],
                "strategic_focus": ["Cloud monitoring", "AI/ML infrastructure"],
                "use_cases": ["Real-time alerting", "Log management"],
                "partners_mentioned": ["AWS", "Azure"],
                "hiring_signals": ["Hiring senior ML engineers"],
                "pain_points": ["Complex multi-cloud monitoring"],
                "email_angles": ["AI observability synergy"],
                "best_hook": "Saw your new AI observability launch — we help teams like yours ship faster.",
            },
            "contacts": [
                {
                    "name": "John Doe",
                    "title": "CTO",
                    "email": "john.doe@datadoghq.com",
                    "email_status": "generated",
                    "linkedin_url": "https://www.linkedin.com/in/johndoe",
                    "source": "tavily_search",
                },
                {
                    "name": "Jane Smith",
                    "title": "Head of Product",
                    "email": "",  # will be skipped
                    "email_status": "none",
                    "linkedin_url": "",
                    "source": "tavily_search",
                },
            ],
        }
    ]

    product = (
        "We are an AI-powered DevOps platform that automates incident response, "
        "reduces MTTR by 60%, and integrates natively with existing monitoring stacks."
    )

    result = build_sequences(test_companies, product)
    print(json.dumps(result, indent=2, ensure_ascii=False))