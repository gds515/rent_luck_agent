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
10. 使用 data/ 中的 Risk 案例，比對實際判斷與人工標註答案。（完成：25 筆，其中 R023–R025 取自 E3 真實資料）

其他：
- 「潛在風險提示」與「已確認的違法事項」要區分：說明與提問不得出現違法、詐騙等斷定用語。
- 否定詞（非頂加）、有條件價格（租補後、雙人）不造成誤判。
- 管理費、設備不列入缺漏檢查（政大周邊多為一般住宅；設備多在照片中）。
- E3 的房源格式（schemas/listing.py）可以直接輸入；E3 的真實資料全部能正常跑完。
- risk_level（整體風險等級）與 risk_score（風險總分）：每個案例都有人工計算的預期結果。
- LangGraph 節點 risk_node：能讀 State 裡的 Listing 物件，只回傳 risk_results，可與 Cost 平行執行。
"""
import json
from pathlib import Path

import pytest

from agents.risk_agent import QUESTION_TEMPLATES, compute_risk_level, risk_node, run_risk_agent
from schemas.risk import RiskFinding, RiskResult
from tools.risk_rules import load_rules

ROOT = Path(__file__).resolve().parent.parent
RISK_DIR = ROOT / "data" / "risks"
E3_REAL_LISTINGS = ROOT / "data" / "listings" / "processed" / "sample_listings_202609.json"
SAMPLE_LISTINGS = ROOT / "data" / "listings" / "sample_listings.json"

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


@pytest.fixture(autouse=True)
def no_real_gemini(monkeypatch):
    """確保測試不會呼叫真正的 Gemini（risk_node 預設會使用 Gemini）。"""
    monkeypatch.setenv("RISK_AGENT_USE_LLM", "0")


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
ROOM_TYPES = {
    "independent_studio", "shared_suite", "private_room_shared_bathroom",  # 雅房（E3 新增）
    "entire_home", "other", "unknown",
}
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
# 風險總分（risk_score）與整體風險等級（risk_level）
# 計分：high 3 分、medium 2 分、low 1 分，加總為 risk_score
#   有任何 high 或總分 ≥ 6 → high；總分 3～5 → medium；總分 0～2 → low
# 下表是人工計算的預期結果：(risk_level, risk_score)，註解為計算過程
# ---------------------------------------------------------------------------
EXPECTED_RISK = {
    "R001": ("medium", 4),  # 電費 2 + 水費 2 = 4
    "R002": ("low", 1),  # 寵物須議 1
    "R003": ("high", 3),  # 寵物矛盾（high）
    "R004": ("high", 3),  # 管理費矛盾（high）
    "R005": ("low", 2),  # 頂加 2
    "R006": ("low", 2),  # 無對外窗 2
    "R007": ("low", 2),  # 二房東 2
    "R008": ("low", 2),  # 電費 2
    "R009": ("low", 0),  # 無風險 0
    "R010": ("medium", 3),  # 押金 2 + 寵物未提供 1 = 3
    "R011": ("high", 3),  # 租金矛盾
    "R012": ("high", 3),  # 押金矛盾
    "R013": ("high", 3),  # 管理費矛盾
    "R014": ("low", 2),  # 費用另計 2
    "R015": ("low", 0),  # 無風險
    "R016": ("low", 0),  # 無風險
    "R017": ("low", 0),  # 無風險
    "R018": ("high", 6),  # 頂加 2 + 寵物須議 1 + 電費 2 + 坪數 1 = 6
    "R019": ("medium", 3),  # 寵物 1 + 坪數 1 + 房型 1 = 3
    "R020": ("high", 3),  # 寵物矛盾
    "R021": ("low", 2),  # 公電 2
    "R022": ("medium", 4),  # 電費 2 + 公電 2 = 4
    "R023": ("high", 7),  # 真實資料：電費 2 + 水費 2 + 寵物 1 + 押金 2 = 7
    "R024": ("medium", 5),  # 真實資料：電費 2 + 水費 2 + 寵物 1 = 5
    "R025": ("medium", 4),  # 真實資料：電費 2 + 水費 2 = 4
}


def test_every_case_has_expected_risk():
    assert set(EXPECTED_RISK) == {c["case_id"] for c in CASES}


@pytest.mark.parametrize("case", CASES, ids=[c["case_id"] for c in CASES])
def test_case_risk_level_and_score(case):
    result = run_risk_agent(case, RULES)
    assert (result.risk_level, result.risk_score) == EXPECTED_RISK[case["case_id"]]


def test_risk_score_matches_findings():
    """risk_score 一定等於各風險項目分數的加總。"""
    points = {"high": 3, "medium": 2, "low": 1}
    for case in CASES:
        result = run_risk_agent(case, RULES)
        assert result.risk_score == sum(points[f.severity] for f in result.findings)


def _findings(*severities):
    """測試用：產生指定嚴重度的風險項目。"""
    return [RiskFinding(type="missing_information", severity=s, field=f"f{i}", message="測試")
            for i, s in enumerate(severities)]


@pytest.mark.parametrize("severities, expected", [
    ((), "low"),                                   # 0 分
    (("low", "low"), "low"),                       # 2 分（low 的上限）
    (("medium",), "low"),                          # 2 分
    (("low", "low", "low"), "medium"),             # 3 分（medium 的下限）
    (("medium", "medium", "low"), "medium"),       # 5 分（medium 的上限）
    (("medium", "medium", "medium"), "high"),      # 6 分（high 的下限）
    (("high",), "high"),                           # 只要有 high 就是 high
])
def test_risk_level_boundaries(severities, expected):
    assert compute_risk_level(_findings(*severities)) == expected


# ---------------------------------------------------------------------------
# E3 真實資料：全部都能跑完、輸出符合 schema、不會出現原文類的風險
# ---------------------------------------------------------------------------
@pytest.mark.skipif(not E3_REAL_LISTINGS.exists(), reason="尚未取得 E3 的真實資料")
def test_e3_real_listings_run_without_error():
    listings = json.loads(E3_REAL_LISTINGS.read_text(encoding="utf-8"))
    assert listings
    text_based = {"rooftop_addition", "window", "sublease", "other_fees", "shared_electricity"}
    for listing in listings:
        result = run_risk_agent(listing, RULES)
        assert RiskResult.model_validate_json(result.model_dump_json()) == result
        assert result.risk_level in {"low", "medium", "high"}
        if listing["raw_text"] is None:
            assert not {f.field for f in result.findings} & text_based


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


# ---------------------------------------------------------------------------
# LangGraph 節點（給 E1 串接用）
# ---------------------------------------------------------------------------
def _listing_models():
    """讀取專案的房源範例，轉成 State 裡實際會出現的 Listing 物件。"""
    from schemas.listing import Listing
    data = json.loads(SAMPLE_LISTINGS.read_text(encoding="utf-8"))
    return [Listing.model_validate(item) for item in data]


def test_risk_node_reads_listing_models_and_returns_only_risk_results():
    listings = _listing_models()
    output = risk_node({"listings": listings})
    assert set(output) == {"risk_results"}          # 只更新自己負責的欄位
    results = output["risk_results"]
    assert [r.listing_id for r in results] == [x.listing_id for x in listings]
    assert all(isinstance(r, RiskResult) for r in results)


def test_risk_node_without_listings():
    assert risk_node({}) == {"risk_results": []}


def test_risk_node_runs_in_parallel_with_cost_in_langgraph():
    """用 E1 的 RentalState 建一個小流程，Risk 與假的 Cost 節點同時執行。"""
    from langgraph.graph import END, START, StateGraph

    from graph.state import RentalState

    def fake_cost_node(state):
        return {"cost_results": []}

    builder = StateGraph(RentalState)
    builder.add_node("cost_commute", fake_cost_node)
    builder.add_node("risk", risk_node)
    builder.add_edge(START, "cost_commute")
    builder.add_edge(START, "risk")
    builder.add_edge("cost_commute", END)
    builder.add_edge("risk", END)

    listings = _listing_models()
    result = builder.compile().invoke({"listings": listings})
    assert len(result["risk_results"]) == len(listings)