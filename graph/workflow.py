
"""
E1 - Minimal LangGraph Workflow.

目前使用 Mock Nodes 測試流程，不呼叫 Gemini 或 SQLite。
本階段僅驗證 State 傳遞與 LangGraph 執行。
"""

from langgraph.graph import StateGraph, START, END

from graph.state import RentalState
from schemas.requirement import Requirement
from schemas.listing import Listing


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
