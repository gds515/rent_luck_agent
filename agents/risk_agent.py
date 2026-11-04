"""risk_agent — E1-E6 implementation placeholder.

Import input/output models from schemas; never duplicate contracts here.
"""

# TODO: Implement this agent and connect it in graph/workflow.py.
"""E5｜Rental Information Risk Agent

這個檔案負責「整體流程」：
1. 接收一筆房源
2. 呼叫 tools/risk_rules.py 跑完所有規則
3. 針對每個風險產生「建議向房東確認的問題」
4. 包成 RiskResult（schemas/risk.py 定義的格式）回傳

W2 原型：只用規則（不呼叫 Gemini）。W5 再加入 Gemini 文字語意檢查。
"""
from __future__ import annotations

from typing import Any

from schemas.risk import RiskFinding, RiskResult, RiskRulesRecord
from tools.risk_rules import apply_all_rules, load_rules

# 每個欄位對應的確認問題（risk_rules.json 新增欄位時，這裡也要加）
QUESTION_TEMPLATES: dict[str, str] = {
    "rent": "月租金是多少？",
    "deposit": "押金是幾個月租金？",
    "management_fee": "管理費每月多少？是否另外收取？",
    "electricity_fee": "電費如何計價？每度多少元？",
    "water_fee": "水費如何計算？",
    "pet_policy": "是否允許飼養寵物？若可以，有哪些限制？",
    "size_ping": "房間坪數是多少？",
    "room_type": "房型是套房還是雅房？",
    "rooftop_addition": "此房源是否為頂樓加蓋？夏季隔熱與漏水狀況如何？",
    "window": "房間是否有對外窗？通風與採光情況如何？",
    "sublease": "出租人是否為屋主，或已取得屋主書面同意轉租？",
    "other_fees": "除了租金，還有哪些費用（清潔費、網路費等）？各多少錢？",
    "shared_electricity": "公共電費如何分攤（依人數、依度數或固定金額）？每月大約多少？",
}


def build_question(finding: RiskFinding) -> str:
    """依風險項目產生一個確認問題。"""
    if finding.type == "inconsistency":
        # 矛盾的問題直接附上證據，讓使用者知道哪裡衝突
        return f"刊登資訊不一致（{finding.evidence}），請向房東確認實際情況。"
    return QUESTION_TEMPLATES.get(finding.field, f"請向房東確認「{finding.field}」的資訊。")


def normalize_listing(listing: dict[str, Any]) -> dict[str, Any]:
    """
    統一房源格式成 {"listing_id", "title", "raw_text", "fields": {...}}。
    - 測試案例（risk_cases.json）本來就是這個格式
    - E3 的 RentalListing（手冊 7.3）是攤平的，這裡把其他欄位收進 fields，
      並把 location 裡的 address 拿出來放在 fields["address"]
    """
    if "fields" in listing:
        return listing
    meta_keys = {"listing_id", "title", "raw_text", "location"}
    fields = {k: v for k, v in listing.items() if k not in meta_keys}
    location = listing.get("location") or {}
    fields["address"] = location.get("address")
    return {
        "listing_id": listing.get("listing_id"),
        "title": listing.get("title"),
        "raw_text": listing.get("raw_text"),
        "fields": fields,
    }


def run_risk_agent(
    listing: dict[str, Any], rules: list[RiskRulesRecord] | None = None
) -> RiskResult:
    """Risk Agent 主程式：輸入一筆房源，輸出 RiskResult。"""
    listing = normalize_listing(listing)
    findings = apply_all_rules(listing, rules)
    questions = [build_question(f) for f in findings]
    return RiskResult(
        listing_id=listing["listing_id"],
        findings=findings,
        verification_questions=questions,
    )


def run_risk_agent_batch(listings: list[dict[str, Any]]) -> list[RiskResult]:
    """一次檢查多筆房源；規則只讀一次。"""
    rules = load_rules()
    return [run_risk_agent(listing, rules) for listing in listings]


# 直接執行這個檔案時：用測試案例跑一次，印出結果
if __name__ == "__main__":
    import json
    from pathlib import Path

    cases_path = Path(__file__).resolve().parent.parent / "data" / "risks" / "risk_cases.json"
    with open(cases_path, encoding="utf-8") as f:
        cases = json.load(f)

    for case, result in zip(cases, run_risk_agent_batch(cases)):
        print(f"=== {case['case_id']}｜{case['title']} ===")
        if not result.findings:
            print("  沒有發現資訊風險")
        for finding in result.findings:
            print(f"  [{finding.severity}] {finding.type}｜{finding.field}｜{finding.message}")
            if finding.evidence:
                print(f"      證據：{finding.evidence}")
        for q in result.verification_questions:
            print(f"  ？ {q}")
        print()
