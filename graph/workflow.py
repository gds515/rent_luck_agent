"""LangGraph orchestration for the rental decision workflow."""
from functools import partial
from pathlib import Path
from schemas.requirement import Requirement
from schemas.risk import PriceAnomalyPolicy, RiskResult
from tools.risk_rules import DEFAULT_MARKET_PATH
from langgraph.graph import StateGraph, START, END

from agents import requirement_agent, discovery_agent, cost_commute_agent, risk_agent, comparison_agent
from agents.supervisor import AGENTS, finish
from graph.state import RentalState
from schemas.common import AgentInput
from schemas.cost_commute import CostResult, CommuteResult
from services.database import DEFAULT_DB_PATH
from services.requirement_clarification import unanswered_preferences

MAX_ROUTE_LISTINGS = 30
MAX_RISK_LLM_LISTINGS = 3

def start(state):
    if not state.get("raw_input", "").strip():
        raise ValueError("raw_input cannot be empty")
    return {"workflow_status": "running", "current_agent": "supervisor",
            "completed_agents": [], "pending_agents": list(AGENTS), "errors": [],
            "agent_statuses": {}, "cost_errors": [], "risk_errors": [],
            "cost_status": {}, "risk_status": {}, "listings": [],
            "cost_results": [], "commute_results": [], "risk_results": [],
            "comparison_result": None, "clarification_questions": [], "discovery_pending": {},
            "requested_roads": [], "road_matches": {}}


def requirement_node(state, extractor=None):
    envelope = requirement_agent.run(AgentInput(execution_id=state["execution_id"],
        requirement_version=state["requirement_version"], payload={"raw_input": state["raw_input"]}), extractor=extractor)
    updates = requirement_agent.to_state_update(envelope)
    requirement = updates.get("requirement")
    if requirement is not None and envelope.status in ("completed", "needs_input"):
        questions = unanswered_preferences(state["raw_input"], requirement)
        updates["clarification_questions"] = list(dict.fromkeys([*updates["clarification_questions"], *questions]))
    status = "needs_input" if envelope.status in ("completed", "needs_input") and updates["clarification_questions"] else envelope.status
    return {**updates, "current_agent": "requirement",
            "agent_statuses": {"requirement": status}, "errors": envelope.errors,
            "workflow_status": status if status in ("needs_input", "failed") else "running"}


def discovery_node(state, db_path=DEFAULT_DB_PATH):
    envelope = discovery_agent.discover_listings(state.get("requirement"), execution_id=state["execution_id"],
        requirement_version=state["requirement_version"], db_path=db_path, limit=None)
    from schemas.listing import Listing
    result = envelope.result or {}
    return {"current_agent": "discovery", "listings": [Listing.model_validate(x) for x in result.get("listings", [])],
            "requested_roads": result.get("requested_roads", []), "road_matches": result.get("road_matches", {}),
            "discovery_pending": result.get("pending_fields_by_listing", {}),
            "agent_statuses": {**state["agent_statuses"], "discovery": envelope.status},
            "errors": [*state.get("errors", []), *envelope.errors],
            "clarification_questions": result.get("clarification_questions", []),
            "workflow_status": envelope.status if envelope.status in ("needs_input", "failed") else "running"}


def cost_node(state, route_query=None):
    try:
        requirement = state["requirement"]
        requested_mode = requirement.transport_mode
        envelope = cost_commute_agent.analyze_cost_commute(state["listings"], execution_id=state["execution_id"],
            requirement_version=state["requirement_version"],
            mode=None if requested_mode in (None, "walk", "bicycle", "scooter", "drive", "transit") else requested_mode,
            destination=requirement.destination, max_route_listings=MAX_ROUTE_LISTINGS, route_query=route_query)
        result = envelope.result or {}
        return {"cost_results": [CostResult.model_validate(c) for c in result.get("cost_results", [])],
                "commute_results": [CommuteResult.model_validate(c) for c in result.get("commute_results", [])],
                "cost_errors": envelope.errors, "cost_status": {"cost_commute": envelope.status},
                "route_deferred_count": max(0, len(state["listings"]) - MAX_ROUTE_LISTINGS)}
    except Exception as exc:
        return {"cost_results": [], "commute_results": [], "cost_errors": [f"成本與通勤分析失敗：{exc}"],
                "cost_status": {"cost_commute": "failed"}}


def risk_node(state):
    try:
        rules = risk_agent.load_rules()
        llm = risk_agent.get_llm_or_none()
        results, errors = [], []
        try:
            references = risk_agent.load_market_references()
        except (OSError, ValueError) as exc:
            references = None
            errors.append(f"歷史行情載入失敗：{exc}")
        for index, listing in enumerate(state["listings"]):
            try:
                result = risk_agent.run_risk_agent(listing.model_dump(mode="json"), rules, state["requirement"],
                                                   llm if index < MAX_RISK_LLM_LISTINGS else None)
                if references is not None:
                    price = risk_agent.assess_price(listing, references)
                    result.findings.extend(price.findings)
                    result.verification_questions.extend(q for q in price.verification_questions if q not in result.verification_questions)
                    result.risk_score = risk_agent.compute_risk_score(result.findings)
                    result.risk_level = risk_agent.compute_risk_level(result.findings)
                results.append(result)
            except Exception as exc:
                errors.append(f"{listing.listing_id} 風險分析失敗：{exc}")
        return {"risk_results": results, "risk_errors": errors,
                "risk_status": {"risk": "partial" if errors else "completed"},
                "risk_rules_only_count": max(0, len(state["listings"]) - MAX_RISK_LLM_LISTINGS) if llm else len(state["listings"])}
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
    from protocols.a2a import SupervisorProtocol

    supervisor = SupervisorProtocol(db_path=db_path, extractor=extractor)
    builder = StateGraph(RentalState)
    builder.add_node("start", start)
    builder.add_node("requirement", partial(supervisor.delegate, "requirement"))
    builder.add_node("discovery", partial(supervisor.delegate, "discovery"))
    builder.add_node("cost_commute", partial(supervisor.delegate, "cost_commute"))
    builder.add_node("risk", partial(supervisor.delegate, "risk"))
    builder.add_node("comparison", partial(supervisor.delegate, "comparison"))
    builder.add_node("finish", finish)
    builder.add_edge(START, "start")
    builder.add_edge("start", "requirement")
    builder.add_conditional_edges("requirement", route_requirement, {"discovery": "discovery", "finish": "finish"})
    builder.add_conditional_edges("discovery", route_discovery, ["cost_commute", "risk", "finish"])
    builder.add_edge(["cost_commute", "risk"], "comparison")
    builder.add_edge("comparison", "finish")
    builder.add_edge("finish", END)
    return builder.compile()


def build_database_graph(
    *, db_path: Path | str, market_reference_path: Path | str = DEFAULT_MARKET_PATH,
    policy: PriceAnomalyPolicy | None = None, limit: int = 10,
):
    """串接實際 E3 與 E5；E2 須由呼叫端提供需求，E4/E6 尚未完成。"""
    from agents.discovery_agent import discovery_node as sqlite_discovery_node

    def database_start(state):
        updates = {"workflow_status": "running", "current_agent": "supervisor", "completed_agents": [], "pending_agents": ["requirement", "discovery", "cost_commute", "risk", "comparison"], "errors": []}
        updates.update(listings=[], risk_results=[], clarification_questions=[])
        return updates

    def structured_requirement(state):
        try:
            requirement = Requirement.model_validate(state.get("requirement"))
        except ValueError as error:
            return {
                "current_agent": "requirement", "workflow_status": "needs_input",
                "clarification_questions": ["請先提供符合 Requirement 格式的結構化租屋需求。"],
                "errors": [*state.get("errors", []), str(error)],
            }
        if requirement.missing_required_fields:
            return {
                "requirement": requirement, "current_agent": "requirement",
                "workflow_status": "needs_input",
                "clarification_questions": requirement.clarification_questions or ["請補齊租屋必要需求。"],
            }
        return {
            "requirement": requirement, "current_agent": "requirement",
            "completed_agents": ["requirement"],
            "pending_agents": ["discovery", "cost_commute", "risk", "comparison"],
        }

    def discover(state):
        updates = sqlite_discovery_node(state, db_path=db_path, limit=limit)
        if updates.get("workflow_status") not in ("failed", "needs_input"):
            updates["completed_agents"] = [*state.get("completed_agents", []), "discovery"]
            updates["pending_agents"] = [name for name in state["pending_agents"] if name != "discovery"]
        return updates

    def historical_risk(state):
        envelope = risk_agent.analyze_risks(
            state.get("listings", []), execution_id=state["execution_id"],
            requirement_version=state["requirement_version"],
            market_reference_path=market_reference_path, policy=policy,
        )
        updates = {
            "risk_results": [RiskResult.model_validate(r) for r in envelope.result["risk_results"]],
            "current_agent": "risk",
            "errors": [*state.get("errors", []), *envelope.errors],
            "risk_errors": envelope.errors,
            "risk_status": {"risk": envelope.status},
        }
        if envelope.status != "completed":
            updates["workflow_status"] = envelope.status
        if envelope.status != "failed":
            updates["completed_agents"] = list(dict.fromkeys([*state.get("completed_agents", []), "risk"]))
            updates["pending_agents"] = [name for name in state.get("pending_agents", []) if name != "risk"]
        return updates

    def finish(state):
        return {
            "current_agent": "supervisor",
            "workflow_status": state["workflow_status"] if state["workflow_status"] in (
                "failed", "needs_input",
            ) else "partial",
        }

    def proceed(state):
        return "supervisor_finish" if state["workflow_status"] in ("failed", "needs_input") else "continue"

    builder = StateGraph(RentalState)
    builder.add_node("supervisor_start", database_start)
    builder.add_node("requirement", structured_requirement)
    builder.add_node("discovery", discover)
    builder.add_node("risk", historical_risk)
    builder.add_node("supervisor_finish", finish)
    builder.add_edge(START, "supervisor_start")
    builder.add_edge("supervisor_start", "requirement")
    builder.add_conditional_edges("requirement", proceed, {
        "continue": "discovery", "supervisor_finish": "supervisor_finish",
    })
    builder.add_conditional_edges("discovery", proceed, {
        "continue": "risk", "supervisor_finish": "supervisor_finish",
    })
    builder.add_edge("risk", "supervisor_finish")
    builder.add_edge("supervisor_finish", END)
    return builder.compile()

