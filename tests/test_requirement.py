"""
E2 - Requirement Agent Tests

測試項目：
1. 測試自然語言租屋需求是否能正確解析為結構化資料。
2. 測試租金預算、房型、寵物、通勤、偏好地區等條件是否正確擷取。
3. 測試 Hard Constraints（必要條件）與 Soft Preferences（偏好條件）是否正確分類。
4. 測試缺少必要資訊時，是否能辨識缺漏欄位並提出澄清問題。
5. 測試模糊或矛盾的租屋需求是否能正確處理。
6. 測試 Agent 輸出是否符合 Requirement Pydantic Schema。
7. 使用 data/ 中的需求案例，比對實際解析結果與人工標註答案。
8. 測試例外狀態：Gemini 額度用完、逾時、金鑰錯誤、回傳格式不對、輸入太長時，外殼狀態與訊息是否正確。

大部分測試用假的 Gemini 回傳（fake extractor），只測 Python 的整理規則和共用外殼，不呼叫 API。
最後的 test_llm_accuracy 會真的呼叫模型跑全部案例，預設跳過，要這樣才會跑：
    RUN_LLM_TESTS=1 uv run pytest tests/test_requirement.py -k llm_accuracy -s  # 約 12 分鐘
"""
import json
import os
from datetime import datetime
from pathlib import Path

import pytest

import agents.requirement_agent as requirement_agent
from agents.requirement_agent import (
    build_requirement,
    compare_with_ground_truth,
    evaluate_cases,
    load_cases,
    parse_requirement,
    run,
    save_results,
    summarize,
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
        "transport_mode": None, "destination": None, "preferred_areas": [], "must_have": [], "nice_to_have": [],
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


# ---- 必填欄位（標註規則 §3） ----

def test_no_budget_asks_for_rent_budget():
    requirement = build(rent_budget_max=None)
    assert requirement.missing_required_fields == ["rent_budget_max"]
    assert requirement.clarification_questions == ["請問每月房租預算上限是多少？"]


def test_total_budget_alone_is_enough():
    requirement = build(rent_budget_max=None, total_monthly_budget_max=18000)
    assert requirement.missing_required_fields == []
    assert requirement.clarification_questions == []


# ---- 通勤目的地（標註規則 §6） ----

def test_commute_without_destination_defaults_to_nccu_with_warning():
    """Q025、Q049：有通勤時間沒說目的地 → 預設政大，不追問，但留警告。"""
    requirement, warnings = build_requirement("測試句子", "REQ_TEST", extracted(commute_max_minutes=25))
    assert requirement.destination == "NCCU"
    assert requirement.missing_required_fields == []
    assert requirement.clarification_questions == []
    assert warnings == ["沒有說通勤目的地，先以政大計算"]


def test_no_commute_no_destination_stays_null():
    """Q042：沒提通勤就不用補目的地。"""
    requirement, warnings = build_requirement("測試句子", "REQ_TEST", extracted())
    assert requirement.destination is None
    assert warnings == []


@pytest.mark.parametrize("written", ["NCCU", "nccu", "政大", "政大附近", "國立政治大學", "政治大學附近"])
def test_nccu_spellings_normalized(written):
    requirement, warnings = build_requirement("測試句子", "REQ_TEST", extracted(destination=written))
    assert requirement.destination == "NCCU"
    assert warnings == []


def test_non_nccu_destination_kept_with_warning():
    """Q023：照原文記錄，提醒目前只支援政大。"""
    requirement, warnings = build_requirement(
        "測試句子", "REQ_TEST", extracted(destination="台北車站", commute_max_minutes=30)
    )
    assert requirement.destination == "台北車站"
    assert warnings == ["目前只支援到政大的通勤，「台北車站」的通勤時間可能無法查詢"]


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
    """Q045：停車位、頂加不在清單裡 → 不放進條件，但留下警告，不會默默消失；網路是 E3 有的設備，照記。"""
    requirement, warnings = build_requirement(
        "測試句子", "REQ_TEST",
        extracted(must_have=["停車位", "不要頂樓加蓋", "網路"], nice_to_have=["木柵一帶"]),
    )
    assert requirement.must_have == ["internet"]
    assert requirement.nice_to_have == []
    assert warnings == ["無法對應的條件已略過：停車位、不要頂樓加蓋、木柵一帶"]


def test_listing_equipment_terms_match_e3():
    """可篩選的設備詞要和 E3 找房源時用的清單一致，哪邊改了用詞這裡會先發現。"""
    from agents.discovery_agent import EQUIPMENT

    assert set(requirement_agent.LISTING_EQUIPMENT_TERMS) == set(EQUIPMENT)


def test_unverifiable_terms_kept_with_warning():
    """Q019、Q050：電梯、陽台、可開伙房源資料沒有 → 照樣記錄，但留警告。"""
    requirement, warnings = build_requirement(
        "測試句子", "REQ_TEST", extracted(must_have=["elevator", "冷氣"], nice_to_have=["可開伙"])
    )
    assert requirement.must_have == ["elevator", "air_conditioner"]
    assert requirement.nice_to_have == ["cooking_allowed"]
    assert warnings == ["目前房源資料沒有電梯、可開伙的資訊，無法自動篩選，需另外向房東確認"]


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


# ---- 例外狀態 ----

def raises(exc: Exception):
    def extractor(_):
        raise exc

    return extractor


@pytest.mark.parametrize(("exc", "kind"), [
    (RuntimeError("429 RESOURCE_EXHAUSTED. Quota exceeded"), "quota"),
    (RuntimeError("503 UNAVAILABLE. The model is overloaded"), "unavailable"),
    (RuntimeError("500 INTERNAL"), "unavailable"),
    (RuntimeError("504 DEADLINE_EXCEEDED"), "timeout"),
    (TimeoutError("read timed out"), "timeout"),
    (type("ReadTimeout", (Exception,), {})("boom"), "timeout"),
    (RuntimeError("403 PERMISSION_DENIED"), "auth"),
    (RuntimeError("401 UNAUTHENTICATED. API key not valid"), "auth"),
    (RuntimeError("Your default credentials were not found"), "auth"),
    (RuntimeError("404 NOT_FOUND. models/gemini-x is not found"), "not_found"),
    (requirement_agent.EmptyModelOutputError("模型沒有回傳結構化結果"), "bad_output"),
    (RuntimeError("1 validation error for Requirement: rent_budget_max input_value=15000"), "bad_output"),
    (RuntimeError("something odd"), "unknown"),
    (RuntimeError(""), "unknown"),
])
def test_classify_error(exc, kind):
    assert requirement_agent.classify_error(exc)[0] == kind


def test_google_auth_error_is_auth():
    from google.auth.exceptions import DefaultCredentialsError

    exc = DefaultCredentialsError("The file bad_key.json does not have a valid type.")
    assert requirement_agent.classify_error(exc)[0] == "auth"


def test_project_id_hidden_in_error_message():
    exc = RuntimeError("404 NOT_FOUND. Publisher model `projects/my-secret-project/locations/global/x` not found")
    message = requirement_agent.failure_message(exc)
    assert "my-secret-project" not in message
    assert "projects/…/locations/global" in message


def test_number_inside_other_number_is_not_an_error_code():
    assert requirement_agent.classify_error(RuntimeError("budget 15000 too high"))[0] == "unknown"


@pytest.mark.parametrize("exc", [
    RuntimeError("429 RESOURCE_EXHAUSTED"),
    TimeoutError("timed out"),
    RuntimeError("403 PERMISSION_DENIED"),
    requirement_agent.EmptyModelOutputError("模型沒有回傳結構化結果"),
])
def test_run_failed_message_has_kind_and_original_error(exc):
    envelope = run(make_input(raw_input="房租一萬五以下"), extractor=raises(exc))
    assert envelope.status == "failed"
    assert envelope.result is None and envelope.missing_fields == []
    kind, message = requirement_agent.classify_error(exc)
    assert envelope.errors == [requirement_agent.failure_message(exc)]
    assert f"（{kind}）" in envelope.errors[0] and message in envelope.errors[0]


def test_run_failed_when_extractor_returns_garbage():
    envelope = run(make_input(raw_input="房租一萬五以下"), extractor=lambda _: None)
    assert envelope.status == "failed"
    assert envelope.result is None


def test_run_rejects_too_long_input_without_calling_model():
    long_text = "房租一萬五以下" * 200
    envelope = run(make_input(raw_input=long_text), extractor=lambda _: pytest.fail("不應該呼叫 Gemini"))
    assert envelope.status == "needs_input"
    assert envelope.missing_fields == ["raw_input"]
    assert "太長" in envelope.errors[0]


def test_run_accepts_input_at_length_limit():
    text = "房" * requirement_agent.MAX_INPUT_CHARS
    assert run(make_input(raw_input=text), extractor=lambda _: extracted()).status == "completed"


def test_run_blank_input_is_needs_input():
    envelope = run(make_input(raw_input="   \n "), extractor=lambda _: pytest.fail("不應該呼叫 Gemini"))
    assert envelope.status == "needs_input"


class FakeLLM:
    """假的 Gemini：記下 E2 設定的逾時與重試，並回傳指定結果。"""

    def __init__(self, answer):
        self.answer, self.update, self.prompt = answer, None, None

    def model_copy(self, update):
        self.update = update
        return self

    def with_structured_output(self, schema):
        assert schema is ExtractedRequirement
        return self

    def invoke(self, prompt):
        self.prompt = prompt
        return self.answer


def use_fake_llm(monkeypatch, answer) -> FakeLLM:
    import services.gemini_client

    fake = FakeLLM(answer)
    monkeypatch.setattr(services.gemini_client, "get_llm", lambda **_: fake)
    return fake


def test_to_state_update_completed():
    envelope = run(make_input(raw_input="房租一萬五以下"), extractor=lambda _: extracted())
    update = requirement_agent.to_state_update(envelope)
    assert set(update) == {"requirement", "clarification_questions"}
    assert isinstance(update["requirement"], Requirement)
    assert update["clarification_questions"] == []


def test_to_state_update_needs_input_keeps_questions():
    envelope = run(make_input(raw_input="幫我找房子"), extractor=lambda _: extracted(rent_budget_max=None))
    update = requirement_agent.to_state_update(envelope)
    assert update["clarification_questions"] == update["requirement"].clarification_questions != []


def test_to_state_update_failed_has_no_requirement():
    envelope = run(make_input(raw_input="房租一萬五以下"), extractor=raises(RuntimeError("503 UNAVAILABLE")))
    assert requirement_agent.to_state_update(envelope) == {"requirement": None, "clarification_questions": []}


def test_call_gemini_sets_timeout_and_retries(monkeypatch):
    fake = use_fake_llm(monkeypatch, extracted())
    envelope = run(make_input(raw_input="房租一萬五以下"))
    assert envelope.status == "completed"
    assert fake.update == {
        "timeout": requirement_agent.GEMINI_TIMEOUT_SECONDS,
        "max_retries": requirement_agent.GEMINI_MAX_ATTEMPTS,
    }
    assert "房租一萬五以下" in fake.prompt


def test_call_gemini_empty_answer_is_bad_output(monkeypatch):
    use_fake_llm(monkeypatch, None)
    envelope = run(make_input(raw_input="房租一萬五以下"))
    assert envelope.status == "failed"
    assert "（bad_output）" in envelope.errors[0]


def test_parse_requirement_uses_given_extractor():
    requirement = parse_requirement("房租一萬五以下", extractor=lambda _: extracted())
    assert requirement.rent_budget_max == 15000


# ---- 和標準答案比對 ----

@pytest.mark.parametrize("area, stations", [
    ("木柵", ["木柵站"]),
    ("捷運景美站", ["景美站"]),
    ("萬芳", ["萬芳社區站", "萬芳醫院站"]),
    ("萬芳醫院站", ["萬芳醫院站"]),
])
def test_areas_become_stations(area, stations):
    assert build(preferred_areas=[area]).preferred_areas == stations


def test_areas_are_deduped():
    assert build(preferred_areas=["萬芳", "萬芳社區"]).preferred_areas == ["萬芳社區站", "萬芳醫院站"]


def test_unknown_area_is_dropped_with_warning():
    requirement, warnings = build_requirement("測試句子", "REQ_TEST", extracted(preferred_areas=["興隆路", "木柵"]))
    assert requirement.preferred_areas == ["木柵站"]
    assert warnings == []  # 路段交由 Discovery 以約略位置優先排序。


def test_evaluate_counts_unavailable_separately():
    """Gemini 忙碌或額度用完的題目不算答錯，也不算進正確率。"""
    cases = load_cases()[:3]
    answers = iter([
        ExtractedRequirement(**cases[0]["expected"]),
        extracted(rent_budget_max=1),  # 答錯
        RuntimeError("503 UNAVAILABLE"),
    ])

    def fake(_):
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    results = evaluate_cases(cases, extractor=fake)
    assert [r["outcome"] for r in results] == ["ok", "wrong", "unavailable"]
    summary = summarize(results)
    assert (summary["ok"], summary["wrong"], summary["unavailable"]) == (1, 1, 1)
    assert summary["accuracy"] == 0.5


def test_evaluate_other_errors_count_as_wrong():
    """不是額度或忙碌的錯誤（例如 Gemini 回傳格式不對）要算進正確率。"""
    def broken(_):
        raise ValueError("Gemini 回傳的格式不對")

    summary = summarize(evaluate_cases(load_cases()[:1], extractor=broken))
    assert summary["error"] == 1
    assert summary["accuracy"] == 0


def test_evaluate_keeps_full_answer():
    """答對的題目也要留下模型的完整回答，結果檔才查得到。"""
    case = load_cases()[0]
    result = evaluate_cases([case], extractor=lambda _: ExtractedRequirement(**case["expected"]))[0]
    assert result["outcome"] == "ok"
    assert result["actual"]["rent_budget_max"] == case["expected"]["rent_budget_max"]
    assert result["expected"] == case["expected"]


def test_save_results_writes_json_and_markdown(tmp_path):
    cases = load_cases()[:2]
    answers = iter([ExtractedRequirement(**cases[0]["expected"]), extracted(rent_budget_max=1)])
    results = evaluate_cases(cases, extractor=lambda _: next(answers))
    run_at = datetime(2026, 11, 6, 15, 30)

    json_path, md_path = save_results(results, "gemini-3.1-flash-lite", out_dir=tmp_path, run_at=run_at)

    assert json_path.name == "2026-11-06_1530_gemini-3.1-flash-lite.json"
    record = json.loads(json_path.read_text(encoding="utf-8"))
    assert record["model"] == "gemini-3.1-flash-lite"
    assert record["summary"]["ok"] == 1
    assert record["results"][1]["wrong_fields"][0]["field"] == "rent_budget_max"
    markdown = md_path.read_text(encoding="utf-8")
    assert "1/2（50%）" in markdown
    assert f"### {cases[1]['case_id']}" in markdown


# ---- 實際呼叫模型（預設跳過） ----

LLM_ACCURACY_THRESHOLD = 0.9


@pytest.mark.skipif(os.getenv("RUN_LLM_TESTS") != "1", reason="會呼叫模型（Gemini 會消耗額度），設 RUN_LLM_TESTS=1 才跑")
def test_llm_accuracy():
    """真的呼叫模型跑全部案例，完全正確的比例要 ≥ 90%（暫時無法使用的題目不算）。"""
    cases = load_cases()
    results = evaluate_cases(cases, delay=float(os.getenv("EVAL_DELAY", "13")))  # 額度夠可設 EVAL_DELAY=0
    summary = summarize(results)

    for r in results:
        if r["outcome"] != "ok":
            print(r["case_id"], r["outcome"], r.get("error") or r["wrong_fields"])
    print(summary)

    if summary["answered"] < len(cases) / 2:
        pytest.skip(f"模型暫時無法使用的題目太多（{summary['unavailable']}/{len(cases)}），無法判斷")
    assert summary["accuracy"] >= LLM_ACCURACY_THRESHOLD, summary
