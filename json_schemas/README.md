# json_schemas/｜資料格式規格（全組共用）

這裡的每個檔案規定 `data/` 裡對應的 JSON **可以有哪些欄位、每個欄位能填什麼**。就像答案卡的格式：哪一格填數字、哪一格只能從選項選。

對應方式：`data/costs/cost_cases.json` ↔ `json_schemas/costs/cost_cases.schema.json`

---

## ⚠️ 不得單方面修改

schema 是全組之間的約定。你改了一個欄位名稱，用到它的組員的程式和測試就會壞掉。

- **可以自己做**：在 `data/` 自己的 JSON 裡新增題目、修改資料值（只要符合 schema）。
- **要全組同意才能做**：修改這個資料夾裡的任何檔案（增減欄位、改型別、改 enum、改必填）。

### 想改 schema 的流程

1. 在群組或 GitHub Issue 說明：要改什麼、為什麼、會影響哪些 Agent。
2. 受影響的組員同意後，開一個分支（例如 `fix/E4-commute-status-enum`）。
3. 在**同一個 PR** 裡一起改好：`json_schemas/` 的 schema、`data/` 裡受影響的 JSON、`schemas/` 對應的 Pydantic model。
4. `uv run python validate_examples.py` 全部 `ok`。
5. PR 請受影響的組員 review，通過後再合併。

12/17 功能凍結後就不再修改。

---

## 怎麼看懂一個 schema

以 `commute/commute_cases.schema.json` 的一部分為例：

```json
{
  "type": "array",
  "items": {
    "type": "object",
    "properties": {
      "case_id": { "type": "string" },
      "origin": { "type": ["string", "null"] },
      "mode": {
        "type": "string",
        "enum": ["transit", "walk", "drive", "bicycle"]
      },
      "expected_is_approximate": { "type": "boolean" }
    },
    "required": ["case_id", "origin", "mode", "expected_is_approximate"],
    "additionalProperties": false
  }
}
```

| 寫法 | 意思 |
| --- | --- |
| `"type": "array"` + `"items"` | 檔案是一個清單，`items` 規定清單裡每一筆長什麼樣子 |
| `"properties"` | 列出每個欄位和它的規則 |
| `"type": "string"` | 文字 |
| `"type": "integer"` / `"number"` | 整數 / 可以有小數的數字 |
| `"type": "boolean"` | `true` 或 `false` |
| `"type": ["string", "null"]` | 文字，或 `null`（不知道） |
| `"enum": [...]` | 只能從這幾個值裡選一個 |
| `"required": [...]` | 這些欄位一定要有（值可以是 `null`，如果 type 允許的話） |
| `"additionalProperties": false` | 不能多出 `properties` 以外的欄位（防止欄位名稱打錯） |

全部共用的 enum 值整理在 [data/README.md](../data/README.md#共用-enum)。

---

## 檢查

```bash
uv run python validate_examples.py
```

錯誤訊息怎麼看：[03｜資料與測試案例](../docs/guides/03_資料與測試案例.md#看懂驗證的錯誤訊息)
