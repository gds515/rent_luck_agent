"""RentLuck 多代理人租屋系統 - E6 房源比價與推薦決策介面"""
import json
from pathlib import Path
import streamlit as st

from schemas.comparison import ScoringWeights
from tools.db_adapter import fetch_evaluated_listings_from_db

st.set_page_config(page_title="RentLuck 租事大吉", page_icon="🏠", layout="wide")

st.markdown("""
<style>
    .reportview-container { background-color: #f8fafc; }
    .rec-card { border-left: 5px solid #10b981; background: #ffffff; padding: 18px; border-radius: 8px; margin-bottom: 14px; box-shadow: 0 1px 3px rgba(0,0,0,0.08); }
    .conf-card { border-left: 5px solid #f59e0b; background: #ffffff; padding: 18px; border-radius: 8px; margin-bottom: 14px; box-shadow: 0 1px 3px rgba(0,0,0,0.08); }
    .excl-card { border-left: 5px solid #ef4444; background: #ffffff; padding: 18px; border-radius: 8px; margin-bottom: 14px; box-shadow: 0 1px 3px rgba(0,0,0,0.08); }
    .badge-green { background: #d1fae5; color: #065f46; padding: 3px 10px; border-radius: 12px; font-weight: bold; font-size: 0.85rem; }
    .badge-yellow { background: #fef3c7; color: #92400e; padding: 3px 10px; border-radius: 12px; font-weight: bold; font-size: 0.85rem; }
    .badge-red { background: #fee2e2; color: #991b1b; padding: 3px 10px; border-radius: 12px; font-weight: bold; font-size: 0.85rem; }
</style>
""", unsafe_allow_html=True)

st.title("🏠 RentLuck 租事大吉 — 租屋推薦與決策系統")
st.caption("E6 Comparison Agent & UI Lead | 即時多屬性決策分析 (MCDA)")

# 側邊欄控制項
st.sidebar.header("🔍 篩選與偏好設定")
data_source = st.sidebar.radio("資料來源", ["SQLite 真實資料庫 (1290 筆)", "第一週 10 筆標準樣本 (Mock)"])
budget_max = float(st.sidebar.slider("最高預算上限 (NTD)", min_value=5000, max_value=100000, value=30000, step=1000))

# 通勤設定（模擬 E4 Agent 注入）
enable_commute = st.sidebar.checkbox("模擬 E4 通勤模組計算結果", value=True)
commute_mins = st.sidebar.slider("預估目標通勤時間 (分鐘)", 5, 60, 20) if enable_commute else None

st.sidebar.subheader("⚖️ MCDA 權重配置")
w_cost = st.sidebar.slider("費用權重", 0.0, 1.0, 0.35, 0.05)
w_commute = st.sidebar.slider("通勤權重", 0.0, 1.0, 0.30, 0.05)
w_pref = st.sidebar.slider("偏好權重", 0.0, 1.0, 0.20, 0.05)
w_info = st.sidebar.slider("資訊完整度權重", 0.0, 1.0, 0.15, 0.05)

total_w = w_cost + w_commute + w_pref + w_info
if total_w > 0:
    custom_weights = ScoringWeights(
        cost=w_cost / total_w,
        commute=w_commute / total_w,
        preferences=w_pref / total_w,
        information_quality=w_info / total_w,
    )
else:
    custom_weights = ScoringWeights()

# 載入資料
if data_source.startswith("SQLite"):
    cases = fetch_evaluated_listings_from_db(budget=budget_max, weights=custom_weights)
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

col1, col2, col3 = st.columns(3)
col1.metric("🟢 推薦房源", f"{len(rec_list)} 間")
col2.metric("🟡 待確認房源", f"{len(conf_list)} 間")
col3.metric("🔴 排除清單", f"{len(excl_list)} 間")

tab1, tab2, tab3 = st.tabs(["🟢 推薦清單", "🟡 待核實名單", "🔴 排除名單"])

with tab1:
    if not rec_list:
        st.info("目前無完全符合之推薦房源（關鍵維度缺漏將分流至待核實）。")
    for item in rec_list:
        st.markdown(f"""
        <div class="rec-card">
            <span class="badge-green">MCDA 評分: {item.get('mcda_score', 0):.1f} 分</span>
            <h3 style="margin: 8px 0;">{item.get('title')}</h3>
            <p><strong>月租金:</strong> NT$ {item.get('rent', '未知'):,} | <strong>坪數:</strong> {item.get('size_ping', '未知')} 坪</p>
            <p style="color: #64748b; font-size: 0.9rem;">📍 {item.get('address', '文山區')}</p>
        </div>
        """, unsafe_allow_html=True)

with tab2:
    if not conf_list:
        st.info("目前無待確認房源。")
    st.caption("提示：依據嚴格 Null Defense 原則，通勤或租金等關鍵資訊未詳之房源不強制補零，全數歸入待核實。")
    # 限制前 50 筆渲染，維持流暢度
    for item in conf_list[:50]:
        st.markdown(f"""
        <div class="conf-card">
            <span class="badge-yellow">⚠️ 資訊待核實</span>
            <h3 style="margin: 8px 0;">{item.get('title')}</h3>
            <p><strong>申報月租:</strong> {f"NT$ {item.get('rent'):,}" if item.get('rent') else '面議 / 未提供'} | <strong>申報坪數:</strong> {item.get('size_ping') or '未詳'}</p>
        </div>
        """, unsafe_allow_html=True)
        checks = item.get("pending_checks") or ["需致電房東確認詳細細節"]
        with st.expander(f"📞 房源確認清單 ({item.get('id')})", expanded=False):
            for check in checks:
                st.write(f"- [ ] {check}")
    if len(conf_list) > 50:
        st.info(f"尚有 {len(conf_list) - 50} 筆待核實房源未展開。")

with tab3:
    if not excl_list:
        st.info("目前無排除房源。")
    for item in excl_list:
        st.markdown(f"""
        <div class="excl-card">
            <span class="badge-red">已排除</span>
            <h3 style="margin: 8px 0;">{item.get('title')}</h3>
            <p><strong>排除原因:</strong> {', '.join(item.get('exclusion_reasons', ['未符條件']))}</p>
        </div>
        """, unsafe_allow_html=True)
