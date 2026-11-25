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
            <div class="mag-title">{item.get('title')}</div>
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
            <div class="mag-title">{item.get('title')}</div>
            <div class="highlight-metrics">
                <div>
                    <span class="hm-item-label">申報月租金</span>
                    <span class="hm-item-val">{rent_str}</span>
                </div>
                <div>
                    <span class="hm-item-label">排除原因</span>
                    <span class="hm-item-val" style="font-size:1.15rem; color:#b91c1c !important;">{', '.join(item.get('exclusion_reasons', ['未符條件']))}</span>
                </div>
            </div>
        </div>
        """, unsafe_allow_html=True)

st.markdown("""
<div class="brand-footer">
    <div><strong>RentLuck 租事大吉</strong> · 多代理人智慧租屋決策系統 (Multi-Agent MCDA Engine)</div>
    <div>E6 Comparison &amp; Decision UI · Powered by LangGraph &amp; SQLite</div>
</div>
""", unsafe_allow_html=True)