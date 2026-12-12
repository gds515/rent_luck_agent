"""RentLuck 多代理人租屋系統 - E6 房源比價與推薦決策介面"""
from html import escape
import pandas as pd
import streamlit as st

import os
import re
import uuid
import hashlib
import json
from pathlib import Path
from dotenv import load_dotenv
import graph.workflow as workflow
from schemas.comparison import ScoringWeights
from schemas.requirement import Requirement
from services.location_hints import location_display
from services.analysis_progress import initial_progress, update_progress, render_progress
from services.comparison_advice import generate_comparison_advice
from tools.nl_parser import parse_rental_chat_prompt
from tools.rent_bounds import parse_rent_bounds

load_dotenv()


def _fallback_requirement_extractor(raw_text: str) -> Requirement:
    """當未設定 GEMINI_API_KEY 時，使用本地規則引擎解析需求，確保 LangGraph 全流程可離線運作。"""
    # 從最新一輪開始取得各欄位，讓後續修改覆蓋先前的需求。
    parsed = {}
    for turn in reversed(raw_text.splitlines()):
        for key, value in parse_rental_chat_prompt(turn, {}).items():
            if key not in parsed and key not in ("reply", "confirmed_slots"):
                parsed[key] = value
    room_map = {
        "independent_suite": "independent_studio",
        "shared_suite": "shared_suite",
        "rooftop": "rooftop",
        "whole_floor": "whole_floor",
    }
    raw_room = parsed.get("room_type")
    mapped_room = room_map.get(raw_room, raw_room)
    bounds = parse_rent_bounds(raw_text)
    budget = bounds.get("rent_budget_max")
    budget_min = bounds.get("rent_budget_min")
    commute = parsed.get("commute_mins")
    # 本地備援僅辨識明確的常見條件；未提及的項目不自行推測。
    preference_terms = {
        "洗衣機": "washing_machine", "冷氣": "air_conditioner", "冰箱": "refrigerator",
        "熱水器": "water_heater", "衣櫃": "wardrobe", "書桌": "desk",
        "網路": "internet", "電視": "television", "陽台": "balcony",
        "可養貓": "cats_allowed", "可以養貓": "cats_allowed", "能養貓": "cats_allowed",
        "可養寵物": "pets_allowed", "可以養寵物": "pets_allowed", "可養狗": "pets_allowed",
    }
    conditions = {}
    for clause in re.split(r"[，,。；;\n]", raw_text):
        if any(word in clause for word in ("不需要", "不要", "不必", "不用", "不養", "不可以", "不能養")):
            continue
        soft = any(word in clause for word in ("希望", "最好", "偏好", "想要", "加分"))
        for term, code in preference_terms.items():
            if term in clause:
                conditions[code] = soft
        if re.search(r"空間.{0,4}(?:大|寬敞)|(?:大|寬敞).{0,4}空間|\d+(?:\.\d+)?\s*坪", clause):
            conditions[clause.strip()] = soft
    must_have = [item for item, soft in conditions.items() if not soft]
    nice_to_have = [item for item, soft in conditions.items() if soft]
    pet = next((item for item in reversed(list(conditions)) if item in ("cats_allowed", "pets_allowed")), None)
    missing = [] if budget is not None or budget_min is not None else ["rent_budget_max"]
    questions = [] if not missing else ["請問您的每月租金預算上限是多少元？"]
    if budget_min is not None and budget is not None and budget_min > budget:
        questions.append("租金下限高於上限，請確認希望的租金區間。")

    return Requirement(
        requirement_id=f"REQ_{uuid.uuid4().hex[:8]}",
        raw_input=raw_text,
        rent_budget_min=budget_min,
        rent_budget_max=int(budget) if budget is not None else None,
        total_monthly_budget_max=None,
        room_type=mapped_room,
        pet_requirement=pet,
        commute_max_minutes=int(commute) if commute is not None else None,
        commute_is_hard_constraint=bool(parsed.get("enable_commute", False)),
        transport_mode=None,
        destination="NCCU" if commute is not None else None,
        preferred_areas=[],
        must_have=must_have,
        nice_to_have=nice_to_have,
        missing_required_fields=missing,
        clarification_questions=questions,
    )


def _get_configured_graph():
    """有 Gemini API key 或 Vertex 憑證時使用 Gemini，否則使用本地解析。"""
    has_credentials = bool(
        os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        or os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
        or (Path(__file__).resolve().parent / "vertex.json").is_file()
    )
    if has_credentials:
        return workflow.build_graph()
    try:
        return workflow.build_graph(extractor=_fallback_requirement_extractor)
    except TypeError:
        return workflow.build_graph()



def _convert_workflow_state_to_cases(state: dict, weights: ScoringWeights | None = None) -> list[dict]:
    """將 E1~E6 LangGraph 狀態機輸出轉為 E6 Bento 卡片渲染格式（100% 對齊渲染鍵名）。"""
    comparison = state.get("comparison_result")
    if not comparison:
        return []

    listings_map = {x.listing_id: x for x in state.get("listings", [])}
    costs_map = {x.listing_id: x for x in state.get("cost_results", [])}
    risks_map = {x.listing_id: x for x in state.get("risk_results", [])}
    commutes_map = {}
    for c in state.get("commute_results", []):
        commutes_map.setdefault(c.listing_id, []).append(c)

    converted = []
    for item in comparison.results:
        listing = listings_map.get(item.listing_id)
        if not listing:
            continue
        cost = costs_map.get(item.listing_id)
        risk = risks_map.get(item.listing_id)
        requested_mode = state.get("requirement").transport_mode if state.get("requirement") else None
        avail_c = [c for c in commutes_map.get(item.listing_id, []) if c.duration_minutes is not None
                   and (not requested_mode or c.mode == requested_mode)]
        min_commute = min((c.duration_minutes for c in avail_c), default=None)
        selected_commute = min(avail_c, key=lambda c: c.duration_minutes) if avail_c else None

        # 從 subscores 或 breakdown 讀取各維度分數
        raw_sub = (
            getattr(item, "subscores", None)
            or getattr(item, "breakdown", None)
            or getattr(item, "dimension_scores", None)
            or getattr(item, "scores", None)
        )
        if isinstance(raw_sub, dict):
            s_cost = raw_sub.get("cost")
            s_commute = raw_sub.get("commute")
            s_pref = raw_sub.get("preferences")
            s_info = raw_sub.get("information_quality")
        elif raw_sub is not None:
            s_cost = getattr(raw_sub, "cost", None)
            s_commute = getattr(raw_sub, "commute", None)
            s_pref = getattr(raw_sub, "preferences", None)
            s_info = getattr(raw_sub, "information_quality", None)
        else:
            s_cost = s_commute = s_pref = s_info = None

        # 若使用者有在側邊欄調整自訂權重，即時依四維度分數重新加權計算總分
        mcda_val = round(item.total_score, 1) if item.total_score is not None else None
        if weights and item.category.value == "recommended" and all(v is not None for v in (s_cost, s_commute, s_pref, s_info)):
            mcda_val = round(
                float(s_cost) * weights.cost
                + float(s_commute) * weights.commute
                + float(s_pref) * weights.preferences
                + float(s_info) * weights.information_quality,
                1,
            )

        internal_market_messages = {finding.message for finding in risk.findings
                                    if finding.field == "market_reference"} if risk else set()
        pending_list = [text for text in (item.unconfirmed_constraints or [])
                        if not any(message in text for message in internal_market_messages)]
        if risk and getattr(risk, "findings", None):
            for f in risk.findings:
                q = getattr(f, "verification_question", None) or getattr(f, "reason", None)
                if q and q not in pending_list:
                    pending_list.append(q)

        converted.append({
            "id": listing.listing_id,
            "title": re.sub(r"\s*[｜|]\s*歷史資料\s*\d+\s*$", "", listing.title),
            **location_display(listing),
            "room_type": getattr(listing, "room_type", None),
            "source_name": listing.source_name,
            "availability_status": listing.availability_status,
            "raw_text": listing.raw_text,
            "rent": listing.rent,
            "known_monthly_cost": cost.known_monthly_cost if cost else None,
            "known_move_in_funds": cost.move_in_funds_known if cost else None,
            "size_ping": listing.size_ping,
            "management_fee": listing.management_fee,
            "deposit": listing.deposit,
            "electricity_fee": listing.electricity_fee,
            "water_fee": listing.water_fee,
            "pet_policy": listing.pet_policy,
            "equipment": listing.equipment,
            "missing_fields": listing.missing_fields,
            "has_exact_address": bool(listing.location and listing.location.address),
            "unknown_cost_items": cost.unknown_cost_items if cost else [],
            "risk_questions": [question for question in risk.verification_questions
                               if question not in internal_market_messages] if risk else [],
            "risk_level": risk.risk_level if risk else None,
            "risk_alerts": [finding.message for finding in risk.findings
                            if finding.type in ("inconsistency", "potential_risk", "price_anomaly")] if risk else [],
            "commute_minutes": min_commute,
            "commute_mode": selected_commute.mode if selected_commute else None,
            "commute_approximate": selected_commute.is_approximate if selected_commute else False,
            "commutes": {c.mode: {"status": c.status, "minutes": c.duration_minutes,
                                   "approximate": c.is_approximate}
                         for c in commutes_map.get(item.listing_id, []) if c.mode},
            "category": item.category.value,
            "rank": item.rank,
            "mcda_score": mcda_val,
            "scores": {
                "cost": round(float(s_cost), 1) if s_cost is not None else None,
                "commute": round(float(s_commute), 1) if s_commute is not None else None,
                "preferences": round(float(s_pref), 1) if s_pref is not None else None,
                "information_quality": round(float(s_info), 1) if s_info is not None else None,
            },
            "recommendation_reason": item.recommendation_reason,
            "advantages": item.advantages,
            "disadvantages": item.disadvantages,
            "exclusion_reasons": item.exclusion_reasons,
            "pending_checks": pending_list,
            "url": listing.source_url,
            "source_date": listing.source_date,
            "road_match": state.get("road_matches", {}).get(listing.listing_id),
        })
    return converted


st.set_page_config(page_title="RentLuck 租事大吉", page_icon="🏠", layout="wide")

st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Noto+Sans+TC:wght@400;500;700;900&family=Plus+Jakarta+Sans:wght@600;800&display=swap');
    @import url('https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined');

    .analysis-card { padding: 24px; border: 1px solid #e2e8f0; border-radius: 20px; background: #fafafa; }
    .analysis-header { display: flex; align-items: center; gap: 12px; color: #0f172a; font-size: 1.1rem; }
    .analysis-logo { display: grid; place-items: center; width: 48px; height: 48px; border-radius: 15px; background: #2563eb; color: white; font-size: 1.5rem; }
    .analysis-subtitle { color: #64748b; font-size: 0.9rem; margin-top: 3px; }
    .analysis-track { height: 7px; background: #e8ebf1; border-radius: 99px; margin: 18px 0 12px; overflow: hidden; }
    .analysis-fill { height: 100%; background: #377bf5; border-radius: inherit; transition: width .3s ease; }
    .analysis-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 10px 0; color: #1e293b; }
    .analysis-step { display: flex; align-items: center; gap: 12px; }
    .analysis-icon { width: 20px; height: 20px; border-radius: 50%; display: inline-grid; place-items: center; background: #e2e8f0; color: #64748b; font-size: 0.8rem; font-weight: 700; }
    .analysis-status { color: #64748b; font-size: .85rem; white-space: nowrap; }
    .analysis-row.done .analysis-icon { background: #dcfce7; color: #15803d; }
    .analysis-row.done .analysis-status { color: #15803d; }
    .analysis-row.done_incomplete .analysis-icon { background: #dcfce7; color: #15803d; }
    .analysis-row.done_incomplete .analysis-status { color: #15803d; }
    .analysis-row.running .analysis-icon { background: #dbeafe; color: #2563eb; animation: analysis-spin 1.2s linear infinite; }
    .analysis-row.running .analysis-status { color: #2563eb; }
    .analysis-row.partial .analysis-icon, .analysis-row.needs_input .analysis-icon { background: #fef3c7; color: #a16207; }
    .analysis-row.failed .analysis-icon, .analysis-row.partial_error .analysis-icon { background: #fee2e2; color: #b91c1c; }
    .analysis-row.partial_error .analysis-status { color: #b91c1c; }
    @keyframes analysis-spin { to { transform: rotate(360deg); } }

    .commute-details { margin-top: 16px; border: 1px solid #e2e8f0; border-radius: 14px; background: #f8fafc; }
    .commute-details summary { cursor: pointer; padding: 14px 18px; color: #1e3a5f; font-weight: 700; }
    .commute-options { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; padding: 0 18px 16px; }
    .commute-option { display: flex; align-items: center; gap: 9px; color: #334155; }
    .commute-option .material-symbols-outlined { font-family: 'Material Symbols Outlined' !important; font-size: 24px; color: #2563eb; }
    .commute-option span:last-child { display: flex; flex-direction: column; font-size: 0.9rem; }
    .commute-option strong { color: #0f172a; }
    .commute-note { padding: 0 18px 14px; color: #64748b; font-size: 0.8rem; }
    .listing-info { margin-top: 20px; padding: 20px; border: 1px solid #e2e8f0; border-radius: 14px; background: #f8fafc; }
    .listing-info h4 { margin: 0 0 12px; color: #0f172a; }
    .listing-info table { width: 100%; border-collapse: collapse; font-size: 0.94rem; }
    .listing-info th, .listing-info td { padding: 9px 4px; border-bottom: 1px solid #e2e8f0; text-align: left; vertical-align: top; }
    .listing-info th { width: 110px; color: #64748b; font-weight: 600; }
    .check-details { margin-top: 14px; border: 1px solid #e2e8f0; border-radius: 14px; }
    .check-details summary { padding: 15px 20px; cursor: pointer; font-weight: 700; color: #1e3a5f; }
    .check-content { padding: 0 20px 18px; color: #334155; }
    .check-tags { display: flex; flex-wrap: wrap; gap: 8px; margin: 10px 0 18px; }
    .check-tag { background: #fff7e6; color: #9a5b0b; border-radius: 999px; padding: 4px 10px; font-size: 0.85rem; }
    .check-content ul { padding-left: 20px; margin-bottom: 0; }
    .cost-chart { display: grid; gap: 24px; padding: 14px 0 22px; }
    .cost-chart-row { display: grid; grid-template-columns: minmax(200px, 300px) minmax(0, 1fr) auto; align-items: center; gap: 16px; }
    .cost-chart-label { color: #334155; font-size: .95rem; overflow-wrap: anywhere; }
    .cost-chart-track { height: 20px; background: #edf2f7; border-radius: 10px; overflow: hidden; }
    .cost-chart-fill { height: 100%; border-radius: 10px; background: #3478f6; }
    .cost-chart-value { color: #0f172a; font-weight: 700; white-space: nowrap; }
    @media (max-width: 700px) {
        .cost-chart-row { grid-template-columns: minmax(0, 1fr) auto; gap: 8px 12px; }
        .cost-chart-label { grid-column: 1 / -1; }
    }

    /* 全域字體放大與質感排版 */
    html, body, [class*="css"] {
        font-family: 'Plus Jakarta Sans', 'Noto Sans TC', 'Microsoft JhengHei', sans-serif !important;
        font-size: 17px !important;
        line-height: 1.65 !important;
        font-variant-numeric: tabular-nums;
    }

    /* 放大側邊欄文字與控制項 */
    section[data-testid="stSidebar"] {
        background-color: #f1f5f9;
        border-right: 1px solid #e2e8f0;
    }
    section[data-testid="stSidebar"] label,
    section[data-testid="stSidebar"] p,
    section[data-testid="stSidebar"] span {
        font-size: 16px !important;
    }
    section[data-testid="stSidebar"] h3 {
        font-size: 1.25rem !important;
        font-weight: 800 !important;
        color: #0f172a !important;
        letter-spacing: -0.02em;
    }

    /* 編輯誌風格頂部視覺 (Editorial Hero) */
    .editorial-hero {
        position: relative;
        background: radial-gradient(circle at 88% 18%, rgba(37, 99, 235, 0.28) 0%, transparent 45%),
                    linear-gradient(125deg, #0b1120 0%, #172554 100%);
        color: #ffffff;
        padding: 36px 42px;
        border-radius: 24px;
        margin-bottom: 28px;
        box-shadow: 0 20px 40px -15px rgba(15, 23, 42, 0.35);
        overflow: hidden;
    }
    .editorial-kicker {
        display: inline-block;
        font-size: 0.85rem;
        font-weight: 800;
        letter-spacing: 0.14em;
        text-transform: uppercase;
        color: #93c5fd;
        background: rgba(59, 130, 246, 0.16);
        border: 1px solid rgba(147, 197, 253, 0.3);
        padding: 5px 14px;
        border-radius: 999px;
        margin-bottom: 14px;
    }
    .editorial-title {
        font-size: 2.45rem !important;
        font-weight: 900 !important;
        letter-spacing: -0.03em;
        line-height: 1.2 !important;
        margin: 0 0 10px 0 !important;
        color: #ffffff !important;
    }
    .editorial-desc {
        font-size: 1.12rem !important;
        color: #cbd5e1 !important;
        max-width: 760px;
        margin: 0 !important;
    }

    /* Bento 便當盒非對稱數據區 */
    .bento-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 18px;
        margin: 22px 0 30px 0;
    }
    .bento-box {
        border-radius: 20px;
        padding: 22px 26px;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
        transition: transform 0.2s ease;
    }
    .bento-box:hover {
        transform: translateY(-3px);
    }
    .bento-featured-navy {
        background: linear-gradient(145deg, #1e3a8a, #1d4ed8);
        color: #ffffff !important;
        box-shadow: 0 12px 24px -8px rgba(29, 78, 216, 0.45);
    }
    .bento-featured-dark {
        background: #0f172a;
        color: #ffffff !important;
        box-shadow: 0 12px 24px -8px rgba(15, 23, 42, 0.35);
    }
    .bento-soft {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        color: #0f172a !important;
        box-shadow: 0 4px 14px rgba(15, 23, 42, 0.04);
    }
    .bento-tag {
        font-size: 0.95rem;
        font-weight: 700;
        opacity: 0.85;
        margin-bottom: 8px;
    }
    .bento-num {
        font-size: 2.35rem;
        font-weight: 900;
        letter-spacing: -0.03em;
        line-height: 1.1;
    }
    .bento-featured-navy .bento-tag, .bento-featured-navy .bento-num,
    .bento-featured-dark .bento-tag, .bento-featured-dark .bento-num {
        color: #ffffff !important;
    }
    .bento-soft .bento-tag { color: #475569 !important; }
    .bento-soft .bento-num { color: #0f172a !important; }

    /* 雜誌感大圓角房源卡片 */
    .mag-card {
        background: #ffffff;
        color: #0f172a;
        border-radius: 22px;
        padding: 28px 32px;
        margin-bottom: 22px;
        border: 1px solid #e2e8f0;
        box-shadow: 0 8px 28px -6px rgba(15, 23, 42, 0.07);
        transition: all 0.22s cubic-bezier(0.16, 1, 0.3, 1);
    }
    .mag-card:hover {
        transform: translateY(-4px);
        box-shadow: 0 18px 36px -10px rgba(15, 23, 42, 0.14);
        border-color: #93c5fd;
    }
    .mag-top {
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        gap: 16px;
        margin-bottom: 14px;
        flex-wrap: wrap;
    }
    .rank-pill {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        background: #eff6ff;
        color: #1d4ed8;
        font-weight: 800;
        font-size: 0.95rem;
        padding: 6px 16px;
        border-radius: 999px;
    }
    .score-orb {
        background: #0f172a;
        color: #ffffff;
        padding: 8px 18px;
        border-radius: 14px;
        font-weight: 800;
        font-size: 1.15rem;
        letter-spacing: -0.01em;
    }
    .score-orb span {
        font-size: 0.85rem;
        font-weight: 500;
        color: #94a3b8;
        margin-right: 6px;
    }
    .mag-title {
        font-size: 1.48rem !important;
        font-weight: 800 !important;
        color: #0f172a !important;
        margin: 8px 0 18px 0 !important;
        line-height: 1.35 !important;
    }

    /* 座標位置街景（不一定是該房屋） */
    .mag-street {
        margin: 0 0 20px 0;
    }
    .mag-street iframe {
        display: block;
        width: 100%;
        height: 260px;
        border: 0;
        border-radius: 16px;
        background: #e2e8f0;
    }
    .mag-street-note {
        font-size: 0.85rem;
        color: #64748b !important;
        margin-top: 6px;
    }
    .mag-street-note a {
        color: #475569 !important;
    }
    .mag-street-empty {
        padding: 18px;
        border: 1px dashed #cbd5e1;
        border-radius: 16px;
        text-align: center;
    }

    /* 大字級關鍵數據雙欄條 */
    .highlight-metrics {
        display: flex;
        flex-wrap: wrap;
        gap: 28px;
        padding: 16px 22px;
        background: #f8fafc;
        border-radius: 16px;
        margin-bottom: 20px;
        align-items: baseline;
    }
    .hm-item-label {
        font-size: 0.9rem;
        color: #64748b !important;
        font-weight: 600;
        display: block;
    }
    .hm-item-val {
        font-size: 1.45rem;
        font-weight: 900;
        color: #0f172a !important;
    }
    .hm-item-val.price {
        color: #1d4ed8 !important;
    }

    /* 視覺化四維度進度條 (Progress Bars) */
    .dim-grid {
        display: grid;
        grid-template-columns: repeat(4, 1fr);
        gap: 14px;
        margin-bottom: 18px;
    }
    .dim-box {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 10px 14px;
    }
    .dim-head {
        display: flex;
        justify-content: space-between;
        font-size: 0.9rem;
        font-weight: 700;
        color: #334155 !important;
        margin-bottom: 6px;
    }
    .dim-track {
        width: 100%;
        height: 8px;
        background: #e2e8f0;
        border-radius: 999px;
        overflow: hidden;
    }
    .dim-fill {
        height: 100%;
        background: linear-gradient(90deg, #1e3a8a, #2563eb);
        border-radius: 999px;
    }

    .mag-footer {
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 10px;
        padding-top: 14px;
        border-top: 1px solid #f1f5f9;
        font-size: 1rem;
        color: #475569 !important;
    }
    .mag-link {
        display: inline-block;
        background: #eff6ff;
        color: #1d4ed8 !important;
        padding: 6px 16px;
        border-radius: 999px;
        font-weight: 700;
        font-size: 0.95rem;
        text-decoration: none !important;
        transition: background 0.15s ease;
    }
    .mag-link:hover {
        background: #dbeafe;
    }
    .mag-source {
        display: inline-flex;
        align-items: center;
        gap: 10px;
        flex-wrap: wrap;
    }
    .mag-source-note {
        font-size: 0.85rem;
        color: #64748b !important;
    }

    /* 待核實與排除卡片徽章 */
    .pill-amber {
        background: #fef3c7;
        color: #92400e;
        padding: 6px 16px;
        border-radius: 999px;
        font-weight: 800;
        font-size: 0.95rem;
    }
    .pill-red {
        background: #fee2e2;
        color: #991b1b;
        padding: 6px 16px;
        border-radius: 999px;
        font-weight: 800;
        font-size: 0.95rem;
    }

    /* 品牌標誌與價值支柱排版 */
    .brand-lockup {
        display: flex;
        align-items: center;
        gap: 18px;
        margin-bottom: 14px;
    }
    .brand-emblem {
        width: 58px;
        height: 58px;
        background: linear-gradient(135deg, #2563eb 0%, #3b82f6 100%);
        border-radius: 16px;
        display: flex;
        align-items: center;
        justify-content: center;
        box-shadow: 0 8px 20px rgba(37, 99, 235, 0.4);
        border: 1px solid rgba(255, 255, 255, 0.25);
        flex-shrink: 0;
    }
    .brand-name-en {
        font-size: 0.92rem;
        font-weight: 800;
        letter-spacing: 0.16em;
        color: #93c5fd;
        display: block;
    }
    .brand-pillars {
        display: flex;
        flex-wrap: wrap;
        gap: 12px;
        margin-top: 20px;
        padding-top: 18px;
        border-top: 1px solid rgba(255, 255, 255, 0.14);
    }
    .pillar-chip {
        background: rgba(255, 255, 255, 0.08);
        border: 1px solid rgba(255, 255, 255, 0.16);
        color: #e2e8f0 !important;
        padding: 6px 14px;
        border-radius: 999px;
        font-size: 0.88rem !important;
        font-weight: 600;
    }
    .sidebar-brand {
        background: #0f172a;
        color: #ffffff;
        padding: 16px 18px;
        border-radius: 14px;
        margin-bottom: 18px;
        display: flex;
        align-items: center;
        gap: 12px;
    }
    .sidebar-brand-title {
        font-size: 1.1rem !important;
        font-weight: 800 !important;
        color: #ffffff !important;
        line-height: 1.2;
    }
    .sidebar-brand-sub {
        font-size: 0.78rem !important;
        color: #93c5fd !important;
        letter-spacing: 0.08em;
    }

    /* 放大 Tabs 與聊天文字 */
    button[data-baseweb="tab"] {
        font-size: 1.12rem !important;
        font-weight: 800 !important;
        padding: 14px 22px !important;
    }
    div[data-testid="stChatMessageContent"] p,
    div[data-testid="stChatMessageContent"] li {
        font-size: 1.05rem !important;
        line-height: 1.7 !important;
    }
</style>
""", unsafe_allow_html=True)

# 初始化 Session State
if "w_cost" not in st.session_state:
    st.session_state.w_cost = 0.35
if "w_commute" not in st.session_state:
    st.session_state.w_commute = 0.30
if "w_pref" not in st.session_state:
    st.session_state.w_pref = 0.20
if "w_info" not in st.session_state:
    st.session_state.w_info = 0.15
if "confirmed_slots" not in st.session_state:
    st.session_state.confirmed_slots = set()
if "chat_messages" not in st.session_state:
    st.session_state.chat_messages = [
        {
            "role": "assistant",
            "content": "你好！請告訴我你的租屋需求，例如：「找政大附近月租 1.5 萬以內的獨立套房，通勤 15 分鐘內。」你也可以隨時補充或修改條件。",
        }
    ]

# 品牌級頂部橫幅 (含專屬 SVG 標誌與核心價值支柱)
st.markdown("""
<div class="editorial-hero">
    <div class="brand-lockup">
        <div class="brand-emblem">
            <svg width="32" height="32" viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path d="M5 14.5L16 5.5L27 14.5V25.5C27 26.3284 26.3284 27 25.5 27H6.5C5.67157 27 5 26.3284 5 25.5V14.5Z" stroke="white" stroke-width="2.4" stroke-linejoin="round"/>
                <path d="M16 12.5L17.6 16.4L21.5 18L17.6 19.6L16 23.5L14.4 19.6L10.5 18L14.4 16.4L16 12.5Z" fill="#93C5FD"/>
            </svg>
        </div>
        <div>
            <span class="brand-name-en">Agentic AI-based Intelligent Rental Decision Support System</span>
            <h1 class="editorial-title" style="margin:2px 0 0 0 !important;">租事大吉：基於 Multi-Agent 的智慧租屋整合決策系統</h1>
        </div>
    </div>
    <p class="editorial-desc">從個人租屋需求出發，透過 AI 整合房源資訊、居住成本、通勤條件與租屋風險，幫助你比較不同房源，找到最適合自己的居住選擇。</p>
    <div class="brand-pillars">
        <span class="pillar-chip">✦ 智慧配對・符合需求</span>
        <span class="pillar-chip">✦ 成本試算・透明比較</span>
        <span class="pillar-chip">✦ 風險評估・安心租屋</span>
    </div>
</div>
""", unsafe_allow_html=True)

# 對話式租屋條件設定區（整合 E1~E6 LangGraph 多代理人管線與多輪追問）
with st.expander("💬 智慧租屋需求分析與多輪對話設定", expanded=True):
    chat_history = st.empty().container()
    with chat_history:
        for msg in st.session_state.chat_messages:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

    user_prompt = st.chat_input("請輸入您的租屋需求")
    if user_prompt:
        st.session_state.chat_messages.append({"role": "user", "content": user_prompt})
        with chat_history.chat_message("user"):
            st.markdown(user_prompt)
        parsed = parse_rental_chat_prompt(user_prompt, st.session_state.confirmed_slots)
        st.session_state.confirmed_slots = parsed["confirmed_slots"]

        if "weights" in parsed:
            w = parsed["weights"]
            st.session_state.w_cost = float(w["cost"])
            st.session_state.w_commute = float(w["commute"])
            st.session_state.w_pref = float(w["preferences"])
            st.session_state.w_info = float(w["info"])

        version = st.session_state.get("requirement_version", 0) + 1
        st.session_state.requirement_version = version
        st.session_state.pop("lg_result", None)
        transcript = "\n".join(msg["content"] for msg in st.session_state.chat_messages if msg["role"] == "user")
        state = {"execution_id": uuid.uuid4().hex, "requirement_version": version, "raw_input": transcript}
        with chat_history.chat_message("assistant"):
            try:
                progress_view = st.empty()
                progress_steps = initial_progress()
                progress_view.markdown(render_progress(progress_steps), unsafe_allow_html=True)
                for event in _get_configured_graph().stream(state, stream_mode="updates"):
                    for node, updates in event.items():
                        if not isinstance(updates, dict):
                            continue
                        state.update(updates)
                        update_progress(progress_steps, node, updates, state)
                        progress_view.markdown(render_progress(progress_steps, finished=node == "finish"), unsafe_allow_html=True)
                status = state.get("workflow_status")
                st.session_state.lg_result = state
                questions = state.get("clarification_questions") or []
                if status == "needs_input":
                    reply = "為了繼續分析，請幫我補充：\n\n" + "\n".join(f"- {q}" for q in (questions or ["請再提供更詳細的租屋需求。"] ))
                elif status == "failed":
                    reply = "這次分析未能完成。" + ("\n\n" + "\n".join(state.get("errors", [])) if state.get("errors") else "請調整需求後再試一次。")
                else:
                    reply = ("部分分析發生問題：\n\n" + "\n".join(f"- {error}" for error in state["errors"])) if state.get("errors") else ""
                if reply:
                    st.markdown(reply)
            except Exception as err:
                for step, step_status in progress_steps.items():
                    if step_status == "running":
                        progress_steps[step] = "failed"
                    elif step_status == "waiting":
                        progress_steps[step] = "skipped"
                progress_view.markdown(render_progress(progress_steps, finished=True), unsafe_allow_html=True)
                reply = f"分析時發生錯誤：{err}。請稍後再試。"
                st.error(reply)
            if reply:
                st.session_state.chat_messages.append({"role": "assistant", "content": reply})

# 側邊欄品牌識別卡與控制項
st.sidebar.markdown("""
<div class="sidebar-brand">
    <svg width="26" height="26" viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg">
        <path d="M5 14.5L16 5.5L27 14.5V25.5C27 26.3284 26.3284 27 25.5 27H6.5C5.67157 27 5 26.3284 5 25.5V14.5Z" stroke="#60A5FA" stroke-width="2.6" stroke-linejoin="round"/>
        <circle cx="16" cy="18.5" r="3" fill="#FFFFFF"/>
    </svg>
    <div>
        <div class="sidebar-brand-title">RentLuck 租事大吉</div>
    </div>
</div>
""", unsafe_allow_html=True)
st.sidebar.subheader("⚖️ MCDA 權重配置", help="依照個人重視的程度，為各項條件分配權重，幫助比較房源。")
st.sidebar.caption("直接輸入數值或百分比，系統自動正規化為 100%")
col_w1, col_w2 = st.sidebar.columns(2)
w_cost = col_w1.number_input("費用權重", min_value=0.0, max_value=100.0, step=0.05, format="%.2f", key="w_cost")
w_commute = col_w2.number_input("通勤權重", min_value=0.0, max_value=100.0, step=0.05, format="%.2f", key="w_commute")
col_w3, col_w4 = st.sidebar.columns(2)
w_pref = col_w3.number_input("偏好權重", min_value=0.0, max_value=100.0, step=0.05, format="%.2f", key="w_pref")
w_info = col_w4.number_input("資訊完整度", min_value=0.0, max_value=100.0, step=0.05, format="%.2f", key="w_info")

total_w = w_cost + w_commute + w_pref + w_info
if total_w > 0:
    custom_weights = ScoringWeights(
        cost=w_cost / total_w,
        commute=w_commute / total_w,
        preferences=w_pref / total_w,
        information_quality=w_info / total_w,
    )
    st.sidebar.info(
        f"套用比例：費用 {custom_weights.cost:.0%} ｜ 通勤 {custom_weights.commute:.0%} ｜ "
        f"偏好 {custom_weights.preferences:.0%} ｜ 完整度 {custom_weights.information_quality:.0%}"
    )
else:
    st.sidebar.warning("權重總和為 0，已自動套用系統預設權重 (35% / 30% / 20% / 15%)")
    custom_weights = ScoringWeights()

display_limit = st.sidebar.selectbox("單頁顯示筆數上限", [5, 10, 20], index=2)

# 載入與分類資料
lg_state = st.session_state.get("lg_result")
cases = _convert_workflow_state_to_cases(lg_state, weights=custom_weights) if lg_state else []

rec_list = [c for c in cases if c.get("category") == "recommended"]
conf_list = [c for c in cases if c.get("category") == "needs_confirmation"]
excl_list = [c for c in cases if c.get("category") == "excluded"]

rec_list.sort(key=lambda x: x.get("mcda_score") or 0.0, reverse=True)
all_candidates = rec_list + conf_list
if lg_state and lg_state.get("requested_roads"):
    all_candidates.sort(key=lambda item: item.get("road_match") != "match")
candidate_list = all_candidates[:20]
top_score_display = f"{rec_list[0]['mcda_score']:.1f} 分" if rec_list and rec_list[0]['mcda_score'] is not None else "—"

# Bento 非對稱數據儀表板
st.markdown(f"""
<div class="bento-grid">
    <div class="bento-box bento-featured-navy">
        <div class="bento-tag">✨ 推薦房源</div>
        <div class="bento-num">{sum(item['category'] == 'recommended' for item in candidate_list):,} 間</div>
    </div>
    <div class="bento-box bento-featured-dark">
        <div class="bento-tag">🏆 最高綜合評分</div>
        <div class="bento-num">{top_score_display}</div>
    </div>
</div>
""", unsafe_allow_html=True)

st.caption(
    "歷史資料，非即時空房；同一物件出現在多個月份時只顯示最新月份，原刊登可能已下架。來源未提供門牌與房屋照片：「約略位置」由約略座標推估至路段"
    "（道路資料 © OpenStreetMap contributors，ODbL）；街景為約略座標附近（200 公尺內）最近的 Google 街景，非房屋實照。"
)
if lg_state and lg_state.get("requested_roads"):
    st.info("已優先顯示推估位置接近「" + "、".join(lg_state["requested_roads"]) + "」的房源；路段由約略座標推估，實際地址需向房東確認。")

tab1, tab2 = st.tabs([
    f"🏠 房源清單 ({len(candidate_list)})",
    "⚖️ 房源綜合比較",
])


def _dim_bar(label: str, val) -> str:
    if val is None:
        return f'<div class="dim-box"><div class="dim-head"><span>{label}</span><span>—</span></div><div class="dim-track"><div class="dim-fill" style="width:0%;"></div></div></div>'
    pct = max(0, min(100, float(val)))
    return f'<div class="dim-box"><div class="dim-head"><span>{label}</span><span>{pct:.0f} 分</span></div><div class="dim-track"><div class="dim-fill" style="width:{pct}%;"></div></div></div>' 


def _source_link_html(item: dict) -> str:
    """原刊登連結；歷史物件多半已下架，標示資料月份讓使用者自行判斷。"""
    url = item.get("url")
    if not url:
        return ""
    month = f"{escape(str(item['source_date']))} 資料，" if item.get("source_date") else ""
    return (
        f'<span class="mag-source"><a class="mag-link" href="{escape(url)}" target="_blank" rel="noopener">'
        f'查看 591 原刊登 ↗</a><span class="mag-source-note">{month}物件可能已下架</span></span>'
    )


def _street_view_html(item: dict) -> str:
    """座標位置街景：有 Embed key 時內嵌，否則顯示連結；沒有街景欄位（Mock 樣本）時不顯示。"""
    if "street_view" not in item:
        return ""
    view = item["street_view"]
    if not view:
        return '<div class="mag-street mag-street-empty mag-street-note">此房源未提供座標，無法顯示街景</div>'
    link = f'<a href="{escape(view["link_url"])}" target="_blank" rel="noopener">在 Google 地圖開啟街景</a>'
    note = "座標附近最近的街景，非房屋實照"
    if not view["embed_url"]:
        return f'<div class="mag-street mag-street-empty mag-street-note">📍 {link}<br>{note}</div>'
    return (
        f'<div class="mag-street"><iframe src="{escape(view["embed_url"])}" title="座標位置街景" loading="lazy" '
        f'referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe>'
        f'<div class="mag-street-note">📍 {note}｜{link}</div></div>'
    )


def _commute_details_html(item: dict) -> str:
    """顯示已查到的路線，未知狀態不推測為零。"""
    modes = (("walk", "directions_walk", "步行"), ("bicycle", "directions_bike", "腳踏車"),
             ("scooter", "two_wheeler", "機車"), ("drive", "directions_car", "汽車"),
             ("transit", "directions_transit", "大眾運輸"))
    labels = {"not_queried": "尚未查詢", "no_route": "查無路線", "failed": "查詢失敗",
              "insufficient_address": "位置資料不足"}
    rows = []
    approximate = False
    for mode, icon, label in modes:
        data = item.get("commutes", {}).get(mode, {})
        minutes = data.get("minutes")
        if data.get("status") == "completed" and minutes is not None:
            hours, remainder = divmod(minutes, 60)
            duration = (f"{hours} 小時" + (f" {remainder} 分鐘" if remainder else "")) if hours else f"{minutes} 分鐘"
            approximate = approximate or data.get("approximate", False)
            if data.get("approximate"):
                duration = "約 " + duration
        else:
            duration = labels.get(data.get("status"), "尚未查詢")
        rows.append(f'<div class="commute-option"><span class="material-symbols-outlined" aria-hidden="true">{icon}</span>'
                    f'<span>{label}<strong>{duration}</strong></span></div>')
    note = ("時間依約略座標計算，實際路程可能不同。" if approximate else "通勤時間以政大為目的地。") + "步行、腳踏車與機車路線為測試版，可能缺少明確的人行道或適用道路。"
    return ('<details class="commute-details"><summary>查看各交通方式的通勤時間</summary>'
            f'<div class="commute-options">{"".join(rows)}</div><div class="commute-note">{note}</div></details>')


EQUIPMENT_LABELS = {"bed": "床", "desk": "書桌", "chair": "椅子", "television": "電視",
                    "water_heater": "熱水器", "air_conditioner": "冷氣", "sofa": "沙發",
                    "washing_machine": "洗衣機", "wardrobe": "衣櫃", "refrigerator": "冰箱",
                    "internet": "網路", "cable_tv": "第四台", "natural_gas": "天然瓦斯"}
FIELD_LABELS = {"rent": "月租金", "management_fee": "管理費", "deposit": "押金", "size_ping": "坪數",
                "room_type": "房型", "pet_policy": "寵物規定", "equipment": "設備",
                "electricity_fee": "電費", "water_fee": "水費", "location.address": "詳細地址",
                "rental_subsidy": "租屋補助"}
QUESTION_BY_FIELD = {"rent": "每月租金是多少？", "management_fee": "管理費每月多少？是否另收？",
                     "deposit": "押金是多少？", "size_ping": "實際可使用坪數是多少？",
                     "room_type": "房型及衛浴配置是什麼？", "pet_policy": "是否可以養寵物？有什麼限制？",
                     "equipment": "房內提供哪些設備？", "electricity_fee": "電費如何計算？",
                     "water_fee": "水費如何計算？", "location.address": "可以提供房源的詳細地址嗎？",
                     "rental_subsidy": "是否可以申請租屋補助？"}


def _question_topic(question: str) -> str:
    """把風險問題與欄位範本依主題合併，保留第一個問題。"""
    topics = (("rental_subsidy", ("租屋補助", "租金補貼", "租屋補貼", "租金補助", "租補")),
              ("electricity_fee", ("電費", "每度電", "一度電")), ("water_fee", ("水費",)),
              ("management_fee", ("管理費",)), ("deposit", ("押金",)),
              ("pet_policy", ("寵物", "養貓", "養狗", "飼養貓", "飼養狗")),
              ("location.address", ("地址", "門牌")), ("size_ping", ("坪數",)),
              ("room_type", ("房型", "衛浴配置")),
              ("equipment", ("設備", "洗衣機", "冰箱", "冷氣")),
              ("rent", ("租金", "月租")))
    return next((field for field, terms in topics
                 if not (field == "rent" and "除了租金" in question)
                 and any(term in question for term in terms)), question.strip())


def _listing_information_html(item: dict) -> str:
    def money(value):
        return f"NT$ {value:,}" if value is not None else "未提供"
    rooms = {"entire_home": "整層住家", "independent_studio": "獨立套房", "shared_suite": "分租套房",
             "private_room_shared_bathroom": "雅房"}
    pets = {"allowed": "可養寵物", "not_allowed": "不可養寵物", "negotiable": "需與房東商議", "unknown": "未提供"}
    equipment = "、".join(EQUIPMENT_LABELS.get(x, x) for x in item.get("equipment", [])) or "未提供"
    availability = {"unknown": "未確認", "confirmed_available": "已確認可租", "confirmed_unavailable": "已確認不可租"}
    rows = [("房源編號", item.get("id") or "未提供"), ("月租金", money(item.get("rent"))), ("管理費", money(item.get("management_fee"))),
            ("押金", money(item.get("deposit"))), ("電費", money(item.get("electricity_fee"))),
            ("水費", money(item.get("water_fee"))),
            ("坪數", f"{item['size_ping']} 坪" if item.get("size_ping") is not None else "未提供"),
            ("房型", rooms.get(item.get("room_type"), "未提供")),
            ("寵物", pets.get(item.get("pet_policy"), "未提供")), ("租屋補助", "未提供"), ("設備", equipment),
            ("位置", item.get("address") or "未提供"), ("資料來源", item.get("source_name") or "未提供"),
            ("資料月份", item.get("source_date") or "未提供"),
            ("出租狀態", availability.get(item.get("availability_status"), "未確認"))]
    if item.get("raw_text"):
        rows.append(("刊登描述", item["raw_text"]))
    table = "".join(f'<tr><th scope="row">{escape(label)}</th><td>{escape(str(value))}</td></tr>' for label, value in rows)
    fields = list(item.get("missing_fields") or [])
    for name in ("rent", "management_fee", "deposit", "electricity_fee", "water_fee", "size_ping"):
        if item.get(name) is None:
            fields.append(name)
    if item.get("pet_policy") in (None, "unknown", "negotiable"):
        fields.append("pet_policy")
    if item.get("room_type") in (None, "unknown"):
        fields.append("room_type")
    if not item.get("has_exact_address"):
        fields.append("location.address")
    if not item.get("equipment"):
        fields.append("equipment")
    fields.append("rental_subsidy")
    fields = list(dict.fromkeys(field for field in fields if field in FIELD_LABELS))
    tags = [FIELD_LABELS[field] for field in fields]
    if item.get("category") == "needs_confirmation":
        tags.extend(x for x in item.get("pending_checks", []) if x not in tags
                    and not x.startswith("缺漏欄位:") and "？" not in x and "?" not in x)
    tags_html = "".join(f'<span class="check-tag">{escape(str(tag))}</span>' for tag in dict.fromkeys(tags)) or "目前沒有已知缺漏"
    questions_by_topic = {}
    for question in item.get("risk_questions") or []:
        questions_by_topic.setdefault(_question_topic(question), question)
    for field in fields:
        if field in QUESTION_BY_FIELD:
            questions_by_topic.setdefault(field, QUESTION_BY_FIELD[field])
    questions = list(questions_by_topic.values())
    questions_html = "".join(f'<li>{escape(str(question))}</li>' for question in questions) or "<li>目前沒有額外問題。</li>"
    alerts = item.get("risk_alerts") or []
    alerts_html = ('<strong>資訊風險</strong><ul>' + ''.join(f'<li>{escape(str(alert))}</li>' for alert in dict.fromkeys(alerts)) + '</ul>') if alerts else ''
    return (f'<section class="listing-info"><h4>房源資料</h4><table>{table}</table>'
            '<p class="commute-note">設備依刊登資料列出，未列出的項目仍需確認。</p></section>'
            f'<details class="check-details"><summary>待確認清單</summary><div class="check-content">'
            f'<strong>未知項目</strong><div class="check-tags">{tags_html}</div>'
            f'{alerts_html}<strong>向房東詢問</strong><ul>{questions_html}</ul></div></details>')


with tab1:
    if not candidate_list:
        st.info("目前沒有可顯示的房源，請在對話中輸入或調整租屋需求。")
    for rank, item in enumerate(candidate_list[:display_limit], start=1):
        scores = item.get("scores") or {}
        rent_val = item.get("rent")
        ping_val = item.get("size_ping")
        url_btn = _source_link_html(item)
        confirmed = item.get("category") == "recommended"
        rank_label = ("推薦房源" if lg_state and lg_state.get("requested_roads") else f"推薦順位 #{rank}") if confirmed else "部分條件待確認"
        road_label = {"match": "推估接近指定路段，請確認地址", "other": "推估位於其他路段，請確認地址",
                      "unknown": "路段資訊不足，請確認地址"}.get(item.get("road_match"))
        road_html = f'<div class="check-tags"><span class="check-tag">{escape(road_label)}</span></div>' if road_label else ""
        score_val = f"{item['mcda_score']:.1f}" if confirmed and item.get("mcda_score") is not None else "待確認"
        rent_text = f"NT$ {rent_val:,}" if rent_val is not None else "未提供"
        ping_text = f"{ping_val} 坪" if ping_val is not None else "未提供"

        bars_html = (
            _dim_bar("💰 費用", scores.get("cost"))
            + _dim_bar("🚇 通勤", scores.get("commute"))
            + _dim_bar("✨ 偏好", scores.get("preferences"))
            + _dim_bar("📋 完整度", scores.get("information_quality"))
        )

        card_html = (
            f'<div class="mag-card">'
            f'<div class="mag-top"><span class="rank-pill">{rank_label}</span>'
            f'<div class="score-orb"><span>MCDA 總分</span>{score_val}</div></div>'
            f'<div class="mag-title">{escape(item.get("title") or "未提供標題")}</div>'
            f'{road_html}'
            f'{_street_view_html(item)}'
            f'<div class="highlight-metrics">'
            f'<div><span class="hm-item-label">每月租金</span><span class="hm-item-val price">{rent_text}</span></div>'
            f'<div><span class="hm-item-label">室內坪數</span><span class="hm-item-val">{ping_text}</span></div>'
            f'</div>'
            f'<div class="dim-grid">{bars_html}</div>'
            f'{_commute_details_html(item)}'
            f'<div class="mag-footer"><span>📍 {escape(item.get("address") or "臺北市文山區")}</span>{url_btn}</div>'
            f'{_listing_information_html(item)}'
            f'</div>'
        )
        st.markdown(card_html, unsafe_allow_html=True)
    if len(candidate_list) > display_limit:
        st.caption(f"尚有 {len(candidate_list) - display_limit} 筆房源未顯示，可在側邊欄調整顯示筆數。")

with tab2:
    st.subheader("房源綜合比較")
    st.caption("從不同面向比較候選房源，找出符合需求的選擇。")
    candidate_pool = candidate_list
    if len(candidate_pool) < 2:
        st.info("目前候選房源不足 2 間，請放寬篩選條件後再進行並排比較。")
    else:
        option_map = {
            f"[{'推薦' if c.get('category') == 'recommended' else '待確認'}] {c.get('title')} (NT${c['rent'] if c.get('rent') is not None else '未知'}) — {c.get('id')}": c
            for c in candidate_pool
        }
        all_labels = list(option_map.keys())
        default_selection = all_labels[: min(3, len(all_labels))]
        picked_labels = st.multiselect(
            "選擇要比較的房源（2～3 間）：",
            options=all_labels,
            default=default_selection,
            max_selections=3,
        )

        if len(picked_labels) < 2:
            st.warning("請至少選擇 2 間房源進行比較。")
        else:
            picked_items = [option_map[lbl] for lbl in picked_labels]
            mode_labels = {"walk": "步行", "bicycle": "腳踏車", "scooter": "機車", "drive": "汽車", "transit": "大眾運輸"}
            pet_labels = {"allowed": "可養寵物", "not_allowed": "不可養寵物", "negotiable": "需商議", "unknown": "未提供"}
            def money(value):
                return f"NT$ {value:,}" if value is not None else "未提供"
            def commute_text(item):
                minutes = item.get("commute_minutes")
                if minutes is None:
                    selected_mode = lg_state.get("requirement").transport_mode if lg_state.get("requirement") else None
                    routes = item.get("commutes") or {}
                    statuses = [routes[selected_mode].get("status")] if selected_mode in routes else [r.get("status") for r in routes.values()] if not selected_mode else []
                    mode = mode_labels.get(selected_mode, "")
                    status = next(iter(statuses)) if statuses and len(set(statuses)) == 1 else None
                    label = {"no_route": "查無路線", "failed": "查詢失敗", "insufficient_address": "位置資料不足", "not_queried": "尚未查詢"}.get(status, "尚未取得")
                    return f"{mode} {label}".strip()
                mode = mode_labels.get(item.get("commute_mode"), "通勤")
                prefix = "約 " if item.get("commute_approximate") else ""
                hours, remainder = divmod(minutes, 60)
                duration = (f"{hours} 小時" + (f" {remainder} 分鐘" if remainder else "")) if hours else f"{minutes} 分鐘"
                return f"{mode} {prefix}{duration}"
            names = [f"選項 {i + 1}：{it.get('title', '')}（{it['id']}）" for i, it in enumerate(picked_items)]
            comp_rows = {
                "綜合評分": [f"{it['mcda_score']:.1f} 分" if it.get("mcda_score") is not None else "待確認" for it in picked_items],
                "每月租金": [money(it.get("rent")) for it in picked_items],
                "已知每月費用": [money(it.get("known_monthly_cost")) for it in picked_items],
                "押金": [money(it.get("deposit")) for it in picked_items],
                "已知入住資金": [money(it.get("known_move_in_funds")) for it in picked_items],
                "通勤時間": [commute_text(it) for it in picked_items],
                "寵物規定": [pet_labels.get(it.get("pet_policy"), "未提供") for it in picked_items],
                "租屋補助": ["未提供" for _ in picked_items],
                "資訊風險": [{"low": "低", "medium": "中", "high": "高"}.get(it.get("risk_level"), "未完成") for it in picked_items],
            }
            st.dataframe(pd.DataFrame(comp_rows, index=names).T, width="stretch")
            st.caption("已知每月費用與入住資金僅加總已提供的金額；水電、交通等未知費用未包含，並非完整總額。通勤可能依約略座標估算；資訊風險僅反映刊登資料，未代表房屋安全或租賃合法性。")
            st.markdown("#### 各房源已知每月費用")
            cost_rows = [{"房源": names[i], "已知每月費用": it["known_monthly_cost"]}
                         for i, it in enumerate(picked_items) if it.get("known_monthly_cost") is not None]
            if cost_rows:
                max_cost = max(row["已知每月費用"] for row in cost_rows)
                chart_rows = []
                for row in cost_rows:
                    amount = row["已知每月費用"]
                    percent = amount / max_cost * 100 if max_cost else 0
                    chart_rows.append(f'<div class="cost-chart-row"><span class="cost-chart-label">{escape(row["房源"])}</span>'
                                      f'<div class="cost-chart-track"><div class="cost-chart-fill" style="width:{percent:.2f}%"></div></div>'
                                      f'<span class="cost-chart-value">NT$ {amount:,}</span></div>')
                st.markdown('<div class="cost-chart">' + ''.join(chart_rows) + '</div>', unsafe_allow_html=True)
            else:
                st.info("目前沒有可比較的已知每月費用。")
            if len(cost_rows) < len(picked_items):
                st.caption("沒有費用結果的房源未顯示在圖表中，並非零元。")

            st.markdown("#### AI 綜合決策建議")
            st.caption("依已知資料與你的需求比較；未知條件仍需確認。")
            requirement = lg_state.get("requirement")
            requirement_data = requirement.model_dump(mode="json") if requirement else {}
            requirement_data["comparison_weights"] = custom_weights.model_dump()
            advice_items = [{"id": it["id"], "title": it["title"], "category": it["category"],
                             "score": it.get("mcda_score"), "rent": it.get("rent"),
                             "known_monthly_cost": it.get("known_monthly_cost"),
                             "known_move_in_funds": it.get("known_move_in_funds"), "deposit": it.get("deposit"),
                             "unknown_cost_items": it.get("unknown_cost_items"), "commute": commute_text(it),
                             "pet_policy": it.get("pet_policy"), "rental_subsidy": None,
                             "risk_level": it.get("risk_level"), "risk_alerts": it.get("risk_alerts"),
                             "pending_checks": it.get("pending_checks")} for it in picked_items]
            advice_key = hashlib.sha256(json.dumps({"requirement": requirement_data, "items": advice_items,
                                                    "weights": custom_weights.model_dump()}, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
            if st.button("產生 AI 比較建議", key="generate_comparison_advice"):
                try:
                    with st.spinner("正在整理比較建議……"):
                        advice = generate_comparison_advice(requirement_data, advice_items)
                    st.session_state["comparison_advice"] = {"key": advice_key, "result": advice.model_dump()}
                except Exception:
                    st.session_state.pop("comparison_advice", None)
                    st.error("目前無法產生 AI 建議，請稍後再試。")
            cached_advice = st.session_state.get("comparison_advice", {})
            if cached_advice.get("key") == advice_key:
                advice = cached_advice["result"]
                st.write(advice["summary"])
                if advice["limitations"]:
                    st.markdown("**待確認事項**")
                    for limitation in advice["limitations"]:
                        st.write(f"- {limitation}")
