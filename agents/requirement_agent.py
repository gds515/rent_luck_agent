"""E2 Requirement Agent：把一句自然語言租屋需求轉成 `Requirement`。

分工（依 data/requirements/labeling_rules.md 標註規則）：
- Gemini：讀懂句子，填預算、房型、寵物、通勤、必要／偏好條件，矛盾時寫追問。
- Python：整理用詞、目的地、檢查必填欄位、補上缺漏追問。這部分不靠 Gemini，結果固定。

用法：
    uv run python -m agents.requirement_agent "房租兩萬以下，一定要能養貓"
    uv run python -m agents.requirement_agent --eval                 # 跑全部案例並和標準答案比對
    uv run python -m agents.requirement_agent --eval --only Q007,Q032 --delay 13

想留結果檔就加 --output 資料夾，會存 .md（給人看）和 .json（完整欄位），預設不存檔。

--delay 是每題之間等幾秒（免費額度每分鐘只有幾次時用）。
Gemini 一律透過 services/gemini_client.py 呼叫，模型預設跟它一樣，可用環境變數 GEMINI_MODEL 換。

例外狀態：Gemini 出錯時外殼 status 為 failed，errors 寫「需求解析失敗（種類）：說明。原始錯誤：…」，
種類見 ERROR_KINDS（quota／unavailable／timeout／auth／not_found／bad_output／unknown）；
沒給句子或句子太長時 status 為 needs_input。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from schemas.common import AgentEnvelope, AgentInput
from schemas.nested import Requirementgroundtruthrecordexpected as ExtractedRequirement
from schemas.requirement import Requirement

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "requirements"

# 必要／偏好條件只能用這些詞（標註規則 §4、§5）。
# 房源資料有的設備，和 E3 agents/discovery_agent.py 的 EQUIPMENT 一致，可以直接篩選。
LISTING_EQUIPMENT_TERMS = [
    "washing_machine", "air_conditioner", "refrigerator", "bed", "desk", "chair", "wardrobe",
    "water_heater", "internet", "television", "cable_tv", "sofa", "natural_gas",
]
# 使用者常提、但房源資料目前沒有的條件：照樣記錄（E3 會標成待確認），另外留警告。
UNVERIFIABLE_TERMS = {"elevator": "電梯", "balcony": "陽台", "cooking_allowed": "可開伙"}
EQUIPMENT_TERMS = LISTING_EQUIPMENT_TERMS + list(UNVERIFIABLE_TERMS)
PET_TERMS = ["cats_allowed", "pets_allowed"]
PREFERENCE_TERMS = EQUIPMENT_TERMS + PET_TERMS

# 偏好地區目前以文山區的捷運站為主（標註規則 §9），地名對應到要比對的站。
AREA_STATIONS = {
    "動物園": ["動物園站"],
    "木柵": ["木柵站"],
    "萬芳": ["萬芳社區站", "萬芳醫院站"],
    "萬芳社區": ["萬芳社區站"],
    "萬芳醫院": ["萬芳醫院站"],
    "辛亥": ["辛亥站"],
    "景美": ["景美站"],
    "萬隆": ["萬隆站"],
}

# Gemini 偶爾會把清單裡的條件寫成中文，先轉回英文代號，才不會被當成無法對應的條件。
TERM_ALIASES = {
    "洗衣機": "washing_machine", "冷氣": "air_conditioner", "冰箱": "refrigerator",
    "電梯": "elevator", "陽台": "balcony", "開伙": "cooking_allowed", "可開伙": "cooking_allowed",
    "床": "bed", "書桌": "desk", "桌子": "desk", "椅子": "chair", "衣櫃": "wardrobe", "熱水器": "water_heater",
    "網路": "internet", "wifi": "internet", "WiFi": "internet", "Wi-Fi": "internet",
    "電視": "television", "第四台": "cable_tv", "沙發": "sofa", "天然瓦斯": "natural_gas", "瓦斯": "natural_gas",
    "養貓": "cats_allowed", "可養貓": "cats_allowed", "養狗": "pets_allowed", "可養狗": "pets_allowed",
    "養寵物": "pets_allowed", "可養寵物": "pets_allowed",
}

# 通勤目的地（標註規則 §6）：MVP 只支援到政大的通勤。
DEFAULT_DESTINATION = "NCCU"
NCCU_KEYWORDS = ("政大", "政治大學", "nccu")

# 缺漏欄位的追問（標註規則 §3）。已經有提到同一件事的追問就不再重複加。
MISSING_FIELD_QUESTIONS = {
    "rent_budget_max": ("請問每月房租預算上限是多少？", ("預算", "房租", "租金")),
}

# 呼叫 Gemini 的限制：每次最多等幾秒、最多試幾次（含第一次）。
# gemini_client 預設會試 6 次，額度用完時要等很久才回報，流程會卡住，所以 E2 自己調小。
GEMINI_TIMEOUT_SECONDS = 60
GEMINI_MAX_ATTEMPTS = 3

# 需求文字的長度上限。一般需求一兩句話就講完，太長多半是貼錯東西，也浪費額度。
MAX_INPUT_CHARS = 1000

# 呼叫失敗的種類（例外狀態），依序比對錯誤訊息裡的關鍵字，第一個符合的算數。
# (代號, 給人看的說明, 關鍵字)
ERROR_KINDS = [
    ("bad_output", "Gemini 回傳的格式不對，無法解析", ("validation error", "OutputParser", "沒有回傳")),
    ("quota","Gemini 額度用完，請稍後再試", ("429", "RESOURCE_EXHAUSTED", "quota")),
    ("auth", "Gemini 金鑰或憑證有問題，請檢查 .env 或 vertex.json",
     ("401", "403", "UNAUTHENTICATED", "PERMISSION_DENIED", "API key", "credentials")),
    ("timeout", f"Gemini 超過 {GEMINI_TIMEOUT_SECONDS} 秒沒有回應，請稍後再試",
     ("504", "DEADLINE_EXCEEDED", "timeout", "timed out")),
    ("unavailable", "Gemini 伺服器忙碌，請稍後再試", ("500", "503", "UNAVAILABLE", "INTERNAL", "overloaded")),
    ("not_found", "找不到指定的 Gemini 模型，請檢查模型名稱", ("404", "NOT_FOUND")),
]
# 評估時不算答錯的種類（模型暫時無法使用）。
UNAVAILABLE_KINDS = ("quota", "unavailable")


class EmptyModelOutputError(ValueError):
    """模型有回應，但沒有填出結構化結果。"""

# 抽取函式：輸入原句，回傳 Gemini 填好的欄位。測試時可換成假的，不用真的呼叫 API。
Extractor = Callable[[str], ExtractedRequirement]

PROMPT = """你是租屋需求解析助手。把使用者的一句話轉成結構化欄位，依照下列規則，不要猜測。
輸入可能包含依時間排列的多輪使用者訊息。後一輪是對前面需求的補充或修改；同一欄位有新值時採用最新值，其他條件繼續保留。只有最新需求本身互相矛盾時才追問。

【基本】沒提到的欄位填 null（清單填 []）。金額轉成新臺幣整數：2w=20000、12k=12000、15,000=15000、1.2萬=12000、萬五=15000、
一萬伍=15000、1萬8=18000、一萬二千五=12500。

【預算】
- 房租、租金、月租、預算的下限填 rent_budget_min，上限填 rent_budget_max；沒特別說明的「預算」一律當房租。只有下限時上限填 null；只有上限時下限填 null。
- 「一萬到一萬五」「12000～18000」等區間的兩端分別填下限及上限；「至少」「以上」「不低於」是下限，「最多」「以下」「以內」「不超過」是上限。後一輪對單一界線的修改只替換該界線。
- 全部加起來、含水電管理費、總支出、每個月總共 → total_monthly_budget_max。
- 合租的「總租金」「兩人合計」→ rent_budget_max（整間的租金）。
- 合租時說「每人」多少 → 乘上人數，記整間的租金（兩人每人一萬 → 20000）。
- 「左右」「大概」直接取該數字；房租範圍「A 到 B」分別保留 A 作下限、B 作上限。
- 上下限矛盾（例：最多一萬但最低一萬二）→ 預算填 null，並在 clarification_questions 追問。

【必要與偏好】must_have / nice_to_have 只能使用這些英文代號：
washing_machine 洗衣機、air_conditioner 冷氣、refrigerator 冰箱、bed 床、desk 書桌、chair 椅子、wardrobe 衣櫃、
water_heater 熱水器、internet 網路（含 Wi-Fi）、television 電視、cable_tv 第四台、sofa 沙發、natural_gas 天然瓦斯、
elevator 電梯、balcony 陽台、cooking_allowed 可開伙、cats_allowed 可養貓、pets_allowed 可養狗或其他寵物。
「房租加水電網路不超過…」這種是在講費用，不是設備條件，不要放進來。
- 一定、必須、必備、要、房東必須同意、「…就好」→ must_have。
- 沒有語氣詞、直接列出的條件（例：「預算兩萬，可以養貓」的可以養貓）→ must_have。
- 最好、希望、有更好、加分、不行也沒關係、沒有也可以接受 → nice_to_have。
- 有沒有都沒差、都可以 → 兩邊都不放。
- 上面清單以外的條件（例：停車位、不要頂樓加蓋、想住的區域）照中文原文放進 must_have 或 nice_to_have，
  不要硬換成清單裡的代號，程式會另外處理。
- 對空間大小或坪數的要求，保留中文原文在 must_have 或 nice_to_have（例如「空間大」或「至少8坪」）。
- 想住的路名或路段是地點需求，不要放入 must_have 或 nice_to_have；保留於 preferred_areas。

【寵物】pet_requirement 只記需要哪一種：養貓 cats_allowed；養狗或其他寵物 pets_allowed；
沒養、不需要 none（不放進 must_have / nice_to_have）；不確定、之後可能 unknown；沒提到 null。
是硬條件還是偏好，看 cats_allowed / pets_allowed 放在 must_have 還是 nice_to_have。

【矛盾】矛盾是指同一件事前後提出相反的要求，例如前面說不需要、後面又說一定要。
只是說明理由或背景、或替同住的人提出的需求，不算矛盾，照需求記錄。
寵物前後矛盾 → pet_requirement 填 unknown、寵物不放進 must_have，並追問。
- 矛盾：「我沒有養寵物，但一定要可以養貓」→ 自己說沒養又說一定要能養貓，填 unknown 並追問是否之後會養。
- 不矛盾：「我對貓過敏，但想找可以養貓的地方給室友」→ 貓是室友的，cats_allowed 放進 must_have。

【通勤】
- commute_max_minutes 轉成分鐘（半小時 = 30）。
- commute_is_hard_constraint：一定要、必須、不能超過 → true；希望、最好或沒說 → false。
- transport_mode：公車、捷運 → transit；走路 → walk；騎車、騎機車 → scooter；
  腳踏車、YouBike → bicycle；開車 → drive；沒提 → null。
- destination：政大、政大附近、離政大近、上學（政大學生）→ "NCCU"；其他通勤地點照原文記錄（例：台北車站）；
  沒說要去哪裡 → null。destination 只記「要通勤去的地方」；想住的區域（例：木柵一帶）不是目的地。

【偏好地區】
preferred_areas 記使用者想住的地區或捷運站，只寫地名（「木柵一帶」→ 木柵；「捷運景美站附近」→ 景美）；沒提 → []。
上班、上學的地方是通勤目的地，「政大附近」也是，都不放這裡。

【房型】套房、獨立套房 → independent_studio；分租套房 → shared_suite；雅房 → private_room_shared_bathroom；整層、整層住家 → entire_home；
說好幾種都可以 → null。

【追問】missing_required_fields 一律填 []（由程式檢查）。clarification_questions 只寫「前後矛盾」的追問，
用繁體中文、一題一句；沒有矛盾就填 []。

使用者的需求：
{raw_input}
"""


def model_name() -> str:
    """目前用哪個 Gemini 模型，也會記在結果檔裡。預設跟 services/gemini_client.py 一樣，可用 GEMINI_MODEL 換。"""
    from services.gemini_client import DEFAULT_MODEL  # 這個 import 也會讀 .env

    return os.getenv("GEMINI_MODEL") or DEFAULT_MODEL


def _call_gemini(raw_input: str) -> ExtractedRequirement:
    """透過共用的 services/gemini_client.py 呼叫 Gemini（根目錄有 vertex.json 就走 Vertex AI）。"""
    from services.gemini_client import get_llm

    # 逾時和重試次數在每次呼叫時才讀，所以複製一份改設定就好，不用動 E1 的 get_llm()。
    llm = get_llm(model=model_name(), temperature=0).model_copy(
        update={"timeout": GEMINI_TIMEOUT_SECONDS, "max_retries": GEMINI_MAX_ATTEMPTS}
    )
    result = llm.with_structured_output(ExtractedRequirement).invoke(PROMPT.format(raw_input=raw_input))
    if result is None:
        raise EmptyModelOutputError("模型沒有回傳結構化結果")
    return result


def _short_error(exc: Exception) -> str:
    """Gemini 的錯誤訊息很長，只留第一行的開頭。"""
    lines = str(exc).strip().splitlines()
    text = lines[0] if lines else type(exc).__name__
    text = re.sub(r"projects/[^/\s'\"`]+", "projects/…", text)  # 不把 GCP 專案 ID 顯示給使用者
    return text[:200]


def classify_error(exc: Exception) -> tuple[str, str]:
    """判斷呼叫失敗的種類，回傳 (代號, 給人看的說明)。對不上任何種類就是 ("unknown", ...)。"""
    messages = {kind: message for kind, message, _ in ERROR_KINDS}
    if isinstance(exc, TimeoutError) or "Timeout" in type(exc).__name__:
        return "timeout", messages["timeout"]
    if isinstance(exc, EmptyModelOutputError) or type(exc).__name__ in ("ValidationError", "OutputParserException"):
        return "bad_output", messages["bad_output"]
    # google.auth 的錯誤（憑證檔壞掉、找不到）訊息裡沒有代碼，看類型判斷。
    if any(c.__name__ == "GoogleAuthError" for c in type(exc).__mro__):
        return "auth", messages["auth"]
    text = f"{getattr(exc, 'code', '')} {exc}".casefold()
    for kind, message, keywords in ERROR_KINDS:
        # 數字代碼要整個數字相符，才不會把訊息裡的「15000」當成 500。
        if any(re.search(rf"\b{k}\b", text) if k.isdigit() else k.casefold() in text for k in keywords):
            return kind, message
    return "unknown", "需求解析時發生未預期的錯誤"


def failure_message(exc: Exception) -> str:
    """寫進外殼 errors 的失敗訊息：說明在前，原始錯誤在後，方便除錯。"""
    kind, message = classify_error(exc)
    return f"需求解析失敗（{kind}）：{message}。原始錯誤：{_short_error(exc)}"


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


def _resolve_destination(extracted: ExtractedRequirement) -> tuple[str | None, list[str]]:
    """統一目的地寫法，回傳 (destination, 警告訊息)（標註規則 §6）。"""
    destination = (extracted.destination or "").strip() or None
    if destination and any(k in destination.casefold() for k in NCCU_KEYWORDS):
        destination = DEFAULT_DESTINATION

    if destination is None and extracted.commute_max_minutes is not None:
        return DEFAULT_DESTINATION, ["沒有說通勤目的地，先以政大計算"]
    if destination not in (None, DEFAULT_DESTINATION):
        return destination, [f"目前只支援到政大的通勤，「{destination}」的通勤時間可能無法查詢"]
    return destination, []


def _resolve_areas(extracted: ExtractedRequirement) -> tuple[list[str], list[str]]:
    """地名換成捷運站，回傳 (捷運站, 警告訊息)（標註規則 §9）。"""
    stations, warnings = [], []
    for area in extracted.preferred_areas:
        from services.road_matching import requested_roads
        if requested_roads(area):
            continue  # 路段由 Discovery 依原始需求做約略排序。
        matched = AREA_STATIONS.get(area.strip().replace("捷運", "").removesuffix("站"))
        if matched:
            stations += matched
        else:
            warnings.append(f"偏好地區目前以捷運站為主，「{area}」無法比對，已略過")
    return _dedupe(stations), warnings


def _missing_required_fields(extracted: ExtractedRequirement) -> list[str]:
    if extracted.rent_budget_min is None and extracted.rent_budget_max is None and extracted.total_monthly_budget_max is None:
        return ["rent_budget_max"]
    return []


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
    destination, warnings = _resolve_destination(extracted)
    areas, area_warnings = _resolve_areas(extracted)
    warnings += area_warnings
    missing = _missing_required_fields(extracted)
    questions = list(extracted.clarification_questions)
    if extracted.rent_budget_min is not None and extracted.rent_budget_max is not None and extracted.rent_budget_min > extracted.rent_budget_max:
        questions.append("租金下限高於上限，請確認希望的租金區間。")
    requirement = Requirement(
        requirement_id=requirement_id,
        raw_input=raw_input,
        rent_budget_min=extracted.rent_budget_min,
        rent_budget_max=extracted.rent_budget_max,
        total_monthly_budget_max=extracted.total_monthly_budget_max,
        room_type=extracted.room_type,
        pet_requirement=extracted.pet_requirement,
        commute_max_minutes=extracted.commute_max_minutes,
        commute_is_hard_constraint=extracted.commute_is_hard_constraint,
        transport_mode=extracted.transport_mode,
        destination=destination,
        preferred_areas=areas,
        must_have=must,
        nice_to_have=nice,
        missing_required_fields=missing,
        clarification_questions=_clarification_questions(questions, missing),
    )
    unverifiable = [UNVERIFIABLE_TERMS[t] for t in must + nice if t in UNVERIFIABLE_TERMS]
    if unverifiable:
        warnings.append(f"目前房源資料沒有{'、'.join(unverifiable)}的資訊，無法自動篩選，需另外向房東確認")
    if dropped:
        warnings.append(f"無法對應的條件已略過：{'、'.join(dropped)}")
    return requirement, warnings


def parse_requirement(
    raw_input: str, requirement_id: str = "REQ001", extractor: Extractor | None = None
) -> Requirement:
    """解析一句需求。extractor 不給就呼叫模型（預設 Gemini）。"""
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
    if len(raw_input) > MAX_INPUT_CHARS:
        return AgentEnvelope(
            **envelope, status="needs_input", missing_fields=["raw_input"],
            errors=[f"需求文字太長（{len(raw_input)} 字），請精簡到 {MAX_INPUT_CHARS} 字以內"],
        )

    requirement_id = agent_input.payload.get("requirement_id") or f"REQ_{agent_input.execution_id}"
    try:
        extracted = (extractor or _call_gemini)(raw_input)
        requirement, warnings = build_requirement(raw_input, requirement_id, extracted)
    except Exception as exc:  # 模型連線、金鑰、格式錯誤都不能讓整個流程停下來
        return AgentEnvelope(**envelope, status="failed", errors=[failure_message(exc)])

    return AgentEnvelope(
        **envelope,
        status="needs_input" if requirement.missing_required_fields else "completed",
        result=requirement.model_dump(),
        missing_fields=requirement.missing_required_fields,
        errors=warnings,
    )


def to_state_update(envelope: AgentEnvelope) -> dict:
    """給 E1 用（可選）：把外殼轉成 graph/state.py 的 E2 欄位 requirement、clarification_questions。

    status 和 errors 怎麼處理（要不要追問、要不要停）由 E1 決定，這裡不動 workflow 欄位。
    """
    requirement = Requirement(**envelope.result) if envelope.result else None
    return {
        "requirement": requirement,
        "clarification_questions": requirement.clarification_questions if requirement else [],
    }


# ---- 和標準答案比對（命令列 --eval 和 tests/test_requirement.py 共用） ----

COMPARED_FIELDS = [f for f in ExtractedRequirement.model_fields if f != "clarification_questions"]


def compare_with_ground_truth(requirement: Requirement, expected: dict) -> list[str]:
    """回傳不一致的欄位名稱。must/nice 不看順序；追問只看有沒有，不比文字。"""
    actual = requirement.model_dump()
    wrong = []
    for field in COMPARED_FIELDS:
        a, e = actual[field], expected.get(field)
        if isinstance(e, list):
            a, e = sorted(a), sorted(e)
        if a != e:
            wrong.append(field)
    if bool(actual["clarification_questions"]) != bool(expected["clarification_questions"]):
        wrong.append("clarification_questions")
    return wrong


def load_cases() -> list[dict]:
    """讀取全部案例，每筆附上標準答案 expected。"""
    cases = json.loads((DATA_DIR / "requirement_cases.json").read_text(encoding="utf-8"))
    truth = json.loads((DATA_DIR / "requirement_ground_truth.json").read_text(encoding="utf-8"))
    expected_by_id = {t["case_id"]: t["expected"] for t in truth}
    return [case | {"expected": expected_by_id[case["case_id"]]} for case in cases]


def evaluate_cases(
    cases: list[dict],
    delay: float = 0,
    extractor: Extractor | None = None,
    on_result: Callable[[dict], None] | None = None,
) -> list[dict]:
    """逐題解析並比對。每題結果的 outcome 是 ok／wrong／unavailable（模型暫時無法使用）／error。"""
    results = []
    for i, case in enumerate(cases):
        if i and delay:
            time.sleep(delay)
        result = {
            "case_id": case["case_id"],
            "raw_input": case["raw_input"],
            "expected": case["expected"],
            "actual": None,
            "warnings": [],
            "wrong_fields": [],
        }
        try:
            extracted = (extractor or _call_gemini)(case["raw_input"])
            requirement, warnings = build_requirement(case["raw_input"], case["case_id"], extracted)
        except Exception as exc:
            unavailable = classify_error(exc)[0] in UNAVAILABLE_KINDS
            result |= {"outcome": "unavailable" if unavailable else "error", "error": failure_message(exc)}
        else:
            wrong = compare_with_ground_truth(requirement, case["expected"])
            actual = requirement.model_dump(exclude={"requirement_id", "raw_input"})
            result |= {
                "outcome": "wrong" if wrong else "ok",
                "actual": actual,
                "warnings": warnings,
                "wrong_fields": [(f, actual[f], case["expected"][f]) for f in wrong],
            }
        results.append(result)
        if on_result:
            on_result(result)
    return results


def summarize(results: list[dict]) -> dict:
    """統計結果。正確率只算有拿到模型回答的題目（unavailable 不算進去）。"""
    counts = {k: sum(r["outcome"] == k for r in results) for k in ("ok", "wrong", "unavailable", "error")}
    answered = counts["ok"] + counts["wrong"] + counts["error"]
    return counts | {"answered": answered, "accuracy": counts["ok"] / answered if answered else None}


OUTCOME_LABELS = {"ok": "✅ 正確", "wrong": "❌ 錯誤", "unavailable": "⚠️ 模型暫時無法使用", "error": "❌ 呼叫失敗"}


def _json_value(value) -> str:
    return f"`{json.dumps(value, ensure_ascii=False)}`"


def _results_markdown(record: dict) -> str:
    s, results = record["summary"], record["results"]
    accuracy = f"{s['accuracy']:.0%}" if s["accuracy"] is not None else "—"
    lines = [
        "# E2 Requirement Agent 實測結果",
        "",
        "| 項目 | 內容 |",
        "| --- | --- |",
        f"| 測試時間 | {record['run_at']} |",
        f"| 模型 | `{record['model']}` |",
        f"| 題數 | {len(results)}" + (f"（只跑 {', '.join(record['only'])}）" if record["only"] else "") + " |",
        f"| 完全正確 | **{s['ok']}/{s['answered']}（{accuracy}）** |",
        f"| 答錯 | {s['wrong']} 題 |",
        f"| 呼叫失敗 | {s['error']} 題（算進正確率） |",
        f"| 模型暫時無法使用 | {s['unavailable']} 題（429/503，不算進正確率） |",
        "",
        "「完全正確」是這一題全部欄位都和 data/requirements/requirement_ground_truth.json 一致"
        "（必要／加分條件不看順序；追問只看有沒有問，不比文字）。完整欄位見同名的 .json 檔。",
    ]
    wrong = [r for r in results if r["outcome"] == "wrong"]
    if wrong:
        lines += ["", "## 答錯的題目"]
        for r in wrong:
            lines += ["", f"### {r['case_id']}", "", f"> {r['raw_input']}", "",
                      "| 欄位 | 模型回答 | 標準答案 |", "| --- | --- | --- |"]
            lines += [f"| {f['field']} | {_json_value(f['actual'])} | {_json_value(f['expected'])} |"
                      for f in r["wrong_fields"]]
    lines += ["", "## 逐題結果", "", "| 題號 | 需求句子 | 結果 | 備註 |", "| --- | --- | --- | --- |"]
    for r in results:
        note = r.get("error") or "、".join([f["field"] for f in r["wrong_fields"]] + r["warnings"])
        text = r["raw_input"].replace("|", "｜")
        lines.append(f"| {r['case_id']} | {text} | {OUTCOME_LABELS[r['outcome']]} | {note.replace('|', '｜')} |")
    return "\n".join(lines) + "\n"


def save_results(
    results: list[dict],
    model: str,
    out_dir: Path,
    only: list[str] | None = None,
    run_at: datetime | None = None,
) -> tuple[Path, Path]:
    """把這次比對結果存成 .json（完整欄位）和 .md（給人看），回傳兩個檔案路徑。"""
    run_at = run_at or datetime.now()
    record = {
        "run_at": run_at.strftime("%Y-%m-%d %H:%M"),
        "model": model,
        "only": only,
        "summary": summarize(results),
        "results": [
            r | {"wrong_fields": [{"field": f, "actual": a, "expected": e} for f, a, e in r["wrong_fields"]]}
            for r in results
        ],
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{run_at:%Y-%m-%d_%H%M}_{model.replace('/', '-').replace(':', '-')}"
    json_path, md_path = out_dir / f"{stem}.json", out_dir / f"{stem}.md"
    json_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(_results_markdown(record), encoding="utf-8")
    return json_path, md_path


def _print_result(result: dict) -> None:
    case_id, outcome = result["case_id"], result["outcome"]
    if outcome == "ok":
        print(f"{case_id} OK", flush=True)
    elif outcome in ("unavailable", "error"):
        print(f"{case_id} 呼叫失敗：{result['error']}", flush=True)
    else:
        print(f"{case_id} 不一致：{result['raw_input']}", flush=True)
        for field, actual, expected in result["wrong_fields"]:
            print(f"    {field}: 得到 {actual!r}，答案 {expected!r}", flush=True)


def _evaluate(only: list[str] | None = None, delay: float = 0, output: Path | None = None) -> None:
    cases = [c for c in load_cases() if not only or c["case_id"] in only]
    model = model_name()
    print(f"模型：{model}，共 {len(cases)} 題", flush=True)
    results = evaluate_cases(cases, delay, on_result=_print_result)
    summary = summarize(results)
    if summary["answered"]:
        print(f"\n完全正確：{summary['ok']}/{summary['answered']}（{summary['accuracy']:.0%}）")
    print(f"模型暫時無法使用：{summary['unavailable']} 題")
    if output:
        json_path, md_path = save_results(results, model, output, only)
        print(f"結果檔：{md_path}、{json_path.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="E2 Requirement Agent")
    parser.add_argument("raw_input", nargs="?", help="要解析的需求句子")
    parser.add_argument("--eval", action="store_true", help="跑 data/requirements 的案例並和標準答案比對")
    parser.add_argument("--only", help="只跑這些題號，逗號分隔，例：Q007,Q032")
    parser.add_argument("--delay", type=float, default=0, help="每題之間等幾秒（免費額度用）")
    parser.add_argument("--output", type=Path, help="把結果檔存到這個資料夾，不給就不存")
    args = parser.parse_args()

    if args.eval:
        _evaluate(args.only.split(",") if args.only else None, args.delay, args.output)
    elif args.raw_input:
        result = run(AgentInput(execution_id="CLI", requirement_version=1, payload={"raw_input": args.raw_input}))
        print(result.model_dump_json(indent=2))
    else:
        parser.print_help()
