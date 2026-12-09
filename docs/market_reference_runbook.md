# E3 行情資料與 E5 價格檢查操作指南

## 本次實作範圍

E3 依結構化需求從本機 SQLite 選出房源，E5 將每筆房源與同來源、同月份、同縣市／行政區、同房型及坪數組別的歷史行情比較。全程不搜尋外部網站、不呼叫 Gemini，也不直接排除價格異常房源。

原始房源的坪數仍是 `listings.payload_json` 裡的 `size_ping`，月租金是 `rent`。本次沒有更改 SQLite 結構。`market_reference.json` 是獨立、可提交 Git 的統計結果；`size_min`、`size_max` 表示行情的適用範圍，並非使用者需求或某間房的最大／最小面積。

## 組員取得資料與重建行情

合併後，組員在對應分支執行 `git pull` 即可取得 Schema、行情 JSON、統計程式與測試。單純使用已發布的行情不必重新產生 JSON；SQLite 不在 Git 內，需要本機房源搜尋時再依 [SQLite 操作指南](e3_sqlite_runbook.md) 重建。

在專案根目錄執行：

```bash
uv run --frozen python -m scripts.build_listings_db \
  --dataset wenshan_clean_202609_202611 --db data/listings/listings.db

uv run --frozen python -m scripts.build_market_reference \
  --dataset wenshan_clean_202609_202611 \
  --db data/listings/listings.db \
  --output data/listings/market_reference.json
```

建庫命令會替換指定的本機資料庫，執行前請關閉使用它的程式；行情命令只唯讀 SQLite，驗證成功才原子替換輸出 JSON。預設行情命令使用 9～11 月合併版本 `wenshan_clean_202609_202611`，不會誤將十筆開發資料當作完整行情。程式核對 manifest 的筆數、內容 SHA-256、資料完整性、來源與搜尋欄位，再核對實際統計快照。失敗時保留既有 JSON；缺少 DB 時不建立空 DB。

新增資料版本時，先由資料維護者更新及驗證 `config/listing_datasets.json`，再用相同版本重建房源庫與行情。不要為通過檢查而直接更改既有版本的檢查碼。

## 欄位與統計方式

行情繼續使用 `schemas/listing.py` 的 `MarketReferenceRecord`，並沿用既有 registry。新增欄位如下：

| 欄位 | 意義與相容行為 |
| --- | --- |
| `city` | 縣市；舊資料預設臺北市，新統計依房源實際縣市填入 |
| `size_min` | 坪數下限，包含該值；必須為非負有限數值。舊資料省略時為 null，E5 不使用該筆未分組行情 |
| `size_max` | 坪數上限，不包含該值；null 表示無上限。有上限時須大於下限 |

`median_rent` 改為可接受小數，保留偶數樣本中位數可能出現的 0.5 元，不做整數截斷。原本整數資料仍可讀取。兩種中位數均拒絕 NaN、Infinity；樣本數為零時不能填入中位數。

統計來源僅限 `open_dataset`，來源 ID、日期、地區、房型明確，且租金與坪數為正的房源。重複 listing_id 直接報錯，不重複加權。沒有有效樣本的組別不產生紀錄；樣本較少的組別仍保留真實數量，由 E5 決定是否足以比較。

依縣市、行政區、房型、月份、來源 ID 分組，再切成四段：

| `size_min` | `size_max` | 適用坪數 |
| --- | --- | --- |
| 0 | 6 | 大於 0、未滿 6 坪 |
| 6 | 9 | 6～未滿 9 坪 |
| 9 | 13 | 9～未滿 13 坪 |
| 13 | null | 13 坪以上 |

四段目前定義在 `scripts/build_market_reference.py` 的 `SIZE_BINS`。每筆房源僅歸入一組。這是初始分組，未宣稱為經過校準的最佳分組；尤其 13 坪以上範圍較廣，後續可依資料量細分，再重新產生行情。

- `sample_size`：該組納入的有效房源筆數。
- `median_rent`：該組逐筆純月租金的中位數，不含管理費、停車費。
- `median_rent_per_ping`：每筆先計算 `rent / size_ping`，再取中位數，保留六位小數；不是兩個中位數相除。
- 原始 CSV 的「每坪租金（含管理費與停車費）」與本次口徑不同，沒有直接使用。
- `period`：刊登資料月份，不是執行程式或取得 JSON 的日期。
- `source_id`：保留可對照 `source_metadata.json` 的真實來源，不再使用 PENDING。
- 輸出按固定鍵排序，不加入執行時間或本機路徑；同版本資料可重現相同 JSON。

## 已發布的 2026-09 文山區行情

目前行情為 9～11 月各 16 組、共 48 組，納入 3,435 筆月份快照（`2026-09-11-wenshan-v1`）；每筆房源只與同月份的行情比較。下表為 2026-09（1,282 筆，來源 `SRC-OPEN-202609-DEDUP`）；10、11 月請見 `market_reference.json`。以下金額均為新臺幣月租中位數。

| 房型 | 未滿 6 坪：筆數／租金 | 6～未滿 9 坪 | 9～未滿 13 坪 | 13 坪以上 |
| --- | --- | --- | --- | --- |
| 整層住家 `entire_home` | 1／9,000 | 4／16,500 | 23／16,000 | 506／32,000 |
| 獨立套房 `independent_studio` | 116／9,999 | 165／12,499 | 60／17,000 | 35／18,000 |
| 雅房 `private_room_shared_bathroom` | 126／7,500 | 50／8,000 | 5／10,000 | 5／10,990 |
| 分租套房 `shared_suite` | 73／9,500 | 82／10,900 | 25／14,000 | 6／28,000 |

## E5 使用與初始門檻

`tools/risk_rules.py` 負責載入、驗證行情與比較。重複 reference_id、同組重疊區間會報錯；相鄰且不重疊區間可用。只比較來源、月份、地區、房型與坪數全部相符的唯一一組，不跨月份猜測最新行情。

`schemas/risk.py` 的 `PriceAnomalyPolicy` 集中定義可調整門檻：

| 參數 | 預設 | 行為 |
| --- | --- | --- |
| `min_sample_size` | 20 | 至少 20 筆才判斷價格異常 |
| `low_ratio` | 0.6 | 月租金／同組月租中位數嚴格小於 0.6 時提示偏低 |
| `high_ratio` | 1.6 | 比值嚴格大於 1.6 時提示偏高 |

比值恰好等於門檻不提示異常。這些是可調的初始啟發式數值，尚未經人工標註資料校準，並非市場標準。

租金、坪數缺漏或無效、房型或來源未知、找不到同月份行情、樣本不足時，輸出 `needs_confirmation`，不推斷價格正常。有效比較若偏離門檻，輸出 `price_anomaly`、medium 等級、reference_id、來源、月份、區間、樣本數、參考租金與比值等證據，以及待詢問問題。有效比較且未達門檻時，該價格檢查不新增 finding；這不表示其他資訊已驗證無風險。

`agents/risk_agent.py` 的 `analyze_risks` 回傳既有 `AgentEnvelope`，`result.risk_results` 符合 `RiskResult`，`result.scope` 明示目前只檢查歷史價格。缺少可比較資訊時狀態為 partial，行情檔案不存在或格式錯誤時為 failed，沒有候選房源時不讀行情檔。`risk_node` 提供 State 介接，不修改原輸入。

目前沒有完成其他 E5 文字矛盾、電費與寵物規則，也沒有將異常房源自動排除。候選房源可能包含在行情統計母體中；此版不是逐筆排除自身後的比較。歷史刊登資料不代表當前空房或即時市場價格。

## E3 → E5 實際流程

`build_graph()` 與原本 `python -m graph.workflow` 的 Mock 示範保留。實際資料庫流程使用新增的 `build_database_graph`；呼叫端必須提供已結構化的 Requirement，沒有暗中解析自然語言。

```python
from graph.workflow import build_database_graph
from schemas.requirement import Requirement
from schemas.risk import PriceAnomalyPolicy

workflow = build_database_graph(
    db_path="data/listings/listings.db",
    market_reference_path="data/listings/market_reference.json",
    policy=PriceAnomalyPolicy(min_sample_size=20, low_ratio=0.6, high_ratio=1.6),
    limit=10,
)
result = workflow.invoke({
    "execution_id": "RUN-MARKET-001",
    "requirement_version": 1,
    "raw_input": "文山區獨立套房，月租一萬五以下",
    "requirement": Requirement(
        requirement_id="REQ-MARKET-001",
        raw_input="文山區獨立套房，月租一萬五以下",
        rent_budget_max=15000,
        room_type="independent_studio",
    ),
})
for item in result["risk_results"]:
    print(item.model_dump_json(indent=2))
```

此流程依序為 Supervisor Start → 結構化需求檢查 → 真正 SQLite Discovery → Risk → Supervisor Finish。需求不完整時停止並追問，E3 失敗時跳過 E5，E5 失敗時保留 failed。無候選房源時回傳空結果。每次執行會清空舊候選與風險結果，保留執行 ID 與需求版本，更新完成／待完成名單。

E4 與 E6 尚未串接，正常跑完仍是 `workflow_status=partial`，不能將它當作完整推薦系統。需求端若要支援坪數上下限篩選，仍需另外修改 Requirement 與 E3；本次只有行情分組上下限。

## 修改檔案與驗證

| 檔案 | 本次變更 |
| --- | --- |
| `schemas/listing.py` | 行情縣市、坪數區間、有限數值驗證及可保留小數的月租中位數 |
| `schemas/risk.py` | 新增集中設定的 PriceAnomalyPolicy |
| `scripts/build_market_reference.py`（新增） | 驗證固定版本 DB、統計、原子輸出 |
| `data/listings/market_reference.json` | 真實 16 組統計取代兩筆待填示例 |
| `tools/risk_rules.py` | 行情載入、重疊檢查、匹配及價格異常比較 |
| `agents/risk_agent.py` | 價格檢查 AgentEnvelope 與 State adapter |
| `graph/workflow.py` | 新增可選的實際 E3 → E5 流程 |
| `tests/test_market_reference.py`（新增） | 區間、統計、來源隔離、版本失敗保留及完整資料重現測試 |
| `tests/test_risk.py` | 以可執行的價格規則測試取代原本佔位說明 |
| `tests/test_database_risk_workflow.py`（新增） | SQLite 與 Risk 串接、缺少需求、失敗與空結果分支 |
| `scripts/README.md`、`schemas/README.md`、`graph/README.md`、`docs/README.md` | 新增功能入口與契約說明 |
| `docs/market_reference_runbook.md`（本文件，新增） | 操作、分工、行情、門檻、限制與交付清單 |

既有 `schemas/registry.py` 已註冊行情檔，不需修改。原有 SQLite、房源 CSV、來源 metadata、資料版本 manifest、Requirement 與 E3 搜尋條件均沿用；沒有更動使用者原本尚未提交的 `agents/discovery_agent.py`。

```bash
uv run --frozen python validate_examples.py
uv run --frozen pytest
```

測試包含 6、9、13 坪邊界、小數中位數、各月份／來源／縣市隔離、樣本不足、價格門檻邊界、資料缺漏、無效行情及來源不匹配；並從 Git 內完整 CSV 在暫存 DB 重建行情，比對已發布 JSON 位元組一致且 DB 未被修改。

本次行情測試不需網路、Gemini API 或本機既有資料庫。完整測試套件仍包含專案其他既有測試。
