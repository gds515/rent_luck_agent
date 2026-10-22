# data/ 與 json_schemas/ 使用說明（JSON Schema v1）

每個 `data/<資料夾>/<名稱>.json` 都對應一個 `json_schemas/<資料夾>/<名稱>.schema.json`。
改完任何 JSON 後執行：

```bash
uv run python validate_examples.py
```

全部顯示 `ok` 才能 commit。

## 分工

| 負責人 | 資料夾 | 檔案 |
| --- | --- | --- |
| E1 Supervisor | `evaluation/` | shared_state_example、agent_envelope_example、e2e_cases、expected_results、evaluation_report |
| E2 Requirement | `requirements/` | requirement_cases、requirement_ground_truth |
| E3 Discovery | `listings/` | sample_listings、source_metadata |
| E4 Cost & Commute | `costs/`、`commute/` | cost_cases、cost_ground_truth、commute_cases、test_routes |
| E5 Risk | `risks/` | risk_cases、risk_ground_truth、risk_rules |
| E6 Comparison | `comparison/` | comparison_cases、comparison_ground_truth、scoring_config |

房源資料來源尚未決定，目前 `listings/` 只有合成示範資料。

## 共同規則

- 金額一律新台幣整數。`0` = 確定免費，`null` = 未知。不要用 `0` 代表未知。
- `pet_policy`：`allowed` / `not_allowed` / `negotiable` / `unknown`。`negotiable`（寵物須議）不等於 `allowed`。
- `room_type`：`independent_studio`（獨立套房）/ `shared_studio`（分租套房）/ `shared_room`（雅房）/ `whole_unit`（整層整戶）/ `unknown`。
- Agent 執行狀態 `status`：`completed` / `partial` / `needs_clarification` / `failed`。
- 硬條件判定：`pass` / `fail` / `pending`。
- 房源分類：`recommended` / `pending` / `excluded`。
- 風險等級：`low` / `medium` / `high`。
- `listing_id` 前綴：`SYN-` 合成、`MAN-` 人工抄錄、`URL-` 使用者貼網址、`OD-` 開放資料、`API-` 授權介接。
- 每筆 Agent 輸出都包在統一信封裡（見 `evaluation/agent_envelope_example.json`）：`agent`、`run_id`、`requirement_version`、`listing_id`、`status`、`result`、`missing_fields`、`errors`、`clarification_questions`、時間戳。
- 租金預算（`rent_budget_max`）與每月總支出預算（`total_monthly_budget_max`）分開。
- 押金列入入住資金（`move_in_funds_known`），不列入月支出。
- 通勤查詢固定目的地為國立政治大學，`approximate: true` 表示地址不完整。
- 固定樣本不得包含房東姓名、電話等個資。

## 目前狀態

- 所有房源為合成示範資料（`source_type: synthetic`），demo 時須標示。
- 市場參考價（Risk 規則 RL008/RL009 用）資料來源未定，`risk_ground_truth.json` 的 `price_anomaly` 暫填「暫不判斷」。
- `test_routes.json` 的通勤時間為示範值（`verified_by_api: false`），E4 串接 Google Routes 後覆蓋。
- `scoring_config.json` 為 `provisional`：權重已定（35/30/20/15），正規化公式為暫定，全組確認後改 `final` 並重算 `comparison_ground_truth.json`。
- `evaluation_report.json` 為空模板（`status: not_run`）。

## 擴充案例

各組員直接在自己的 JSON 陣列後面加新物件，ID 依序編號（Q004、C003、R004…），跑驗證確認通過。
`scripts/generate_schema_pack.py` 是產生這批初始檔案的腳本，之後請直接改 JSON，不要再跑它（會覆蓋手動新增的內容）。
