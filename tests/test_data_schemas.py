
"""All JSON examples use Pydantic models in schemas/ (no json_schemas folder)."""

import pytest
from pydantic import ValidationError

import validate_examples
from schemas.cost_commute import CostCasesRecord


def test_all_data_files_match_schema():
    """
    測試項目：
    1. 驗證 data/ 中所有 JSON 範例符合對應的 Pydantic Schema。
    """
    assert validate_examples.main() == 0


def test_negative_rent_is_rejected():
    """
    測試項目：
    1. 驗證租金不能為負數。
    2. 確認不合法資料會觸發 Pydantic ValidationError。
    """
    sample = {
        "case_id": "NEG",
        "listing_id": "NEG",
        "rent": -1,
        "management_fee": 0,
        "deposit": 0,
        "electricity_fee": None,
        "water_fee": None,
        "transportation_cost": None,
    }

    with pytest.raises(ValidationError):
        CostCasesRecord.model_validate(sample)


def test_fixtures_match_agent_models():
    """
    測試項目：
    1. 範例資料也要能通過 Agent 實際使用的 Pydantic Model，避免兩邊欄位對不上。
    """
    import json
    from pathlib import Path

    from schemas.common import AgentEnvelope
    from schemas.listing import Listing
    from schemas.requirement import Requirement

    data = Path(__file__).resolve().parent.parent / "data"
    envelope = json.loads((data / "evaluation/agent_envelope_example.json").read_text(encoding="utf-8"))
    state = json.loads((data / "evaluation/shared_state_example.json").read_text(encoding="utf-8"))
    listings = json.loads((data / "listings/sample_listings.json").read_text(encoding="utf-8"))

    AgentEnvelope.model_validate(envelope)
    Requirement.model_validate(envelope["result"])
    Requirement.model_validate(state["requirement"])
    for listing in listings + state["listings"]:
        Listing.model_validate(listing)


@pytest.mark.parametrize("field, bad_value", [
    ("expected_status", "ok"),
    ("mode", "bus"),
    ("origin_precision", "invalid_precision"),
])
def test_commute_case_rejects_unknown_values(field, bad_value):
    """
    測試項目：
    1. 只能填允許清單裡的值，打錯字或用錯名稱要被擋下來。
    """
    from schemas.cost_commute import CommuteCasesRecord

    sample = {
        "case_id": "T999",
        "listing_id": "L001",
        "origin": None,
        "origin_precision": "unknown",
        "destination": "NCCU",
        "mode": "transit",
        "departure_time": "2026-10-26T08:00:00+08:00",
        "expected_status": "insufficient_address",
        "expected_is_approximate": False,
    }
    CommuteCasesRecord.model_validate(sample)

    with pytest.raises(ValidationError):
        CommuteCasesRecord.model_validate({**sample, field: bad_value})


def test_commute_result_accepts_no_route():
    """
    測試項目：
    1. Agent 輸出的通勤狀態要能表示「沒有路線」。
    """
    from schemas.cost_commute import CommuteResult

    CommuteResult(listing_id="L001", status="no_route")
