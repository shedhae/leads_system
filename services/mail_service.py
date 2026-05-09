"""
mail_service.py — Email Service Tool Layer (v3 — Corrected Architecture)

Pure service layer exposing LangChain @tool functions that Agent 4 calls.
This module does NOT orchestrate anything — it provides tools:

  TOOL 1: validate_email_content    — quality gate for a single email
  TOOL 2: create_sequence_object    — build a CRM-ready sequence record
  TOOL 3: create_email_objects      — build CRM-ready email records
  TOOL 4: assess_email_quality      — score a full 3-email sequence
  TOOL 5: check_contact_eligible    — verify a contact has a usable email

Agent 4 is the orchestrator. This module is its toolbox.
"""

from __future__ import annotations

import logging
import uuid

from langchain_core.tools import tool

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════════
# CONSTANTS
# ═══════════════════════════════════════════════════════════════════════════════

_SPAM_WORDS: set[str] = {
    "guarantee", "guaranteed", "best solution", "act now", "exclusive offer",
    "limited time", "100%", "free trial", "click here", "buy now",
    "no obligation", "risk-free", "once in a lifetime", "congratulations",
    "winner", "urgent", "apply now", "order now",
}

_GENERIC_OPENERS: set[str] = {
    "hope you're doing well",
    "hope this finds you",
    "hope this email finds you",
    "i came across your company",
    "i came across your profile",
    "i wanted to reach out",
}

_WEAK_CTAS: set[str] = {
    "would you be open to a call",
    "are you open to a call",
    "can we schedule a call",
    "let me know if you're interested",
    "would love to chat",
    "open to a quick chat",
}

_MAX_BODY_WORDS = 180  # hard ceiling (150 target + 30 tolerance)


# ═══════════════════════════════════════════════════════════════════════════════
# TOOL 1: validate_email_content
# ═══════════════════════════════════════════════════════════════════════════════

@tool
def validate_email_content(email: dict) -> dict:
    """
    Validate a single email dict against quality rules.

    Checks:
      - subject is non-empty
      - body is non-empty
      - body word count <= 180 (hard ceiling)
      - no spam words
      - no generic openers
      - no weak CTAs

    Args:
        email: {"step": int, "subject": str, "body": str, "delay_days": int}

    Returns:
        {
            "valid": bool,
            "issues": ["list of issues found"],
            "word_count": int
        }
    """
    issues: list[str] = []

    subject = (email.get("subject") or "").strip()
    body = (email.get("body") or "").strip()

    if not subject:
        issues.append("empty_subject")
    if not body:
        issues.append("empty_body")
        return {"valid": False, "issues": issues, "word_count": 0}

    word_count = len(body.split())
    if word_count > _MAX_BODY_WORDS:
        issues.append(f"body_too_long ({word_count} words, max {_MAX_BODY_WORDS})")

    body_lower = body.lower()

    for spam in _SPAM_WORDS:
        if spam in body_lower:
            issues.append(f"spam_word: {spam}")
            break  # one is enough to flag

    for opener in _GENERIC_OPENERS:
        if opener in body_lower:
            issues.append(f"generic_opener: {opener}")
            break

    for cta in _WEAK_CTAS:
        if cta in body_lower:
            issues.append(f"weak_cta: {cta}")
            break

    return {
        "valid": len(issues) == 0,
        "issues": issues,
        "word_count": word_count,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# TOOL 2: create_sequence_object
# ═══════════════════════════════════════════════════════════════════════════════

@tool
def create_sequence_object(contact_email: str, contact_name: str,
                           campaign_id: str) -> dict:
    """
    Create a CRM-ready sequence tracking record for a contact.

    Args:
        contact_email: the contact's email address
        contact_name: the contact's full name
        campaign_id: the campaign this sequence belongs to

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
        "contact_email": contact_email,
        "contact_name": contact_name,
        "status": "pending_review",
        "campaign_id": campaign_id,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# TOOL 3: create_email_objects
# ═══════════════════════════════════════════════════════════════════════════════

@tool
def create_email_objects(sequence_id: str, emails: list[dict]) -> list[dict]:
    """
    Convert raw LLM-generated email dicts into structured CRM-ready records.

    Each email is validated inline; the 'valid' field reflects the result.

    Args:
        sequence_id: the parent sequence ID
        emails: list of {"step": int, "subject": str, "body": str, "delay_days": int}

    Returns:
        list of {
            "email_id": str,
            "sequence_id": str,
            "step": int,
            "subject": str,
            "body": str,
            "delay_days": int,
            "valid": bool,
            "issues": [str]
        }
    """
    result = []
    for email in emails:
        validation = validate_email_content.invoke({"email": email})
        result.append({
            "email_id": f"eml_{uuid.uuid4().hex[:10]}",
            "sequence_id": sequence_id,
            "step": email.get("step", 0),
            "subject": email.get("subject", ""),
            "body": email.get("body", ""),
            "delay_days": email.get("delay_days", 0),
            "valid": validation["valid"],
            "issues": validation.get("issues", []),
        })
    return result


# ═══════════════════════════════════════════════════════════════════════════════
# TOOL 4: assess_email_quality
# ═══════════════════════════════════════════════════════════════════════════════

@tool
def assess_email_quality(sequence: list[dict],
                         personalization_score: float) -> dict:
    """
    Score a full 3-email sequence as 'good' or 'weak'.

    Checks per-email issues (spam, length, openers, CTAs) plus
    cross-email signal diversity (body word overlap).

    Args:
        sequence: list of 3 email dicts from the LLM
        personalization_score: 0.0-1.0 score from signal availability

    Returns:
        {
            "quality": "good" | "weak",
            "total_issues": int,
            "per_email": [{"step": int, "valid": bool, "issues": [...]}]
        }
    """
    total_issues = 0
    per_email = []

    for email in sequence:
        validation = validate_email_content.invoke({"email": email})
        step_issues = len(validation.get("issues", []))
        total_issues += step_issues
        per_email.append({
            "step": email.get("step", 0),
            "valid": validation["valid"],
            "issues": validation.get("issues", []),
        })

    # Low personalization penalty
    if personalization_score < 0.2:
        total_issues += 1

    # Cross-email similarity check
    if len(sequence) == 3:
        bodies = [set(e.get("body", "").lower().split()) for e in sequence]
        if all(bodies):
            overlap_12 = len(bodies[0] & bodies[1]) / max(len(bodies[0] | bodies[1]), 1)
            overlap_23 = len(bodies[1] & bodies[2]) / max(len(bodies[1] | bodies[2]), 1)
            if overlap_12 > 0.6 and overlap_23 > 0.6:
                total_issues += 2  # emails too similar

    return {
        "quality": "good" if total_issues <= 1 else "weak",
        "total_issues": total_issues,
        "per_email": per_email,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# TOOL 5: check_contact_eligible
# ═══════════════════════════════════════════════════════════════════════════════

@tool
def check_contact_eligible(contact: dict) -> dict:
    """
    Check whether a contact has a usable email for outreach.

    Args:
        contact: contact dict with at least an 'email' field

    Returns:
        {
            "eligible": bool,
            "reason": str,
            "email": str
        }
    """
    email = (contact.get("email") or "").strip()

    if not email:
        return {"eligible": False, "reason": "no_email", "email": ""}
    if "@" not in email:
        return {"eligible": False, "reason": "invalid_email_format", "email": email}
    if email.endswith(("@example.com", "@test.com", "@placeholder.com")):
        return {"eligible": False, "reason": "placeholder_email", "email": email}

    return {"eligible": True, "reason": "ok", "email": email}


# ═══════════════════════════════════════════════════════════════════════════════
# SERVICE CLASS (tool provider for agent4)
# ═══════════════════════════════════════════════════════════════════════════════

class MailService:
    """Exposes email-related tools for Agent 4 to bind into its tool belt."""

    def __init__(self):
        print("✅ MailService v3 — Tool layer for Agent 4")
        print("   Tools: validate_email_content, create_sequence_object, "
              "create_email_objects, assess_email_quality, check_contact_eligible")

    def get_tools(self) -> list:
        """Return all mail-service tools for agent binding."""
        return [
            validate_email_content,
            create_sequence_object,
            create_email_objects,
            assess_email_quality,
            check_contact_eligible,
        ]


mail_service = MailService()