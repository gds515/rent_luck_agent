# E1～E6 任務與驗收（v1 Pydantic）

專案採 `main` 為 Default Branch。各組員從 main 開 `feature/E*-...`，PR 回 main；合併前需執行 `uv run python validate_examples.py`、`uv run pytest`。

1. **E1 Supervisor**：實作 `agents/supervisor.py`、`graph/workflow.py`，讀取 `schemas/common.py` 的 AgentEnvelope，統一 execution_id/requirement_version。維護 `data/evaluation/`，不可假造評分。
2. **E2 Requirement**：實作 `agents/requirement_agent.py`，使用 `schemas/requirement.py`；擴充 `data/requirements/` 中自然語言與人工 ground truth。
3. **E3 Discovery**：實作 `agents/discovery_agent.py`，使用 `schemas/listing.py`；整理合法公開資料、處理去重與 `data/listings/source_metadata.json` 來源授權資訊。
4. **E4 Cost & Commute**：實作 `agents/cost_commute_agent.py` 與 `tools/calculator.py`；依 `schemas/cost_commute.py` 計算，不可把未知費用視為零，未查詢通勤不填假數值。
5. **E5 Risk**：實作 `agents/risk_agent.py`，使用 `schemas/risk.py`；針對缺漏與互相矛盾資訊建立附證據的 findings，標準答案人工審核。
6. **E6 Comparison**：實作 `agents/comparison_agent.py`，使用 `schemas/comparison.py`；硬條件 fail 要排除，pending 不應冒充推薦；定義權重與分數正規化。

每位組員只負責 Agent 邏輯與資料擴充，**不要重新設計 schema 欄位**。目前 `agents/` 與 `graph/` 是待實作骨架，不是已能運作的 Multi-Agent 系統。

## 原有文件相容性
原本 `docs/guides/`、`docs/planning/` 大部分保留供參考，但其中提到 `json_schemas/`、`jsonschema`、兩套 Schema 的說明已過時，一律以本文件、`schemas/README.md` 與 `data/README.md` 為準。
