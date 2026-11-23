"""
E5 - Risk Agent × Gemini 測試（全部使用假的 Gemini，不呼叫真正的 API、不花額度）

測試項目：
B. 原文語意檢查
  1. Gemini 找到規則漏掉的風險時會加入，嚴重度依 risk_rules.json，說明標示【AI 語意檢查】
  2. 證據沒有出現在原文中（Gemini 編造）→ 不採用
  3. 沒有原文時不呼叫 Gemini
  4. 說明含「違法、詐騙」等斷定用語 → 改用規則的說明
  5. Gemini 找到更重要的類型（矛盾）可取代規則的缺漏；不能把規則的矛盾降級
  6. Gemini 失敗 → 結果與只用規則相同
C. 個人化建議提問
  7. 題數正確時採用 Gemini 的問題，並把使用者需求提供給 Gemini
  8. 題數不符、含斷定用語、Gemini 失敗 → 使用模板問題
其他
  9. risk_node 會把 State 裡的需求與 Gemini 交給 Agent；RISK_AGENT_USE_LLM=0 時不使用 Gemini
"""
import pytest

from agents.risk_agent import get_llm_or_none, risk_node, run_risk_agent
from schemas.risk import RiskResult
from tools.risk_llm import LLM_TAG, LLMQuestions, LLMRiskCheck, LLMRiskItem
from tools.risk_rules import load_rules

RULES = load_rules()


@pytest.fixture(autouse=True)
def no_real_gemini(monkeypatch):
    """確保測試不會呼叫真正的 Gemini。"""
    monkeypatch.setenv("RISK_AGENT_USE_LLM", "0")


class FakeLLM:
    """假的 Gemini：依回傳格式（LLMRiskCheck／LLMQuestions）回傳事先準備好的答案或錯誤。"""

    def __init__(self, check=None, questions=None):
        self.responses = {"LLMRiskCheck": check, "LLMQuestions": questions}
        self.calls = []

    def with_structured_output(self, schema):
        fake = self

        class Runner:
            def invoke(self, messages):
                fake.calls.append((schema.__name__, messages))
                response = fake.responses[schema.__name__]
                if isinstance(response, Exception):
                    raise response
                if response is None:
                    raise RuntimeError("假的 Gemini 沒有準備這個回答")
                return response

        return Runner()

    def called(self, schema_name):
        return [messages for name, messages in self.calls if name == schema_name]


def _listing(raw_text, title="測試套房", **fields):
    base = {
        "rent": 12000, "management_fee": 0, "deposit": 24000, "electricity_fee": 5,
        "water_fee": 200, "pet_policy": "not_allowed", "size_ping": 7,
        "room_type": "independent_studio", "address": "台北市文山區指南路二段",
    }
    base.update(fields)
    return {"listing_id": "TEST", "title": title, "raw_text": raw_text, "fields": base}


def _check(*items):
    return LLMRiskCheck(items=[LLMRiskItem(**item) for item in items])


# ---------------------------------------------------------------------------
# B. 原文語意檢查
# ---------------------------------------------------------------------------
ROOF_TEXT = "雖然在頂樓，但這間是屋頂增建的小屋，月租12000元。"
ROOF_ITEM = {"field": "rooftop_addition", "type": "needs_confirmation",
             "evidence": "屋頂增建的小屋", "description": "房間為屋頂增建，需確認居住條件"}


def test_rules_alone_miss_this_wording():
    """前提：「屋頂增建」不在規則的關鍵字裡，只用規則抓不到。"""
    assert run_risk_agent(_listing(ROOF_TEXT), RULES).findings == []


def test_gemini_adds_missed_risk_with_rule_severity():
    llm = FakeLLM(check=_check(ROOF_ITEM), questions=LLMQuestions(questions=["請問是屋頂增建嗎？"]))
    result = run_risk_agent(_listing(ROOF_TEXT), RULES, llm=llm)

    assert [(f.field, f.type, f.severity) for f in result.findings] == [
        ("rooftop_addition", "needs_confirmation", "medium")  # 嚴重度來自 risk_rules.json
    ]
    finding = result.findings[0]
    assert finding.message.startswith(LLM_TAG)
    assert finding.evidence == "屋頂增建的小屋"
    assert result.risk_score == 2
    assert RiskResult.model_validate_json(result.model_dump_json()) == result


def test_fabricated_evidence_is_rejected():
    fake_item = dict(ROOF_ITEM, evidence="本物件為頂樓加蓋")  # 原文沒有這句
    llm = FakeLLM(check=_check(fake_item))
    assert run_risk_agent(_listing(ROOF_TEXT), RULES, llm=llm).findings == []


def test_evidence_with_extra_spaces_is_accepted():
    item = dict(ROOF_ITEM, evidence="屋頂 增建的 小屋")
    llm = FakeLLM(check=_check(item), questions=LLMQuestions(questions=["請問是屋頂增建嗎？"]))
    assert [f.field for f in run_risk_agent(_listing(ROOF_TEXT), RULES, llm=llm).findings] == [
        "rooftop_addition"
    ]


def test_no_raw_text_does_not_call_gemini():
    llm = FakeLLM(check=_check(ROOF_ITEM))
    run_risk_agent(_listing(None), RULES, llm=llm)
    assert llm.called("LLMRiskCheck") == []


def test_accusing_description_is_replaced():
    item = dict(ROOF_ITEM, description="這是違建，很危險")
    llm = FakeLLM(check=_check(item), questions=LLMQuestions(questions=["請問是屋頂增建嗎？"]))
    finding = run_risk_agent(_listing(ROOF_TEXT), RULES, llm=llm).findings[0]
    assert "違建" not in finding.message and "危險" not in finding.message
    assert finding.message == LLM_TAG + "刊登文字提及頂樓加蓋，需確認居住條件"


def test_gemini_inconsistency_replaces_rule_missing_information():
    """規則只知道寵物 unknown（缺漏），Gemini 找到標題與內文矛盾 → 改報矛盾（high）。"""
    listing = _listing("本套房僅限飼養魚缸。", title="寵物友善套房", pet_policy="unknown")
    assert [f.type for f in run_risk_agent(listing, RULES).findings] == ["missing_information"]

    item = {"field": "pet_policy", "type": "inconsistency", "evidence": "僅限飼養魚缸",
            "description": "標題寫寵物友善，內文只允許魚缸"}
    llm = FakeLLM(check=_check(item), questions=LLMQuestions(questions=["可以養貓嗎？"]))
    result = run_risk_agent(listing, RULES, llm=llm)
    assert [(f.field, f.type, f.severity) for f in result.findings] == [
        ("pet_policy", "inconsistency", "high")
    ]
    assert result.risk_level == "high"


def test_gemini_cannot_downgrade_rule_inconsistency():
    listing = _listing("月租13000元")  # 欄位 12000 → 規則判定租金矛盾
    item = {"field": "rent", "type": "needs_confirmation", "evidence": "月租13000元",
            "description": "租金需確認"}
    llm = FakeLLM(check=_check(item), questions=LLMQuestions(questions=["租金是多少？"]))
    result = run_risk_agent(listing, RULES, llm=llm)
    assert [(f.field, f.type) for f in result.findings] == [("rent", "inconsistency")]
    assert not result.findings[0].message.startswith(LLM_TAG)


def test_gemini_failure_falls_back_to_rules():
    listing = _listing("頂樓加蓋套房，電費另計", electricity_fee=None)
    expected = run_risk_agent(listing, RULES)
    llm = FakeLLM(check=TimeoutError("逾時"), questions=TimeoutError("逾時"))
    assert run_risk_agent(listing, RULES, llm=llm) == expected


# ---------------------------------------------------------------------------
# C. 個人化建議提問
# ---------------------------------------------------------------------------
PET_LISTING = _listing(None, pet_policy="unknown", electricity_fee=None)
REQUIREMENT = {"raw_input": "預算一萬二以內，想養貓", "rent_budget_max": 12000,
               "pet_requirement": "cats_allowed"}


def test_personalized_questions_are_used():
    questions = ["這間的電費怎麼算呢？每度多少錢？", "你想養貓，可以先問房東是否允許養貓嗎？"]
    llm = FakeLLM(questions=LLMQuestions(questions=questions))
    result = run_risk_agent(PET_LISTING, RULES, requirement=REQUIREMENT, llm=llm)

    assert result.verification_questions == questions
    prompt = llm.called("LLMQuestions")[0][1][1]  # 使用者訊息的內容
    assert "想養貓" in prompt  # 使用者需求有交給 Gemini


@pytest.mark.parametrize("response", [
    LLMQuestions(questions=["只有一題"]),                          # 題數不符
    LLMQuestions(questions=["電費多少？", "這間是違法的嗎？"]),     # 斷定用語
    RuntimeError("API 錯誤"),                                     # Gemini 失敗
])
def test_bad_personalized_questions_fall_back_to_templates(response):
    expected = run_risk_agent(PET_LISTING, RULES).verification_questions
    llm = FakeLLM(questions=response)
    result = run_risk_agent(PET_LISTING, RULES, requirement=REQUIREMENT, llm=llm)
    assert result.verification_questions == expected


def test_no_findings_does_not_call_gemini_for_questions():
    llm = FakeLLM()
    run_risk_agent(_listing(None), RULES, llm=llm)
    assert llm.calls == []


# ---------------------------------------------------------------------------
# risk_node
# ---------------------------------------------------------------------------
def test_get_llm_or_none_respects_switch():
    assert get_llm_or_none() is None  # RISK_AGENT_USE_LLM=0


def test_risk_node_passes_requirement_and_llm(monkeypatch):
    questions = ["電費怎麼算呢？", "可以養貓嗎？"]
    llm = FakeLLM(questions=LLMQuestions(questions=questions))
    monkeypatch.setattr("agents.risk_agent.get_llm_or_none", lambda: llm)

    output = risk_node({"listings": [PET_LISTING], "requirement": REQUIREMENT})
    assert output["risk_results"][0].verification_questions == questions
    assert "想養貓" in llm.called("LLMQuestions")[0][1][1]
