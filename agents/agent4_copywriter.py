"""
agent4.py — Agent 4: Personalized Cold Email Sequence Generator

Generates a 3-email sequence per contact using LLM, tailored to:
  - Contact role (CEO, CTO, Head of Product, etc.)
  - Company context (signals, strategy, pain points)
  - Product description

All LLM calls include retry logic and strict JSON enforcement.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from config.config import settings

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")

_MAX_RETRIES = 2
_LLM_TEMPERATURE = 0.3


# ═══════════════════════════════════════════════════════════════════════════════
# LLM
# ═══════════════════════════════════════════════════════════════════════════════

def _build_llm() -> ChatOpenAI:
    """Build LLM instance using Qwen via OpenRouter."""
    return ChatOpenAI(
        model=os.getenv("QWEN_MODEL", "qwen-2.5-72b-instruct"),
        api_key=settings.Qwen_API_KEY,
        base_url=os.getenv("QWEN_BASE_URL", "https://openrouter.ai/api/v1"),
        temperature=_LLM_TEMPERATURE,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# TONE MAPPING
# ═══════════════════════════════════════════════════════════════════════════════

_ROLE_TONE: dict[str, str] = {
    "ceo": "Focus on business outcomes, growth, ROI, and strategic impact.",
    "chief executive": "Focus on business outcomes, growth, ROI, and strategic impact.",
    "founder": "Focus on vision alignment, growth trajectory, and founder-to-founder honesty.",
    "cto": "Focus on architecture, scalability, integration, and technical debt reduction.",
    "chief technology": "Focus on architecture, scalability, integration, and technical debt reduction.",
    "vp engineering": "Focus on engineering velocity, team productivity, and infrastructure reliability.",
    "head of engineering": "Focus on engineering velocity, team productivity, and infrastructure reliability.",
    "director of engineering": "Focus on delivery speed, developer experience, and process efficiency.",
    "engineering manager": "Focus on team output, tooling, and reducing friction in the dev workflow.",
    "head of product": "Focus on delivery speed, roadmap execution, UX quality, and time-to-market.",
    "product director": "Focus on delivery speed, roadmap execution, UX quality, and time-to-market.",
    "cpo": "Focus on product strategy, user experience, and competitive differentiation.",
}


def _get_role_tone(title: str) -> str:
    """Return tone guidance for a given job title."""
    if not title:
        return "Focus on concrete business value and measurable impact."
    t = title.lower()
    for pattern, tone in _ROLE_TONE.items():
        if pattern in t:
            return tone
    if any(kw in t for kw in ["chief", "vp", "vice president", "head of"]):
        return "Focus on strategic value, leadership priorities, and measurable outcomes."
    if any(kw in t for kw in ["director", "manager", "lead"]):
        return "Focus on operational efficiency, team impact, and practical benefits."
    return "Focus on concrete business value and measurable impact."


# ═══════════════════════════════════════════════════════════════════════════════
# PERSONALIZATION SCORE
# ═══════════════════════════════════════════════════════════════════════════════

def compute_personalization_score(personalization: dict) -> float:
    """
    Score 0.0–1.0 based on signal availability.
    Priority: best_hook > recent_signals > pain_points > strategic_focus > use_cases
    """
    score = 0.0
    weights = {
        "best_hook": 0.25,
        "recent_signals": 0.20,
        "pain_points": 0.20,
        "strategic_focus": 0.15,
        "use_cases": 0.10,
        "email_angles": 0.05,
        "hiring_signals": 0.05,
    }
    for key, weight in weights.items():
        val = personalization.get(key, None)
        if isinstance(val, str) and val.strip():
            score += weight
        elif isinstance(val, list) and len(val) > 0:
            score += weight
    return round(min(score, 1.0), 2)


# ═══════════════════════════════════════════════════════════════════════════════
# PROMPT BUILDER
# ═══════════════════════════════════════════════════════════════════════════════

_SYSTEM_PROMPT = """\
You are an elite B2B cold email copywriter. You write short, personalized, \
high-converting cold email sequences. You NEVER invent facts, hallucinate \
metrics, or fabricate client names. You ONLY use the signals provided.

Rules:
- Max 120-150 words per email.
- Short paragraphs (2-3 lines max).
- No generic openings like "I hope you're doing well".
- No spam words: "guarantee", "best solution", "act now", "exclusive offer".
- No emojis.
- Natural, human, concise tone.
- Return ONLY valid JSON — no markdown, no backticks, no preamble, no explanation.
"""


def _build_user_prompt(
    company: dict,
    contact: dict,
    personalization: dict,
    product_description: str,
) -> str:
    """Build the user prompt for email generation."""

    # Gather available signals
    best_hook = personalization.get("best_hook", "") or ""
    recent_signals = personalization.get("recent_signals", []) or []
    pain_points = personalization.get("pain_points", []) or []
    strategic_focus = personalization.get("strategic_focus", []) or []
    use_cases = personalization.get("use_cases", []) or []
    email_angles = personalization.get("email_angles", []) or []

    signals_block = ""
    if best_hook:
        signals_block += f"Best hook: {best_hook}\n"
    if recent_signals:
        signals_block += f"Recent signals: {', '.join(recent_signals[:5])}\n"
    if pain_points:
        signals_block += f"Pain points: {', '.join(pain_points[:5])}\n"
    if strategic_focus:
        signals_block += f"Strategic focus: {', '.join(strategic_focus[:5])}\n"
    if use_cases:
        signals_block += f"Use cases: {', '.join(use_cases[:3])}\n"
    if email_angles:
        signals_block += f"Email angles: {', '.join(email_angles[:3])}\n"

    if not signals_block.strip():
        signals_block = (
            "No specific signals available. Use industry-level messaging based on "
            f"the company's domain ({company.get('domain', '')}) and classification "
            f"({company.get('classification', 'lead')})."
        )

    role_tone = _get_role_tone(contact.get("title", ""))

    return f"""\
Generate a 3-email cold outreach sequence.

--- COMPANY ---
Name: {company.get("name", "")}
Domain: {company.get("domain", "")}
Country: {company.get("country", "")}
Classification: {company.get("classification", "lead")}

--- CONTACT ---
Name: {contact.get("name", "")}
Title: {contact.get("title", "")}
Email: {contact.get("email", "")}

--- TONE GUIDANCE ---
{role_tone}

--- PERSONALIZATION SIGNALS ---
{signals_block}

--- OUR PRODUCT / SERVICE ---
{product_description}

--- SEQUENCE STRUCTURE ---
Email 1 (Initial):
  - Strong personalized hook using best_hook or recent_signals
  - Clear value proposition
  - Short intro of who we are
  - Soft CTA (non-pushy)
  - delay_days: 0

Email 2 (Follow-up):
  - Reference the previous email
  - Add insight, use case, or proof
  - Reinforce value
  - Clear CTA
  - delay_days: 3

Email 3 (Breakup):
  - Friendly, human tone
  
  - "Should I stop reaching out?" style CTA
  - delay_days: 7

--- OUTPUT FORMAT ---
Return ONLY this JSON array (no markdown, no backticks, no extra text):
[
  {{"step": 1, "subject": "...", "body": "...", "delay_days": 0}},
  {{"step": 2, "subject": "...", "body": "...", "delay_days": 3}},
  {{"step": 3, "subject": "...", "body": "...", "delay_days": 7}}
]
"""


# ═══════════════════════════════════════════════════════════════════════════════
# JSON PARSING
# ═══════════════════════════════════════════════════════════════════════════════

def _parse_llm_json(raw: str) -> list[dict] | None:
    """Attempt to parse LLM output as JSON array of emails."""
    text = raw.strip()

    # Strip markdown fences
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
        text = text.strip()

    # Try direct parse
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list) and len(parsed) >= 1:
            return parsed
    except json.JSONDecodeError:
        pass

    # Try extracting JSON array from surrounding text
    match = re.search(r"\[.*\]", text, re.DOTALL)
    if match:
        try:
            parsed = json.loads(match.group())
            if isinstance(parsed, list):
                return parsed
        except json.JSONDecodeError:
            pass

    return None


# ═══════════════════════════════════════════════════════════════════════════════
# MAIN GENERATION FUNCTION
# ═══════════════════════════════════════════════════════════════════════════════

def generate_email_sequence(
    company: dict,
    contact: dict,
    personalization: dict,
    product_description: str,
) -> dict:
    """
    Generate a 3-email personalized cold outreach sequence for one contact.

    Returns:
        {
            "company_name": str,
            "contact_name": str,
            "contact_email": str,
            "personalization_score": float,
            "email_quality": "good" | "weak",
            "sequence": [{"step": int, "subject": str, "body": str, "delay_days": int}]
        }
    """
    company_name = company.get("name", "Unknown")
    contact_name = contact.get("name", "Unknown")
    contact_email = contact.get("email", "")

    p_score = compute_personalization_score(personalization)
    user_prompt = _build_user_prompt(company, contact, personalization, product_description)
    llm = _build_llm()

    sequence: list[dict] = []
    last_error = ""

    for attempt in range(1, _MAX_RETRIES + 1):
        try:
            logger.info(
                "Generating sequence for %s @ %s (attempt %d)",
                contact_name, company_name, attempt,
            )
            response = llm.invoke([
                SystemMessage(content=_SYSTEM_PROMPT),
                HumanMessage(content=user_prompt),
            ])

            parsed = _parse_llm_json(response.content)
            if parsed and len(parsed) >= 3:
                sequence = parsed[:3]
                break
            elif parsed:
                # Partial result — use what we have
                sequence = parsed
                logger.warning(
                    "LLM returned %d emails instead of 3 for %s",
                    len(parsed), contact_name,
                )
                break
            else:
                last_error = f"JSON parse failed (attempt {attempt})"
                logger.warning("%s — raw[:200]: %s", last_error, response.content[:200])

        except Exception as e:
            last_error = str(e)[:150]
            logger.error("LLM call failed (attempt %d): %s", attempt, last_error)
            time.sleep(1)

    # Fallback: empty sequence if all retries fail
    if not sequence:
        logger.error(
            "All retries exhausted for %s @ %s: %s",
            contact_name, company_name, last_error,
        )
        sequence = [
            {"step": 1, "subject": "", "body": "", "delay_days": 0},
            {"step": 2, "subject": "", "body": "", "delay_days": 3},
            {"step": 3, "subject": "", "body": "", "delay_days": 7},
        ]

    # Normalize each email
    for i, email in enumerate(sequence):
        email.setdefault("step", i + 1)
        email.setdefault("subject", "")
        email.setdefault("body", "")
        email.setdefault("delay_days", [0, 3, 7][i] if i < 3 else 7)

    # Quality heuristic
    email_quality = _assess_quality(sequence, p_score)

    return {
        "company_name": company_name,
        "contact_name": contact_name,
        "contact_email": contact_email,
        "personalization_score": p_score,
        "email_quality": email_quality,
        "sequence": sequence,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# QUALITY ASSESSMENT
# ═══════════════════════════════════════════════════════════════════════════════

_SPAM_WORDS = {
    "guarantee", "guaranteed", "best solution", "act now", "exclusive offer",
    "limited time", "100%", "free trial", "click here", "buy now",
    "no obligation", "risk-free", "once in a lifetime", "congratulations",
}


def _assess_quality(sequence: list[dict], p_score: float) -> str:
    """Heuristic quality check: 'good' or 'weak'."""
    issues = 0

    for email in sequence:
        body = email.get("body", "")
        subject = email.get("subject", "")

        # Empty
        if not body.strip() or not subject.strip():
            issues += 2

        # Too long
        word_count = len(body.split())
        if word_count > 180:
            issues += 1

        # Spam words
        body_lower = body.lower()
        if any(sw in body_lower for sw in _SPAM_WORDS):
            issues += 1

        # Generic opener
        if "hope you're doing well" in body_lower or "hope this finds you" in body_lower:
            issues += 1

    # Low personalization
    if p_score < 0.2:
        issues += 1

    return "good" if issues <= 1 else "weak"