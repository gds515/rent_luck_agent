"""E5｜資訊風險判斷規則（Information Risk Rules）

這個檔案負責「怎麼檢查」：
- 讀取 data/risks/risk_rules.json 裡的規則
- 依照每條規則的 condition，檢查一筆房源有沒有觸發
- 觸發的話，產生一個 RiskFinding（風險項目）

原則（來自開發手冊 7.5）：
- 只判斷「刊登資訊」的完整性與一致性，不斷定詐騙、違法或房屋安全
- 沒有原文（raw_text 為 null）時，不做任何文字或矛盾判斷
- 0 代表免費，不算缺漏；null 才是缺漏（手冊 7.3）

condition 的四種寫法：
- is_null              欄位值是 null
- equals:值            欄位值剛好等於某個值
- text_contains:A|B    原文出現 A 或 B，而且前面沒有否定詞（非、不是、沒有…）
- custom:名稱          複雜判斷，呼叫下面 CUSTOM_CHECKS 裡的函式
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from schemas.risk import RiskFinding, RiskRulesRecord

# 規則檔的預設位置：專案根目錄/data/risks/risk_rules.json
DEFAULT_RULES_PATH = Path(__file__).resolve().parent.parent / "data" / "risks" / "risk_rules.json"


# ---------------------------------------------------------------------------
# 1. 讀取規則
# ---------------------------------------------------------------------------
def load_rules(path: str | Path = DEFAULT_RULES_PATH) -> list[RiskRulesRecord]:
    """讀取 risk_rules.json，並用 Pydantic 檢查每條規則格式正確。"""
    with open(path, encoding="utf-8") as f:
        raw_rules = json.load(f)
    return [RiskRulesRecord(**rule) for rule in raw_rules]


# ---------------------------------------------------------------------------
# 2. 文字搜尋工具
# ---------------------------------------------------------------------------
# 否定詞：出現在關鍵字前面，代表意思相反（「非頂加」≠「頂加」）
NEGATION_WORDS = ("並非", "不是", "沒有", "非", "無", "不", "未")
# 標點符號：往前找否定詞時，碰到標點就停（否定詞要在同一個短句裡才算）
CLAUSE_BREAK = re.compile(r"[，。、；！？,;!?\s]")
NEGATION_LOOKBACK = 4  # 最多往前看幾個字


# 否定詞和關鍵字中間允許出現的字：「不是頂加」「不屬於頂加」「並非為頂加」
NEGATION_FILLER = re.compile(r"(是|屬於|為|算)$")


def is_negated(text: str, start: int) -> bool:
    """
    檢查 text[start] 開始的關鍵字，是不是「緊接」在否定詞後面。
    - 「非頂加」「不是頂加」「不屬於頂加」→ 否定
    - 「不錯的頂加套房」→ 不算否定（「不」沒有緊接在關鍵字前）
    """
    before = text[max(0, start - NEGATION_LOOKBACK):start]
    clause = CLAUSE_BREAK.split(before)[-1]  # 只看最後一個標點之後的部分
    clause = NEGATION_FILLER.sub("", clause)
    return any(clause.endswith(word) for word in NEGATION_WORDS)


def find_affirmed(pattern: str, text: str | None) -> str | None:
    """
    在文字裡找 pattern，而且「沒有被否定」的第一個片段。
    例：「屋主直租，非頂樓加蓋」→ 找「頂樓加蓋」時，因為前面有「非」，所以不算。
    """
    if not text:
        return None
    for match in re.finditer(pattern, text):
        if not is_negated(text, match.start()):
            return match.group(0)
    return None


def find_plain(pattern: str, text: str | None) -> str | None:
    """單純找 pattern（不檢查否定詞），找到回傳片段，找不到回傳 None。"""
    if not text:
        return None
    match = re.search(pattern, text)
    return match.group(0) if match else None


# 中文數字 → 阿拉伯數字（押金「兩個月」用）
CHINESE_DIGITS = {"一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6}


def parse_amount(number: str, unit: str | None = None) -> int:
    """把「14,000」「1.4」+「萬」這類文字轉成整數金額。"""
    value = float(number.replace(",", ""))
    if unit == "萬":
        value *= 10000
    return int(round(value))


# ---------------------------------------------------------------------------
# 3. 自訂（custom）規則：需要同時比對兩個地方，無法用一句 condition 描述
#    每個函式回傳「證據文字」（觸發）或 None（沒觸發）
# ---------------------------------------------------------------------------

# --- 3-1 寵物矛盾 ---------------------------------------------------------
PET_ALLOWED_PATTERN = r"可養寵物|可養貓|可養狗|可養犬|寵物友善|歡迎寵物|可帶寵物"
PET_FORBIDDEN_PATTERN = r"禁止[^，。]{0,4}(寵物|犬|貓|狗)|禁養|不可養|不能養|謝絕寵物"


def check_pet_policy_conflict(listing: dict[str, Any]) -> str | None:
    """
    寵物規定前後不一致。比對三個地方：標題、內文、pet_policy 欄位。
    (1) 標題說可養、內文說禁止（或反過來）
    (2) 欄位是 allowed、內文說禁止；或欄位是 not_allowed、內文說可養
    """
    title = listing.get("title")
    raw_text = listing.get("raw_text")
    if not raw_text:  # 沒有原文就不判斷矛盾
        return None

    text_allows = find_plain(PET_ALLOWED_PATTERN, raw_text)
    text_forbids = find_plain(PET_FORBIDDEN_PATTERN, raw_text)

    title_allows = find_plain(PET_ALLOWED_PATTERN, title)
    if title_allows and text_forbids:
        return f"標題：「{title_allows}」；內文：「{text_forbids}」"
    title_forbids = find_plain(PET_FORBIDDEN_PATTERN, title)
    if title_forbids and text_allows:
        return f"標題：「{title_forbids}」；內文：「{text_allows}」"

    policy = listing.get("fields", {}).get("pet_policy")
    if policy == "allowed" and text_forbids:
        return f"寵物欄位：allowed；內文：「{text_forbids}」"
    if policy == "not_allowed" and text_allows:
        return f"寵物欄位：not_allowed；內文：「{text_allows}」"
    return None


# --- 3-2 管理費：內文說「已含」，欄位卻另外收 -----------------------------
FEE_INCLUDED_PATTERN = r"(?<!不)(已含|包含|含)管理費|管理費(已)?(包含在|含在)(房租|租金)"


def check_fee_included_but_charged(listing: dict[str, Any]) -> str | None:
    fee = listing.get("fields", {}).get("management_fee")
    if fee is None or fee <= 0:
        return None
    evidence = find_plain(FEE_INCLUDED_PATTERN, listing.get("raw_text"))
    if evidence:
        return f"內文：「{evidence}」；管理費欄位：{fee} 元"
    return None


# --- 3-3 數字矛盾：內文寫的金額 ≠ 欄位的金額 -----------------------------
# 「月租14000元」「租金：1.4萬」「月租租補後8000」；排除「租金補貼3000元」
RENT_TEXT_PATTERN = r"(?:月租金?|租金|房租)(?!補)[^\d，。]{0,6}?(\d[\d,]*(?:\.\d+)?)\s*(萬)?"
# 有附帶條件的價格：「租補後」「補貼後」「雙人」「兩人」…
# 這類價格不是一般租金，不能拿來判斷矛盾
CONDITIONAL_PRICE_WORDS = r"租補|補貼|補助|雙人|兩人|二人|2人"
# 沒有「月租／租金」字樣的有條件價格：「租補後8000元」「補貼後實付約9000」
CONDITIONAL_PRICE_PATTERN = r"(?:租補|補貼|補助)後[^\d，。]{0,4}?(\d[\d,]*(?:\.\d+)?)\s*(萬)?"
# 「管理費500元」「管理費每月1000」「管理費0」
FEE_TEXT_PATTERN = r"管理費[^\d，。]{0,3}?(\d[\d,]*)\s*元?"
FEE_FREE_PATTERN = r"免管理費|無管理費|管理費全免|管理費0元"
# 「押金兩個月」「押金2個月」
DEPOSIT_MONTHS_PATTERN = r"押金[^\d，。]{0,2}?([一二兩三四五六1-6])\s*個月"
# 「押金30000元」
DEPOSIT_AMOUNT_PATTERN = r"押金[^\d，。]{0,3}?(\d[\d,]*)\s*元"


def _clause_around(text: str, start: int, end: int) -> str:
    """取出 text[start:end] 所在的短句（前後碰到標點為止）。"""
    left = max((text.rfind(p, 0, start) for p in "，。；！？,;"), default=-1) + 1
    rights = [i for i in (text.find(p, end) for p in "，。；！？,;") if i != -1]
    return text[left:min(rights) if rights else len(text)]


def check_rent_text_mismatch(listing: dict[str, Any]) -> str | None:
    """
    內文寫的租金 ≠ 欄位租金 → 矛盾。
    房東常寫多種價格，例如「單人月租10000，（雙人）月租12000，租補後8000」：
    1. 找出內文所有租金數字，同一短句有「租補／補貼／雙人…」的算「有條件價格」
    2. 欄位租金等於其中任何一個 → 一致，不算矛盾
    3. 都不相等，而且至少有一個「一般價格」→ 矛盾
    4. 只有「有條件價格」→ 無法判斷，不報
    """
    rent = listing.get("fields", {}).get("rent")
    raw_text = listing.get("raw_text")
    if rent is None or not raw_text:
        return None

    plain_mentions = []
    all_amounts = set()
    for match in re.finditer(RENT_TEXT_PATTERN, raw_text):
        amount = parse_amount(match.group(1), match.group(2))
        all_amounts.add(amount)
        clause = _clause_around(raw_text, match.start(), match.end())
        if not re.search(CONDITIONAL_PRICE_WORDS, clause):
            plain_mentions.append(match.group(0))
    for match in re.finditer(CONDITIONAL_PRICE_PATTERN, raw_text):
        all_amounts.add(parse_amount(match.group(1), match.group(2)))

    if rent in all_amounts or not plain_mentions:
        return None
    return f"內文：「{plain_mentions[0]}」；租金欄位：{rent} 元"


def check_management_fee_text_mismatch(listing: dict[str, Any]) -> str | None:
    fee = listing.get("fields", {}).get("management_fee")
    raw_text = listing.get("raw_text")
    if fee is None or not raw_text:
        return None
    free = find_plain(FEE_FREE_PATTERN, raw_text)
    if free and fee > 0:
        return f"內文：「{free}」；管理費欄位：{fee} 元"
    match = re.search(FEE_TEXT_PATTERN, raw_text)
    if match and parse_amount(match.group(1)) != fee:
        return f"內文：「{match.group(0)}」；管理費欄位：{fee} 元"
    return None


def check_deposit_text_mismatch(listing: dict[str, Any]) -> str | None:
    fields = listing.get("fields", {})
    deposit, rent = fields.get("deposit"), fields.get("rent")
    raw_text = listing.get("raw_text")
    if deposit is None or not raw_text:
        return None

    # 先找「押金兩個月」，再找「押金30000元」（順序不能反，否則「押金2個月」會被當成 2 元）
    match = re.search(DEPOSIT_MONTHS_PATTERN, raw_text)
    if match:
        if rent is None:
            return None
        digit = match.group(1)
        months = CHINESE_DIGITS.get(digit) or int(digit)
        expected = months * rent
        if expected != deposit:
            return f"內文：「{match.group(0)}」（{expected} 元）；押金欄位：{deposit} 元"
        return None

    match = re.search(DEPOSIT_AMOUNT_PATTERN, raw_text)
    if match and parse_amount(match.group(1)) != deposit:
        return f"內文：「{match.group(0)}」；押金欄位：{deposit} 元"
    return None


# custom 規則名稱 → 對應的檢查函式
CUSTOM_CHECKS = {
    "pet_policy_conflict": check_pet_policy_conflict,
    "fee_included_but_charged": check_fee_included_but_charged,
    "rent_text_mismatch": check_rent_text_mismatch,
    "management_fee_text_mismatch": check_management_fee_text_mismatch,
    "deposit_text_mismatch": check_deposit_text_mismatch,
}


# ---------------------------------------------------------------------------
# 4. 套用單一規則
# ---------------------------------------------------------------------------
def apply_rule(rule: RiskRulesRecord, listing: dict[str, Any]) -> RiskFinding | None:
    """
    用一條規則檢查一筆房源。
    觸發 → 回傳 RiskFinding；沒觸發 → 回傳 None。

    listing 格式：{"listing_id", "title", "raw_text", "fields": {...}}
    """
    fields = listing.get("fields", {})
    condition = rule.condition
    evidence: str | None = None

    # (a) is_null：欄位值是 null（欄位不存在也視為 null）
    if condition == "is_null":
        if fields.get(rule.field) is not None:
            return None

    # (b) equals:xxx：欄位值剛好等於 xxx
    elif condition.startswith("equals:"):
        target = condition.split(":", 1)[1]
        if fields.get(rule.field) != target:
            return None
        if rule.field == "pet_policy":
            evidence = find_plain(r"寵物須議|寵物可議|寵物面議", listing.get("raw_text"))

    # (c) text_contains:A|B：原文出現 A 或 B，且沒有被否定
    elif condition.startswith("text_contains:"):
        keywords = condition.split(":", 1)[1]
        evidence = find_affirmed(keywords, listing.get("raw_text"))
        if evidence is None:
            return None

    # (d) custom:名稱：呼叫上面寫好的自訂函式
    elif condition.startswith("custom:"):
        name = condition.split(":", 1)[1]
        check = CUSTOM_CHECKS.get(name)
        if check is None:
            raise ValueError(f"找不到自訂規則 {name}（rule_id={rule.rule_id}）")
        evidence = check(listing)
        if evidence is None:
            return None

    else:
        raise ValueError(f"不認得的 condition：{condition}（rule_id={rule.rule_id}）")

    return RiskFinding(
        type=rule.type,
        severity=rule.severity,
        field=rule.field,
        message=rule.message,
        evidence=evidence,
    )


# ---------------------------------------------------------------------------
# 5. 套用全部規則 + 去除重複
# ---------------------------------------------------------------------------
# 同一個欄位若被多條規則抓到，只留最重要的那個：矛盾 > 需確認 > 缺漏
# 例：R003 的 pet_policy 是 unknown（缺漏），但同時有矛盾 → 只報矛盾
TYPE_PRIORITY = {"inconsistency": 3, "needs_confirmation": 2, "missing_information": 1}


def apply_all_rules(
    listing: dict[str, Any], rules: list[RiskRulesRecord] | None = None
) -> list[RiskFinding]:
    """用所有規則檢查一筆房源，回傳去重後的風險清單。"""
    if rules is None:
        rules = load_rules()

    best_by_field: dict[str, RiskFinding] = {}
    for rule in rules:
        finding = apply_rule(rule, listing)
        if finding is None:
            continue
        current = best_by_field.get(finding.field)
        if current is None or TYPE_PRIORITY[finding.type] > TYPE_PRIORITY[current.type]:
            best_by_field[finding.field] = finding

    return list(best_by_field.values())


from math import isfinite
from schemas.listing import Listing, MarketReferenceRecord
from schemas.risk import PriceAnomalyPolicy, RiskResult

DEFAULT_MARKET_PATH = Path(__file__).resolve().parents[1] / "data/listings/market_reference.json"


def load_market_references(path: Path | str = DEFAULT_MARKET_PATH) -> list[MarketReferenceRecord]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("行情 JSON 最外層必須為陣列")
    records = [MarketReferenceRecord.model_validate(item) for item in data]
    ids = set()
    groups = {}
    for record in records:
        if record.reference_id in ids:
            raise ValueError(f"行情 reference_id 重複：{record.reference_id}")
        ids.add(record.reference_id)
        if record.size_min is None:
            continue  # 舊版未分組資料僅供讀取，不參與價格判斷。
        key = (record.city.replace("台北", "臺北"), record.district,
               record.room_type, record.period, record.source_id)
        groups.setdefault(key, []).append(record)
    for group in groups.values():
        ordered = sorted(group, key=lambda r: r.size_min)
        for previous, current in zip(ordered, ordered[1:]):
            if previous.size_max is None or previous.size_max > current.size_min:
                raise ValueError(f"行情坪數區間重疊：{previous.reference_id} / {current.reference_id}")
    return records


def assess_price(
    listing: Listing, references: list[MarketReferenceRecord],
    policy: PriceAnomalyPolicy | None = None,
) -> RiskResult:
    policy = policy or PriceAnomalyPolicy()
    result = RiskResult(listing_id=listing.listing_id, risk_level="low", risk_score=0)

    def pending(field: str, message: str) -> RiskResult:
        result.findings.append(RiskFinding(
            type="needs_confirmation", severity="low", field=field, message=message,
            evidence=f"listing_id={listing.listing_id}",
        ))
        result.verification_questions.append(message)
        result.risk_score = 1
        return result

    if listing.size_ping is None or not isfinite(listing.size_ping) or listing.size_ping <= 0:
        return pending("size_ping", "請確認房源的有效坪數，補齊後才能比較行情。")
    if listing.rent is None or listing.rent <= 0:
        return pending("rent", "請確認房源的實際月租金，補齊後才能比較行情。")
    location = listing.location
    if not location or not location.city or not location.district:
        return pending("location", "請確認房源縣市與行政區，才能選擇對應行情。")
    if (not listing.source_date or not listing.source_id or listing.room_type == "unknown"
            or listing.source_type != "open_dataset"):
        return pending("market_reference", "請確認房源期間、來源與房型，才能選擇對應行情。")
    matches = [r for r in references if (
        r.city.replace("台北", "臺北") == location.city.replace("台北", "臺北")
        and r.district == location.district and r.room_type == listing.room_type
        and r.period == listing.source_date[:7] and r.source_id == listing.source_id
        and r.size_min is not None and r.size_min <= listing.size_ping
        and (r.size_max is None or listing.size_ping < r.size_max)
    )]
    if len(matches) != 1:
        return pending("market_reference", "缺少唯一且同來源、期間、地區、房型與坪數的行情，請補充可比較資料。")
    reference = matches[0]
    if (reference.sample_size < policy.min_sample_size
            or reference.median_rent is None or reference.median_rent <= 0):
        return pending("market_reference", f"行情 {reference.reference_id} 樣本不足或參考租金無效；"
                       f"樣本 {reference.sample_size} 筆，至少需要 {policy.min_sample_size} 筆，請補充行情。")
    ratio = listing.rent / reference.median_rent
    if ratio < policy.low_ratio or ratio > policy.high_ratio:
        direction = "偏低" if ratio < policy.low_ratio else "偏高"
        result.findings.append(RiskFinding(
            type="price_anomaly", severity="medium", field="rent",
            message=f"月租金相較同組歷史行情{direction}，需確認費用與承租條件。",
            evidence=(f"reference_id={reference.reference_id}; source_id={reference.source_id}; "
                      f"period={reference.period}; city={reference.city}; district={reference.district}; "
                      f"room_type={reference.room_type}; size_range=[{reference.size_min}, {reference.size_max}); "
                      f"size_ping={listing.size_ping}; rent={listing.rent}; median_rent={reference.median_rent}; "
                      f"sample_size={reference.sample_size}; ratio={ratio:.4f}; "
                      f"low_ratio={policy.low_ratio}; high_ratio={policy.high_ratio}"),
        ))
        result.verification_questions.append("請確認租金是否另計管理費、其他費用，或有特殊承租條件？")
        result.risk_score = 2
    return result
