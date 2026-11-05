"""
E1 - Supervisor & LangGraph Workflow Tests

測試項目：
1. 測試 LangGraph 是否能正確啟動完整的 Multi-Agent 流程。
2. 測試 Supervisor 是否能依照流程正確調用各 Agent。
3. 測試 Requirement Agent 的輸出是否正確傳遞給 Discovery Agent。
4. 測試房源搜尋結果是否正確傳遞給 Cost、Risk Agent。
5. 測試 Cost、Risk 結果是否正確傳遞給 Comparison Agent。
6. 測試各 Agent 之間的資料是否符合統一的 Pydantic Schemas。
7. 測試正常租屋需求是否能完成完整推薦流程。
8. 測試使用者需求資訊不足時，是否能正確進入澄清流程。
9. 測試沒有符合條件的房源時，是否能正確結束流程。
10. 測試單一 Agent 執行失敗時，Supervisor 是否能妥善處理。
11. 測試 Gemini API 發生錯誤或逾時時的處理方式。
12. 測試完整流程是否能產生符合格式的最終推薦結果。
13. 使用 data/ 中的 E2E 測試案例，驗證完整系統輸出。

TODO:
- E1 完成 LangGraph 與 Supervisor 整合後補上 pytest 測試。
- 測試應使用 Mock Agent 與 Mock LLM，避免依賴真實 Gemini API。
- 完整整合測試應另外確認各 Agent 能正常協作。
"""


"""
E1 - Minimal LangGraph Tests.

本週先驗證最小 Graph 與 Shared State。
完整 Multi-Agent 整合測試留待後續開發。
"""

import pytest

from graph.workflow import build_graph
from schemas.requirement import Requirement
from schemas.listing import Listing


@pytest.fixture
def initial_state():
    return {
        "execution_id": "RUN001",
        "requirement_version": 1,
        "raw_input": "我想找政大附近月租10000元以下的套房",
    }


def test_graph_runs(initial_state):
    """測試 Graph 能成功執行到 END。"""

    graph = build_graph()
    result = graph.invoke(initial_state)

    assert result["workflow_status"] == "partial"


def test_requirement_state(initial_state):
    """測試 Requirement Node 正確寫入 State。"""

    graph = build_graph()
    result = graph.invoke(initial_state)

    assert isinstance(result["requirement"], Requirement)
    assert result["requirement"].raw_input == initial_state["raw_input"]


def test_discovery_state(initial_state):
    """測試 Discovery Node 正確傳遞房源資料。"""

    graph = build_graph()
    result = graph.invoke(initial_state)

    assert len(result["listings"]) == 2
    assert all(
        isinstance(listing, Listing)
        for listing in result["listings"]
    )

    assert all(
        listing.listing_id
        for listing in result["listings"]
    )


def test_supervisor_state(initial_state):
    """測試 Supervisor 正確管理執行資訊。"""

    graph = build_graph()
    result = graph.invoke(initial_state)

    assert result["execution_id"] == "RUN001"
    assert result["requirement_version"] == 1

    assert result["current_agent"] == "supervisor"

    assert result["completed_agents"] == [
        "requirement",
        "discovery",
    ]

    assert "cost_commute" in result["pending_agents"]
    assert "risk" in result["pending_agents"]
    assert "comparison" in result["pending_agents"]


def test_empty_input_raises_error():
    """測試空白需求不會繼續執行。"""

    graph = build_graph()

    with pytest.raises(ValueError, match="raw_input"):
        graph.invoke({
            "execution_id": "RUN002",
            "requirement_version": 1,
            "raw_input": "",
        })
