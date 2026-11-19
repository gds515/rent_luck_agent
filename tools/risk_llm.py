"""E5｜Gemini 輔助檢查（規則負責判斷，Gemini 補充語意與表達）

B. 原文語意檢查 semantic_check()
   - 只有房源有原文（raw_text）時才使用
   - 請 Gemini 找出規則漏掉的「需確認」或「矛盾」
   - Gemini 的結果一律經過程式檢查才採用：
       * 證據必須真的出現在標題或原文中（不採用 Gemini 編造的內容）
       * 欄位只能是 E5 已定義的類別
       * 嚴重度與預設說明由 risk_rules.json 決定，不由 Gemini 決定
       * 說明中出現「違法、詐騙」等斷定用語時，改用規則的說明

C. 個人化建議提問 personalize_questions()
   - 依「已找到的風險」與「使用者需求」改寫確認問題，語氣較親切
   - 不能新增或刪除風險：題數必須與風險項目相同，否則不採用

任何 Gemini 錯誤（逾時、未設定金鑰、格式不符）都由呼叫端退回只用規則的結果。
Gemini 由 services/gemini_client.py 的 get_llm() 提供（E1）。
"""
from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

import logging

from schemas.risk import RiskFinding, RiskRulesRecord

logger = logging.getLogger(__name__)

# Gemini 找到的風險，說明前會加上這個標記
LLM_TAG = "【AI 語意檢查】"

# 不可出現在說明中的斷定用語（手冊 7.5：不斷定詐騙、違法或房屋安全）
ACCUSING_WORDS = ("違法", "非法", "詐騙", "違建", "危險")

# Gemini 只能使用這些欄位（都是 E5 已定義的風險類別）
LLMField = Literal[
    "rooftop_addition", "window", "sublease", "other_fees", "shared_electricity",
    "pet_policy", "rent", "deposit", "management_fee", "electricity_fee", "water_fee",
]

FIELD_DESCRIPTIONS = {
    "rooftop_addition": "頂樓加蓋或屋頂增建",
    "window": "房間沒有對外窗、窗戶面向室內或走廊",
    "sublease": "二房東、轉租、出租人不是屋主",
    "other_fees": "還有其他費用未說明金額（清潔費、網路費、雜費等）",
    "shared_electricity": "公共電費分攤，實際電費不易估算",
    "pet_policy": "寵物規定需確認，或前後說法不一致",
    "rent": "租金說法不一致或附帶條件",
    "deposit": "押金說法不一致",
    "management_fee": "管理費說法不一致",
    "electricity_fee": "電費計價方式不清楚或前後不一致",
    "water_fee": "水費計價方式不清楚或前後不一致",
}


# ---------------------------------------------------------------------------
# Gemini 回傳格式（只在這個檔案內部使用，不是組內共用的資料格式）
# ---------------------------------------------------------------------------
class LLMRiskItem(BaseModel):
    field: LLMField
    type: Literal["needs_confirmation", "inconsistency"]
    evidence: str = Field(description="逐字複製標題或原文中的片段，不可改寫")
    description: str = Field(description="一句話說明需要確認的地方")


class LLMRiskCheck(BaseModel):
    items: list[LLMRiskItem] = Field(default_factory=list)


class LLMQuestions(BaseModel):
    questions: list[str]


def _call_structured(llm: Any, schema: type[BaseModel], messages: list) -> BaseModel:
    """請 Gemini 依指定格式回答；回傳 dict 時也轉成 Pydantic 物件。"""
    result = llm.with_structured_output(schema).invoke(messages)
    if isinstance(result, schema):
        return result
    return schema.model_validate(result)


# ---------------------------------------------------------------------------
# B. 原文語意檢查
# ---------------------------------------------------------------------------
SEMANTIC_SYSTEM_PROMPT = """你是租屋刊登資訊的檢查助手，協助學生找出刊登內容中需要向房東確認的地方。
規則：
1. 只檢查刊登資訊是否需要確認、或前後說法不一致；不要判斷是否詐騙、違法或房屋是否安全。
2. 只能根據提供的標題與原文判斷，不要推測沒有寫出來的事。
3. evidence 必須逐字複製標題或原文中的片段，不可改寫、不可摘要。
4. 「已由規則找到的項目」不需要用相同類型重複回報；但若同一欄位有更嚴重的情況
   （例如規則只發現資訊缺漏，你卻發現標題、內文或欄位的說法前後不一致），請回報為 inconsistency。
5. 注意否定說法：例如「不是頂加」「非二房東」代表沒有該情況，不要回報。
6. 沒有需要回報的項目時，回傳空的 items。
可使用的 field：
{fields}"""


def _normalize(text: str) -> str:
    """去掉空白，避免 Gemini 多加或少加空格就被判定為找不到。"""
    return re.sub(r"\s+", "", text or "")


def _evidence_in_source(evidence: str, listing: dict[str, Any]) -> bool:
    source = _normalize(listing.get("title") or "") + _normalize(listing.get("raw_text") or "")
    evidence = _normalize(evidence)
    return bool(evidence) and evidence in source


def _rule_for(field: str, risk_type: str, rules: list[RiskRulesRecord]) -> RiskRulesRecord | None:
    """找出同欄位、同類型的規則，用它的嚴重度與說明。"""
    for rule in rules:
        if rule.field == field and rule.type == risk_type:
            return rule
    return None


def _to_finding(item: LLMRiskItem, rules: list[RiskRulesRecord]) -> RiskFinding:
    rule = _rule_for(item.field, item.type, rules)
    if rule is not None:
        severity, fallback_message = rule.severity, rule.message
    elif item.type == "inconsistency":
        severity, fallback_message = "high", "刊登資訊前後不一致，需向房東確認"
    else:
        severity, fallback_message = "medium", "刊登文字有需要向房東確認的地方"

    description = item.description.strip()
    if not description or any(word in description for word in ACCUSING_WORDS):
        description = fallback_message
    return RiskFinding(
        type=item.type,
        severity=severity,
        field=item.field,
        message=LLM_TAG + description,
        evidence=item.evidence.strip(),
    )


def semantic_check(
    listing: dict[str, Any],
    rule_findings: list[RiskFinding],
    rules: list[RiskRulesRecord],
    llm: Any,
) -> list[RiskFinding]:
    """
    B：請 Gemini 找出規則漏掉的風險，回傳「通過檢查」的 RiskFinding。
    沒有原文時直接回傳空清單（不呼叫 Gemini）。Gemini 出錯時會丟出例外，由呼叫端處理。
    """
    if not listing.get("raw_text"):
        return []

    fields_text = "\n".join(f"- {k}：{v}" for k, v in FIELD_DESCRIPTIONS.items())
    found_text = "\n".join(f"- {f.field}：{f.message}" for f in rule_findings) or "（無）"
    user_prompt = (
        f"標題：{listing.get('title') or ''}\n"
        f"原文：{listing.get('raw_text')}\n"
        f"結構化欄位：{json.dumps(listing.get('fields', {}), ensure_ascii=False, default=str)}\n"
        f"已由規則找到的項目：\n{found_text}"
    )
    messages = [
        ("system", SEMANTIC_SYSTEM_PROMPT.format(fields=fields_text)),
        ("human", user_prompt),
    ]
    result = _call_structured(llm, LLMRiskCheck, messages)

    # 只採用證據真的出現在標題或原文中的項目；其餘記錄下來方便檢查 Gemini 的表現
    accepted = []
    for item in result.items:
        if _evidence_in_source(item.evidence, listing):
            accepted.append(_to_finding(item, rules))
        else:
            logger.info("不採用（證據不在原文中）：%s／%s／%s", item.field, item.type, item.evidence)
    logger.info(
        "Gemini 語意檢查（%s）：回報 %d 項，採用 %d 項",
        listing.get("listing_id"), len(result.items), len(accepted),
    )
    for item in result.items:
        logger.info("  Gemini 回報：%s／%s／證據「%s」／%s", item.field, item.type, item.evidence, item.description)
    return accepted


# ---------------------------------------------------------------------------
# C. 個人化建議提問
# ---------------------------------------------------------------------------
QUESTION_SYSTEM_PROMPT = """你是陪學生找房的助手，要幫學生寫出看房前可以問房東的問題。
規則：
1. 每個風險項目寫一個問題，題數與順序必須和風險項目完全相同。
2. 不能新增或刪除風險，也不要提到清單以外的問題。
3. 如果使用者需求和該風險有關（例如要養貓、有預算上限），請在問題中自然地提到。
4. 使用繁體中文，語氣親切自然，每題一到兩句。
5. 不要使用「違法」「詐騙」「危險」等斷定用語。"""


def _requirement_summary(requirement: Any) -> str:
    """把 E2 的需求（Pydantic 物件或 dict）整理成文字，只保留有填的欄位。"""
    if requirement is None:
        return "（未提供）"
    if hasattr(requirement, "model_dump"):
        requirement = requirement.model_dump(mode="json")
    useful = {k: v for k, v in requirement.items() if v not in (None, [], "") and k != "raw_input"}
    raw_input = requirement.get("raw_input")
    text = json.dumps(useful, ensure_ascii=False)
    return f"使用者原話：{raw_input}\n解析結果：{text}" if raw_input else text


def personalize_questions(
    findings: list[RiskFinding],
    template_questions: list[str],
    requirement: Any,
    llm: Any,
) -> list[str]:
    """
    C：依風險與使用者需求改寫確認問題。
    題數不符或有斷定用語時丟出 ValueError，由呼叫端退回模板問題。
    """
    if not findings:
        return []
    items_text = "\n".join(
        f"{i}. [{f.type}／{f.severity}] {f.message}"
        + (f"（證據：{f.evidence}）" if f.evidence else "")
        + f"\n   原本的問題：{q}"
        for i, (f, q) in enumerate(zip(findings, template_questions), start=1)
    )
    messages = [
        ("system", QUESTION_SYSTEM_PROMPT),
        ("human", f"使用者需求：\n{_requirement_summary(requirement)}\n\n風險項目：\n{items_text}"),
    ]
    result = _call_structured(llm, LLMQuestions, messages)
    questions = [q.strip() for q in result.questions]

    if len(questions) != len(findings) or not all(questions):
        raise ValueError(f"題數不符：風險 {len(findings)} 項，Gemini 回傳 {len(questions)} 題")
    if any(word in q for q in questions for word in ACCUSING_WORDS):
        raise ValueError("Gemini 的問題含有斷定用語")
    return questions