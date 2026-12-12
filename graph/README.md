
# graph/｜LangGraph 工作流程（E1）

## 目前可執行的整合流程

`start → requirement → discovery → [cost_commute ∥ risk] → comparison → finish`。

需求不足或解析失敗時回傳追問或錯誤；查無房源時正常結束。成本與風險分支寫入不同狀態欄位，兩者結束後才比較。

開始搜尋前，除了預算，也會確認房型及通勤時間或交通方式；使用者可明確回答「房型不限」、「通勤不限」或「都不限」。已提供的條件不重複追問。

執行前請依根目錄 README 設定 Gemini 憑證並建立 SQLite；無 Routes 金鑰或地址精度不足時通勤維持未知。前端修改並重新提交需求時，需求版本遞增並重新執行流程。

以下各階段內容保留為開發紀錄。

## 模組說明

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

## 2026-11-12：SQLite 與歷史行情整合（開發紀錄）

新增 `build_database_graph(db_path=...)`：

- 接收結構化 Requirement。
- 執行真正的 SQLite E3 搜尋。
- 執行 E5 歷史價格檢查。
- 包含需求不足、搜尋失敗、行情失敗與空結果分支。

此階段 E4/E6 尚未完成，因此當時的結果仍為 partial。

此階段保留原本的 `build_graph()` 與最小 Mock 示範。

完整範例見 [行情操作指南](../docs/market_reference_runbook.md)。

## E1 11/5 第一階段：Shared State 與最小 Graph（開發紀錄）

### 本週目標

完成可獨立執行的 LangGraph，驗證節點之間的資料傳遞，不依賴 Gemini API、SQLite 或其他組員尚未完成的 Agent。

### 已規劃的最小流程

```text
START
  ↓
Supervisor Start
  ↓
Requirement（Mock）
  ↓
Discovery（Mock）
  ↓
Supervisor Finish
  ↓
END
```

### Shared State

由 `graph/state.py` 的 `RentalState` 定義。

State 使用 `TypedDict`，並沿用 `schemas/` 中已定義的 Pydantic 模型。

主要欄位：

- `execution_id`、`requirement_version`：執行識別與需求版本
- `workflow_status`、`current_agent`：執行狀態
- `raw_input`：使用者原始租屋需求
- `requirement`：E2 需求解析結果
- `listings`：E3 候選房源
- `cost_results`、`commute_results`：E4 分析結果
- `risk_results`：E5 風險結果
- `comparison_result`：E6 比較結果
- `completed_agents`、`pending_agents`、`errors`：E1 流程管理

### 執行方式

```bash
uv run python -m graph.workflow
```

### 執行測試

```bash
uv run pytest tests/test_workflow.py -v
uv run pytest -v
```

### 第一階段限制

1. Requirement Node 只保留原始需求，尚未呼叫 Gemini 解析。
2. Discovery Node 使用現有的 JSON 示意房源，不進行 SQLite 搜尋或真正的條件篩選。
3. Cost & Commute、Risk、Comparison 尚未串接。
4. Supervisor 目前僅初始化及彙整狀態，尚未實作條件路由、重試和錯誤恢復。
5. `workflow_status = partial` 代表最小 Graph 已執行，但完整租屋決策流程尚未完成。
6. 本階段不提供真實租屋推薦結果。

### 後續整合規範

- 各 Agent 使用 `schemas/` 中已定義的 Pydantic 模型。
- 各 Agent 只更新自己負責的 State 欄位。
- 各房源及分析結果使用 `listing_id` 關聯。
- Cost 與 Risk 平行執行時應避免同時修改相同 State Key。
- 共用 State 的結構變更須由 E1 與受影響組員確認。

### 下一階段（第一階段規劃）

- 將 Mock Requirement 替換成 E2 真正的 Agent。
- 將 Mock Discovery 替換成 E3 SQLite 查詢。
- 加入資訊不足與無符合房源的條件分支。
- 串接 E4、E5、E6。
- 完成 Supervisor Agent、錯誤處理與 E2E 測試。
