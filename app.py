import json
import os
import re
import streamlit as st
from schemas.comparison import DimensionScores, ScoringWeights
from tools.scoring import calculate_mcda_score

st.set_page_config(
    page_title="租事大吉｜政大學生智慧租屋決策系統",
    page_icon="🏡",
    layout="wide",
    initial_sidebar_state="expanded"
)

# 1. 初始化 Session State 紀錄對話紀錄與解析條件
if "chat_history" not in st.session_state:
    st.session_state.chat_history = [
        {
            "role": "assistant",
            "content": "你好！我是你的租屋決策助理 🏡\n你可以直接告訴我你的預算、通勤偏好或生活需求（例如：「我想找木柵附近能養貓的套房，預算兩萬內，希望有獨立洗衣機」）。"
        }
    ]

if "parsed_budget" not in st.session_state:
    st.session_state.parsed_budget = 20000

if "parsed_pet" not in st.session_state:
    st.session_state.parsed_pet = True

# 頂部標題
st.title("🏡 租事大吉｜政大學生智慧租屋決策系統")
st.caption("提示：結合自然語言需求對話與 MCDA 多準則評分模型，精準篩選文山區房源。")

# 2. 自然語言需求對話框區塊
st.subheader("💬 智慧需求對話")
chat_container = st.container(border=True, height=260)
with chat_container:
    for msg in st.session_state.chat_history:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

user_prompt = st.chat_input("請輸入你的租屋條件或需求...")
if user_prompt:
    st.session_state.chat_history.append({"role": "user", "content": user_prompt})
    
    # 簡易模擬解析邏輯（W6 正式接入 E1/LLM 解析器）
    extracted_budget = None
    num_match = re.search(r"(\d+)[kK千萬元]", user_prompt)
    if num_match:
        val = int(num_match.group(1))
        extracted_budget = val * 1000 if val < 100 else val
        st.session_state.parsed_budget = extracted_budget
        
    pet_detected = "貓" in user_prompt or "狗" in user_prompt or "寵物" in user_prompt
    if pet_detected:
        st.session_state.parsed_pet = True

    response_text = f"收到你的需求！我已為你自動鎖定：\n"
    if extracted_budget:
        response_text += f"- **預算上限**：NT$ {st.session_state.parsed_budget:,}\n"
    if pet_detected:
        response_text += f"- **特殊需求**：必須允許飼養寵物\n"
    response_text += "正在依據文山區最新房源為你重新跑 MCDA 加權排序..."
    
    st.session_state.chat_history.append({"role": "assistant", "content": response_text})
    st.rerun()

# 3. 側邊欄：手動覆蓋與權重調整
with st.sidebar:
    st.header("🎯 租屋條件微調")
    budget = st.number_input(
        "每月總支出預算上限 (NTD)",
        min_value=5000,
        max_value=50000,
        value=st.session_state.parsed_budget,
        step=1000
    )
    pet_required = st.checkbox("必須可養寵物", value=st.session_state.parsed_pet)
    
    st.markdown("---")
    st.subheader("⚖️ MCDA 評分權重微調")
    w_cost = st.slider("成本權重", 0.0, 1.0, 0.35, 0.05)
    w_commute = st.slider("通勤權重", 0.0, 1.0, 0.30, 0.05)
    w_pref = st.slider("偏好權重", 0.0, 1.0, 0.20, 0.05)
    w_quality = st.slider("品質權重", 0.0, 1.0, 0.15, 0.05)
    custom_weights = ScoringWeights(cost=w_cost, commute=w_commute, preferences=w_pref, information_quality=w_quality)

# 4. 載入並過濾 10 筆樣本資料
data_path = "data/sample_comparison_cases.json"
if os.path.exists(data_path):
    with open(data_path, "r", encoding="utf-8") as f:
        sample_cases = json.load(f)
else:
    sample_cases = []

recommended_list = []
pending_list = []
excluded_list = []

for case in sample_cases:
    category = case.get("category")
    raw_scores = case.get("scores", {})
    
    dim_scores = DimensionScores(
        cost=raw_scores.get("cost"),
        commute=raw_scores.get("commute"),
        preferences=raw_scores.get("preferences"),
        information_quality=raw_scores.get("information_quality")
    )
    
    live_score = calculate_mcda_score(dim_scores, custom_weights)
    case_copy = dict(case)
    case_copy["live_total_score"] = live_score
    
    if category == "recommended":
        recommended_list.append(case_copy)
    elif category == "needs_confirmation":
        pending_list.append(case_copy)
    else:
        excluded_list.append(case_copy)

recommended_list.sort(key=lambda x: x["live_total_score"] or 0, reverse=True)

# 5. 狀態摘要卡
kpi1, kpi2, kpi3 = st.columns(3)
kpi1.metric("🟢 符合推薦房源", f"{len(recommended_list)} 筆")
kpi2.metric("🟡 待進一步確認", f"{len(pending_list)} 筆")
kpi3.metric("🔴 不合硬條件已排除", f"{len(excluded_list)} 筆")

st.markdown("---")

# 6. 三大分類頁籤
tab_rec, tab_pending, tab_excluded = st.tabs([
    f"🟢 推薦房源 ({len(recommended_list)})",
    f"🟡 待確認房源 ({len(pending_list)})",
    f"🔴 排除清單 ({len(excluded_list)})"
])

with tab_rec:
    st.markdown("#### ✅ 符合所有必要條件，依 MCDA 加權分數排序")
    for idx, item in enumerate(recommended_list, start=1):
        with st.container(border=True):
            col_info, col_score = st.columns([3, 1])
            with col_info:
                st.subheader(f"#{idx} {item['title']}")
                st.write(f"🏷️ **房源編號**：`{item['listing_id']}`")
                st.write(f"💡 **推薦原因**：{item['recommendation_reason']}")
                c_adv, c_dis = st.columns(2)
                with c_adv:
                    st.markdown("**🟢 優勢**")
                    for adv in item.get("advantages", []):
                        st.write(f"- {adv}")
                with c_dis:
                    st.markdown("**🟠 劣勢 / 留意點**")
                    for dis in item.get("disadvantages", []):
                        st.write(f"- {dis}")
            with col_score:
                st.metric("MCDA 總分", f"{item['live_total_score']} 分")
                s = item["scores"]
                st.caption(f"💰 成本: {s['cost']}")
                st.caption(f"🚌 通勤: {s['commute']}")
                st.caption(f"✨ 偏好: {s['preferences']}")
                st.caption(f"📋 品質: {s['information_quality']}")

with tab_pending:
    st.markdown("#### ⚠️ 關鍵資訊待確認，暫不計分")
    for item in pending_list:
        with st.container(border=True):
            st.subheader(f"❓ {item['title']}")
            st.write(f"🏷️ **房源編號**：`{item['listing_id']}`")
            st.warning("⚠️ **待確認項目**：\n" + "\n".join([f"- {c}" for c in item.get("unconfirmed_constraints", [])]))
            st.info(f"💡 **系統行動建議**：{item['recommendation_reason']}")

with tab_excluded:
    st.markdown("#### ❌ 未滿足必要硬條件")
    for item in excluded_list:
        with st.container(border=True):
            st.subheader(f"🚫 {item['title']}")
            st.write(f"🏷️ **房源編號**：`{item['listing_id']}`")
            st.error(f"❌ **排除原因**：{item['recommendation_reason']}")
