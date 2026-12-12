# E3 資料來源：房源、推估路段與街景

## 房源

「開放台灣民間租屋資料」2026-09～2026-11（CC0），共 3,435 筆月份快照、2,684 個不同物件：

| 月份 | 文山區原始 | 沒有座標 | 座標超出區界 | 納入 |
| --- | --- | --- | --- | --- |
| 2026-09 | 1,290 | 7 | 1 | 1,282 |
| 2026-10 | 1,116 | 4 | 3 | 1,109 |
| 2026-11 | 1,057 | 9 | 4 | 1,044 |

同一物件出現在多個月份時，資料庫保留每月快照（E5 行情按月份比較），查詢與前端只顯示最新月份。來源與限制見 `data/listings/source_metadata.json`，欄位轉換見 [欄位對照](e3_listing_field_mapping.md)。歷史資料，不代表目前可租。

這份資料**沒有門牌地址，也沒有房屋照片**，只有約略座標。專案範圍不含 591 擷取，因此不由物件編號回查刊登頁，也不使用刊登照片。

## 座標檢查

清理時移除兩種資料：沒有座標，以及標示文山區但座標超出區界 150 公尺以上。2026-09 資料中後者只有 22050380（離區界約 860 公尺，位於公館）；另有 3 筆在區界外約 81 公尺，屬約略座標的誤差，保留。

區界存於 `config/wenshan_boundary.json`，取自 OpenStreetMap relation 2881105（2026-12-03 下載；© OpenStreetMap contributors，ODbL 1.0）。

## 原刊登連結

原始資料的「最大物件編號」就是 591 物件編號，`source_url` 組成 `https://rent.591.com.tw/{編號}`。2026-12-08 手動開啟 3 筆確認：11 月的物件仍在，頁面的房型、坪數、樓層、租金與資料相符；9 月的 2 筆顯示「物件不存在，可能已關閉或者被刪除」。

專案範圍不含 591 擷取，因此**沒有逐筆自動檢查物件是否仍在架**；卡片標示資料月份與「物件可能已下架」，由使用者點開確認。Facebook 社團需登入且無穩定物件編號，未納入。

## 前端顯示的位置與街景

| 項目 | 內容 | 來源與授權 |
| --- | --- | --- |
| `data/listings/location_hints.json` | 每筆房源的推估路段 | 由房源座標與 OpenStreetMap 道路計算；© OpenStreetMap contributors，ODbL 1.0 |
| 街景 | 依房源座標即時開啟，不下載、不儲存影像 | Google 街景，依 Google 地圖平台條款使用 |

- **位置**：取 150 公尺內最近的道路，只保留到「路／街＋段」，畫面一律標示「約略位置」。3,435 筆中 3,433 筆有路段，其餘 2 筆為 null。路口附近可能推到相鄰道路。
- **街景**：全部可用，內嵌時取座標 200 公尺內最近的戶外街景（API 預設 50 公尺，找不到會顯示黑畫面）；標示「座標附近最近的街景，非房屋實照」。
- **使用界線**：可用於顯示及指定路段時的約略優先排序，不用來判定精確地址或排除房源。`Listing.location.address` 仍為 null，不影響 E4 通勤、E5 風險與 E6 評分；來源日後若提供真實地址，`location_display()` 會優先採用。

### 為什麼不推估門牌

[資料集說明](https://github.com/g0v/tw-rental-house-data/blob/master/ui-next/src/content/about-data-set/0.3.md)指出座標「不一定是物件所在地」。2026-12-03 以[臺北市門牌位置數值資料](https://data.gov.tw/dataset/155472)檢查：各房源最近門牌的最高樓層，只有 43% 與登記的建物樓高相符（座標隨機移開 200 公尺時為 15%）；座標 30 公尺內的門牌數中位數為 12。因此無法可靠認定是哪一棟。

### 在卡片上直接顯示街景（選填）

未設定 key 時，卡片顯示「在 Google 地圖開啟街景」連結。要內嵌畫面：

1. 在 Google Cloud 專案啟用 **Maps Embed API**。依[官方計價說明](https://developers.google.com/maps/documentation/embed/usage-and-billing)，此 API 不收費且無用量上限，但專案仍須綁定帳單帳戶。
2. 建立一把**新的** key，網站限制設為 `http://localhost:8501/*`（部署時加上實際網址），API 限制只勾 Maps Embed API。這把 key 會出現在瀏覽器，不要與通勤查詢的 `GOOGLE_MAPS_API_KEY` 共用。
3. 在 `.env` 填入 `GOOGLE_MAPS_EMBED_API_KEY`，重新啟動 Streamlit。

呼叫方式：`services.location_hints.location_display(listing)` 回傳 `{"address": str, "street_view": {"link_url": str, "embed_url": str | None} | None}`。

## 重新產生

目前版本使用 2026-12-08 的 OSM 道路資料。道路資料會持續更新，重新下載後結果可能有少量差異。

```bash
curl -o /tmp/wenshan_roads.json https://overpass-api.de/api/interpreter \
  --data-urlencode 'data=[out:json][timeout:90];area["boundary"="administrative"]["name"="文山區"]->.a;way(area.a)["highway"]["name"];out tags geom;'

uv run --frozen python -m scripts.build_location_hints --roads /tmp/wenshan_roads.json
```
