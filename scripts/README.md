# scripts/｜E3 資料處理與 SQLite

組員放置 CSV、重建本機資料庫、驗證結果、查閱報告，以及資料來源與欄位說明，統一見 [組員重建 SQLite 操作指南](../docs/e3_sqlite_runbook.md)。

三個月的原始 CSV 放在 `data/listings/raw/2026-MM/tw-rental-data/` 後，先產生合併的標準 CSV：

```bash
uv run --frozen python -m scripts.clean_listings --monthly
```

再建庫：

```bash
uv run --frozen python -m scripts.build_listings_db \
  --dataset wenshan_clean_202609_202611 --db data/listings/listings.db
```

## 模組索引

| 檔案 | 用途 |
| --- | --- |
| `build_listings_db.py` | 單一入口：版本核對、匯入、驗證、替換與報告 |
| `build_market_reference.py` | 唯讀完整版本 DB，分組統計歷史行情並輸出 JSON |
| `build_location_hints.py` | 由約略座標推估路段，輸出前端展示用 JSON |
| `verify_e3_handoff.py` | 用30筆合成測試素材及暫存SQLite驗證E3介面，無須其他Agent |
| `init_db.py` | 建立 SQLite 資料庫與資料表 |
| `clean_listings.py` | 原始 CSV 篩選、轉換、去重並輸出標準 CSV；`--monthly` 合併 9～11 月 |
| `geo.py` | 平面距離與文山區界線判斷，供清理與路段推估共用 |
| `import_listings.py` | 標準 CSV 或 JSON 經驗證後，以交易 UPSERT 匯入 |
| `verify_listings.py` | 唯讀檢查資料庫、來源、筆數、搜尋欄位及內容檢查碼 |
| `listing_fingerprints.py` | 輸入檔與標準資料內容的 SHA-256 |
| `inspect_listings.py` | 第一週原始欄位盤點與文山區資料另存 |
| `prepare_listing_samples.py` | 挑選十筆起始樣本 |
| `convert_listing_samples.py` | 原始列轉換共用邏輯與十筆 JSON 樣本產生入口 |

入口預設不帶 `--dataset` 時仍使用十筆開發樣本；團隊統一完整資料請使用上述指令。

## 產生 E5 使用的坪數行情

完整資料庫建好後執行：

```bash
uv run --frozen python -m scripts.build_market_reference \
  --dataset wenshan_clean_202609_202611 --db data/listings/listings.db
```

產出 `data/listings/market_reference.json`，與 Schema、統計程式一起提交 Git。行情程式預設核對完整版本，僅唯讀 SQLite。分組、門檻、E5 呼叫與更新方式見 [行情操作指南](../docs/market_reference_runbook.md)。

## E3 獨立交付驗收

```bash
uv run --frozen python -m scripts.verify_e3_handoff
```

使用獨立的暫存資料庫，驗證30筆合成測試素材完整保存、9種搜尋與例外情境，輸出JSON報告。報告明示真實敘述蒐集與完整流程驗證仍待完成。所有案例通過時退出碼為0，不需要API金鑰或其他Agent，不變更既有SQLite。詳見 [W5測試素材與進度文件](../docs/e3_w5_handoff.md)。
