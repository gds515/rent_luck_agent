# data/ 與 json_schemas/ 使用說明

每個 `data/<資料夾>/<名稱>.json` 都對應一個 `json_schemas/<資料夾>/<名稱>.schema.json`。
欄位語意以 [專案總規劃](../docs/planning/租事大吉_00_專案總規劃.md) 第七章為準。
改完任何 JSON 後執行：

```bash
uv run python validate_examples.py
```

全部顯示 `ok` 才能 commit。schema 是全組共用介面，不得單方面變更，要改請開 PR 並通知受影響的組員。

## 分工

| 負責人 | 資料夾 | 檔案 |
| --- | --- | --- |
| E1 Supervisor | `evaluation/` | shared_state_example、agent_envelope_example、e2e_cases、expected_results、evaluation_report |
| E2 Requirement | `requirements/` | requirement_cases、requirement_ground_truth |
| E3 Discovery | `listings/` | sample_listings、source_metadata、market_reference |
| E4 Cost & Commute | `costs/`、`commute/` | cost_cases、cost_ground_truth、commute_cases、test_routes |
| E5 Risk | `risks/` | risk_cases、risk_ground_truth、risk_rules |
| E6 Comparison | `comparison/` | comparison_cases、comparison_ground_truth、scoring_config |

## 共同規則

- 金額單位新台幣。未知值一律 `null`，不可當成 `0`；`0` 代表確定為零（例如管理費 0 與 null 意義不同）。
- `rent_budget_max`（租金預算）與 `total_monthly_budget_max`（每月總支出預算）不可混用。
- 押金列入入住資金（`move_in_funds_known`），不計入月支出。
- 需求中「希望」不等於硬性條件；未提及的欄位為 `null`。
- 資料以 `listing_id` 串接；`execution_id` 與 `requirement_version` 必須跨 Agent 一致，使用者修改需求時 `requirement_version` 加一。
- 沒有足夠地址時不查通勤，`duration_minutes` 為 `null`。
- 風險只指刊登資訊的完整性、一致性與需確認事項，不斷定詐騙或違法；沒有原文證據時不判定矛盾。

## 共用 enum

| 欄位 | 可用值 |
| --- | --- |
| Agent `status` | `completed` / `partial` / `needs_input` / `failed` |
| `workflow_status` | `running` / `completed` / `partial` / `needs_input` / `failed` |
| `source_type` | `open_dataset` / `synthetic` |
| `availability_status` | `unknown` / `confirmed_available` / `confirmed_unavailable` |
| `location_precision` | `exact` / `street` / `district` / `unknown` |
| `room_type` | `independent_studio` / `shared_suite` / `entire_home` / `other` / `unknown` |
| `pet_policy` | `allowed` / `not_allowed` / `negotiable` / `unknown`（`negotiable` 不等於 `allowed`） |
| `pet_requirement` | `cats_allowed` / `pets_allowed` / `none` / `unknown` |
| 交通方式 | `transit` / `walk` / `drive` / `bicycle` |
| 通勤查詢 `status` | `completed` / `failed` / `not_queried` / `no_route` / `insufficient_address` |
| 風險 `type` | `missing_information` / `inconsistency` / `needs_confirmation` / `price_anomaly` |
| 風險等級 | `low` / `medium` / `high` |
| Hard constraint | `pass` / `fail` / `pending` |
| 房源分類 `category` | `recommended` / `needs_confirmation` / `excluded` |

## 目前狀態

- 所有房源為合成示範資料（`source_type: synthetic`，`listing_id` 以 `SYN-` 開頭），不得當作真實可租房源，demo 時須標示。
- `market_reference.json` 尚無真實樣本（`sample_size: 0`），待 E3 匯入有授權的真實資料後計算；樣本不足時不得判定價格異常。

## 擴充案例

各組員直接在自己的 JSON 陣列後面加新物件，ID 依序編號，跑驗證確認通過。
JSON 寫法、編號方式、錯誤訊息怎麼看，見 [03｜資料與測試案例](../docs/guides/03_資料與測試案例.md)。
