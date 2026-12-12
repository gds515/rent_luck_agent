"""
E3－Discovery Agent 測試

測試項目：
1. 測試 SQLite 資料庫是否能正確讀取房源資料。
2. 測試租金、地區、房型等條件是否能正確篩選房源。
3. 測試硬性條件是否確實排除不符合要求的房源。
4. 測試查詢結果是否包含正確的 listing_id 與房源資訊。
5. 測試房源資料缺少部分欄位時，是否能正確處理。
6. 測試沒有符合條件的房源時，是否回傳空結果與適當訊息。
7. 測試重複房源是否能正確辨識與處理。
8. 測試 Agent 輸出是否符合 Listing 的 Pydantic 資料模型。

待補強項目：
- 目前已涵蓋有符合房源、無符合房源及需求不足；其餘情境持續補齊 pytest 測試。
"""
from pathlib import Path

import pytest

from agents.discovery_agent import discover_listings
from scripts.import_listings import import_listings


def test_main_workflow_does_not_truncate_candidates_before_comparison(monkeypatch):
    from graph.workflow import discovery_node
    from schemas.listing import Listing
    from schemas.requirement import Requirement

    listings = [Listing(listing_id=f"L{i}", title=f"房源 {i}", source_type="open_dataset",
                        source_name="test", rent=10000) for i in range(15)]
    monkeypatch.setattr("agents.discovery_agent.query_listings", lambda *args, **kwargs: listings)
    state = {"execution_id": "test", "requirement_version": 1,
             "requirement": Requirement(requirement_id="R", raw_input="月租 15000 以下", rent_budget_max=15000),
             "agent_statuses": {}, "errors": []}
    result = discovery_node(state)
    assert {listing.listing_id for listing in result["listings"]} == {listing.listing_id for listing in listings}


@pytest.fixture
def listing_db(tmp_path):
    """每次使用獨立測試資料庫，不影響正式資料庫。"""
    project_root = Path(__file__).resolve().parents[1]
    sample_path = (
        project_root
        / "data/listings/processed/sample_listings_202609.json"
    )
    db_path = tmp_path / "listings.db"

    import_listings(sample_path, db_path=db_path)
    return db_path


@pytest.mark.parametrize(
    "rent_max, expected_ids",
    [
        (
            15000,
            {
                "OPEN-202609-21756608",
                "OPEN-202609-22048281",
            },
        ),
        (1, set()),
    ],
)
def test_discovery_returns_query_result(
    listing_db, rent_max, expected_ids
):
    envelope = discover_listings(
        {
            "requirement_id": "TEST-REQ001",
            "raw_input": "測試獨立套房租金篩選",
            "rent_budget_max": rent_max,
            "room_type": "independent_studio",
        },
        execution_id="TEST-RUN001",
        requirement_version=1,
        db_path=listing_db,
    )

    assert envelope.status == "completed"
    assert envelope.errors == []
    assert envelope.result is not None

    result = envelope.result
    assert result["matched_count"] == len(expected_ids)
    assert result["returned_count"] == len(expected_ids)
    assert len(result["listings"]) == len(expected_ids)
    assert {
        listing["listing_id"] for listing in result["listings"]
    } == expected_ids
    assert result["message"]


def test_discovery_reports_missing_requirement(listing_db):
    envelope = discover_listings(
        None,
        execution_id="TEST-RUN002",
        requirement_version=1,
        db_path=listing_db,
    )

    assert envelope.status == "needs_input"
    assert "requirement" in envelope.missing_fields
    assert envelope.result is not None
    assert envelope.result["listings"] == []
    assert envelope.result["message"]
