"""LangGraph orchestration for the rental decision workflow."""
from functools import partial
from langgraph.graph import StateGraph, START, END

from agents import requirement_agent, discovery_agent, cost_commute_agent, risk_agent, comparison_agent
from agents.supervisor import AGENTS, finish
from graph.state import RentalState
from schemas.common import AgentInput
from schemas.cost_commute import CostResult, CommuteResult
from services.database import DEFAULT_DB_PATH


def start(state):
    if not state.get("raw_input", "").strip():
        raise ValueError("raw_input cannot be empty")
    return {"workflow_status": "running", "current_agent": "supervisor",
            "completed_agents": [], "pending_agents": list(AGENTS), "errors": [],
            "agent_statuses": {}, "cost_errors": [], "risk_errors": [],
            "cost_status": {}, "risk_status": {}, "listings": [],
            "cost_results": [], "commute_results": [], "risk_results": [],
            "comparison_result": None, "clarification_questions": [], "discovery_pending": {}}


def requirement_node(state, extractor=None):
    envelope = requirement_agent.run(AgentInput(execution_id=state["execution_id"],
        requirement_version=state["requirement_version"], payload={"raw_input": state["raw_input"]}), extractor=extractor)
    updates = requirement_agent.to_state_update(envelope)
    status = "needs_input" if envelope.status == "completed" and updates["clarification_questions"] else envelope.status
    return {**updates, "current_agent": "requirement",
            "agent_statuses": {"requirement": status}, "errors": envelope.errors,
            "workflow_status": status if status in ("needs_input", "failed") else "running"}


def discovery_node(state, db_path=DEFAULT_DB_PATH):
    envelope = discovery_agent.discover_listings(state.get("requirement"), execution_id=state["execution_id"],
        requirement_version=state["requirement_version"], db_path=db_path)
    from schemas.listing import Listing
    result = envelope.result or {}
    return {"current_agent": "discovery", "listings": [Listing.model_validate(x) for x in result.get("listings", [])],
            "discovery_pending": result.get("pending_fields_by_listing", {}),
            "agent_statuses": {**state["agent_statuses"], "discovery": envelope.status},
            "errors": [*state.get("errors", []), *envelope.errors],
            "clarification_questions": result.get("clarification_questions", []),
            "workflow_status": envelope.status if envelope.status in ("needs_input", "failed") else "running"}


def cost_node(state):
    try:
        requirement = state["requirement"]
        envelope = cost_commute_agent.analyze_cost_commute(state["listings"], execution_id=state["execution_id"],
            requirement_version=state["requirement_version"], mode=requirement.transport_mode,
            destination=requirement.destination)
        result = envelope.result or {}
        return {"cost_results": [CostResult.model_validate(c) for c in result.get("cost_results", [])],
                "commute_results": [CommuteResult.model_validate(c) for c in result.get("commute_results", [])],
                "cost_errors": envelope.errors, "cost_status": {"cost_commute": envelope.status}}
    except Exception as exc:
        return {"cost_results": [], "commute_results": [], "cost_errors": [f"成本與通勤分析失敗：{exc}"],
                "cost_status": {"cost_commute": "failed"}}


def risk_node(state):
    try:
        rules = risk_agent.load_rules()
        llm = risk_agent.get_llm_or_none()
        results, errors = [], []
        for listing in state["listings"]:
            try:
                results.append(risk_agent.run_risk_agent(listing.model_dump(mode="json"), rules, state["requirement"], llm))
            except Exception as exc:
                errors.append(f"{listing.listing_id} 風險分析失敗：{exc}")
        return {"risk_results": results, "risk_errors": errors,
                "risk_status": {"risk": "partial" if errors else "completed"}}
    except Exception as exc:
        return {"risk_results": [], "risk_errors": [f"風險分析失敗：{exc}"], "risk_status": {"risk": "failed"}}


def comparison_node(state):
    try:
        output = comparison_agent.comparison_node(state)
        response = output["comparison_result"]
        from schemas.comparison import HardConstraintStatus, ListingCategory
        for item in response.results:
            pending = [field for field in state.get("discovery_pending", {}).get(item.listing_id, [])
                       if field not in ("commute", "total_monthly_cost")]
            if pending:
                item.unconfirmed_constraints.extend(f"必要條件待確認：{field}" for field in pending)
                if item.hard_constraint_status != HardConstraintStatus.FAIL:
                    item.hard_constraint_status = HardConstraintStatus.PENDING
                    item.category = ListingCategory.NEEDS_CONFIRMATION
                    item.rank = None
                    item.recommendation_reason = "必要條件資料不足，請先確認。"
        recommended = sorted((x for x in response.results if x.category == ListingCategory.RECOMMENDED),
                             key=lambda x: x.total_score or 0, reverse=True)
        for rank, item in enumerate(recommended, 1):
            item.rank = rank
        response.results = recommended + [x for x in response.results if x.category != ListingCategory.RECOMMENDED]
        return {"comparison_result": output["comparison_result"], "current_agent": "comparison",
                "agent_statuses": {**state["agent_statuses"], "comparison": "completed"}}
    except Exception as exc:
        return {"agent_statuses": {**state["agent_statuses"], "comparison": "failed"},
                "errors": [*state.get("errors", []), f"比較分析失敗：{exc}"], "workflow_status": "partial"}


def route_requirement(state):
    return "discovery" if state["workflow_status"] == "running" else "finish"


def route_discovery(state):
    return ["cost_commute", "risk"] if state["workflow_status"] == "running" and state.get("listings") else ["finish"]


def build_graph(*, db_path=DEFAULT_DB_PATH, extractor=None):
    builder = StateGraph(RentalState)
    builder.add_node("start", start)
    builder.add_node("requirement", partial(requirement_node, extractor=extractor))
    builder.add_node("discovery", partial(discovery_node, db_path=db_path))
    builder.add_node("cost_commute", cost_node)
    builder.add_node("risk", risk_node)
    builder.add_node("comparison", comparison_node)
    builder.add_node("finish", finish)
    builder.add_edge(START, "start")
    builder.add_edge("start", "requirement")
    builder.add_conditional_edges("requirement", route_requirement, {"discovery": "discovery", "finish": "finish"})
    builder.add_conditional_edges("discovery", route_discovery, ["cost_commute", "risk", "finish"])
    builder.add_edge(["cost_commute", "risk"], "comparison")
    builder.add_edge("comparison", "finish")
    builder.add_edge("finish", END)
    return builder.compile()
