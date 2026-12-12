import pytest

from agents.discovery_agent import check_constraints
from agents.requirement_agent import build_requirement
from schemas.listing import Listing
from schemas.nested import Requirementgroundtruthrecordexpected
from schemas.requirement import Requirement
from tools.rent_bounds import parse_rent_bounds


@pytest.mark.parametrize(("text", "expected"), [
    ("月租 12,000 到 18,000 元", {"rent_budget_min": 12000, "rent_budget_max": 18000}),
    ("找月租金8000~10000的獨立套房", {"rent_budget_min": 8000, "rent_budget_max": 10000}),
    ("房租一萬到一萬五", {"rent_budget_min": 10000, "rent_budget_max": 15000}),
    ("月租至少 12000 元", {"rent_budget_min": 12000}),
    ("租金 15k 以下", {"rent_budget_max": 15000}),
    ("房租一萬以上\n上限 18000", {"rent_budget_min": 10000, "rent_budget_max": 18000}),
    ("通勤 20 分鐘，8 坪", {}),
    ("希望至少8坪，通勤最多20分鐘", {}),
    ("希望 8～10 坪", {}),
    ("房租超過10000元", {"rent_budget_min": 10001}),
    ("含水電總支出 18000 以下", {}),
])
def test_offline_rent_bounds(text, expected):
    assert parse_rent_bounds(text) == expected


def test_range_filters_known_rents_and_keeps_unknown():
    req = Requirement(requirement_id="R", raw_input="", rent_budget_min=10000, rent_budget_max=15000)
    def check(rent):
        listing = Listing(listing_id="L", title="房源", source_type="open_dataset", source_name="test", rent=rent)
        return check_constraints(listing, req, city="臺北市", district="文山區")
    assert check(9999)[0] == "fail"
    assert check(10000)[0] != "fail"
    assert check(15000)[0] != "fail"
    assert check(15001)[0] == "fail"
    assert "rent" in check(None)[1]


def test_structured_range_and_contradiction():
    data = dict(rent_budget_min=12000, rent_budget_max=18000, total_monthly_budget_max=None, room_type=None,
                pet_requirement=None, commute_max_minutes=None, commute_is_hard_constraint=False,
                transport_mode=None, destination=None, preferred_areas=[], must_have=[], nice_to_have=[],
                missing_required_fields=[], clarification_questions=[])
    req, _ = build_requirement("", "R", Requirementgroundtruthrecordexpected(**data))
    assert (req.rent_budget_min, req.rent_budget_max) == (12000, 18000)
    data.update(rent_budget_min=20000)
    req, _ = build_requirement("", "R", Requirementgroundtruthrecordexpected(**data))
    assert req.clarification_questions
