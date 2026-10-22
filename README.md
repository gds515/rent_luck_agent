# 租事大吉：基於 Multi-Agent 的智慧租屋整合決策系統

115-1 Agentic AI 在金融領域的應用｜第六組期末專案

以 Supervisor + 五個專業 Agent（Requirement、Discovery、Cost & Commute、Risk、Comparison）協助政大學生搜尋、整理、分析與比較租屋房源。

## 技術組合

Python 3.12 + LangGraph + Gemini API + Pydantic + SQLite，使用 `uv` 管理環境。

## 文件

- [期末專案提案](docs/租事大吉_01_期末專案提案.md)
- [1022 討論：實作建議](docs/租事大吉_02_1022討論_實作建議.md)
- [待辦事項與分工](docs/租事大吉_03_待辦事項.md)

## 開發環境

需要 Python 3.12。相依套件已鎖定在 `uv.lock` 與 `requirements.txt`，兩種方式擇一即可。

### 方式 A：uv（建議）

```bash
# 沒裝過 uv 的話先裝（macOS / Linux）
curl -LsSf https://astral.sh/uv/install.sh | sh
# Windows (PowerShell)
# powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

git clone <repo-url>
cd FinalProject
uv sync          # 自動建立 .venv 並安裝所有套件（含 dev）
uv run finalproject
uv run pytest
```

之後要加套件請用 `uv add <套件名>`，會同步更新 `pyproject.toml` 與 `uv.lock`，再執行 `uv export --no-hashes --no-emit-project -o requirements.txt` 更新給 venv 使用者。

### 方式 B：venv + pip

```bash
git clone <repo-url>
cd FinalProject
python3.12 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .                 # 以可編輯模式安裝本專案
finalproject
pytest
```

### 環境變數

複製 `.env.example` 為 `.env`，填入自己的 API 金鑰。`.env` 已在 `.gitignore`，不要上傳。
