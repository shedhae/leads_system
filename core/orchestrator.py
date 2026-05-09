"""
Pipeline orchestrator — single entry point for running the full 4-agent workflow.

Usage:
    from core.orchestrator import run_pipeline

    final_state = run_pipeline()                    # auto-picks a launched campaign
    final_state = run_pipeline("camp_abc123")        # explicit campaign id
"""

from __future__ import annotations

import logging
from typing import Any

from core.state import GraphState, build_graph_state
from core.workflow import workflow_app

logger = logging.getLogger(__name__)


def run_pipeline(campaign_id: str | None = None) -> GraphState:
    """
    Run the lead engagement pipeline end-to-end.

    Steps:
        1. Build a fresh GraphState (optionally pinned to a campaign_id).
        2. Invoke the compiled LangGraph app.
        3. Return the final merged state so callers can inspect results
           (sequences, stats, processed campaigns, etc.).

    Args:
        campaign_id: optional — if provided, Agent 1 will load that specific
                     campaign from the DB. Otherwise Agent 1 picks the first
                     launched campaign.

    Returns:
        Final GraphState containing:
            campaigns, campaign_runs, companies,
            classified_companies, enriched_companies, sequences,
            total_campaigns, total_companies_collected, ...
    """
    initial_state: GraphState = build_graph_state(campaign_id)

    logger.info(
        "Pipeline start — campaign_id=%s",
        campaign_id or "<auto>",
    )

    final_state: dict[str, Any] = workflow_app.invoke(initial_state)

    logger.info(
        "Pipeline complete — campaigns=%d, collected=%d, classified=%d, "
        "enriched=%d, sequences=%d",
        final_state.get("total_campaigns", 0),
        len(final_state.get("companies", [])),
        len(final_state.get("classified_companies", [])),
        len(final_state.get("enriched_companies", [])),
        len(final_state.get("sequences", [])),
    )

    return final_state  # type: ignore[return-value]


# ═══════════════════════════════════════════════════════════════════════════════
# STANDALONE ENTRY POINT
# ═══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
    )

    result = run_pipeline()

    print("\n" + "=" * 70)
    print("PIPELINE RESULT SUMMARY")
    print("=" * 70)
    print(f"Campaigns processed     : {result.get('total_campaigns', 0)}")
    print(f"Companies collected     : {len(result.get('companies', []))}")
    print(f"Companies classified    : {len(result.get('classified_companies', []))}")
    print(f"Companies enriched      : {len(result.get('enriched_companies', []))}")
    print(f"Email sequences generated: {len(result.get('sequences', []))}")
    if result.get("error"):
        print(f"Error                   : {result['error']}")
