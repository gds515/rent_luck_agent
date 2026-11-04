"""
E2 - Requirement Agent Tests

測試項目：
1. 測試自然語言租屋需求是否能正確解析為結構化資料。
2. 測試租金預算、地區、房型、坪數等條件是否正確擷取。
3. 測試 Hard Constraints（必要條件）與 Soft Preferences（偏好條件）是否正確分類。
4. 測試缺少必要資訊時，是否能辨識缺漏欄位並提出澄清問題。
5. 測試模糊或矛盾的租屋需求是否能正確處理。
6. 測試 Agent 輸出是否符合 Requirement Pydantic Schema。
7. 使用 data/ 中的需求案例，比對實際解析結果與人工標註答案。

W2：以下測試用假的 Gemini 回傳（fake extractor），只測 Python 的整理規則和共用外殼，不呼叫 API。
TODO（W3）：補上真正呼叫 Gemini、比對全部案例標準答案的測試。
"""
import json
from pathlib import Path

import pytest

from agents.requirement_agent import (
    build_requirement,
    compare_with_ground_truth,
    parse_requirement,
    run,
)
from schemas.common import AgentEnvelope, AgentInput
from schemas.nested import Requirementgroundtruthrecordexpected as ExtractedRequirement
from schemas.requirement import Requirement

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "requirements"
CASES = json.loads((DATA_DIR / "requirement_cases.json").read_text(encoding="utf-8"))
TRUTH = {
    t["case_id"]: t["expected"]
    for t in json.loads((DATA_DIR / "requirement_ground_truth.json").read_text(encoding="utf-8"))
}


def extracted(**overrides) -> ExtractedRequirement:
    """一份「Gemini 回傳」的預設值，只改需要的欄位。"""
    base = {
        "rent_budget_max": 15000, "total_monthly_budget_max": None, "room_type": None,
        "pet_requirement": None, "commute_max_minutes": None, "commute_is_hard_constraint": False,
        "transport_mode": None, "destination": None, "must_have": [], "nice_to_have": [],
        "missing_required_fields": [], "clarification_questions": [],
    }
    return ExtractedRequirement(**(base | overrides))


def build(**overrides) -> Requirement:
    return build_requirement("測試句子", "REQ_TEST", extracted(**overrides))[0]


# ---- 標準答案本身和 Python 規則一致 ----

@pytest.mark.parametrize("case", CASES, ids=lambda c: c["case_id"])
def test_ground_truth_passes_through_rules(case):
    """把標準答案當成 Gemini 的回傳，整理後應該還是標準答案。"""
    expected = TRUTH[case["case_id"]]
    requirement = build_requirement(case["raw_input"], case["case_id"], ExtractedRequirement(**expected))[0]
    assert compare_with_ground_truth(requirement, expected) == []


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["case_id"])
def test_missing_fields_recomputed_even_if_gemini_forgets(case):
    """Gemini 沒填缺漏欄位和缺漏追問時，Python 也要自己補上。"""
    expected = TRUTH[case["case_id"]]
    forgetful = ExtractedRequirement(**(expected | {"missing_required_fields": [], "clarification_questions": []}))
    requirement = build_requirement(case["raw_input"], case["case_id"], forgetful)[0]
    assert requirement.missing_required_fields == expected["missing_required_fields"]
    if expected["missing_required_fields"]:
        assert requirement.clarification_questions


# ---- 必填欄位（標註規則 §3、§6） ----

def test_no_budget_asks_for_rent_budget():
    requirement = build(rent_budget_max=None)
    assert requirement.missing_required_fields == ["rent_budget_max"]
    assert requirement.clarification_questions == ["請問每月房租預算上限是多少？"]


def test_total_budget_alone_is_enough():
    requirement = build(rent_budget_max=None, total_monthly_budget_max=18000)
    assert requirement.missing_required_fields == []
    assert requirement.clarification_questions == []


def test_commute_without_destination_asks_destination():
    requirement = build(commute_max_minutes=25)
    assert requirement.missing_required_fields == ["destination"]
    assert requirement.clarification_questions == ["請問通勤的目的地是哪裡？"]


def test_contradiction_question_comes_first_and_is_not_duplicated():
    """Q032：矛盾追問已經在問預算，就不再補一題預算追問。"""
    question = "您提到房租最多一萬，但最低也要一萬二，請問房租預算上限是多少？"
    requirement = build(rent_budget_max=None, clarification_questions=[question])
    assert requirement.missing_required_fields == ["rent_budget_max"]
    assert requirement.clarification_questions == [question]


def test_contradiction_then_missing_order():
    """Q033：先問矛盾，再問缺漏。"""
    pet_question = "您提到沒有養寵物，但又需要可以養貓，請問是否需要可養寵物的房源？"
    requirement = build(rent_budget_max=None, pet_requirement="unknown", clarification_questions=[pet_question])
    assert requirement.clarification_questions == [pet_question, "請問每月房租預算上限是多少？"]


# ---- 必要／偏好條件整理（標註規則 §4、§5） ----

def test_item_in_both_lists_stays_must_have():
    requirement = build(must_have=["air_conditioner"], nice_to_have=["air_conditioner", "elevator"])
    assert requirement.must_have == ["air_conditioner"]
    assert requirement.nice_to_have == ["elevator"]


def test_duplicates_removed():
    requirement = build(must_have=["washing_machine", "washing_machine"])
    assert requirement.must_have == ["washing_machine"]


def test_chinese_terms_mapped_to_codes():
    """Gemini 把清單裡的條件寫成中文時，轉回英文代號，不算無法對應。"""
    requirement, warnings = build_requirement(
        "測試句子", "REQ_TEST", extracted(must_have=["冷氣", "air_conditioner"], nice_to_have=["洗衣機"])
    )
    assert requirement.must_have == ["air_conditioner"]
    assert requirement.nice_to_have == ["washing_machine"]
    assert warnings == []


def test_unsupported_conditions_dropped_with_warning():
    """Q045：停車位、頂加、網路不在清單裡 → 不放進條件，但留下警告，不會默默消失。"""
    requirement, warnings = build_requirement(
        "測試句子", "REQ_TEST",
        extracted(must_have=["停車位", "不要頂樓加蓋", "網路"], nice_to_have=["木柵一帶"]),
    )
    assert requirement.must_have == []
    assert requirement.nice_to_have == []
    assert warnings == ["無法對應的條件已略過：停車位、不要頂樓加蓋、網路、木柵一帶"]


@pytest.mark.parametrize("pet_requirement", ["none", "unknown", None])
def test_pet_not_a_condition_when_not_needed(pet_requirement):
    requirement = build(pet_requirement=pet_requirement, must_have=["cats_allowed"], nice_to_have=["pets_allowed"])
    assert requirement.must_have == []
    assert requirement.nice_to_have == []


def test_pet_preference_kept_as_nice_to_have():
    """Q012：最好可以養貓 → pet_requirement 有值，但只放在 nice_to_have。"""
    requirement = build(pet_requirement="cats_allowed", nice_to_have=["cats_allowed"])
    assert requirement.must_have == []
    assert requirement.nice_to_have == ["cats_allowed"]


# ---- Agent 入口與共用外殼 ----

def make_input(**payload) -> AgentInput:
    return AgentInput(execution_id="RUN_TEST", requirement_version=1, payload=payload)


def test_run_completed_envelope():
    envelope = run(make_input(raw_input="房租一萬五以下", requirement_id="REQ001"), extractor=lambda _: extracted())
    assert isinstance(envelope, AgentEnvelope)
    assert envelope.agent == "requirement"
    assert envelope.status == "completed"
    assert envelope.missing_fields == []
    requirement = Requirement(**envelope.result)
    assert requirement.requirement_id == "REQ001"
    assert requirement.raw_input == "房租一萬五以下"


def test_run_puts_warning_in_errors_but_stays_completed():
    envelope = run(make_input(raw_input="租金一萬六以下，有停車位"), extractor=lambda _: extracted(must_have=["停車位"]))
    assert envelope.status == "completed"
    assert envelope.errors == ["無法對應的條件已略過：停車位"]


def test_run_needs_input_when_budget_missing():
    envelope = run(make_input(raw_input="幫我找房子"), extractor=lambda _: extracted(rent_budget_max=None))
    assert envelope.status == "needs_input"
    assert envelope.missing_fields == ["rent_budget_max"]
    assert envelope.result["clarification_questions"]


def test_run_without_raw_input():
    envelope = run(make_input(), extractor=lambda _: pytest.fail("不應該呼叫 Gemini"))
    assert envelope.status == "needs_input"
    assert envelope.missing_fields == ["raw_input"]
    assert envelope.result is None


def test_run_failed_when_gemini_errors():
    def broken(_):
        raise RuntimeError("429 RESOURCE_EXHAUSTED")

    envelope = run(make_input(raw_input="房租一萬五以下"), extractor=broken)
    assert envelope.status == "failed"
    assert envelope.result is None
    assert "429" in envelope.errors[0]


def test_parse_requirement_uses_given_extractor():
    requirement = parse_requirement("房租一萬五以下", extractor=lambda _: extracted())
    assert requirement.rent_budget_max == 15000
