# scripts/｜資料處理腳本（E3）

把公開租屋資料變成 SQLite 資料庫的步驟。照順序執行：

| 順序 | 檔案 | 做什麼 |
| --- | --- | --- |
| 1 | `init_db.py` | 建立 SQLite 資料庫和資料表（例如 `listings`） |
| 2 | `clean_listings.py` | 用 pandas 讀原始 CSV，篩選文山區、檢查缺失值、去重、統一欄位名稱 |
| 3 | `import_listings.py` | 清理後的資料經 Pydantic 驗證後匯入 SQLite |

## 執行方式

在專案最外層執行（不要 `cd` 進 scripts）：

```bash
uv run python -m scripts.init_db
uv run python -m scripts.clean_listings
uv run python -m scripts.import_listings
```

## 規則

- **可重現**：任何組員 clone 專案後，照上面三行就能建出一樣的資料庫。
- 原始 CSV（`data/listings/rental_data.csv`）太大不上傳，已在 `.gitignore`。下載位置、資料日期、授權寫在 `docs/data_sources.md`。
- 欄位缺值保留 `null`，不要猜。
- 資料來源見 [專案總規劃 6.1](../docs/planning/租事大吉_00_專案總規劃.md)。
