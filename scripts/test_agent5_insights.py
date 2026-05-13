"""
Test script — Agent 5 Insight Extraction
=========================================

Diagnoses why campaign_insights stays empty after a campaign launch and
lets you validate each layer independently.

USAGE
-----
    # Full diagnostic (read-only, no DB writes)
    python scripts/test_agent5_insights.py

    # Also fire the real LLM + persist an insight row (requires actual campaign data)
    python scripts/test_agent5_insights.py --force-extract

    # Inject synthetic metric data then call the LLM (no real campaign needed)
    python scripts/test_agent5_insights.py --inject-fake-metrics

    # Run the full pre-launch node exactly as the workflow does
    python scripts/test_agent5_insights.py --run-node

Run from the project root:
    cd c:\\Users\\chahi\\Desktop\\lead_engagement_system
    python scripts/test_agent5_insights.py [flags]
"""

import argparse
import json
import sys
import os

# ── Make sure the project root is on sys.path ─────────────────────────────────
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from db.database import SessionLocal
from db.models.campaign import Campaign
from db.models.campaign_metrics import CampaignMetrics
from db.models.campaign_insights import CampaignInsights as CampaignInsightsModel
from db.Crud.campaign_insights import create_insight, get_latest_global_insight
from db.schemas.campaign_insights import InsightsPayload, TopPatterns
from services.metrics_service import (
    METRICS_CAMPAIGN_STATUSES,
    compute_global_metrics,
    compute_campaign_metrics,
    upsert_campaign_metrics,
    refresh_launched_campaign_metrics,
)
from agents.agent5_analyzer import (
    extract_global_insights,
    get_latest_feedback,
    agent5_pre_launch_node,
)


# ═════════════════════════════════════════════════════════════════════════════
# Helpers
# ═════════════════════════════════════════════════════════════════════════════

SEPARATOR = "─" * 70

def section(title: str) -> None:
    print(f"\n{SEPARATOR}")
    print(f"  {title}")
    print(SEPARATOR)

def ok(msg: str) -> None:
    print(f"  [OK]   {msg}")

def warn(msg: str) -> None:
    print(f"  [WARN] {msg}")

def fail(msg: str) -> None:
    print(f"  [FAIL] {msg}")

def info(msg: str) -> None:
    print(f"         {msg}")


# ═════════════════════════════════════════════════════════════════════════════
# Step 1 — Campaign status audit
# ═════════════════════════════════════════════════════════════════════════════

def check_campaigns(db) -> dict:
    """
    Show every campaign's status and explain whether it will be included
    in the metrics scope (METRICS_CAMPAIGN_STATUSES).
    """
    section("STEP 1 — Campaign status audit")
    print(f"  Metrics service only reads campaigns with status IN: {METRICS_CAMPAIGN_STATUSES}")
    print()

    campaigns = db.query(Campaign).all()
    if not campaigns:
        fail("No campaigns found in the database.")
        return {"eligible": [], "all": []}

    eligible = []
    for c in campaigns:
        in_scope = c.status in METRICS_CAMPAIGN_STATUSES
        marker = "[in metrics scope]" if in_scope else "[EXCLUDED from metrics scope]"
        line = f"  Campaign {c.id_campaign[:8]}...  status={c.status!r}  {marker}"
        if in_scope:
            ok(line.strip())
            eligible.append(c.id_campaign)
        else:
            warn(line.strip())

    if not eligible:
        fail(
            f"DIAGNOSIS: All campaigns are excluded from the metrics scope.\n"
            f"         Metrics service requires status in {METRICS_CAMPAIGN_STATUSES},\n"
            f"         but your campaigns have other statuses (e.g. 'launched').\n"
            f"         → compute_global_metrics() will always return total_sent=0.\n"
            f"         → extract_global_insights() will always skip.\n"
            f"         FIX: Either update METRICS_CAMPAIGN_STATUSES to include\n"
            f"              'launched', or mark campaigns as 'completed' when done."
        )
    else:
        ok(f"{len(eligible)} campaign(s) are in the metrics scope.")

    return {"eligible": eligible, "all": [c.id_campaign for c in campaigns]}


# ═════════════════════════════════════════════════════════════════════════════
# Step 2 — Metrics rows in campaign_metrics table
# ═════════════════════════════════════════════════════════════════════════════

def check_metrics_table(db) -> None:
    section("STEP 2 — campaign_metrics table")

    rows = db.query(CampaignMetrics).all()
    if not rows:
        warn("campaign_metrics table is empty — no metrics have been persisted yet.")
        info("This means refresh_launched_campaign_metrics() found nothing to refresh.")
        return

    ok(f"{len(rows)} row(s) found in campaign_metrics:")
    for r in rows:
        info(
            f"campaign={r.id_campaign[:8]}...  "
            f"sent={r.total_sent}  opened={r.total_opened}  "
            f"replied={r.total_replied}  open_rate={r.open_rate:.2%}"
        )


# ═════════════════════════════════════════════════════════════════════════════
# Step 3 — Insight rows in campaign_insights table
# ═════════════════════════════════════════════════════════════════════════════

def check_insights_table(db) -> int:
    section("STEP 3 — campaign_insights table")

    rows = (
        db.query(CampaignInsightsModel)
        .order_by(CampaignInsightsModel.created_at.desc())
        .limit(5)
        .all()
    )
    if not rows:
        fail("campaign_insights is EMPTY — Agent 5 has never persisted an insight.")
        return 0

    ok(f"{len(rows)} insight row(s) found (showing up to 5 most recent):")
    for r in rows:
        scope = "GLOBAL" if r.id_campaign is None else f"campaign={r.id_campaign[:8]}..."
        info(
            f"id={r.id}  scope={scope}  created={r.created_at}  "
            f"problems={r.problems}  recs={len(r.recommendations or [])} recs"
        )
    return len(rows)


# ═════════════════════════════════════════════════════════════════════════════
# Step 4 — Live compute_global_metrics output
# ═════════════════════════════════════════════════════════════════════════════

def check_global_metrics(db) -> dict:
    section("STEP 4 — compute_global_metrics() live output")

    try:
        metrics = compute_global_metrics(db)
    except Exception as exc:
        fail(f"compute_global_metrics() raised: {exc}")
        return {}

    total_sent = metrics.get("totals", {}).get("total_sent", 0)
    print(json.dumps(metrics, indent=4, default=str))

    if total_sent == 0:
        fail(
            "total_sent == 0 → extract_global_insights() will skip with\n"
            "         'No prior campaign data — skipping insight generation.'\n"
            "         This is the direct reason the insights table stays empty."
        )
    else:
        ok(f"total_sent={total_sent} — enough data for insight extraction.")

    return metrics


# ═════════════════════════════════════════════════════════════════════════════
# Step 5 — Dry-run of agent5_pre_launch_node (traces errors if any)
# ═════════════════════════════════════════════════════════════════════════════

def check_node_errors() -> None:
    section("STEP 5 — agent5_pre_launch_node() dry-run (traces any exception)")
    import logging
    logging.basicConfig(level=logging.INFO, format="  %(levelname)s %(name)s: %(message)s")

    dummy_state = {"campaign_id": "test-dry-run"}
    try:
        result = agent5_pre_launch_node(dummy_state)
        ok("agent5_pre_launch_node() returned without raising.")
        info(f"Returned state keys: {list(result.keys())}")
    except Exception as exc:
        fail(f"agent5_pre_launch_node() raised unexpectedly: {exc}")
        raise


# ═════════════════════════════════════════════════════════════════════════════
# Step 6 — Force extract (calls LLM with real data if total_sent > 0)
# ═════════════════════════════════════════════════════════════════════════════

def force_extract() -> None:
    section("STEP 6 — Force extract_global_insights() [--force-extract]")

    print("  Calling extract_global_insights() now …")
    try:
        payload = extract_global_insights()
    except Exception as exc:
        fail(f"extract_global_insights() raised: {exc}")
        raise

    if payload is None:
        warn(
            "extract_global_insights() returned None — total_sent is still 0.\n"
            "         No insight was persisted. Use --inject-fake-metrics to bypass."
        )
        return

    ok("extract_global_insights() returned a payload and persisted it.")
    print(json.dumps(payload.model_dump(), indent=4))

    db = SessionLocal()
    try:
        latest = get_latest_global_insight(db)
        if latest:
            ok(f"DB verified — latest global insight id={latest.id}, created={latest.created_at}")
        else:
            fail("Payload returned but nothing found in DB — create_insight() may have failed.")
    finally:
        db.close()


# ═════════════════════════════════════════════════════════════════════════════
# Step 7 — Inject fake metrics then call LLM (no real campaign needed)
# ═════════════════════════════════════════════════════════════════════════════

def inject_fake_metrics_and_extract() -> None:
    section("STEP 7 — Inject synthetic metrics + call LLM [--inject-fake-metrics]")

    FAKE_GLOBAL_METRICS = {
        "totals": {
            "total_companies": 10,
            "total_contacts": 50,
            "total_sent": 200,
            "total_opened": 80,
            "total_clicked": 30,
            "total_replied": 20,
            "total_converted": 5,
        },
        "rates": {
            "open_rate": 0.40,
            "click_rate": 0.15,
            "reply_rate": 0.10,
            "conversion_rate": 0.025,
        },
        "funnel": {
            "sent": 200, "opened": 80, "clicked": 30,
            "replied": 20, "converted": 5,
        },
        "persona_performance": {
            "C-Suite": {"sent": 60, "replied": 10, "reply_rate": 0.167},
            "VP/Director": {"sent": 80, "replied": 8, "reply_rate": 0.10},
            "Manager": {"sent": 40, "replied": 2, "reply_rate": 0.05},
            "Individual Contributor": {"sent": 20, "replied": 0, "reply_rate": 0.0},
        },
        "top_subjects": [
            {"subject": "Quick question about your Q3 goals", "sent": 50, "replied": 8, "score": 0.16},
            {"subject": "How [Company] handles enterprise deployment", "sent": 40, "replied": 5, "score": 0.125},
        ],
    }

    FAKE_PER_CAMPAIGN_ROWS = [
        {
            "id_campaign": "fake-campaign-001",
            "total_companies": 10,
            "total_contacts": 50,
            "total_sent": 200,
            "total_opened": 80,
            "total_clicked": 30,
            "total_replied": 20,
            "total_converted": 5,
            "open_rate": 0.40,
            "click_rate": 0.15,
            "reply_rate": 0.10,
            "conversion_rate": 0.025,
        }
    ]

    print("  Synthetic metrics that will be sent to the LLM:")
    print(json.dumps(FAKE_GLOBAL_METRICS, indent=4))

    # Import internal helpers directly so we can bypass the total_sent guard
    from agents.agent5_analyzer import (
        _build_llm, _build_user_prompt, _parse_llm_json,
        _validate_payload,
    )
    from langchain_core.messages import HumanMessage, SystemMessage
    from agents.agent5_analyzer import _SYSTEM_PROMPT

    print("\n  Calling LLM (this may take 10-30 s) …")
    llm = _build_llm()
    try:
        response = llm.invoke([
            SystemMessage(content=_SYSTEM_PROMPT),
            HumanMessage(content=_build_user_prompt(FAKE_GLOBAL_METRICS, FAKE_PER_CAMPAIGN_ROWS)),
        ])
    except Exception as exc:
        fail(f"LLM call failed: {exc}")
        raise

    raw = response.content
    ok("LLM responded.")
    print(f"\n  Raw LLM output:\n  {raw[:800]}")

    parsed = _parse_llm_json(raw)
    if parsed is None:
        fail("_parse_llm_json() could not extract JSON from LLM response.")
        return

    payload = _validate_payload(parsed)
    ok("Payload validated:")
    print(json.dumps(payload.model_dump(), indent=4))

    # Persist to DB
    db = SessionLocal()
    try:
        saved = create_insight(payload=payload, id_campaign=None, db=db)
        ok(f"Insight persisted to DB: id={saved.id}, created_at={saved.created_at}")
    except Exception as exc:
        fail(f"create_insight() raised: {exc}")
        raise
    finally:
        db.close()


# ═════════════════════════════════════════════════════════════════════════════
# Step 8 — get_latest_feedback() (what Agent 4 actually reads)
# ═════════════════════════════════════════════════════════════════════════════

def check_latest_feedback() -> None:
    section("STEP 8 — get_latest_feedback() (what Agent 4 reads)")

    feedback = get_latest_feedback()
    if not any([
        feedback.get("problems"),
        feedback.get("insights"),
        feedback.get("recommendations"),
    ]):
        warn("get_latest_feedback() returned empty defaults — Agent 4 has no guidance.")
    else:
        ok("get_latest_feedback() returned populated data:")
        print(json.dumps(feedback, indent=4))


# ═════════════════════════════════════════════════════════════════════════════
# Main
# ═════════════════════════════════════════════════════════════════════════════

def main() -> None:
    parser = argparse.ArgumentParser(description="Diagnose Agent 5 insight extraction.")
    parser.add_argument(
        "--force-extract",
        action="store_true",
        help="Actually call extract_global_insights() with real DB data and persist the result.",
    )
    parser.add_argument(
        "--inject-fake-metrics",
        action="store_true",
        help="Inject synthetic metrics, call the LLM, and persist a test insight row.",
    )
    parser.add_argument(
        "--run-node",
        action="store_true",
        help="Run the full agent5_pre_launch_node() as the workflow does.",
    )
    args = parser.parse_args()

    print("\n" + "═" * 70)
    print("  Agent 5 — Insight Extraction Diagnostic")
    print("═" * 70)

    db = SessionLocal()
    try:
        campaign_data = check_campaigns(db)
        check_metrics_table(db)
        check_insights_table(db)
        check_global_metrics(db)
    finally:
        db.close()

    check_node_errors()
    check_latest_feedback()

    if args.force_extract:
        force_extract()

    if args.inject_fake_metrics:
        inject_fake_metrics_and_extract()

    if args.run_node:
        section("STEP — Run agent5_pre_launch_node() as the workflow does")
        result = agent5_pre_launch_node({"campaign_id": "manual-test-run"})
        ok(f"Node returned: {result}")

        # Re-check insights table after node run
        db2 = SessionLocal()
        try:
            count = (
                db2.query(CampaignInsightsModel)
                .filter(CampaignInsightsModel.id_campaign.is_(None))
                .count()
            )
            info(f"Global insight rows after node run: {count}")
        finally:
            db2.close()

    print("\n" + "═" * 70)
    print("  Diagnostic complete.")
    print("═" * 70 + "\n")


if __name__ == "__main__":
    main()
