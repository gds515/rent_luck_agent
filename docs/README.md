# docs/｜文件目錄

## guides/｜新手教學（照順序看）

| 文件 | 內容 |
| --- | --- |
| [01｜環境安裝](guides/01_環境安裝.md) | 安裝 VS Code、Git、uv，下載專案，設定 API 金鑰，確認能執行 |
| [02｜Git 與 GitHub 協作](guides/02_Git與GitHub協作.md) | 分支規則、每天的開發流程、開 PR、處理衝突 |
| [03｜資料與測試案例](guides/03_資料與測試案例.md) | JSON 怎麼寫、新增題目與標準答案、看懂驗證錯誤 |
| [04｜開始寫程式](guides/04_開始寫程式.md) | 程式放哪裡、怎麼執行、import、Pydantic、寫測試 |

## planning/｜專案規劃

| 文件 | 內容 |
| --- | --- |
| [00｜專案總規劃](planning/租事大吉_00_專案總規劃.md) | **以這份為準**。開發步驟、技術架構、分工、時程、GitHub 架構、資料收集、各 Agent 的 JSON 格式 |
| [01｜期末專案提案](planning/租事大吉_01_期末專案提案.md) | 最初的提案內容 |
| [02｜1022 討論：實作建議](planning/租事大吉_02_1022討論_實作建議.md) | 10/22 討論紀錄與建議 |
| [03｜待辦事項](planning/租事大吉_03_待辦事項.md) | 待辦清單與各 Agent 負責人待辦 |
| [04｜JSON Schema v1 說明](planning/租事大吉_04_JSON_Schema_v1.md) | `data/` 與 JSON Schema 的介紹（已改用 `schemas/`，僅供參考） |

文件內容有衝突時，以 00 專案總規劃為準。

## E3 資料與 SQLite

| 文件 | 內容 |
| --- | --- |
| [組員重建 SQLite 操作指南](e3_sqlite_runbook.md) | 完整 CSV 放置、單一入口建庫、驗證報告、來源授權與欄位對照 |
| [E3 行情與 E5 價格檢查操作指南](market_reference_runbook.md) | 坪數分組、真實行情、統計重現、判斷門檻、E3→E5 串接與修改清單 |
| [E3 資料來源](data_sources.md) | 房源、推估路段與街景的來源、授權、限制及重新產生方式 |
| [E3 房源欄位對照](e3_listing_field_mapping.md) | 原始CSV→Listing的完整對應、房型設備代碼與未知資訊規則 |
| [E3 W5 測試素材與進度](e3_w5_handoff.md) | 30筆合成測試素材、介面驗證、真實敘述待補與後續流程接入方式 |

## 之後要寫的技術文件

依專案總規劃第五章，以下文件放在 `docs/` 這一層，由負責人建立：

| 檔案 | 負責 | 內容 |
| --- | --- | --- |
| `architecture.md` | E1 | 六個 Agent 的分工、LangGraph 流程、Shared State |
| `evaluation.md` | E1 | 各 Agent 的測試方式、評估指標、結果與限制 |
