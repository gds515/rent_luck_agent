# 租事大吉：基於 Multi-Agent 的智慧租屋整合決策系統

115-1 Agentic AI 在金融領域的應用｜第六組期末專案

以 Supervisor + 五個專業 Agent（Requirement、Discovery、Cost & Commute、Risk、Comparison）協助政大學生搜尋、整理、分析與比較文山區租屋房源。

---

## 第一次來？照這個順序看

如果你沒寫過程式也沒關係，照順序一步一步做就可以。

| 順序 | 文件 | 看完你會 |
| --- | --- | --- |
| 1 | [環境安裝](docs/guides/01_環境安裝.md) | 在自己電腦上把專案跑起來 |
| 2 | [Git 與 GitHub 協作](docs/guides/02_Git與GitHub協作.md) | 知道怎麼開分支、存檔（commit）、送 PR |
| 3 | [資料與測試案例](docs/guides/03_資料與測試案例.md) | 能新增自己負責的測試題目與標準答案 |
| 4 | [開始寫程式](docs/guides/04_開始寫程式.md) | 知道自己的程式要放哪裡、怎麼執行和測試 |

專案的規劃、分工、時程都在 [docs/planning/](docs/planning/)，**以 [專案總規劃](docs/planning/租事大吉_00_專案總規劃.md) 為準**。所有文件的目錄見 [docs/README.md](docs/README.md)。

---

## 分工

| 代號 | 負責 Agent | 你主要會碰的資料夾 |
| --- | --- | --- |
| E1 | Supervisor | `agents/`、`graph/`、`services/`、`data/evaluation/` |
| E2 | Requirement | `agents/`、`schemas/`、`data/requirements/` |
| E3 | Property Discovery | `agents/`、`schemas/`、`scripts/`、`services/`、`data/listings/` |
| E4 | Cost & Commute | `agents/`、`tools/`、`data/costs/`、`data/commute/` |
| E5 | Information Risk | `agents/`、`tools/`、`data/risks/` |
| E6 | Comparison + UI | `agents/`、`tools/`、`app.py`、`data/comparison/` |

每個人要交付的檔案名稱見 [專案總規劃｜三、分工表](docs/planning/租事大吉_00_專案總規劃.md)。

---

## 資料夾地圖

每個資料夾裡都有一份 `README.md`，說明裡面放什麼、誰負責。

```text
rent-luck-agent/
├── app.py              E6｜Streamlit 網頁介面（目前是佔位頁）
├── agents/             六個 Agent 的主程式
├── graph/              E1｜LangGraph 流程與共用狀態（Shared State）
├── schemas/            Pydantic 資料格式，全組唯一的欄位規格（不得單方面修改）
├── tools/              計算、評分、風險規則、Routes API 等工具函式
├── services/           Gemini 與 SQLite 的共用連線
├── scripts/            E3｜資料清理、匯入資料庫的腳本
├── tests/              pytest 自動測試
├── data/               測試題目、標準答案、示範房源（JSON）
├── validate_examples.py  檢查 data/ 是否符合 schemas/
├── docs/               規劃文件與新手教學
├── pyproject.toml      專案設定與套件清單（uv 使用）
├── uv.lock             鎖定的套件版本（不要手動改）
├── requirements.txt    給不用 uv 的人安裝套件用（由 uv 自動產生）
└── .env.example        API 金鑰範本（複製成 .env 再填）
```

---

## 常用指令速查

以下指令都在**專案資料夾**裡、用終端機執行。看不懂沒關係，[環境安裝](docs/guides/01_環境安裝.md) 有逐步說明。

| 想做的事 | 指令 |
| --- | --- |
| 第一次安裝 / 有人加了新套件 | `uv sync` |
| 檢查 data/ 的 JSON 格式 | `uv run python validate_examples.py` |
| 跑全部自動測試 | `uv run pytest` |
| 打開網頁介面 | `uv run streamlit run app.py` |
| 執行某個 Python 檔（例如 `scripts/init_db.py`） | `uv run python -m scripts.init_db` |
| 加新套件（要先跟 E1 說） | `uv add 套件名稱` |

---

## 技術組合

Python 3.12、LangGraph、Gemini API、Pydantic、SQLite、pandas、Streamlit、pytest，用 `uv` 管理環境。

## 安全規則

- `.env`（裡面有 API 金鑰）**絕對不能上傳**，已經設定在 `.gitignore`。
- 本地資料庫（`*.db`）和大型原始 CSV 不上傳。
- 測試資料不能有房東姓名、電話等個資。


## 2026-10-22 Pydantic 單一架構更新

本版本移除 `json_schemas/`，全部資料契約以 `schemas/` 為準。請參考 [`docs/E1-E6_implementation_guide.md`](docs/E1-E6_implementation_guide.md)。原有規劃文檔可能提及舊 JSON Schema；以新指南為準。`uv sync` 將重新產生 lockfile，先執行 `uv run python validate_examples.py` 及 `uv run pytest`。Agent 程式仍待組員開發。
