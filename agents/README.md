# agents/｜六個 Agent 的主程式

每個 Agent 一個檔案，負責「拿到資料 → 呼叫 tools 或 Gemini → 回傳結果」。

| 檔案 | 負責 | 做什麼 |
| --- | --- | --- |
| `supervisor.py` | E1 | 統籌流程，處理追問、重試、錯誤，彙整 Decision Report |
| `requirement_agent.py` | E2 | 用 Gemini 把自然語言需求轉成結構化資料，區分必要條件與偏好 |
| `discovery_agent.py` | E3 | 從 SQLite 找候選房源、初步篩選、去重 |
| `cost_commute_agent.py` | E4 | 計算月支出、入住資金；呼叫 Routes API 查通勤 |
| `risk_agent.py` | E5 | 檢查資料缺漏、文字矛盾、費用不透明，產生待確認問題 |
| `comparison_agent.py` | E6 | 檢查硬條件、MCDA 計分排名，分成推薦／待確認／排除 |

## 寫的時候要注意

- **回傳格式統一**：每個 Agent 的輸出都要包在共用外殼裡（`execution_id`、`requirement_version`、`agent`、`status`、`listing_id`、`result`、`missing_fields`、`errors`），見 [專案總規劃 7.1](../docs/planning/租事大吉_00_專案總規劃.md) 和 `data/evaluation/agent_envelope_example.json`。
- **`status` 只能是** `completed`／`partial`／`needs_input`／`failed`。
- **計算交給 Python，不交給 Gemini**：金額、篩選、分數都在 `tools/` 用程式算，Gemini 只負責理解文字和產生說明。
- **單一房源失敗不能讓整個流程停下來**：把錯誤寫進 `errors`、`status` 設 `partial` 或 `failed`，然後繼續處理下一筆。
- 資料格式用 `schemas/` 裡的 Pydantic model，不要自己用 dict 亂拼欄位。

新手教學：[04｜開始寫程式](../docs/guides/04_開始寫程式.md)
