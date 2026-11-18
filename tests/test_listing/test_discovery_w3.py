"""E3 W3：條件篩選、排序、例外處理與介接測試。"""
import copy

import pytest

from agents.discovery_agent import discover_listings, discovery_node
from schemas.listing import Listing
from schemas.requirement import Requirement
from services.database import connect, upsert_listings


@pytest.fixture
def make_db(tmp_path):
    """每個案例都建立自己的合成房源資料庫。"""
    def create(*changes):
        records = []
        for index, change in enumerate(changes, 1):
            data = {
                "listing_id": f"W3-{index}",
                "title": "W3 合成測試房源",
                "source_type": "synthetic",
                "source_name": "W3 合成案例",
                "rent": 10000,
                "room_type": "independent_studio",
                "pet_policy": "allowed",
                "equipment": ["washing_machine"],
                "location": {
                    "city": "臺北市", "district": "文山區",
                    "address": None, "latitude": None, "longitude": None,
                    "location_precision": "district",
                },
            }
            data.update(change)
            records.append(Listing.model_validate(data))
        path = tmp_path / "w3.db"
        upsert_listings(records, [], path)
        return path
    return create


def run_agent(path, *, limit=10, **changes):
    """建立標準需求，呼叫待驗證的 Discovery Agent。"""
    requirement = {
        "requirement_id": "W3-REQ",
        "raw_input": "文山區獨立套房，一萬五以下",
        "rent_budget_max": 15000,
        "room_type": "independent_studio",
    }
    requirement.update(changes)
    return discover_listings(
        requirement, execution_id="W3-RUN", requirement_version=2,
        db_path=path, limit=limit,
    )


@pytest.mark.parametrize(
    "listing_change, requirement_change, expected, pending_field",
    [
        ({"pet_policy": "allowed"}, {"pet_requirement": "pets_allowed"}, "pass", None),
        ({"pet_policy": "not_allowed"}, {"pet_requirement": "pets_allowed"}, "fail", None),
        ({"pet_policy": "unknown"}, {"pet_requirement": "pets_allowed"}, "pending", "pet_policy"),
        ({"pet_policy": "negotiable"}, {"pet_requirement": "pets_allowed"}, "pending", "pet_policy"),
        ({"equipment": []}, {"must_have": ["washing_machine"]}, "pending", "equipment.washing_machine"),
        ({"equipment": []}, {"nice_to_have": ["washing_machine"]}, "pass", None),
        ({"rent": None}, {}, "pending", "rent"),
        ({"room_type": "unknown"}, {}, "pending", "room_type"),
        ({"rent": 16000}, {}, "fail", None),
        ({"availability_status": "confirmed_unavailable"}, {}, "fail", None),
        ({}, {"total_monthly_budget_max": 15000}, "pending", "total_monthly_cost"),
        ({}, {"commute_is_hard_constraint": True}, "pending", "commute"),
        ({"location": None}, {}, "pending", "location.city"),
    ],
)
def test_constraint_cases(make_db, listing_change, requirement_change, expected, pending_field):
    path = make_db(listing_change)
    envelope = run_agent(path, **requirement_change)
    result = envelope.result

    assert envelope.execution_id == "W3-RUN"
    assert envelope.requirement_version == 2
    assert result is not None
    assert result["message"]
    assert envelope.errors == []

    if expected == "fail":
        assert envelope.status == "completed"
        assert result["matched_count"] == 0
        assert result["listings"] == []
    else:
        assert result["matched_count"] == result["returned_count"] == 1
        assert result["constraint_status_by_listing"]["W3-1"] == expected
        assert Listing.model_validate(result["listings"][0]).listing_id == "W3-1"
        if expected == "pending":
            assert envelope.status == "partial"
            assert pending_field in result["pending_fields_by_listing"]["W3-1"]
            assert f"W3-1.{pending_field}" in envelope.missing_fields
        else:
            assert envelope.status == "completed"
            assert envelope.missing_fields == []


@pytest.mark.parametrize("last_rent, expected_id", [(11000, "W3-4"), (12000, "W3-3")])
def test_filter_sort_then_limit(make_db, last_rent, expected_id):
    path = make_db(
        {"rent": 6000, "pet_policy": "not_allowed"},
        {"rent": 7000, "pet_policy": "unknown"},
        {"rent": 12000, "pet_policy": "allowed"},
        {"rent": last_rent, "pet_policy": "allowed"},
    )
    envelope = run_agent(path, limit=1, pet_requirement="pets_allowed")
    result = envelope.result
    assert envelope.status == "completed"
    assert result["matched_count"] == 3
    assert result["returned_count"] == 1
    assert result["excluded_after_query"] == 1
    assert result["listings"][0]["listing_id"] == expected_id


@pytest.mark.parametrize("corrupt_count", [1, 2])
def test_corrupt_records(make_db, corrupt_count):
    path = make_db({}, {"rent": 11000})
    with connect(path) as db:
        for index in range(1, corrupt_count + 1):
            db.execute(
                "UPDATE listings SET payload_json = ? WHERE listing_id = ?",
                ("invalid-json", f"W3-{index}"),
            )
    envelope = run_agent(path)
    assert len(envelope.errors) == corrupt_count
    assert envelope.result["message"]
    if corrupt_count == 1:
        assert envelope.status == "partial"
        assert envelope.result["matched_count"] == 1
        assert envelope.result["listings"][0]["listing_id"] == "W3-2"
    else:
        assert envelope.status == "failed"
        assert envelope.result["listings"] == []


def test_missing_database(tmp_path):
    path = tmp_path / "missing.db"
    envelope = run_agent(path)
    assert envelope.status == "failed"
    assert envelope.errors
    assert not path.exists()


def test_requirement_needs_clarification(tmp_path):
    path = tmp_path / "unused.db"
    envelope = run_agent(
        path, missing_required_fields=["rent_budget_max"],
        clarification_questions=["請問租金上限是多少？"],
    )
    assert envelope.status == "needs_input"
    assert envelope.missing_fields == ["rent_budget_max"]
    assert envelope.result["clarification_questions"] == ["請問租金上限是多少？"]
    assert envelope.result["listings"] == []
    assert not path.exists()


@pytest.mark.parametrize("limit", [0, -1])
def test_invalid_limit(tmp_path, limit):
    envelope = run_agent(tmp_path / "unused.db", limit=limit)
    assert envelope.status == "failed"
    assert envelope.errors


@pytest.mark.parametrize("mode", ["completed", "partial", "needs_input", "failed"])
def test_e1_node_adapter(make_db, tmp_path, mode):
    path = make_db({"pet_policy": "unknown" if mode == "partial" else "allowed"})
    requirement = Requirement(
        requirement_id="NODE-REQ", raw_input="一定要能養寵物",
        pet_requirement="pets_allowed",
    )
    if mode == "needs_input":
        requirement = None
    if mode == "failed":
        path = tmp_path / "missing.db"
    state = {
        "execution_id": "NODE-RUN", "requirement_version": 2,
        "raw_input": "保留原始需求", "requirement": requirement,
        "workflow_status": "running", "errors": ["既有訊息"],
    }
    before = copy.deepcopy(state)
    updates = discovery_node(state, db_path=path)
    merged = {**state, **updates}

    assert state == before
    assert merged["execution_id"] == "NODE-RUN"
    assert merged["requirement_version"] == 2
    assert merged["raw_input"] == "保留原始需求"
    assert updates["current_agent"] == "discovery"
    assert updates["errors"][0] == "既有訊息"
    assert all(isinstance(item, Listing) for item in updates["listings"])
    if mode in {"completed", "partial"}:
        assert len(updates["listings"]) == 1
    else:
        assert updates["listings"] == []
    if mode == "completed":
        assert merged["workflow_status"] == "running"
    else:
        assert merged["workflow_status"] == mode
    if mode == "needs_input":
        assert updates["clarification_questions"]
    if mode == "failed":
        assert len(updates["errors"]) == 2
