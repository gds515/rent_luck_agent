# graph/｜LangGraph 工作流程（E1）

決定六個 Agent 的執行順序，以及它們之間共用的資料。

| 檔案 | 做什麼 |
| --- | --- |
| `workflow.py` | 建立 LangGraph 的節點（Nodes）與連線（Edges），設定條件路由，以及 Cost 與 Risk 平行執行 |
| `state.py` | 定義 Shared State：所有 Agent 共用的資料（需求、房源、成本、風險、比較結果、錯誤） |

## 流程

```text
使用者輸入
  → Supervisor
  → Requirement（資訊不夠時追問使用者）
  → Discovery（從 SQLite 找候選房源）
  → Cost & Commute ┐
  → Risk           ┘ 兩個同時跑
  → Comparison（最終硬條件判定與排名）
  → Supervisor 彙整 Decision Report
  → Streamlit 顯示
```

## 規則

- Shared State 的欄位見 [專案總規劃 7.7](../docs/planning/租事大吉_00_專案總規劃.md) 與 `data/evaluation/shared_state_example.json`。
- 資料以 `listing_id` 串接；使用者修改需求時 `requirement_version` 加一。
- Cost 和 Risk 同時完成時，各自寫入不同的 State key（`cost_results`、`risk_results`），不要互相覆蓋。
- 其他組員不需要改這個資料夾。想改流程請找 E1。
