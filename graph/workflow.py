
"""
E1 - Minimal LangGraph Workflow.

build_graph 保留 Mock 示範；build_database_graph 提供 SQLite → 歷史價格檢查。
資料庫模式需傳入已結構化的 Requirement，不呼叫 Gemini。
"""

from langgraph.graph import StateGraph, START, END
from functools import partial
from pathlib import Path

from graph.state import RentalState
from schemas.requirement import Requirement
from schemas.listing import Listing
from schemas.risk import PriceAnomalyPolicy
from tools.risk_rules import DEFAULT_MARKET_PATH


def supervisor_start_node(state: RentalState) -> dict:
    """E1：初始化工作流程。"""

    if not state.get("raw_input", "").strip():
        raise ValueError("raw_input cannot be empty")

    return {
        "workflow_status": "running",
        "current_agent": "supervisor",
        "completed_agents": [],
        "pending_agents": [
            "requirement",
            "discovery",
            "cost_commute",
            "risk",
            "comparison",
        ],
        "errors": [],
    }


def requirement_node(state: RentalState) -> dict:
    """Mock E2：產生符合 Schema 的 Requirement。"""

    raw_input = state["raw_input"]

    # 目前只保留原始輸入，不假裝已完成 LLM 解析。
    requirement = Requirement(
        requirement_id="REQ001",
        raw_input=raw_input,
    )

    return {
        "requirement": requirement,
        "clarification_questions": [],
        "current_agent": "requirement",
    }


def discovery_node(state: RentalState) -> dict:
    """Mock E3：使用專案既有房源範例。"""

    if state.get("requirement") is None:
        raise ValueError("Requirement is missing")

    # 使用專案既有的示意資料，不假裝已查詢 SQLite。
    from json import loads
    from pathlib import Path

    data_path = (
        Path(__file__).resolve().parent.parent
        / "data"
        / "listings"
        / "sample_listings.json"
    )

    raw_listings = loads(
        data_path.read_text(encoding="utf-8")
    )

    listings = [
        Listing.model_validate(item)
        for item in raw_listings[:2]
    ]

    return {
        "listings": listings,
        "current_agent": "discovery",
    }


def supervisor_finish_node(state: RentalState) -> dict:
    """E1：結束最小 Graph 測試。"""

    return {
        "workflow_status": "partial",
        "current_agent": "supervisor",
        "completed_agents": [
            "requirement",
            "discovery",
        ],
        "pending_agents": [
            "cost_commute",
            "risk",
            "comparison",
        ],
    }


def build_graph():
    """建立並編譯 LangGraph。"""

    builder = StateGraph(RentalState)

    builder.add_node(
        "supervisor_start",
        supervisor_start_node,
    )
    builder.add_node(
        "requirement",
        requirement_node,
    )
    builder.add_node(
        "discovery",
        discovery_node,
    )
    builder.add_node(
        "supervisor_finish",
        supervisor_finish_node,
    )

    builder.add_edge(START, "supervisor_start")
    builder.add_edge("supervisor_start", "requirement")
    builder.add_edge("requirement", "discovery")
    builder.add_edge("discovery", "supervisor_finish")
    builder.add_edge("supervisor_finish", END)

    return builder.compile()


def build_database_graph(
    *, db_path: Path | str, market_reference_path: Path | str = DEFAULT_MARKET_PATH,
    policy: PriceAnomalyPolicy | None = None, limit: int = 10,
):
    """串接實際 E3 與 E5；E2 須由呼叫端提供需求，E4/E6 尚未完成。"""
    from agents.discovery_agent import discovery_node as sqlite_discovery_node
    from agents.risk_agent import risk_node

    def start(state):
        updates = supervisor_start_node(state)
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
    builder.add_node("supervisor_start", start)
    builder.add_node("requirement", structured_requirement)
    builder.add_node("discovery", discover)
    builder.add_node("risk", partial(risk_node, market_reference_path=market_reference_path, policy=policy))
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


if __name__ == "__main__":
    graph = build_graph()

    initial_state: RentalState = {
        "execution_id": "RUN001",
        "requirement_version": 1,
        "raw_input": "我想找政大附近月租10000元以下的套房",
    }

    result = graph.invoke(initial_state)

    print("Execution ID:", result["execution_id"])
    print("Workflow Status:", result["workflow_status"])
    print("Requirement:", result["requirement"])
    print("Listing Count:", len(result["listings"]))
    print("Completed:", result["completed_agents"])
    print("Pending:", result["pending_agents"])
