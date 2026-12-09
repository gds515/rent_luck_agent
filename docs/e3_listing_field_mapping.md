# E3 原始資料與標準房源欄位對照

適用版本：`2026-09-wenshan-v2`（9 月）與 `2026-09-11-wenshan-v1`（9～11 月合併）。原始資料為各月份的 `2026MM-deduplicated.csv`，欄位與編碼表三個月相同；正式轉換邏輯在 `scripts/convert_listing_samples.py`，完整清理入口在 `scripts/clean_listings.py`。

## 來源與範圍

來源名稱：開放台灣民間租屋資料。來源 ID：`SRC-OPEN-202609-DEDUP`。授權與資料限制記錄於 `data/listings/source_metadata.json`。資料月份為 2026-09，下載時間未記錄，因此 `downloaded_at=null`。資料只代表歷史刊登，不代表現在仍可租。

以原始 `縣市=17`、`鄉鎮市區=1709` 篩選臺北市文山區，共 1,290 筆；再移除沒有座標的 7 筆與座標超出區界的 1 筆，9 月標準資料為 1,282 筆（`2026-09-wenshan-v2`）。10、11 月依相同規則分別為 1,109、1,044 筆，合併共 3,435 筆快照。CSV 欄位名稱先移除空白，將全形 `？` 正規化為 `?`；以下用原始名稱呈現。

## 逐欄對照

| 標準欄位 | 原始來源 | 轉換與缺漏規則 |
| --- | --- | --- |
| `listing_id` | 最大物件編號 | 固定為 `OPEN-{YYYYMM}-{最大物件編號}`；編號缺漏即報錯。代表該月去重群組，同一物件在不同月份各有一筆 |
| `source_id` | 系統來源設定 | `SRC-OPEN-{YYYYMM}-DEDUP`，對應來源 metadata |
| `source_record_id` | 最大物件編號 | 保留文字型態，不視為目前有效的網頁 ID |
| `title` | 系統產生 | `文山區{房型中文名稱}｜歷史資料 {來源編號}`；不冒充房東原始標題 |
| `title_origin` | 系統產生 | `generated` |
| `source_type` | 資料來源分類 | 真實公開資料使用 `open_dataset`；另建文字測試案例使用 `synthetic` |
| `source_name` | 系統來源設定 | `開放台灣民間租屋資料`，與來源 metadata 一致 |
| `source_url` | 租屋平台＋最大物件編號 | 平台為「591 租屋網」時為 `https://rent.591.com.tw/{最大物件編號}`（2026-12 抽查確認格式）；其他平台為 `null`。只組網址、不擷取內容，歷史物件多半已下架 |
| `source_date` | 資料集月份 | 該檔月份，如 `2026-11`；不是下載日期、轉換日期或物件最後更新時間 |
| `availability_status` | 歷史資料無法確認現況 | `unknown`，不根據過去出租紀錄推斷目前可租 |
| `location.city` | 縣市 | 只接受代碼 `17`，轉為 `臺北市` |
| `location.district` | 鄉鎮市區 | 只接受代碼 `1709`，轉為 `文山區` |
| `location.address` | 無完整地址 | `null`，不從約略座標反推門牌；前端的推估路段另存，見 [資料來源](data_sources.md) |
| `location.latitude` | 常見約略地點_x | 本版本 x 約為25，對應緯度；缺值為 null，有值須落於 -90～90 |
| `location.longitude` | 常見約略地點_y | 本版本 y 約為121，對應經度；缺值為 null，有值須落於 -180～180 |
| `location.location_precision` | 約略座標是否齊全 | 兩個座標皆存在時為 `approximate`，否則為 `district`；不宣稱精確門牌 |
| `rent` | 月租金 | 轉非負整數，單位NTD；空白或 `-` 為 null；非整數金額、負數或無限值報錯 |
| `management_fee` | 月管理費 | 同上；明確0元保留0，不把未知當免費 |
| `deposit` | 押金金額 | 同上；不由押金月數推算；不加進每月支出 |
| `size_ping` | 坪數 | 轉非負浮點數，單位坪；空白或 `-` 為 null；不由租金反推坪數 |
| `room_type` | 物件類型 | 依下表對應；不支援的代碼會停止轉換，供人工確認 |
| `pet_policy` | 可寵？ | `T` 轉 `allowed`；其餘先保留 `unknown`。原始旗標不足以還原協議細節，`F` 不直接轉成明確禁寵 |
| `equipment` | 提供家具_各設備？ | 只收錄旗標明確為 `T` 的設備；未列入不表示確定沒有。設備清單對應見下表 |
| `electricity_fee` | 原始資料只有是否額外收費旗標 | `null`；旗標不是每月費用，不能換算成0元或自行猜月費 |
| `water_fee` | 同上 | `null`；不推估每月水費 |
| `raw_text` | 本版本未提供原始描述 | `null`；不把其他欄位拼接後冒充原始刊登文字 |
| `missing_fields` | 系統計算 | 加入值為 null 的頂層欄位、缺漏的 `location.*`，以及未知 `pet_policy`；本月份設備品質有已知限制，所以一律加入 `equipment` 待確認 |

金額與坪數轉換共用 `parse_number`。`0` 為已知零、`null` 為未知。行情統計另外排除租金或坪數為0的房源，以免每坪租金除以零；原始清理不擅自把0改成未知。

## 房型代碼

| 原始物件類型 | 中文名稱 | 標準 `room_type` |
| --- | --- | --- |
| 0 | 整層住家 | `entire_home` |
| 1 | 獨立套房 | `independent_studio` |
| 2 | 分租套房 | `shared_suite` |
| 3 | 雅房 | `private_room_shared_bathroom` |

雅房與分租套房分開保存，避免誤把共用衛浴與獨立衛浴視為同一房型。

## 設備代碼

原始欄位形式為「提供家具_設備名稱？」；僅 `T` 納入清單。

| 中文名稱 | 英文設備值 |
| --- | --- |
| 床 | `bed` |
| 桌子 | `desk` |
| 椅子 | `chair` |
| 電視 | `television` |
| 熱水器 | `water_heater` |
| 冷氣 | `air_conditioner` |
| 沙發 | `sofa` |
| 洗衣機 | `washing_machine` |
| 衣櫃 | `wardrobe` |
| 冰箱 | `refrigerator` |
| 網路 | `internet` |
| 第四台 | `cable_tv` |
| 天然瓦斯 | `natural_gas` |

## 沒有匯入標準模型的原始欄位

樓層、頂加自述、格局、刊登者、停車費、鄰近設施等原始欄位目前沒有對應的標準 Listing 欄位，因此未供 Agent 使用。需要時應由相關組員協調契約後再擴充。原始「每坪租金（含管理費與停車費）」與目前行情的純租金口徑不同，行情採逐筆 `rent / size_ping` 重新計算。

## CSV、JSON 與 SQLite 的保存位置

- 標準CSV：9 月為 `data/listings/processed/clean_listings_202609.csv`，9～11 月合併為 `clean_listings_202609_202611.csv`（前端與完整流程使用）。查詢時同一物件（來源名稱＋`source_record_id`）只取最新月份，且在預算、房型篩選前去重。`location`、`equipment`、`missing_fields` 儲存為 JSON 字串，`read_clean_csv` 還原後送 Pydantic 驗證。
- 真實JSON開發樣本：`data/listings/processed/sample_listings_202609.json`，共10筆；完整資料以CSV交付。
- SQLite：`listings` 表的 `payload_json` 保存完整 Listing，包括坪數及缺漏資訊。租金、地區、房型等搜尋欄位另有獨立欄位與索引。
- 匯入採 UPSERT；同一批若同ID但內容衝突會報錯。來源ID、類型、名稱與月份須符合 metadata。固定版本建庫另驗證檔案與內容SHA-256。

## 合成文字測試資料的對應

新增的 `synthetic_text_listings.json` 是人工情境設計、由AI協助撰寫的測試資料，沒有對應真實CSV原始列。來源另存 `synthetic_text_sources.json`，沒有修改既有真實來源metadata或建庫檢查碼。

描述中若只有「每度電價」，`electricity_fee` 仍為 null，因其欄位是每月金額；若同一描述有互相衝突的租金、坪數或押金，對應結構化值先留 null，不自行挑一個當正確答案。詳見 [E3 W5交付與文字案例](e3_w5_handoff.md)。
