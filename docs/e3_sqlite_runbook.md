# 組員重建 SQLite 資料庫

以下操作都在專案根目錄執行。

## 1. 檔案放哪裡

取得同一版專案，將完整清理後的 CSV 放在：

```text
data/listings/processed/clean_listings_202609_202611.csv
```

專案內還需要有這兩份檔案：

```text
config/listing_datasets.json
data/listings/source_metadata.json
```

## 2. 執行哪些指令

先關閉正在使用這份資料庫的程式，再執行：

```bash
uv sync --locked

uv run --frozen python -m scripts.build_listings_db \
  --dataset wenshan_clean_202609_202611 \
  --db data/listings/listings.db
```

成功後，資料存放在：

```text
data/listings/listings.db
```

此指令會重建並替換這個路徑的資料庫。

## 3. 看到什麼代表成功

建庫輸出包含以下內容，代表成功：

```json
{
  "status": "passed",
  "dataset": "wenshan_clean_202609_202611",
  "database_replaced": true,
  "errors": []
}
```

輸出的 `report_path` 是本次驗證報告的位置。

再執行一次唯讀驗證：

```bash
uv run --frozen python -m scripts.verify_listings \
  --db data/listings/listings.db --expected-count 3435
```

看到 `status` 為 `passed`、`listing_count` 為 `3435`（9～11 月快照；前端去重後顯示 2,684 個物件），且 `checks` 全部為 `true`，即完成。

## 4. 欄位與文字資料交付

- [原始欄位 → 標準房源欄位對照](e3_listing_field_mapping.md)：來源代碼、金額、座標、房型、設備與缺值規則。
- [E3 W5 交付與文字案例](e3_w5_handoff.md)：30筆合成描述、獨立驗收指令、介面與後續整合分工。

文字案例請使用獨立測試DB，勿匯入上述固定版本的正式房源DB，避免影響正式房源版本驗證與行情。
