"""E2 Requirement Agent：把一句自然語言租屋需求轉成 `Requirement`。

分工（依 data/requirements/labeling_rules.md 標註規則 v1）：
- Gemini：讀懂句子，填預算、房型、寵物、通勤、必要／偏好條件，矛盾時寫追問。
- Python：整理用詞、檢查必填欄位、補上缺漏追問。這部分不靠 Gemini，結果固定。

用法：
    uv run python -m agents.requirement_agent "房租兩萬以下，一定要能養貓"
    uv run python -m agents.requirement_agent --eval                 # 跑全部案例並和標準答案比對
    uv run python -m agents.requirement_agent --eval --only Q007,Q032 --delay 13

Gemini 免費額度每分鐘只有幾次，--delay 是每題之間等幾秒；模型可用環境變數 GEMINI_MODEL 換。
"""
from __future__ import annotations

import argparse
import json
import os
import time
from collections.abc import Callable
from pathlib import Path

from schemas.common import AgentEnvelope, AgentInput
from schemas.nested import Requirementgroundtruthrecordexpected as ExtractedRequirement
from schemas.requirement import Requirement

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "requirements"

# 必要／偏好條件只能用這些詞（標註規則 §4、§5）。
EQUIPMENT_TERMS = [
    "washing_machine", "air_conditioner", "refrigerator", "elevator", "balcony", "cooking_allowed",
]
PET_TERMS = ["cats_allowed", "pets_allowed"]
PREFERENCE_TERMS = EQUIPMENT_TERMS + PET_TERMS

# Gemini 偶爾會把清單裡的條件寫成中文，先轉回英文代號，才不會被當成無法對應的條件。
TERM_ALIASES = {
    "洗衣機": "washing_machine", "冷氣": "air_conditioner", "冰箱": "refrigerator",
    "電梯": "elevator", "陽台": "balcony", "開伙": "cooking_allowed", "可開伙": "cooking_allowed",
    "養貓": "cats_allowed", "可養貓": "cats_allowed", "養狗": "pets_allowed", "可養狗": "pets_allowed",
    "養寵物": "pets_allowed", "可養寵物": "pets_allowed",
}

# 缺漏欄位的追問（標註規則 §3、§6）。已經有提到同一件事的追問就不再重複加。
MISSING_FIELD_QUESTIONS = {
    "rent_budget_max": ("請問每月房租預算上限是多少？", ("預算", "房租", "租金")),
    "destination": ("請問通勤的目的地是哪裡？", ("目的地", "通勤")),
}

# 抽取函式：輸入原句，回傳 Gemini 填好的欄位。測試時可換成假的，不用真的呼叫 API。
Extractor = Callable[[str], ExtractedRequirement]

PROMPT = """你是租屋需求解析助手。把使用者的一句話轉成結構化欄位，依照下列規則，不要猜測。

【基本】沒提到的欄位填 null（清單填 []）。金額轉成新臺幣整數：2w=20000、12k=12000、15,000=15000、1.2萬=12000、萬五=15000、
一萬伍=15000、1萬8=18000、一萬二千五=12500。

【預算】
- 房租、租金、月租、預算 → rent_budget_max。沒特別說明的「預算」一律當房租。
- 全部加起來、含水電管理費、總支出、每個月總共 → total_monthly_budget_max。
- 合租的「總租金」「兩人合計」→ rent_budget_max（整間的租金）。
- 合租時說「每人」多少 → 乘上人數，記整間的租金（兩人每人一萬 → 20000）。
- 「左右」「大概」直接取該數字；範圍「A 到 B」取上限 B。
- 上下限矛盾（例：最多一萬但最低一萬二）→ 預算填 null，並在 clarification_questions 追問。

【必要與偏好】must_have / nice_to_have 只能使用這些英文代號：
washing_machine 洗衣機、air_conditioner 冷氣、refrigerator 冰箱、elevator 電梯、balcony 陽台、
cooking_allowed 可開伙、cats_allowed 可養貓、pets_allowed 可養狗或其他寵物。
- 一定、必須、必備、要、房東必須同意、「…就好」→ must_have。
- 最好、希望、有更好、加分、不行也沒關係、沒有也可以接受 → nice_to_have。
- 有沒有都沒差、都可以 → 兩邊都不放。
- 上面清單以外的條件（例：停車位、不要頂樓加蓋、網路、想住的區域）照中文原文放進 must_have 或 nice_to_have，
  不要硬換成清單裡的代號，程式會另外處理。

【寵物】pet_requirement 只記需要哪一種：養貓 cats_allowed；養狗或其他寵物 pets_allowed；
沒養、不需要 none（不放進 must_have / nice_to_have）；不確定、之後可能 unknown；
前後矛盾 unknown 並追問（不放進 must_have）；沒提到 null。
例：「我沒有養寵物，但一定要可以養貓」是矛盾 → pet_requirement 為 unknown，must_have 不放 cats_allowed，並追問。
是硬條件還是偏好，看 cats_allowed / pets_allowed 放在 must_have 還是 nice_to_have。

【通勤】
- commute_max_minutes 轉成分鐘（半小時 = 30）。
- commute_is_hard_constraint：一定要、必須、不能超過 → true；希望、最好或沒說 → false。
- transport_mode：公車、捷運 → transit；走路 → walk；腳踏車 → bicycle；開車 → drive；
  騎車、騎機車 → null（目前沒有機車選項）；沒提 → null。
- destination：政大、政大附近、離政大近、上學（政大學生）→ "NCCU"；其他通勤地點照原文記錄（例：台北車站）。
  destination 只記「要通勤去的地方」；想住的區域（例：木柵一帶）不是目的地，填 null。

【房型】套房、獨立套房 → independent_studio；雅房 → shared_suite；整層、整層住家 → entire_home；
說好幾種都可以 → null。

【追問】missing_required_fields 一律填 []（由程式檢查）。clarification_questions 只寫「前後矛盾」的追問，
用繁體中文、一題一句；沒有矛盾就填 []。

使用者的需求：
{raw_input}
"""


def _call_gemini(raw_input: str) -> ExtractedRequirement:
    """暫時的 Gemini 呼叫。E1 的 services/gemini_client.py 完成後改用它。"""
    from dotenv import load_dotenv
    from langchain_google_genai import ChatGoogleGenerativeAI

    load_dotenv()
    llm = ChatGoogleGenerativeAI(
        model=os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite"),
        temperature=0,
        max_retries=2,
    )
    return llm.with_structured_output(ExtractedRequirement).invoke(PROMPT.format(raw_input=raw_input))


def _short_error(exc: Exception) -> str:
    """Gemini 的錯誤訊息很長，只留第一行的開頭。"""
    return str(exc).splitlines()[0][:200]


def _dedupe(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def _clean_preferences(extracted: ExtractedRequirement) -> tuple[list[str], list[str], list[str]]:
    """整理 must_have / nice_to_have，回傳 (must, nice, 無法對應的條件)。"""
    must_raw = [TERM_ALIASES.get(t.strip(), t.strip()) for t in extracted.must_have]
    nice_raw = [TERM_ALIASES.get(t.strip(), t.strip()) for t in extracted.nice_to_have]
    dropped = [t for t in must_raw + nice_raw if t and t not in PREFERENCE_TERMS]
    must = _dedupe([t for t in must_raw if t in PREFERENCE_TERMS])
    nice = _dedupe([t for t in nice_raw if t in PREFERENCE_TERMS and t not in must])

    # 沒養、不確定、矛盾或沒提到寵物時，寵物不能是條件（標註規則 §5）。
    if extracted.pet_requirement not in PET_TERMS:
        must = [t for t in must if t not in PET_TERMS]
        nice = [t for t in nice if t not in PET_TERMS]
    return must, nice, _dedupe(dropped)


def _missing_required_fields(extracted: ExtractedRequirement) -> list[str]:
    missing = []
    if extracted.rent_budget_max is None and extracted.total_monthly_budget_max is None:
        missing.append("rent_budget_max")
    if extracted.commute_max_minutes is not None and extracted.destination is None:
        missing.append("destination")
    return missing


def _clarification_questions(existing: list[str], missing: list[str]) -> list[str]:
    """先放 Gemini 寫的矛盾追問，再補缺漏追問（標註規則 §8）。"""
    questions = [q.strip() for q in existing if q.strip()]
    for field in missing:
        question, keywords = MISSING_FIELD_QUESTIONS[field]
        if not any(k in q for q in questions for k in keywords):
            questions.append(question)
    return _dedupe(questions)


def build_requirement(
    raw_input: str, requirement_id: str, extracted: ExtractedRequirement
) -> tuple[Requirement, list[str]]:
    """把 Gemini 的抽取結果整理成 Requirement，回傳 (Requirement, 警告訊息)。"""
    must, nice, dropped = _clean_preferences(extracted)
    missing = _missing_required_fields(extracted)
    requirement = Requirement(
        requirement_id=requirement_id,
        raw_input=raw_input,
        rent_budget_max=extracted.rent_budget_max,
        total_monthly_budget_max=extracted.total_monthly_budget_max,
        room_type=extracted.room_type,
        pet_requirement=extracted.pet_requirement,
        commute_max_minutes=extracted.commute_max_minutes,
        commute_is_hard_constraint=extracted.commute_is_hard_constraint,
        transport_mode=extracted.transport_mode,
        destination=extracted.destination,
        must_have=must,
        nice_to_have=nice,
        missing_required_fields=missing,
        clarification_questions=_clarification_questions(extracted.clarification_questions, missing),
    )
    warnings = [f"無法對應的條件已略過：{'、'.join(dropped)}"] if dropped else []
    return requirement, warnings


def parse_requirement(
    raw_input: str, requirement_id: str = "REQ001", extractor: Extractor | None = None
) -> Requirement:
    """解析一句需求。extractor 不給就呼叫 Gemini。"""
    extracted = (extractor or _call_gemini)(raw_input)
    return build_requirement(raw_input, requirement_id, extracted)[0]


def run(agent_input: AgentInput, extractor: Extractor | None = None) -> AgentEnvelope:
    """Agent 入口：payload 要有 raw_input，可選 requirement_id。結果包在共用外殼裡。"""
    envelope = {
        "execution_id": agent_input.execution_id,
        "requirement_version": agent_input.requirement_version,
        "agent": "requirement",
    }
    raw_input = str(agent_input.payload.get("raw_input") or "").strip()
    if not raw_input:
        return AgentEnvelope(
            **envelope, status="needs_input", missing_fields=["raw_input"],
            errors=["沒有收到使用者的需求文字"],
        )

    requirement_id = agent_input.payload.get("requirement_id") or f"REQ_{agent_input.execution_id}"
    try:
        extracted = (extractor or _call_gemini)(raw_input)
        requirement, warnings = build_requirement(raw_input, requirement_id, extracted)
    except Exception as exc:  # Gemini 連線、金鑰、格式錯誤都不能讓整個流程停下來
        return AgentEnvelope(**envelope, status="failed", errors=[f"需求解析失敗：{_short_error(exc)}"])

    return AgentEnvelope(
        **envelope,
        status="needs_input" if requirement.missing_required_fields else "completed",
        result=requirement.model_dump(),
        missing_fields=requirement.missing_required_fields,
        errors=warnings,
    )


# ---- 和標準答案比對（W3 會搬進 pytest） ----

COMPARED_FIELDS = [f for f in ExtractedRequirement.model_fields if f != "clarification_questions"]


def compare_with_ground_truth(requirement: Requirement, expected: dict) -> list[str]:
    """回傳不一致的欄位名稱。must/nice 不看順序；追問只看有沒有，不比文字。"""
    actual = requirement.model_dump()
    wrong = []
    for field in COMPARED_FIELDS:
        a, e = actual[field], expected[field]
        if isinstance(e, list):
            a, e = sorted(a), sorted(e)
        if a != e:
            wrong.append(field)
    if bool(actual["clarification_questions"]) != bool(expected["clarification_questions"]):
        wrong.append("clarification_questions")
    return wrong


def _evaluate(only: list[str] | None = None, delay: float = 0) -> None:
    cases = json.loads((DATA_DIR / "requirement_cases.json").read_text(encoding="utf-8"))
    if only:
        cases = [c for c in cases if c["case_id"] in only]
    truth = json.loads((DATA_DIR / "requirement_ground_truth.json").read_text(encoding="utf-8"))
    expected_by_id = {t["case_id"]: t["expected"] for t in truth}

    field_errors: dict[str, int] = {}
    passed = 0
    for i, case in enumerate(cases):
        if i and delay:
            time.sleep(delay)
        case_id = case["case_id"]
        try:
            requirement = parse_requirement(case["raw_input"], requirement_id=case_id)
        except Exception as exc:
            print(f"{case_id} 失敗：{_short_error(exc)}", flush=True)
            field_errors["(呼叫失敗)"] = field_errors.get("(呼叫失敗)", 0) + 1
            continue
        wrong = compare_with_ground_truth(requirement, expected_by_id[case_id])
        if not wrong:
            passed += 1
            print(f"{case_id} OK", flush=True)
            continue
        print(f"{case_id} 不一致：{case['raw_input']}", flush=True)
        actual = requirement.model_dump()
        for field in wrong:
            field_errors[field] = field_errors.get(field, 0) + 1
            print(f"    {field}: 得到 {actual[field]!r}，答案 {expected_by_id[case_id][field]!r}")

    print(f"\n完全正確：{passed}/{len(cases)}（{passed / len(cases):.0%}）")
    for field, count in sorted(field_errors.items(), key=lambda x: -x[1]):
        print(f"  {field}: 錯 {count} 題")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="E2 Requirement Agent")
    parser.add_argument("raw_input", nargs="?", help="要解析的需求句子")
    parser.add_argument("--eval", action="store_true", help="跑 data/requirements 的案例並和標準答案比對")
    parser.add_argument("--only", help="只跑這些題號，逗號分隔，例：Q007,Q032")
    parser.add_argument("--delay", type=float, default=0, help="每題之間等幾秒（免費額度用）")
    args = parser.parse_args()

    if args.eval:
        _evaluate(args.only.split(",") if args.only else None, args.delay)
    elif args.raw_input:
        result = run(AgentInput(execution_id="CLI", requirement_version=1, payload={"raw_input": args.raw_input}))
        print(result.model_dump_json(indent=2))
    else:
        parser.print_help()
