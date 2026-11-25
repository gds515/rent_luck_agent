"""租事大吉：以 LangGraph 執行租屋分析並顯示決策報告。"""
import uuid
from pathlib import Path

import pandas as pd
import streamlit as st

from graph.workflow import build_graph
from services.database import DEFAULT_DB_PATH

st.set_page_config(page_title="租事大吉", page_icon="🏠", layout="wide")
st.title("🏠 租事大吉")
st.caption("房源為歷史資料，非即時空房；費用與通勤未知時請向房東確認。")

if not Path(DEFAULT_DB_PATH).exists():
    st.warning("尚未建立房源資料庫。請先執行：python -m scripts.build_listings_db")

st.subheader("告訴我們你的租屋需求")
st.caption("例如：政大附近，月租 15000 元以下的獨立套房，搭公車通勤 30 分鐘內。")
with st.form("search"):
    raw_input = st.text_area("租屋需求", value=st.session_state.get("previous_input", ""), height=120)
    submitted = st.form_submit_button("開始分析", type="primary")

if submitted:
    if not raw_input.strip():
        st.error("請先輸入租屋需求。")
    else:
        version = st.session_state.get("requirement_version", 0) + 1
        st.session_state["requirement_version"] = version
        st.session_state["previous_input"] = raw_input
        try:
            with st.spinner("正在解析需求並分析房源…"):
                st.session_state["result"] = build_graph().invoke({"execution_id": uuid.uuid4().hex,
                    "requirement_version": version, "raw_input": raw_input})
        except Exception as error:
            st.session_state.pop("result", None)
            st.error(f"執行流程時發生錯誤：{error}")

result = st.session_state.get("result")
if result:
    labels = {"completed": "完成", "partial": "部分完成", "needs_input": "需要補充需求", "failed": "執行失敗"}
    st.subheader(f"分析狀態：{labels.get(result['workflow_status'], result['workflow_status'])}")
    if result.get("clarification_questions"):
        st.info("請在上方需求中補充以下資訊後重新分析：\n\n" + "\n".join(f"- {q}" for q in result["clarification_questions"]))
    for error in result.get("errors", []):
        st.warning(error)
    requirement = result.get("requirement")
    if requirement:
        with st.expander("查看解析後的需求"):
            st.json(requirement.model_dump(mode="json"))
    comparison = result.get("comparison_result")
    if comparison:
        listings = {x.listing_id: x for x in result.get("listings", [])}
        costs = {x.listing_id: x for x in result.get("cost_results", [])}
        commutes = {}
        for item in result.get("commute_results", []):
            commutes.setdefault(item.listing_id, []).append(item)
        risks = {x.listing_id: x for x in result.get("risk_results", [])}
        categories = [("recommended", "推薦"), ("needs_confirmation", "待確認"), ("excluded", "排除")]
        tabs = st.tabs([f"{label}（{sum(x.category.value == key for x in comparison.results)}）" for key, label in categories] + ["比較表"])
        rows = []
        for item in comparison.results:
            listing = listings[item.listing_id]
            cost = costs.get(item.listing_id)
            available = [c for c in commutes.get(item.listing_id, []) if c.duration_minutes is not None]
            duration = min((c.duration_minutes for c in available), default=None)
            rows.append({"房源": listing.title, "編號": listing.listing_id, "分類": item.category.value,
                "排名": item.rank, "分數": item.total_score, "租金": listing.rent,
                "已知月支出": cost.known_monthly_cost if cost else None, "通勤分鐘": duration})
            index = next(i for i, (key, _) in enumerate(categories) if item.category.value == key)
            with tabs[index]:
                with st.container(border=True):
                    st.markdown(f"### {listing.title} · {listing.listing_id}")
                    st.write(f"租金：{'未提供' if listing.rent is None else f'NT$ {listing.rent:,}'}　｜　坪數：{listing.size_ping if listing.size_ping is not None else '未提供'}　｜　排名：{item.rank or '—'}")
                    st.write(item.recommendation_reason)
                    if cost:
                        st.write(f"已知每月支出：NT$ {cost.known_monthly_cost:,}；已知入住資金：NT$ {cost.move_in_funds_known:,}")
                    for commute in commutes.get(item.listing_id, []):
                        st.write(f"通勤（{commute.mode}）：{str(commute.duration_minutes) + ' 分鐘' if commute.duration_minutes is not None else '未知'}（{commute.status}）")
                    for text in item.advantages + item.disadvantages + item.unconfirmed_constraints:
                        st.write(f"- {text}")
                    if listing.source_url:
                        st.link_button("查看資料來源", listing.source_url)
        with tabs[3]:
            if rows:
                st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
            else:
                st.info("沒有符合初步條件的房源。")
    elif result["workflow_status"] == "completed" and not result.get("listings"):
        st.info("查無符合初步條件的房源，請調整需求後再試。")
