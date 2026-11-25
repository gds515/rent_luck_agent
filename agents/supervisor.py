"""Supervisor helpers for workflow status and decision reporting."""
from collections import Counter

AGENTS = ["requirement", "discovery", "cost_commute", "risk", "comparison"]


def finish(state):
    statuses = state.get("agent_statuses", {})
    errors = list(state.get("errors", []))
    for key in ("cost_errors", "risk_errors"):
        errors.extend(state.get(key, []))
    statuses = {**statuses, **state.get("cost_status", {}), **state.get("risk_status", {})}
    completed = [name for name in AGENTS if statuses.get(name) in ("completed", "partial")]
    pending = [name for name in AGENTS if name not in completed]
    status = state.get("workflow_status", "running")
    if status == "running":
        status = "partial" if errors or any(s in ("partial", "failed") for s in statuses.values()) else "completed"
    comparison = state.get("comparison_result")
    counts = Counter(item.category.value for item in comparison.results) if comparison else {}
    return {"current_agent": "supervisor", "workflow_status": status,
            "completed_agents": completed, "pending_agents": pending,
            "agent_statuses": statuses, "errors": errors,
            "decision_report": {"counts": dict(counts), "listing_count": len(state.get("listings", []))}}
