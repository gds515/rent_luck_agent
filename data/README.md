# E1–E6 資料收集指引（Pydantic 版）

所有 JSON 格式依據 `schemas/` 定義，請勿建立 `json_schemas/`。執行 `uv run python validate_examples.py` 檢查。範例 ID 使用一般編號（例如 `L001`），**ID 不表示資料真實性**。請依 `source_type: "synthetic"` 或 `is_synthetic: true` 等欄位辨別示意資料；示例不可當作真實租屋來源。

| 組員 | 路徑 | 收集或製作方式 |
|---|---|---|
| E1 Supervisor | `evaluation/` | 設計輸入案例、預期結果與評估報告；執行後才填測試指標 |
| E2 Requirement | `requirements/` | 設計多種自然語句和人工校對解析答案；涵蓋未指定及互斥條件 |
| E3 Discovery | `listings/` | 只使用有授權的公開資料集，記錄 source/日期/授權；禁止把示範房源當真實房源 |
| E4 Cost & Commute | `costs/`, `commute/` | 根據來源資料建立可核算成本；通勤無真實查詢時標記 not_queried |
| E5 Risk | `risks/` | 蒐集有明文證據的風險與缺漏；標準答案需人工檢查，不可斷言違法詐騙 |
| E6 Comparison | `comparison/` | 設計含硬條件 pass/pending/fail 的比較案例及評分權重 |

## 資料規範

- 貨幣一律新臺幣；押金為入住資金，不能加進每月支出。
- 未知填 `null`，確認為零才填 `0`；不要猜測缺失欄位。
- 維持共同 `listing_id` 對照，建立預期答案前要人工審核。
- 原始外部資料記錄授權與來源，若是私人資料先移除個資。
- **列表型 JSON 已至少兩筆示例。** `scoring_config.json` 等配置，以及共享狀態、評估摘要，是單一 JSON 物件而非案例列表：保持原格式，不要為湊兩筆而更改其結構。
- 新增欄位要修改對應 Pydantic model 與測試後再提 PR。

## E3 合成房源文字測試素材（2026-11）

`listings/synthetic_text_listings.json` 有30筆可直接用既有Listing模型讀取的文字案例；來源在 `listings/synthetic_text_sources.json`。全部明確標示synthetic，與既有1290筆公開資料及行情分開，沒有回填真實房源的raw_text。這是人工設計、由AI協助撰寫的測試描述，不是實際刊登或E5人工審核的風險標準答案。案例索引、匯入方式與獨立驗收見 [E3 W5交付](../docs/e3_w5_handoff.md)。

真實房源敘述仍待蒐集；未來另以可追溯的真實資料驗證後續Agent流程，合成測試通過不代表此項完成。
