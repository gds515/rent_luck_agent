"""
E4 - Cost & Commute Agent Tests

測試項目：
1. 使用 data/costs/ 的案例，比對已知月支出、入住資金與未知費用。
2. 已知費用為 0 與未知費用 None 是否正確區分；押金不計入月支出。
3. 使用 data/commute/ 的案例，比對通勤查詢狀態與是否為近似值。
4. Routes API 成功、查無路線、失敗、無金鑰時的處理。
5. Agent 與 LangGraph 節點輸出是否符合 Cost & Commute Pydantic Schema。

Routes API 一律使用 Mock，測試不會發出真實 API 請求。
"""
import json
from pathlib import Path
import urllib.error

import pytest

from agents.cost_commute_agent import analyze_cost_commute, cost_commute_node
from schemas.cost_commute import CommuteResult, CostResult
from tools import routes_tool
from tools.calculator import calculate_cost

DATA = Path(__file__).resolve().parents[1] / "data"


def load(path: str) -> list[dict]:
    return json.loads((DATA / path).read_text(encoding="utf-8"))


COST_CASES = load("costs/cost_cases.json")
COST_TRUTH = {row["case_id"]: row for row in load("costs/cost_ground_truth.json")}
COMMUTE_CASES = load("commute/commute_cases.json")
ROUTE = {"routes": [{"duration": "754s", "distanceMeters": 3200}]}


@pytest.fixture
def mock_routes(monkeypatch):
    """以假的 Routes API 回應取代網路呼叫，並記錄呼叫次數。"""
    calls = []

    def use(response):
        def fake_post(url, body, headers, timeout):
            calls.append(body)
            if isinstance(response, Exception):
                raise response
            return response
        monkeypatch.setattr(routes_tool, "_post", fake_post)
        return calls
    return use


@pytest.mark.parametrize("case", COST_CASES, ids=lambda case: case["case_id"])
def test_cost_matches_ground_truth(case):
    fields = {k: v for k, v in case.items() if k not in ("case_id", "listing_id")}
    result = calculate_cost(case["listing_id"], **fields)
    truth = COST_TRUTH[case["case_id"]]
    assert result.known_monthly_cost == truth["known_monthly_cost"]
    assert result.move_in_funds_known == truth["move_in_funds_known"]
    assert result.unknown_cost_items == truth["unknown_cost_items"]


def test_zero_fee_is_known_but_none_is_unknown():
    result = calculate_cost("L1", rent=10000, management_fee=0, deposit=20000)
    assert "management_fee" not in result.unknown_cost_items
    assert "electricity_fee" in result.unknown_cost_items
    assert result.known_monthly_cost == 10000
    assert result.move_in_funds_known == 30000


def test_unknown_deposit_is_flagged_not_counted():
    result = calculate_cost("L1", rent=10000, management_fee=500, deposit=None)
    assert "deposit" in result.unknown_cost_items
    assert result.move_in_funds_known == result.known_monthly_cost == 10500


@pytest.mark.parametrize("case", COMMUTE_CASES, ids=lambda case: case["case_id"])
def test_commute_cases(case, mock_routes):
    responses = {
        "completed": ROUTE,
        "no_route": {},
        "failed": urllib.error.URLError("timeout"),
    }
    calls = mock_routes(responses.get(case["expected_status"], AssertionError("不應呼叫 API")))
    result = routes_tool.query_commute(
        case["listing_id"], address=case["origin"], precision=case["origin_precision"],
        mode=case["mode"], departure_time=case["departure_time"], api_key="test-key",
    )
    assert result.status == case["expected_status"]
    assert result.is_approximate == case["expected_is_approximate"]
    if case["expected_status"] == "insufficient_address":
        assert calls == []
    if case["expected_status"] != "completed":
        assert result.duration_minutes is None


def test_completed_route_uses_coordinates_and_rounds_up(mock_routes):
    calls = mock_routes(ROUTE)
    result = routes_tool.query_commute(
        "L1", latitude=24.99, longitude=121.56, precision="approximate", api_key="test-key",
    )
    assert calls[0]["origin"] == {"location": {"latLng": {"latitude": 24.99, "longitude": 121.56}}}
    assert (result.status, result.duration_minutes, result.distance_meters) == ("completed", 13, 3200)
    assert result.is_approximate is True


def test_missing_api_key_is_not_queried(mock_routes, monkeypatch):
    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)
    calls = mock_routes(AssertionError("不應呼叫 API"))
    result = routes_tool.query_commute("L1", address="臺北市文山區指南路二段64號", precision="exact")
    assert result.status == "not_queried"
    assert calls == []


def test_agent_outputs_valid_results_and_skips_bad_listing(mock_routes):
    mock_routes(ROUTE)
    listings = load("listings/processed/sample_listings_202609.json")[:3]
    envelope = analyze_cost_commute(
        [*listings, {"listing_id": "BAD"}],
        execution_id="RUN001", requirement_version=1, api_key="test-key",
    )
    assert envelope.status == "partial"
    assert len(envelope.result["cost_results"]) == 3
    assert any("BAD" in error for error in envelope.errors)
    for cost in envelope.result["cost_results"]:
        CostResult.model_validate(cost)
    for commute in envelope.result["commute_results"]:
        assert CommuteResult.model_validate(commute).status == "completed"


def test_node_updates_state(mock_routes, monkeypatch):
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "test-key")
    mock_routes(urllib.error.URLError("timeout"))
    listings = load("listings/processed/sample_listings_202609.json")[:2]
    updates = cost_commute_node({
        "execution_id": "RUN001", "requirement_version": 1,
        "listings": listings, "errors": ["既有錯誤"],
    })
    assert updates["current_agent"] == "cost_commute"
    assert all(isinstance(c, CostResult) for c in updates["cost_results"])
    assert [c.status for c in updates["commute_results"]] == ["failed", "failed"]
    assert updates["errors"][0] == "既有錯誤" and len(updates["errors"]) == 3
