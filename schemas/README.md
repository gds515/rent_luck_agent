# schemas/｜Pydantic 資料格式

定義每個 Agent 輸入、輸出的欄位和型別。程式執行時，Pydantic 會自動檢查資料格式，填錯型別會直接報錯，避免把錯誤資料傳給下一個 Agent。

| 檔案 | 負責 | 定義什麼 |
| --- | --- | --- |
| `common.py` | E1 | 共用欄位：`execution_id`、`listing_id`、`status`、`errors`、Agent 回傳外殼 |
| `requirement.py` | E2 | 使用者需求：預算、房型、寵物、通勤、必要條件與偏好 |
| `listing.py` | E3 | 房源：ID、租金、地點、坪數、管理費、押金、設備、資料來源 |
| `cost_commute.py` | E4 | 月支出、入住資金、未知費用、通勤時間與查詢狀態 |
| `risk.py` | E5 | 風險項目、等級、證據、確認問題 |
| `comparison.py` | E6 | 硬條件結果、各項分數、排名、優缺點、推薦理由 |

## 和 json_schemas/ 的關係

| | `json_schemas/` | `schemas/`（這裡） |
| --- | --- | --- |
| 檢查誰 | `data/` 裡的 JSON 檔案 | 程式執行時傳來傳去的資料 |
| 語言 | JSON Schema | Python（Pydantic） |
| 誰寫的 | 全組共用，已定稿 | 各 Agent 負責人照 json_schemas 和專案總規劃第七章寫 |

**兩邊的欄位名稱、型別、enum 值要一致。** 寫法對照表和範例見 [04｜開始寫程式](../docs/guides/04_開始寫程式.md#用-pydantic-定義資料格式schemas)。

## 規則

- 「不知道」用 `None`（型別寫 `int | None`），不能用 `0`。
- 只改自己負責的檔案。要改 `common.py` 或別人的 schema，先跟對方和 E1 講好。
