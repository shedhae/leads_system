"""
Agent 5 — Analyzer

Two responsibilities:

1. METRICS LAYER (delegates to services.metrics_service — no recomputation here):
     - compute_campaign_metrics
     - compute_global_metrics
     - upsert_campaign_metrics
     - refresh_launched_campaign_metrics

2. INSIGHTS LAYER (this file owns it):
     - extract_global_insights : runs an LLM over the metrics, validates strict
                                 JSON output, persists to campaign_insights.
     - get_latest_feedback     : Agent 4 calls this before generating sequences.
                                 Always returns a usable dict (empty defaults
                                 on first run — never raises, never None).
     - agent5_pre_launch_node  : LangGraph node fired at the START of every
                                 campaign launch. Refreshes metrics for prior
                                 launched campaigns and regenerates global
                                 insights so Agent 4 reads fresh feedback.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, Optional

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from sqlalchemy.orm import Session

from config.config import settings
from db.Crud.campaign_insights import (
    create_insight,
    get_latest_global_insight,
)
from db.database import SessionLocal
from db.models.campaign_metrics import CampaignMetrics
from db.schemas.campaign_insights import InsightsPayload
from services.metrics_service import (
    compute_campaign_metrics as _compute_campaign_metrics,
    compute_global_metrics as _compute_global_metrics,
    refresh_launched_campaign_metrics as _refresh_launched_campaign_metrics,
    upsert_campaign_metrics as _upsert_campaign_metrics,
)

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════════
# METRICS LAYER (passthrough)
# ═══════════════════════════════════════════════════════════════════════════════

def compute_campaign_metrics(db: Session, campaign_id: str) -> Dict[str, float]:
    return _compute_campaign_metrics(db, campaign_id)


def compute_global_metrics(db: Session) -> Dict[str, object]:
    return _compute_global_metrics(db)


def upsert_campaign_metrics(db: Session, campaign_id: str, metrics: Dict[str, float]) -> None:
    _upsert_campaign_metrics(db, campaign_id, metrics)


def refresh_launched_campaign_metrics() -> Dict[str, object]:
    return _refresh_launched_campaign_metrics()


# ═══════════════════════════════════════════════════════════════════════════════
# INSIGHTS LAYER — LLM
# ═══════════════════════════════════════════════════════════════════════════════

_LLM_TEMPERATURE = 0.2  # analytical task — keep deterministic

_VALID_PERSONAS = {"C-Suite", "VP/Director", "Manager", "Individual Contributor"}


def _build_llm() -> ChatOpenAI:
    """Reuse the same Qwen-via-OpenRouter setup as Agent 4."""
    return ChatOpenAI(
        model=os.getenv("QWEN_MODEL", "qwen-2.5-72b-instruct"),
        api_key=settings.Qwen_API_KEY,
        base_url=os.getenv("QWEN_BASE_URL", "https://openrouter.ai/api/v1"),
        temperature=_LLM_TEMPERATURE,
    )


_SYSTEM_PROMPT = """\
You are a cold-outreach campaign analyst.

You will be given:
  - Aggregated GLOBAL metrics across all launched campaigns
  - A list of per-campaign metric rows from the campaign_metrics table

Your job: extract a concise, evidence-based feedback packet that the email
generation agent (Agent 4) will use to write better future sequences.

You MUST return ONLY valid JSON in EXACTLY this shape — no prose, no markdown:

{
  "problems":        ["short_tag_1", "short_tag_2", ...],
  "insights":        ["full sentence observation 1", "full sentence observation 2", ...],
  "recommendations": ["imperative action 1", "imperative action 2", ...],
  "top_patterns": {
    "best_subject": "...",
    "best_persona": "..."
  }
}

STRICT RULES:
  1. `problems` are short snake_case tags. Examples: low_open_rate, low_reply_rate,
     low_click_rate, low_conversion_rate, persona_imbalance, weak_subjects.
     Only include a tag if the data supports it.
  2. `insights` are full sentences grounded in the numbers you were given.
     Do NOT invent metrics — refer only to what is in the input.
  3. `recommendations` are imperative ("Use shorter subject lines under 6 words.").
     Each must be directly actionable by Agent 4 when generating emails.
  4. `top_patterns.best_subject` MUST be copied VERBATIM from the `top_subjects`
     list in the input. If `top_subjects` is empty, return an empty string.
  5. `top_patterns.best_persona` MUST be one of:
     "C-Suite", "VP/Director", "Manager", "Individual Contributor".
     Pick the persona with the highest reply_rate that has at least 1 sent email.
     If no persona has any sent emails, return an empty string.
  6. If the data is too sparse to support a field, return an empty list/string —
     do NOT fabricate.
  7. Keep each list under 8 entries. Be concise. Output JSON only.
"""


def _build_user_prompt(
    global_metrics: Dict[str, Any],
    per_campaign_rows: list[Dict[str, Any]],
) -> str:
    return (
        "GLOBAL METRICS (across all launched campaigns):\n"
        f"{json.dumps(global_metrics, indent=2, default=str)}\n\n"
        "PER-CAMPAIGN METRICS (from campaign_metrics table — already computed, do NOT recompute):\n"
        f"{json.dumps(per_campaign_rows, indent=2, default=str)}\n\n"
        "Return the JSON feedback packet now."
    )


def _parse_llm_json(raw: str) -> Optional[Dict[str, Any]]:
    """Robust JSON extraction (handles ```json fences and surrounding text)."""
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", text)
        if match:
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                return None
        return None


def _validate_payload(parsed: Dict[str, Any]) -> InsightsPayload:
    """
    Build a validated InsightsPayload. Falls back to an empty payload if the LLM
    returned garbage — Agent 4 must always get something usable.
    """
    try:
        payload = InsightsPayload(**parsed)
    except Exception as exc:
        logger.warning("Insight LLM output failed validation: %s", exc)
        return InsightsPayload()

    # Persona whitelist enforcement
    if payload.top_patterns.best_persona and payload.top_patterns.best_persona not in _VALID_PERSONAS:
        logger.warning(
            "LLM returned invalid persona %r — clearing.",
            payload.top_patterns.best_persona,
        )
        payload.top_patterns.best_persona = ""

    return payload


def _load_campaign_metrics_rows(db: Session) -> list[Dict[str, Any]]:
    """Read the campaign_metrics table directly — no recomputation."""
    rows = db.query(CampaignMetrics).all()
    return [
        {
            "id_campaign": r.id_campaign,
            "total_companies": r.total_companies,
            "total_contacts": r.total_contacts,
            "total_sent": r.total_sent,
            "total_opened": r.total_opened,
            "total_clicked": r.total_clicked,
            "total_replied": r.total_replied,
            "total_converted": r.total_converted,
            "open_rate": r.open_rate,
            "click_rate": r.click_rate,
            "reply_rate": r.reply_rate,
            "conversion_rate": r.conversion_rate,
        }
        for r in rows
    ]


# ═══════════════════════════════════════════════════════════════════════════════
# PUBLIC: extract + persist global insights
# ═══════════════════════════════════════════════════════════════════════════════

def extract_global_insights(db: Optional[Session] = None) -> Optional[InsightsPayload]:
    """
    Run the insight LLM over global metrics + per-campaign metric rows and
    persist the result as a GLOBAL insight (id_campaign = NULL).

    Returns the validated InsightsPayload, or None if there is no data to
    analyse yet (first-ever campaign).
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True

    try:
        global_metrics = compute_global_metrics(db)
        if global_metrics["totals"]["total_sent"] == 0:
            logger.info("No prior campaign data — skipping insight generation.")
            return None

        per_campaign_rows = _load_campaign_metrics_rows(db)

        llm = _build_llm()
        try:
            response = llm.invoke([
                SystemMessage(content=_SYSTEM_PROMPT),
                HumanMessage(content=_build_user_prompt(global_metrics, per_campaign_rows)),
            ])
        except Exception as exc:
            logger.error("Insight LLM call failed: %s", exc)
            return None

        parsed = _parse_llm_json(response.content)
        if parsed is None:
            logger.warning("Insight LLM returned non-JSON output; raw[:200]=%r", (response.content or "")[:200])
            payload = InsightsPayload()
        else:
            payload = _validate_payload(parsed)

        saved = create_insight(payload=payload, id_campaign=None, db=db)
        logger.info("Saved global insight id=%s", saved.id)
        return payload
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# PUBLIC: feedback consumed by Agent 4
# ═══════════════════════════════════════════════════════════════════════════════

def get_latest_feedback(db: Optional[Session] = None) -> Dict[str, Any]:
    """
    Return the latest GLOBAL insight as a plain dict. ALWAYS returns a usable
    shape — empty defaults if no insight exists yet — so Agent 4 never has to
    null-check. Agent 4 should treat empty fields as "no guidance, skip the
    strategies block in the prompt".
    """
    should_close = False
    if db is None:
        db = SessionLocal()
        should_close = True

    try:
        latest = get_latest_global_insight(db)
        if latest is None:
            return InsightsPayload().model_dump()
        return {
            "problems": latest.problems,
            "insights": latest.insights,
            "recommendations": latest.recommendations,
            "top_patterns": (
                latest.top_patterns.model_dump()
                if hasattr(latest.top_patterns, "model_dump")
                else dict(latest.top_patterns or {})
            ),
        }
    finally:
        if should_close:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# LANGGRAPH NODE — runs at the START of every campaign launch
# ═══════════════════════════════════════════════════════════════════════════════

def agent5_pre_launch_node(state: dict) -> dict:
    """
    Entry node of the workflow. Fires once per campaign launch BEFORE Agent 1.

    Steps:
      1. Refresh campaign_metrics for all already-launched campaigns
         (this excludes the new campaign — it has no sequences yet).
      2. Generate fresh GLOBAL insights from those metrics so that Agent 4
         (later in the pipeline) reads up-to-date feedback.

    No-op for the very first campaign (nothing to learn from yet).
    Never raises — failure to refresh insights must not block sequence
    generation for the new campaign.
    """
    try:
        refresh_launched_campaign_metrics()
    except Exception as exc:
        logger.error("agent5_pre_launch: metrics refresh failed: %s", exc)

    try:
        extract_global_insights()
    except Exception as exc:
        logger.error("agent5_pre_launch: insight extraction failed: %s", exc)

    return state
