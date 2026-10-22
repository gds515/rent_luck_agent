# tests/｜自動測試

用 pytest 自動檢查程式是否正確。每個人至少要為自己的 Agent 準備 5 組案例。

| 檔案 | 負責 | 測什麼 |
| --- | --- | --- |
| `test_data_schemas.py` | 已建立 | `data/` 每個 JSON 是否符合 `json_schemas/` |
| `test_requirement.py` | E2 | 需求解析是否正確、是否符合 Requirement schema |
| `test_discovery.py` | E3 | SQLite 查詢、預算篩選、候選房源 |
| `test_cost.py` | E4 | 月支出、押金、未知費用計算 |
| `test_risk.py` | E5 | 缺漏、矛盾判斷、風險標籤、確認問題 |
| `test_comparison.py` | E6 | 硬條件、MCDA 分數、排名、分類 |
| `test_workflow.py` | E1 | LangGraph 完整流程、追問、部分失敗 |

## 執行

```bash
uv run pytest                              # 全部
uv run pytest tests/test_cost.py -v        # 只跑一個檔案，列出每一題
```

## 規則

- 檔名和函式名稱都要用 `test_` 開頭，pytest 才找得到。
- 題目和標準答案從 `data/` 讀，不要寫死在測試裡。新增題目時測試就會自動變多。
- 呼叫 Gemini 或 Routes API 的測試會花錢、也可能因為網路失敗。核心邏輯的測試盡量不要真的呼叫 API。

範例：[04｜開始寫程式｜寫測試](../docs/guides/04_開始寫程式.md#寫測試tests)
