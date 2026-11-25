"""E5｜Rental Information Risk Agent

這個檔案負責「整體流程」：
1. 接收一筆房源
2. 呼叫 tools/risk_rules.py 跑完所有規則
3. 針對每個風險產生「建議向房東確認的問題」
4. 包成 RiskResult（schemas/risk.py 定義的格式）回傳

W2 原型：只用規則（不呼叫 Gemini）。W5 再加入 Gemini 文字語意檢查。
W3：新增 risk_level（整體風險等級）與 risk_score（風險總分，供 E6 計算資訊完整度）。
W4：加入 Gemini（tools/risk_llm.py），規則負責判斷，Gemini 補充：
    B. 有原文時，找出規則漏掉的風險（證據必須出現在原文中才採用）
    C. 依風險與使用者需求，改寫成較親切的確認問題
    Gemini 失敗時自動退回只用規則的結果。

組長的規定：輸入／輸出格式一律從 schemas 匯入，不在這裡重複定義。
TODO（W4，E1）：在 graph/workflow.py 加入 risk_node 接上 LangGraph。
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from schemas.common import AgentEnvelope
from schemas.listing import Listing
from schemas.risk import PriceAnomalyPolicy, RiskFinding, RiskResult, RiskRulesRecord
from tools.risk_llm import personalize_questions, semantic_check
from tools.risk_rules import (
    DEFAULT_MARKET_PATH, TYPE_PRIORITY, apply_all_rules, assess_price,
    load_market_references, load_rules,
)

logger = logging.getLogger(__name__)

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


# ---------------------------------------------------------------------------
# 風險總分（risk_score）與整體風險等級（risk_level）
# 每個風險項目依 severity 給分，加總就是 risk_score（越高風險越多）：
#   high 3 分、medium 2 分、low 1 分
# risk_level 由 risk_score 決定：
#   - 有任何 high 項目，或總分 ≥ 6 → high
#   - 總分 3～5                     → medium
#   - 總分 0～2                     → low
# 例：電費、水費缺漏（medium 2 分 × 2 = 4 分）→ risk_score 4、risk_level medium
# 注意：只有一項 medium（2 分）時整體為 low，該項目仍會個別列出提醒
# risk_score 交給 E6 換算資訊完整度；換算公式由 E6 決定
# ---------------------------------------------------------------------------
SEVERITY_POINTS = {"high": 3, "medium": 2, "low": 1}
HIGH_THRESHOLD = 6    # 總分達到這個數字 → high
MEDIUM_THRESHOLD = 3  # 總分達到這個數字 → medium


def compute_risk_score(findings: list[RiskFinding]) -> int:
    """風險總分：所有風險項目的 severity 分數加總。"""
    return sum(SEVERITY_POINTS[f.severity] for f in findings)


def compute_risk_level(findings: list[RiskFinding]) -> str:
    """依風險總分計算整體風險等級。"""
    if any(f.severity == "high" for f in findings):
        return "high"
    score = compute_risk_score(findings)
    if score >= HIGH_THRESHOLD:
        return "high"
    if score >= MEDIUM_THRESHOLD:
        return "medium"
    return "low"


def build_question(finding: RiskFinding) -> str:
    """依風險項目產生一個確認問題。"""
    if finding.type == "inconsistency":
        # 矛盾的問題直接附上證據，讓使用者知道哪裡衝突
        return f"刊登資訊不一致（{finding.evidence}），請向房東確認實際情況。"
    if finding.type == "price_anomaly":
        return "請向房東確認租金、計價方式及是否包含其他費用。"
    return QUESTION_TEMPLATES.get(finding.field, f"請向房東確認「{finding.field}」的資訊。")