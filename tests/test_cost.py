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
from datetime import datetime, timedelta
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


def test_limited_route_analysis_keeps_all_listings_and_reuses_same_location(monkeypatch):
    """Only the chosen listings use Routes; identical origins share one request."""
    from agents import cost_commute_agent

    calls = []
    def fake_query(listing_id, **kwargs):
        calls.append(kwargs["mode"])
        return CommuteResult(listing_id=listing_id, status="completed", mode=kwargs["mode"], duration_minutes=12)

    monkeypatch.setattr(cost_commute_agent, "query_commute", fake_query)
    location = {"city": "臺北市", "district": "文山區", "address": None, "latitude": 24.99,
                "longitude": 121.56, "location_precision": "approximate"}
    listings = [{"listing_id": f"L{i}", "title": "房源", "source_type": "open_dataset",
                 "source_name": "test", "rent": 10000, "location": location} for i in range(3)]
    result = analyze_cost_commute(listings, execution_id="test", requirement_version=1,
                                  mode="walk", max_route_listings=2)
    assert calls == ["walk"]
    assert len(result.result["cost_results"]) == 3
    routes = result.result["commute_results"]
    assert [(r["listing_id"], r["status"]) for r in routes] == [
        ("L0", "completed"), ("L1", "completed"), ("L2", "not_queried")]
    assert "L2.commute" in result.missing_fields


@pytest.fixture
def mock_routes(monkeypatch):
    """以假的 Routes API 回應取代網路呼叫，並記錄呼叫次數。

    傳入 list 時依序回應，用來模擬「第一次失敗、重試成功」。
    """
    calls = []
    monkeypatch.setattr(routes_tool, "RETRY_DELAY", 0)

    def use(response):
        def fake_post(url, body, headers, timeout):
            calls.append(body)
            current = response.pop(0) if isinstance(response, list) else response
            if isinstance(current, Exception):
                raise current
            return current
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
    monkeypatch.setattr(routes_tool, "VERTEX_CREDENTIALS_PATH", Path("missing-test-vertex.json"))
    calls = mock_routes(AssertionError("不應呼叫 API"))
    result = routes_tool.query_commute("L1", address="臺北市文山區指南路二段64號", precision="exact")
    assert result.status == "not_queried"
    assert calls == []


def test_missing_duration_is_failed_not_zero(mock_routes):
    mock_routes({"routes": [{"distanceMeters": 3200}]})
    errors = []
    result = routes_tool.query_commute(
        "L1", address="臺北市文山區指南路二段64號", precision="exact", api_key="test-key", errors=errors,
    )
    assert result.status == "failed" and result.duration_minutes is None
    assert "缺少通勤時間" in errors[0]


@pytest.mark.parametrize("error, hint", [
    (urllib.error.HTTPError(routes_tool.ROUTES_URL, 403, "Forbidden", None, None), "重試無效"),
    (urllib.error.HTTPError(routes_tool.ROUTES_URL, 503, "Unavailable", None, None), "可稍後重試"),
    (urllib.error.URLError("timeout"), "可稍後重試"),
])
def test_failure_message_says_whether_retry_helps(mock_routes, error, hint):
    mock_routes(error)
    errors = []
    result = routes_tool.query_commute(
        "L1", address="臺北市文山區指南路二段64號", precision="exact", api_key="test-key", errors=errors,
    )
    assert result.status == "failed"
    assert errors[0].startswith("L1 ") and hint in errors[0]


HTTP_503 = urllib.error.HTTPError(routes_tool.ROUTES_URL, 503, "Unavailable", None, None)
HTTP_403 = urllib.error.HTTPError(routes_tool.ROUTES_URL, 403, "Forbidden", None, None)


@pytest.mark.parametrize("first_error", [HTTP_503, urllib.error.URLError("timeout"), TimeoutError()])
def test_transient_error_retries_once_and_succeeds(mock_routes, first_error):
    calls = mock_routes([first_error, ROUTE])
    errors = []
    result = routes_tool.query_commute(
        "L1", address="臺北市文山區指南路二段64號", precision="exact", api_key="test-key", errors=errors,
    )
    assert result.status == "completed" and len(calls) == 2 and errors == []


def test_transient_error_gives_up_after_one_retry(mock_routes):
    calls = mock_routes([HTTP_503, HTTP_503, ROUTE])
    result = routes_tool.query_commute(
        "L1", address="臺北市文山區指南路二段64號", precision="exact", api_key="test-key",
    )
    assert result.status == "failed" and len(calls) == 2


def test_client_error_is_not_retried(mock_routes):
    calls = mock_routes([HTTP_403, ROUTE])
    result = routes_tool.query_commute(
        "L1", address="臺北市文山區指南路二段64號", precision="exact", api_key="test-key",
    )
    assert result.status == "failed" and len(calls) == 1


@pytest.mark.parametrize("now, expected", [
    ("2026-11-19T07:00:00+08:00", "2026-11-19T08:00:00+08:00"),  # 週四 8 點前 → 當天
    ("2026-11-19T09:00:00+08:00", "2026-11-20T08:00:00+08:00"),  # 週四 8 點後 → 隔天
    ("2026-11-20T09:00:00+08:00", "2026-11-23T08:00:00+08:00"),  # 週五 8 點後 → 下週一
    ("2026-11-21T07:00:00+08:00", "2026-11-23T08:00:00+08:00"),  # 週六 → 下週一
])
def test_next_weekday_morning(now, expected):
    result = routes_tool.next_weekday_morning(datetime.fromisoformat(now))
    assert result.isoformat() == expected


def test_transit_uses_fixed_morning_unless_future_time_given(mock_routes):
    calls = mock_routes(ROUTE)
    future = (datetime.now(routes_tool.TAIPEI) + timedelta(days=3)).isoformat()
    for departure in (None, "2026-10-26T08:00:00+08:00", future):
        routes_tool.query_commute(
            "L1", address="臺北市文山區指南路二段64號", precision="exact",
            departure_time=departure, api_key="test-key",
        )
    default = routes_tool.next_weekday_morning().isoformat()
    assert [call["departureTime"] for call in calls] == [default, default, future]
    routes_tool.query_commute("L1", address="臺北市", precision="street", mode="walk", api_key="test-key")
    assert "departureTime" not in calls[-1]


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
    commutes = [CommuteResult.model_validate(c) for c in envelope.result["commute_results"]]
    # 未指定交通方式：每間房源五種交通方式各一筆
    assert len(commutes) == 3 * 5
    assert {c.mode for c in commutes} == {"transit", "walk", "drive", "bicycle", "scooter"}
    assert all(c.status == "completed" for c in commutes)
    assert not any(field.endswith(".commute") for field in envelope.missing_fields)


def test_agent_queries_only_requested_mode(mock_routes):
    calls = mock_routes(ROUTE)
    listings = load("listings/processed/sample_listings_202609.json")[:2]
    envelope = analyze_cost_commute(
        listings, execution_id="RUN001", requirement_version=1, mode="walk", api_key="test-key",
    )
    assert [c["mode"] for c in envelope.result["commute_results"]] == ["walk", "walk"]
    assert [call["travelMode"] for call in calls] == ["WALK", "WALK"]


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
    # 沒有需求資料時視為未指定交通方式：2 間 × 5 種
    assert [c.status for c in updates["commute_results"]] == ["failed"] * 10
    assert updates["errors"][0] == "既有錯誤" and len(updates["errors"]) == 1 + 10

def test_routes_service_account_oauth(monkeypatch, tmp_path):
    credential_path = tmp_path / 'vertex.json'
    credential_path.write_text('{}', encoding='utf-8')
    monkeypatch.setattr(routes_tool, 'VERTEX_CREDENTIALS_PATH', credential_path)
    monkeypatch.delenv('GOOGLE_MAPS_API_KEY', raising=False)
    class Credentials:
        valid = False
        token = None
        project_id = 'test-project'
        quota_project_id = None
        def refresh(self, request):
            self.token = 'fake-token'
            self.valid = True
    credentials = Credentials()
    created = []
    def load(path, scopes):
        created.append((path, scopes))
        return credentials
    monkeypatch.setattr(routes_tool.service_account.Credentials, 'from_service_account_file', load)
    headers = []
    def post(url, body, request_headers, timeout):
        headers.append(request_headers)
        return ROUTE
    monkeypatch.setattr(routes_tool, '_post', post)
    for _ in range(2):
        result = routes_tool.query_commute('L1', address='臺北市文山區', precision='street')
        assert result.status == 'completed' and result.duration_minutes == 13
    assert len(created) == 1 and created[0][1] == [routes_tool.OAUTH_SCOPE]
    assert headers[0]['Authorization'] == 'Bearer fake-token'
    assert headers[0]['X-Goog-User-Project'] == 'test-project'
    assert 'X-Goog-Api-Key' not in headers[0]


def test_routes_api_key_takes_precedence(monkeypatch, tmp_path):
    path = tmp_path / 'vertex.json'
    path.write_text('{}', encoding='utf-8')
    monkeypatch.setattr(routes_tool, 'VERTEX_CREDENTIALS_PATH', path)
    monkeypatch.setenv('GOOGLE_MAPS_API_KEY', 'fake-key')
    monkeypatch.setattr(routes_tool, '_vertex_headers', lambda: pytest.fail('OAuth should not be used'))
    headers = []
    monkeypatch.setattr(routes_tool, '_post', lambda url, body, h, timeout: headers.append(h) or ROUTE)
    assert routes_tool.query_commute('L1', address='臺北市', precision='street').status == 'completed'
    assert headers[0]['X-Goog-Api-Key'] == 'fake-key'


def test_routes_oauth_failure_does_not_expose_secrets(monkeypatch, tmp_path):
    path = tmp_path / 'vertex.json'
    path.write_text('{}', encoding='utf-8')
    monkeypatch.setattr(routes_tool, 'VERTEX_CREDENTIALS_PATH', path)
    monkeypatch.delenv('GOOGLE_MAPS_API_KEY', raising=False)
    def fail():
        raise ValueError('secret-must-not-be-reported')
    monkeypatch.setattr(routes_tool, '_vertex_headers', fail)
    errors = []
    result = routes_tool.query_commute('L1', address='臺北市', precision='street', errors=errors)
    assert result.status == 'failed' and result.duration_minutes is None
    assert errors and 'secret-must-not-be-reported' not in errors[0]
