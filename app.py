"""RentLuck 多代理人租屋系統 - E6 房源比價與推薦決策介面"""
from html import escape
import json
from pathlib import Path
import pandas as pd
import streamlit as st

import os
import uuid
from dotenv import load_dotenv
import graph.workflow as workflow
from schemas.comparison import ScoringWeights
from schemas.requirement import Requirement
from services.location_hints import location_display
from tools.db_adapter import fetch_evaluated_listings_from_db
from tools.nl_parser import parse_rental_chat_prompt

load_dotenv()


def _fallback_requirement_extractor(raw_text: str) -> Requirement:
    """當未設定 GEMINI_API_KEY 時，使用本地規則引擎解析需求，確保 LangGraph 全流程可離線運作。"""
    parsed = parse_rental_chat_prompt(raw_text, {})
    room_map = {
        "independent_suite": "independent_studio",
        "shared_suite": "shared_suite",
        "rooftop": "rooftop",
        "whole_floor": "whole_floor",
    }
    raw_room = parsed.get("room_type")
    mapped_room = room_map.get(raw_room, raw_room)
    budget = parsed.get("budget_max")
    commute = parsed.get("commute_mins")
    missing = [] if budget is not None else ["rent_budget_max"]
    questions = [] if budget is not None else ["請問您的每月租金預算上限是多少元？"]

    return Requirement(
        requirement_id=f"REQ_{uuid.uuid4().hex[:8]}",
        raw_input=raw_text,
        rent_budget_max=int(budget) if budget is not None else None,
        total_monthly_budget_max=None,
        room_type=mapped_room,
        pet_requirement=None,
        commute_max_minutes=int(commute) if commute is not None else 25,
        commute_is_hard_constraint=bool(parsed.get("enable_commute", False)),
        transport_mode="transit",
        destination="NCCU",
        preferred_areas=[],
        must_have=[],
        nice_to_have=[],
        missing_required_fields=missing,
        clarification_questions=questions,
    )


def _get_configured_graph():
    """優先使用 Gemini；若未設定 API Key 則自動掛載本地規則備援解析器。"""
    has_key = bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))
    if has_key:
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
        avail_c = [c for c in commutes_map.get(item.listing_id, []) if c.duration_minutes is not None]
        min_commute = min((c.duration_minutes for c in avail_c), default=None)

        # 從 subscores 或 breakdown 讀取各維度分數
        raw_sub = (
            getattr(item, "subscores", None)
            or getattr(item, "breakdown", None)
            or getattr(item, "dimension_scores", None)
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
        if weights and all(v is not None for v in (s_cost, s_commute, s_pref, s_info)):
            mcda_val = round(
                float(s_cost) * weights.cost
                + float(s_commute) * weights.commute
                + float(s_pref) * weights.preferences
                + float(s_info) * weights.information_quality,
                1,
            )

        pending_list = list(item.unconfirmed_constraints or [])
        if risk and getattr(risk, "findings", None):
            for f in risk.findings:
                q = getattr(f, "verification_question", None) or getattr(f, "reason", None)
                if q and q not in pending_list:
                    pending_list.append(q)

        converted.append({
            "id": listing.listing_id,
            "title": listing.title,
            **location_display(listing),
            "room_type": getattr(listing, "room_type", None),
            "rent": listing.rent,
            "known_monthly_cost": cost.known_monthly_cost if cost else listing.rent,
            "size_ping": listing.size_ping,
            "commute_minutes": min_commute,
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
            "exclude_reasons": item.disadvantages or ["未通過硬約束門檻"],
            "pending_checks": pending_list,
            "url": listing.source_url,
            "source_date": listing.source_date,
        })
    return converted


st.set_page_config(page_title="RentLuck 租事大吉", page_icon="🏠", layout="wide")

st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Noto+Sans+TC:wght@400;500;700;900&family=Plus+Jakarta+Sans:wght@600;800&display=swap');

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
        grid-template-columns: 1.25fr 1fr 1fr 1.25fr;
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
        text-transform: uppercase;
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
    .brand-footer {
        margin-top: 48px;
        padding: 24px 28px;
        background: #f8fafc;
        border: 1px solid #e2e8f0;
        border-radius: 16px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 12px;
        color: #475569 !important;
        font-size: 0.92rem !important;
    }
    .brand-footer strong {
        color: #0f172a !important;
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

ROOM_TYPE_OPTIONS = {
    "全部房型": None,
    "獨立套房": "independent_studio",
    "分租套房": "shared_suite",
    "雅房 (共用衛浴)": "private_room_shared_bathroom",
    "整層住家": "entire_home",
}
CODE_TO_ROOM_LABEL = {v: k for k, v in ROOM_TYPE_OPTIONS.items()}

# 初始化 Session State
if "budget_max" not in st.session_state:
    st.session_state.budget_max = 30000
if "room_label" not in st.session_state:
    st.session_state.room_label = "全部房型"
if "enable_commute" not in st.session_state:
    st.session_state.enable_commute = True
if "commute_mins" not in st.session_state:
    st.session_state.commute_mins = 20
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
            "content": "你好！請直接用自然語言告訴我你的租屋需求（例如：「**找政大附近 1.5 萬以內的獨立套房，通勤 15 分鐘內，省錢優先**」），我會自動幫你調整篩選條件與 MCDA 評分權重！",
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
            <span class="brand-name-en">RENTLUCK · PROPTECH DECISION STUDIO</span>
            <h1 class="editorial-title" style="margin:2px 0 0 0 !important;">租事大吉 — 智慧租屋比價與決策系統</h1>
        </div>
    </div>
    <p class="editorial-desc">以量化決策模型與嚴謹資訊核實機制，將繁雜的租屋條件轉化為清晰、客觀、可比較的居住選擇。</p>
    <div class="brand-pillars">
        <span class="pillar-chip">✦ 透明精算 · 拒絕資訊黑箱</span>
        <span class="pillar-chip">✦ 多維決策 · 量化居住價值</span>
        <span class="pillar-chip">✦ 嚴格核實 · Null Defense 守護</span>
    </div>
</div>
""", unsafe_allow_html=True)

# 對話式租屋條件設定區（整合 E1~E6 LangGraph 多代理人管線與多輪追問）
with st.expander("💬 智慧租屋需求分析與多輪對話設定", expanded=True):
    with st.form("langgraph_search_form"):
        raw_workflow_input = st.text_area(
            "自然語言完整租屋需求（啟動 E1~E6 多代理人全流程分析）",
            value=st.session_state.get("previous_input", ""),
            placeholder="例如：政大附近，月租 15000 元以下的獨立套房，搭公車通勤 30 分鐘內。",
            height=90,
        )
        run_workflow_btn = st.form_submit_button("🚀 執行多代理人分析", type="primary")

    if run_workflow_btn:
        if not raw_workflow_input.strip():
            st.error("請先輸入租屋需求。")
        else:
            version = st.session_state.get("requirement_version", 0) + 1
            st.session_state["requirement_version"] = version
            st.session_state["previous_input"] = raw_workflow_input
            st.session_state["active_data_source"] = "LangGraph 多代理人全流程 (E1~E6)"
            try:
                with st.spinner("正在執行 LangGraph 多代理人分析流程 (E1~E6)..."):
                    st.session_state["lg_result"] = _get_configured_graph().invoke({
                        "execution_id": uuid.uuid4().hex,
                        "requirement_version": version,
                        "raw_input": raw_workflow_input,
                    })
            except Exception as err:
                st.session_state.pop("lg_result", None)
                st.error(f"執行流程時發生錯誤：{err}")

    lg_res = st.session_state.get("lg_result")
    if lg_res:
        status_labels = {"completed": "完成", "partial": "部分完成", "needs_input": "需要補充需求", "failed": "執行失敗"}
        wf_status = lg_res.get("workflow_status", "completed")
        st.subheader(f"分析狀態：{status_labels.get(wf_status, wf_status)}")
        if lg_res.get("clarification_questions"):
            st.info("請在上方需求中補充以下資訊後重新分析：\n\n" + "\n".join(f"- {q}" for q in lg_res["clarification_questions"]))
        for err in lg_res.get("errors", []):
            st.warning(err)

    for msg in st.session_state.chat_messages[-4:]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    user_prompt = st.chat_input("輸入租屋需求，例如：月租 18000 以下的獨立套房，通勤 15 分鐘，重視價格...")
    if user_prompt:
        st.session_state.chat_messages.append({"role": "user", "content": user_prompt})
        parsed = parse_rental_chat_prompt(user_prompt, st.session_state.confirmed_slots)
        st.session_state.confirmed_slots = parsed["confirmed_slots"]

        if "budget_max" in parsed:
            st.session_state.budget_max = int(parsed["budget_max"])
        if "room_type" in parsed:
            st.session_state.room_label = CODE_TO_ROOM_LABEL.get(parsed["room_type"], "全部房型")
        if "enable_commute" in parsed:
            st.session_state.enable_commute = bool(parsed["enable_commute"])
        if "commute_mins" in parsed:
            st.session_state.commute_mins = int(parsed["commute_mins"])
        if "weights" in parsed:
            w = parsed["weights"]
            st.session_state.w_cost = float(w["cost"])
            st.session_state.w_commute = float(w["commute"])
            st.session_state.w_pref = float(w["preferences"])
            st.session_state.w_info = float(w["info"])

        st.session_state.chat_messages.append({"role": "assistant", "content": parsed["reply"]})
        st.session_state["previous_input"] = user_prompt
        if st.session_state.get("active_data_source") == "LangGraph 多代理人全流程 (E1~E6)":
            st.session_state.pop("lg_result", None)
        st.rerun()

# 側邊欄品牌識別卡與控制項
st.sidebar.markdown("""
<div class="sidebar-brand">
    <svg width="26" height="26" viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg">
        <path d="M5 14.5L16 5.5L27 14.5V25.5C27 26.3284 26.3284 27 25.5 27H6.5C5.67157 27 5 26.3284 5 25.5V14.5Z" stroke="#60A5FA" stroke-width="2.6" stroke-linejoin="round"/>
        <circle cx="16" cy="18.5" r="3" fill="#FFFFFF"/>
    </svg>
    <div>
        <div class="sidebar-brand-title">RentLuck 租事大吉</div>
        <div class="sidebar-brand-sub">SMART RENTAL ANALYTICS</div>
    </div>
</div>
""", unsafe_allow_html=True)
st.sidebar.markdown("### 🎛️ 篩選與偏好微調")
source_options = ["SQLite 真實資料庫 (2026-09～11，2684 筆)", "LangGraph 多代理人全流程 (E1~E6)", "第一週 10 筆標準樣本 (Mock)"]
default_idx = 1 if st.session_state.get("active_data_source") == "LangGraph 多代理人全流程 (E1~E6)" else 0
data_source = st.sidebar.radio("資料來源", source_options, index=default_idx)
budget_max = float(
    st.sidebar.slider("最高預算上限 (NTD)", min_value=5000, max_value=100000, step=1000, key="budget_max")
)
selected_room_label = st.sidebar.selectbox("房型格局篩選", list(ROOM_TYPE_OPTIONS.keys()), key="room_label")
selected_room_type = ROOM_TYPE_OPTIONS[selected_room_label]

enable_commute = st.sidebar.checkbox("模擬 E4 通勤模組計算結果", key="enable_commute")
commute_mins = st.sidebar.slider("預估目標通勤時間 (分鐘)", 5, 60, key="commute_mins") if enable_commute else None

st.sidebar.markdown("---")
st.sidebar.markdown("### ⚖️ MCDA 權重配置")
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

display_limit = st.sidebar.selectbox("單頁顯示筆數上限", [20, 50, 100, 500], index=1)

# 載入與分類資料
if data_source.startswith("LangGraph"):
    lg_state = st.session_state.get("lg_result")
    if not lg_state:
        auto_prompt = f"月租 {int(budget_max)} 元以下" + (f"，{selected_room_label}" if selected_room_type else "")
        lg_state = _get_configured_graph().invoke({
            "execution_id": uuid.uuid4().hex,
            "requirement_version": 1,
            "raw_input": auto_prompt,
        })
        st.session_state["lg_result"] = lg_state
    cases = _convert_workflow_state_to_cases(lg_state, weights=custom_weights)
elif data_source.startswith("SQLite"):
    cases = fetch_evaluated_listings_from_db(
        budget=budget_max,
        room_type=selected_room_type,
        weights=custom_weights,
        simulated_commute_min=commute_mins,
    )
else:
    data_path = Path("data/sample_comparison_cases.json")
    if data_path.exists():
        with open(data_path, "r", encoding="utf-8") as f:
            cases = json.load(f)
    else:
        cases = []

rec_list = [c for c in cases if c.get("category") == "recommended"]
conf_list = [c for c in cases if c.get("category") == "needs_confirmation"]
excl_list = [c for c in cases if c.get("category") == "excluded"]

rec_list.sort(key=lambda x: x.get("mcda_score") or 0.0, reverse=True)
top_score_display = f"{rec_list[0]['mcda_score']:.1f} 分" if rec_list else "—"

# Bento 非對稱數據儀表板
st.markdown(f"""
<div class="bento-grid">
    <div class="bento-box bento-featured-navy">
        <div class="bento-tag">✨ 精選推薦房源</div>
        <div class="bento-num">{len(rec_list):,} 間</div>
    </div>
    <div class="bento-box bento-soft">
        <div class="bento-tag">🟡 待核實清單</div>
        <div class="bento-num">{len(conf_list):,} 間</div>
    </div>
    <div class="bento-box bento-soft">
        <div class="bento-tag">🔴 硬約束排除</div>
        <div class="bento-num">{len(excl_list):,} 間</div>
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

tab1, tab2, tab3, tab4 = st.tabs([
    f"🟢 推薦清單 ({len(rec_list)})",
    "⚖️ 並排比價分析",
    f"🟡 待核實名單 ({len(conf_list)})",
    f"🔴 排除名單 ({len(excl_list)})",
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


with tab1:
    if not rec_list:
        st.info("目前無完全符合之推薦房源（請確認左側『模擬 E4 通勤模組計算結果』已開啟，或適度放寬預算與房型條件）。")
    for rank, item in enumerate(rec_list[:display_limit], start=1):
        scores = item.get("scores") or {}
        rent_val = item.get("rent")
        ping_val = item.get("size_ping")
        unit_price = f"NT$ {int(rent_val / ping_val):,} / 坪" if (rent_val and ping_val and ping_val > 0) else "單坪未知"
        url_btn = _source_link_html(item)

        bars_html = (
            _dim_bar("💰 費用", scores.get("cost"))
            + _dim_bar("🚇 通勤", scores.get("commute"))
            + _dim_bar("✨ 偏好", scores.get("preferences"))
            + _dim_bar("📋 完整度", scores.get("information_quality"))
        )

        card_html = (
            f'<div class="mag-card">'
            f'<div class="mag-top"><span class="rank-pill">推薦順位 #{rank}</span>'
            f'<div class="score-orb"><span>MCDA 總分</span>{item.get("mcda_score", 0):.1f}</div></div>'
            f'<div class="mag-title">{item.get("title")}</div>'
            f'{_street_view_html(item)}'
            f'<div class="highlight-metrics">'
            f'<div><span class="hm-item-label">每月租金</span><span class="hm-item-val price">NT$ {rent_val:,}</span></div>'
            f'<div><span class="hm-item-label">室內坪數</span><span class="hm-item-val">{ping_val} 坪</span></div>'
            f'<div><span class="hm-item-label">單坪性價比</span><span class="hm-item-val">{unit_price}</span></div>'
            f'</div>'
            f'<div class="dim-grid">{bars_html}</div>'
            f'<div class="mag-footer"><span>📍 {item.get("address", "臺北市文山區")}</span>{url_btn}</div>'
            f'</div>'
        )
        st.markdown(card_html, unsafe_allow_html=True)
    if len(rec_list) > display_limit:
        st.info(f"尚有 {len(rec_list) - display_limit} 筆推薦房源未展開（可於左側欄調整『單頁顯示筆數上限』）。")

with tab2:
    st.subheader("⚖️ 多房源並排規格與維度對照")
    candidate_pool = rec_list + conf_list
    if len(candidate_pool) < 2:
        st.info("目前候選房源不足 2 間，請放寬篩選條件後再進行並排比較。")
    else:
        option_map = {
            f"[{'推薦' if c.get('category') == 'recommended' else '待確認'}] {c.get('title')} (NT${c.get('rent') or '未知'}) — {c.get('id')}": c
            for c in candidate_pool[:100]
        }
        all_labels = list(option_map.keys())
        default_selection = all_labels[: min(3, len(all_labels))]
        picked_labels = st.multiselect(
            "選擇欲並排比較的房源（建議 2～4 間）：",
            options=all_labels,
            default=default_selection,
            max_selections=4,
        )

        if len(picked_labels) < 2:
            st.warning("請至少選擇 2 間房源進行並排比較。")
        else:
            picked_items = [option_map[lbl] for lbl in picked_labels]
            comp_rows = {
                "房源編號": [it.get("id") for it in picked_items],
                "分類狀態": [
                    "🟢 推薦" if it.get("category") == "recommended" else "🟡 待核實"
                    for it in picked_items
                ],
                "MCDA 綜合評分": [
                    f"{it['mcda_score']:.1f} 分" if it.get("mcda_score") is not None else "待補齊維度 (Null)"
                    for it in picked_items
                ],
                "月租金 (NTD)": [
                    f"NT$ {it['rent']:,}" if it.get("rent") is not None else "未提供"
                    for it in picked_items
                ],
                "坪數 (坪)": [
                    f"{it['size_ping']} 坪" if it.get("size_ping") is not None else "未詳"
                    for it in picked_items
                ],
                "單坪租金": [
                    f"NT$ {int(it['rent'] / it['size_ping']):,}/坪"
                    if (it.get("rent") and it.get("size_ping") and it["size_ping"] > 0)
                    else "—"
                    for it in picked_items
                ],
                "費用維度得分": [str((it.get("scores") or {}).get("cost") or "—") for it in picked_items],
                "通勤維度得分": [str((it.get("scores") or {}).get("commute") or "—") for it in picked_items],
                "偏好維度得分": [str((it.get("scores") or {}).get("preferences") or "—") for it in picked_items],
                "資訊完整度得分": [str((it.get("scores") or {}).get("information_quality") or "—") for it in picked_items],
                "地址位置": [it.get("address") or "臺北市文山區" for it in picked_items],
                "待確認提醒事項": [
                    "；".join(it.get("pending_checks") or ["無缺漏"])
                    for it in picked_items
                ],
            }
            col_names = [f"選項 {i+1}: {it.get('title', '')[:16]}..." for i, it in enumerate(picked_items)]
            df_comp = pd.DataFrame(comp_rows, index=col_names).T
            st.dataframe(df_comp, use_container_width=True)

with tab3:
    if not conf_list:
        st.info("目前無待確認房源。")
    st.caption("依據嚴格 Null Defense 原則，關鍵欄位缺失之房源不強制補零，全數歸入待核實清單供看屋前確認。")
    for item in conf_list[:display_limit]:
        rent_str = f"NT$ {item.get('rent'):,}" if item.get("rent") else "面議 / 未提供"
        ping_str = f"{item.get('size_ping')} 坪" if item.get("size_ping") else "未詳"
        st.markdown(f"""
        <div class="mag-card">
            <div class="mag-top">
                <span class="pill-amber">⚠️ 資訊待核實 (Null Defense)</span>
                <span style="font-size:0.95rem; color:#64748b; font-weight:600;">ID: {item.get('id')}</span>
            </div>
            <div class="mag-title">{item.get('title')}</div>{_street_view_html(item)}
            <div class="highlight-metrics">
                <div>
                    <span class="hm-item-label">申報月租金</span>
                    <span class="hm-item-val">{rent_str}</span>
                </div>
                <div>
                    <span class="hm-item-label">申報坪數</span>
                    <span class="hm-item-val">{ping_str}</span>
                </div>
                <div>
                    <span class="hm-item-label">所在位置</span>
                    <span class="hm-item-val" style="font-size:1.15rem;">{item.get('address') or '臺北市文山區'}</span>
                </div>
            </div>
            <div class="mag-footer"><span></span>{_source_link_html(item)}</div>
        </div>
        """, unsafe_allow_html=True)
        checks = item.get("pending_checks") or ["需致電房東確認詳細細節"]
        with st.expander(f"📞 展開看屋前確認清單 ({item.get('id')})", expanded=False):
            for check in checks:
                st.write(f"- [ ] {check}")
    if len(conf_list) > display_limit:
        st.info(f"尚有 {len(conf_list) - display_limit} 筆待核實房源未展開。")

with tab4:
    if not excl_list:
        st.info("目前無排除房源。")
    for item in excl_list[:display_limit]:
        rent_str = f"NT$ {item.get('rent'):,}" if item.get("rent") else "未提供"
        st.markdown(f"""
        <div class="mag-card">
            <div class="mag-top">
                <span class="pill-red">⛔ 硬約束排除</span>
                <span style="font-size:0.95rem; color:#64748b; font-weight:600;">ID: {item.get('id')}</span>
            </div>
            <div class="mag-title">{item.get('title')}</div>{_street_view_html(item)}
            <div class="highlight-metrics">
                <div>
                    <span class="hm-item-label">申報月租金</span>
                    <span class="hm-item-val">{rent_str}</span>
                </div>
                <div>
                    <span class="hm-item-label">所在位置</span>
                    <span class="hm-item-val" style="font-size:1.15rem;">{item.get('address') or '臺北市文山區'}</span>
                </div>
                <div>
                    <span class="hm-item-label">排除原因</span>
                    <span class="hm-item-val" style="font-size:1.15rem; color:#b91c1c !important;">{', '.join(item.get('exclusion_reasons', ['未符條件']))}</span>
                </div>
            </div>
            <div class="mag-footer"><span></span>{_source_link_html(item)}</div>
        </div>
        """, unsafe_allow_html=True)

st.markdown("""
<div class="brand-footer">
    <div><strong>RentLuck 租事大吉</strong> · 多代理人智慧租屋決策系統 (Multi-Agent MCDA Engine)</div>
    <div>E6 Comparison &amp; Decision UI · Powered by LangGraph &amp; SQLite</div>
</div>
""", unsafe_allow_html=True)
