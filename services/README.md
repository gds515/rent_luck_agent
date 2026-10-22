# services/｜共用服務

很多 Agent 都會用到的連線，統一在這裡處理，避免每個人各寫一套。

| 檔案 | 負責 | 使用者 | 做什麼 |
| --- | --- | --- | --- |
| `gemini_client.py` | E1 | E2、E5、E6 | 統一 Gemini API 的呼叫方式：模型設定、Prompt、結構化輸出、錯誤處理 |
| `database.py` | E3 | E3、E1 | SQLite 連線與查詢：房源新增、讀取、更新 |

## 規則

- API 金鑰從 `.env` 讀取（`from dotenv import load_dotenv`），不能寫在程式碼裡。範例見 [04｜開始寫程式](../docs/guides/04_開始寫程式.md#讀取-api-金鑰env)。
- 其他人需要 Gemini 時 import `services.gemini_client`，不要自己另外建立 Gemini 連線。
- 本地資料庫檔案（`*.db`）不上傳 GitHub，任何人都要能用 `scripts/` 的腳本重新建立。
