"""
E5 - Risk Agent Tests

測試項目：
1. 測試是否能辨識頂樓加蓋、無窗、分租等潛在租屋風險。
2. 測試房源資訊缺漏時，是否能正確標示缺漏欄位。
3. 測試房源描述與結構化欄位矛盾時，是否能正確辨識。
4. 測試押金、電費及其他費用資訊不明確時，是否提出提醒。
5. 測試市場價格異常判斷是否符合預先定義的比較規則。
6. 測試市場參考資料不足時，是否避免直接判定價格異常。
7. 測試正常房源是否不會被錯誤標記為高風險。
8. 測試每項風險是否包含正確的類別、原因及提醒內容。
9. 測試 Agent 輸出是否符合 Risk Pydantic Schema。
10. 使用 data/ 中的 Risk 案例，比對實際判斷與人工標註答案。

TODO:
- E5 完成 Risk Agent 後補上 pytest 測試。
- 測試應區分「潛在風險提示」與「已確認的違法事項」。
"""
"""
E5 - Risk Agent Tests

測試項目（組長原本列的 10 項，括號內為目前狀態）：
1. 測試是否能辨識頂樓加蓋、無窗、分租等潛在租屋風險。（完成：R005–R007、否定詞測試）
2. 測試房源資訊缺漏時，是否能正確標示缺漏欄位。（完成：R001、R008、R010、R019）
3. 測試房源描述與結構化欄位矛盾時，是否能正確辨識。（完成：R003、R004、R011–R013、R020）
4. 測試押金、電費及其他費用資訊不明確時，是否提出提醒。（完成：R014、R021、R022）
5. 測試市場價格異常判斷是否符合預先定義的比較規則。（待做：等 E3 市場參考資料與 risk schema 確認）
6. 測試市場參考資料不足時，是否避免直接判定價格異常。（待做：同上）
7. 測試正常房源是否不會被錯誤標記為高風險。（完成：R009、R015–R017）
8. 測試每項風險是否包含正確的類別、原因及提醒內容。（完成）
9. 測試 Agent 輸出是否符合 Risk Pydantic Schema。（完成）
10. 使用 data/ 中的 Risk 案例，比對實際判斷與人工標註答案。（完成：22 筆）

其他：
- 「潛在風險提示」與「已確認的違法事項」要區分：說明與提問不得出現違法、詐騙等斷定用語。
- 否定詞（非頂加）、有條件價格（租補後、雙人）不造成誤判。
- 管理費、設備不列入缺漏檢查（政大周邊多為一般住宅；設備多在照片中）。
- E3 的房源格式（schemas/listing.py）可以直接輸入。
"""
import json
from pathlib import Path

import pytest

from agents.risk_agent import QUESTION_TEMPLATES, run_risk_agent
from schemas.risk import RiskResult
from tools.risk_rules import load_rules

RISK_DIR = Path(__file__).resolve().parent.parent / "data" / "risks"

# 每個案例都必須有的欄位（風險檢查的必要欄位）
REQUIRED_FIELDS = {
    "rent", "management_fee", "deposit", "electricity_fee", "water_fee",
    "pet_policy", "size_ping", "room_type", "address",
}


def _load(name):
    with open(RISK_DIR / name, encoding="utf-8") as f:
        return json.load(f)


CASES = _load("risk_cases.json")
GROUND_TRUTH = {g["case_id"]: g for g in _load("risk_ground_truth.json")}
RULES = load_rules()


def _listing(raw_text, **fields):
    """測試用：建立一筆欄位完整、沒有風險的房源，再用 fields 覆蓋要測的欄位。"""
    base = {
        "rent": 12000, "management_fee": 0, "deposit": 24000, "electricity_fee": 5,
        "water_fee": 200, "pet_policy": "not_allowed", "size_ping": 7,
        "room_type": "independent_studio", "address": "台北市文山區指南路二段",
    }
    base.update(fields)
    return {"listing_id": "TEST", "title": "測試套房", "raw_text": raw_text, "fields": base}


def _fields_found(listing):
    return {f.field for f in run_risk_agent(listing, RULES).findings}


# ---------------------------------------------------------------------------
# 1. 案例與標準答案
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("case", CASES, ids=[c["case_id"] for c in CASES])
def test_case_matches_ground_truth(case):
    expected = GROUND_TRUTH[case["case_id"]]
    result = run_risk_agent(case, RULES)

    assert result.listing_id == case["listing_id"]
    assert {f.type for f in result.findings} == set(expected["expected_types"])
    assert {f.field for f in result.findings} == set(expected["expected_fields"])
    assert bool(result.verification_questions) == bool(expected["verification_questions"])


def test_every_case_has_ground_truth():
    assert {c["case_id"] for c in CASES} == set(GROUND_TRUTH)


@pytest.mark.parametrize("case", CASES, ids=[c["case_id"] for c in CASES])
def test_case_has_all_required_fields(case):
    assert set(case["fields"]) == REQUIRED_FIELDS


# schemas/base.py 的 RoomType 允許的值
ROOM_TYPES = {"independent_studio", "shared_suite", "entire_home", "other", "unknown"}
PET_POLICIES = {"allowed", "not_allowed", "negotiable", "unknown"}


@pytest.mark.parametrize("case", CASES, ids=[c["case_id"] for c in CASES])
def test_case_enum_values_match_listing_schema(case):
    assert case["fields"]["room_type"] in ROOM_TYPES
    assert case["fields"]["pet_policy"] in PET_POLICIES


def test_every_rule_field_has_question_template():
    assert {r.field for r in RULES} <= set(QUESTION_TEMPLATES)


# ---------------------------------------------------------------------------
# 組長清單第 7、8、9 項＋「潛在風險 vs 違法」
# ---------------------------------------------------------------------------
NORMAL_CASES = [c for c in CASES if not GROUND_TRUTH[c["case_id"]]["expected_types"]]


@pytest.mark.parametrize("case", NORMAL_CASES, ids=[c["case_id"] for c in NORMAL_CASES])
def test_normal_listing_has_no_high_risk(case):
    """第 7 項：正常房源不會被標成高風險（也不應有任何風險）。"""
    findings = run_risk_agent(case, RULES).findings
    assert all(f.severity != "high" for f in findings)
    assert findings == []


@pytest.mark.parametrize("case", CASES, ids=[c["case_id"] for c in CASES])
def test_each_finding_has_type_reason_and_question(case):
    """第 8 項：每個風險都有類別、原因（message）和對應的提醒問題。"""
    result = run_risk_agent(case, RULES)
    assert len(result.verification_questions) == len(result.findings)
    for finding in result.findings:
        assert finding.type in {"missing_information", "needs_confirmation", "inconsistency"}
        assert finding.message.strip()


@pytest.mark.parametrize("case", CASES, ids=[c["case_id"] for c in CASES])
def test_output_matches_risk_schema(case):
    """第 9 項：輸出是 RiskResult，轉成 JSON 再讀回來仍然通過 Pydantic 驗證。"""
    result = run_risk_agent(case, RULES)
    assert isinstance(result, RiskResult)
    assert RiskResult.model_validate_json(result.model_dump_json()) == result


ACCUSING_WORDS = ("違法", "非法", "詐騙", "違建", "危險")


@pytest.mark.parametrize("case", CASES, ids=[c["case_id"] for c in CASES])
def test_wording_is_potential_risk_not_accusation(case):
    """只提示需確認的資訊，不斷定違法、詐騙或房屋安全（手冊 7.5）。"""
    result = run_risk_agent(case, RULES)
    texts = [f.message for f in result.findings] + result.verification_questions
    for text in texts:
        assert not any(word in text for word in ACCUSING_WORDS), text


# ---------------------------------------------------------------------------
# 2. 矛盾與嚴重度
# ---------------------------------------------------------------------------
def test_inconsistency_has_evidence_and_is_high():
    for case in CASES:
        for finding in run_risk_agent(case, RULES).findings:
            if finding.type == "inconsistency":
                assert finding.evidence, f"{case['case_id']} 的矛盾沒有證據"
                assert finding.severity == "high"


def test_low_importance_fields_are_low_severity():
    case = next(c for c in CASES if c["case_id"] == "R019")
    severities = {f.severity for f in run_risk_agent(case, RULES).findings}
    assert severities == {"low"}


def test_missing_rent_is_high():
    result = run_risk_agent(_listing(None, rent=None), RULES)
    assert [(f.field, f.severity) for f in result.findings] == [("rent", "high")]


# ---------------------------------------------------------------------------
# 3. 沒有原文
# ---------------------------------------------------------------------------
def test_no_raw_text_means_no_text_based_findings():
    listing = _listing(None, management_fee=1000, pet_policy="allowed")
    listing["title"] = "可養寵物套房"
    assert _fields_found(listing) == set()


def test_complete_listing_without_raw_text_has_no_risk():
    assert _fields_found(_listing(None)) == set()


# ---------------------------------------------------------------------------
# 4. 否定詞
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    "非頂加，月租12000元",
    "本物件不是頂樓加蓋",
    "不屬於頂加",
    "屋主直租，並非二房東",
    "並非無對外窗",
])
def test_negated_keywords_are_ignored(text):
    assert _fields_found(_listing(text)) == set()


@pytest.mark.parametrize("text, field", [
    ("不錯的頂加套房", "rooftop_addition"),
    ("採光不佳，無對外窗", "window"),
    ("非屋主，本人為二房東", "sublease"),
])
def test_affirmed_keywords_are_found(text, field):
    assert field in _fields_found(_listing(text))


# ---------------------------------------------------------------------------
# 5. 數字矛盾、費用、補貼
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("text, rent, expected", [
    ("月租1.2萬", 12000, set()),
    ("月租 12,000 元", 12000, set()),
    ("租金：13000元", 12000, {"rent"}),
    ("可申請租金補貼3000元", 12000, set()),
])
def test_rent_text_mismatch(text, rent, expected):
    assert _fields_found(_listing(text, rent=rent)) == expected


def test_free_management_fee_but_field_charged():
    assert _fields_found(_listing("免管理費", management_fee=800)) == {"management_fee"}


def test_fee_not_included_is_not_inconsistency():
    assert _fields_found(_listing("租金不含管理費", management_fee=1000)) == set()


def test_deposit_amount_in_text():
    assert _fields_found(_listing("押金30000元", deposit=24000)) == {"deposit"}


@pytest.mark.parametrize("text, rent", [
    ("單人月租10000元，（雙人）月租12000元", 10000),   # 欄位是單人價
    ("單人月租10000元，（雙人）月租12000元", 12000),   # 欄位是雙人價
    ("月租10000元，租補後8000元", 8000),              # 欄位記成租補後價格
    ("月租租補後8000", 10000),                        # 只有有條件價格 → 無法判斷
    ("（雙人）月租12000元", 10000),                   # 只有雙人價 → 無法判斷
])
def test_conditional_prices_are_not_inconsistency(text, rent):
    assert _fields_found(_listing(text, rent=rent)) == set()


def test_plain_price_still_checked_when_conditional_price_present():
    text = "單人月租10000元，租補後8000元"
    assert _fields_found(_listing(text, rent=11000)) == {"rent"}


@pytest.mark.parametrize("text, expected", [
    ("另需分攤公共電費", {"shared_electricity"}),
    ("公電依人數平分", {"shared_electricity"}),
    ("無公共電費，獨立電表", set()),
    ("沒有公電分攤", set()),
])
def test_shared_electricity(text, expected):
    assert _fields_found(_listing(text)) == expected


def test_management_fee_and_equipment_are_not_required():
    listing = _listing("月租12000元", management_fee=None)
    listing["fields"]["equipment"] = []
    assert _fields_found(listing) == set()


def test_pet_negotiable_is_low():
    result = run_risk_agent(_listing("寵物須議", pet_policy="negotiable"), RULES)
    assert [(f.field, f.severity) for f in result.findings] == [("pet_policy", "low")]


# ---------------------------------------------------------------------------
# 6. E3 的房源格式（schemas/listing.py 的 Listing）
# ---------------------------------------------------------------------------
E3_SAMPLES = [
    {
        "listing_id": "L001", "source_record_id": None, "title": "示範：文山區獨立套房",
        "source_type": "synthetic", "source_name": "教學合成資料", "source_url": None,
        "source_date": "2026-10-22", "availability_status": "unknown",
        "location": {"city": "臺北市", "district": "文山區", "address": None,
                     "latitude": None, "longitude": None, "location_precision": "district"},
        "rent": 15000, "management_fee": 1000, "deposit": 30000, "size_ping": 8.0,
        "room_type": "independent_studio", "pet_policy": "negotiable",
        "equipment": ["washing_machine"], "electricity_fee": None, "water_fee": None,
        "raw_text": "示範套房，月租15000，管理費1000，寵物須議。",
        "missing_fields": ["location.address", "electricity_fee", "water_fee"],
    },
    {
        "listing_id": "L002", "source_record_id": None, "title": "示範：文山區雅房",
        "source_type": "synthetic", "source_name": "教學合成資料", "source_url": None,
        "source_date": "2026-10-22", "availability_status": "unknown",
        "location": {"city": "臺北市", "district": "文山區", "address": None,
                     "latitude": None, "longitude": None, "location_precision": "district"},
        "rent": 12000, "management_fee": 0, "deposit": 24000, "size_ping": 6.0,
        "room_type": "shared_suite", "pet_policy": "not_allowed", "equipment": [],
        "electricity_fee": 800, "water_fee": 200,
        "raw_text": "雅房12000，管理費0，禁止寵物。", "missing_fields": ["location.address"],
    },
]


def test_e3_sample_listings():
    """E3 的 sample_listings.json 範例可以直接丟給 Risk Agent。"""
    l001, l002 = (run_risk_agent(x, RULES) for x in E3_SAMPLES)
    assert {f.field for f in l001.findings} == {"pet_policy", "electricity_fee", "water_fee"}
    assert l002.findings == []
