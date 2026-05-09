"""
LangGraph workflow wiring the lead engagement pipeline.

Pipeline:
    agent1_collector       → reads launched campaign, collects companies (Tavily)
    agent2_scraper         → classifies companies (lead / partner / none)
    agent3_contact_enricher→ personalisation signals, contacts, persists to DB
    agent4_copywriter      → generates email sequences, persists to DB

Each node returns a partial dict; LangGraph merges it into GraphState.
Conditional edges short-circuit to END when upstream produced nothing or errored.
"""

from __future__ import annotations

from langgraph.graph import StateGraph, END

from core.state import GraphState
from agents.agent1_collector import agent1_node
from agents.agent2_scarper import agent2_node
from agents.agent3_contact_enricher import agent3_node
from agents.agent4_copywriter import agent4_node
from agents.agent5_analyzer import agent5_pre_launch_node


# ═══════════════════════════════════════════════════════════════════════════════
# CONDITIONAL ROUTERS
# ═══════════════════════════════════════════════════════════════════════════════

def _route_after_agent1(state: GraphState) -> str:
    """Continue to Agent 2 only if Agent 1 collected companies."""
    if state.get("error"):
        return "end"
    if not state.get("companies"):
        return "end"
    return "agent2"


def _route_after_agent2(state: GraphState) -> str:
    """Continue to Agent 3 only if Agent 2 produced classified companies."""
    if state.get("error"):
        return "end"
    if not state.get("classified_companies"):
        return "end"
    return "agent3"


def _route_after_agent3(state: GraphState) -> str:
    """Continue to Agent 4 only if Agent 3 produced enriched companies."""
    if state.get("error"):
        return "end"
    if not state.get("enriched_companies"):
        return "end"
    return "agent4"


# ═══════════════════════════════════════════════════════════════════════════════
# GRAPH BUILDER
# ═══════════════════════════════════════════════════════════════════════════════

def build_workflow():
    """
    Compile the 4-agent StateGraph.

    Entry:  agent5_pre_launch
    Flow :  agent5_pre_launch → agent1 → agent2 → agent3 → agent4 → END
            (agent5_pre_launch refreshes metrics + global insights for the
             feedback loop; downstream edges are conditional and short-circuit
             to END on empty/error)

    Returns:
        Compiled LangGraph application ready for .invoke(state).
    """
    graph = StateGraph(GraphState)

    # Pre-launch: refresh metrics for prior campaigns + regenerate global
    # insights so Agent 4 reads fresh feedback before generating sequences.
    graph.add_node("agent5_pre_launch", agent5_pre_launch_node)
    graph.add_node("agent1", agent1_node)
    graph.add_node("agent2", agent2_node)
    graph.add_node("agent3", agent3_node)
    graph.add_node("agent4", agent4_node)

    graph.set_entry_point("agent5_pre_launch")
    graph.add_edge("agent5_pre_launch", "agent1")

    graph.add_conditional_edges(
        "agent1",
        _route_after_agent1,
        {"agent2": "agent2", "end": END},
    )
    graph.add_conditional_edges(
        "agent2",
        _route_after_agent2,
        {"agent3": "agent3", "end": END},
    )
    graph.add_conditional_edges(
        "agent3",
        _route_after_agent3,
        {"agent4": "agent4", "end": END},
    )
    graph.add_edge("agent4", END)

    return graph.compile()


# Module-level singleton — compiled once on import.
workflow_app = build_workflow()
