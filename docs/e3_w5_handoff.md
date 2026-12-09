# E3 W5 測試素材、介面準備與進度盤點

盤點日期：2026-11-25。新增的30筆描述定位為測試素材。真實房源敘述尚待蒐集；本文件不將測試通過視為真實資料已備齊或全組Decision Report已驗收。

## 本次測試素材與文件準備

| 項目 | 完成內容 |
| --- | --- |
| 合成描述測試素材 | 新增30筆合成描述，包含完整Listing欄位及非空raw_text；不計為真實原文蒐集完成 |
| 來源標示 | 每筆source_type為synthetic，來源獨立保存，不冒充真實刊登；描述亦有合成測試標示 |
| 欄位對照表 | 完整對應本版本CSV與Listing，涵蓋缺值、金額、座標、房型、設備與資料限制 |
| E3獨立驗收 | 30筆匯入／讀回一致性，以及9種正常、待確認、無房源與失敗情境 |
| 介面交付準備 | 下方列出E3呼叫方式、回傳欄位、固定資料及其他組員需要接續的部分 |

檔案：

- `data/listings/synthetic_text_listings.json`：30筆合成描述與結構化房源。
- `data/listings/synthetic_text_sources.json`：獨立來源metadata。
- `schemas/registry.py`：兩份新JSON沿用既有模型註冊，沒有另設Listing契約。
- `docs/e3_listing_field_mapping.md`：[完整欄位對照](e3_listing_field_mapping.md)。
- `scripts/verify_e3_handoff.py`：獨立驗收指令。
- `tests/test_e3_text_handoff.py`：資料來源、匯入讀回、行情隔離與錯誤輸入測試。

另更新data、scripts、docs的README與SQLite操作指南，供組員找到新資料。

## 資料性質與使用界線

這30筆是人工情境設計、由AI協助撰寫的合成案例，並非外部蒐集的原始刊登文字。採用專案規劃允許的「缺少原文時自行撰寫並標示synthetic」路徑；原有真實資料raw_text仍保留null。案例無個人聯絡資料與精確地址、座標。

固定ID為 `SYN-TEXT-001`～`SYN-TEXT-030`，來源ID為 `SRC-E3-SYN-TEXT-202611`，資料期間為 `2026-11`。`title_origin=generated` 表示自行製作的測試標題。缺漏或同一描述互相衝突的值保留null；費率不充當月費，已明確免費者保留0。

情境名稱是交付索引，不是已人工審核的E5風險標準答案，不應直接當成驗收準確率或訓練／測試標籤。E5可沿用這些ID，另行審核證據、預期分類及確認問題。文字與標題中保留合成標示，情境分類放在此文件中。

## 30筆情境索引

下表ID省略共同前綴 `SYN-TEXT-`。

| ID | 設計情境 | 資料閱讀重點 |
| --- | --- | --- |
| 001 | 正常獨立套房 | 租金、管理費、押金、坪數、可寵及固定水電月費齊全 |
| 002 | 正常禁寵套房 | 明確not_allowed，可供E3寵物硬條件排除 |
| 003 | 正常雅房 | 與獨立套房、分租套房區分 |
| 004 | 正常分租套房 | 寵物須議，不直接視為可寵 |
| 005 | 正常整層住家 | 房型篩選與較大面積素材 |
| 006 | 未提供電費計價 | electricity_fee為null |
| 007 | 電費只有每度費率 | 每度6元不是每月6元；水費亦未知 |
| 008 | 租金面議 | rent與deposit未知，預算篩選保留待確認 |
| 009 | 未提供坪數 | size_ping為null，不猜面積 |
| 010 | 未說明寵物規定 | pet_policy為unknown |
| 011 | 標題可寵、內文禁寵 | 寵物結構化值保留unknown，供E5檢查原文 |
| 012 | 標題禁寵、內文可養貓 | 不自行挑選其中一種說法為真 |
| 013 | 僅接受貓且須同意 | 現有粗粒度pet_policy用negotiable保留限制 |
| 014 | 寵物須議且可能另收清潔費 | 一次性清潔費不可填進每月管理費 |
| 015 | 明確禁寵 | 與矛盾、須議及未知情境分開 |
| 016 | 管理費0元與800元兩種說法 | management_fee保留null |
| 017 | 月租13000與15000兩種說法 | rent保留null |
| 018 | 押金兩個月與36000元不一致 | deposit保留null，不替房東選數值 |
| 019 | 包水電與按表另付兩種說法 | electricity_fee與water_fee保留null |
| 020 | 管理費零元、水費包含 | management_fee與water_fee保留0，與未知有別 |
| 021 | 12坪與6坪、口徑未交代 | size_ping保留null |
| 022 | 10坪包含陽台 | 保留申報10坪，原文說明室內與陽台，不自行改成室內坪數 |
| 023 | 低租金大坪數 | 缺乏可比較行情時不直接給價格異常標準答案 |
| 024 | 純租金與管理費分列 | rent=13000、management_fee=1000，不誤填合計14000 |
| 025 | 房型未明 | room_type為unknown |
| 026 | 洗衣機摘要與內文不同 | 只列確定有的冷氣，equipment待確認 |
| 027 | 無對外窗描述 | 提供通風確認素材，不斷言違法 |
| 028 | 自述頂樓加蓋 | 提供待確認素材，不推斷合法性 |
| 029 | 共用洗衣機 | equipment保留待確認，避免當作房內獨享 |
| 030 | 設備清單未提供 | 洗衣機必須條件無法確認時由E3標示pending |

## 使用獨立文字測試資料庫

僅需要匯入以供查詢時：

```bash
uv run --frozen python -m scripts.import_listings \
  --input data/listings/synthetic_text_listings.json \
  --sources data/listings/synthetic_text_sources.json \
  --db /private/tmp/e3_synthetic_text.db
```

這個命令對指定DB採UPSERT。請維持獨立路徑，不匯入 `data/listings/listings.db`，避免影響固定版本的筆數與內容檢查碼。合成案例被現有行情程式排除，並非本月真實行情資料。

## 不依賴其他Agent的E3驗收

```bash
uv run --frozen python -m scripts.verify_e3_handoff
```

指令自己建立並清除暫存SQLite，無須手動建庫、網路、API金鑰或組員Agent。先驗證30筆完整匯入與讀回相同，再以各組固定ID獨立驗證：

| 案例 | 預期E3狀態 | 預期行為 |
| --- | --- | --- |
| normal | completed | 回傳001，可寵、租金符合條件 |
| unknown_rent | partial | 保留008，指出rent待確認 |
| unknown_pet | partial | 保留010，指出pet_policy待確認 |
| unknown_equipment | partial | 保留030，指出equipment.washing_machine待確認 |
| no_match | completed | 預算1元，沒有候選房源 |
| pet_excluded | completed | 使用者必須可寵，002遭排除 |
| needs_input | needs_input | 缺少結構化需求，回傳追問所需狀態 |
| missing_database | failed | 資料庫不存在，回報錯誤，不建立空DB |
| corrupt_record | partial | 一筆payload損壞時保留另一筆有效房源並記錄錯誤 |

輸出為JSON報告：`status=passed`、`fixture_count=30`、`roundtrip_passed=true`，且9個case的passed皆為true時成功；退出碼為0。`data_role=synthetic_test_material`、`real_description_collection=pending`與`downstream_workflow_validation=pending`明示資料性質和進度。報告的scope只涵蓋E3測試，沒有執行E2、E4、E5、E6。generated_at是本次實際執行的UTC時間，不是資料刊登時間。

可保存本機驗收證據：

```bash
mkdir -p logs
uv run --frozen python -m scripts.verify_e3_handoff > logs/e3-handoff.json
```

logs不提交Git；資料、腳本與測試本身提交，讓其他電腦重跑相同條件。自訂 `--listings`／`--sources` 必須提供相同固定ID與情境語意的完整測試集。

## 交給E1與後續Agent的既有介面

```python
from agents.discovery_agent import discover_listings
from schemas.requirement import Requirement

result = discover_listings(
    Requirement(
        requirement_id="E3-REQ",
        raw_input="文山區獨立套房，月租15000元以下",
        rent_budget_max=15000,
        room_type="independent_studio",
    ),
    execution_id="E3-RUN",
    requirement_version=1,
    db_path="data/listings/listings.db",
    limit=5,
)
```

使用正式DB需先依 [SQLite指南](e3_sqlite_runbook.md) 重建。E3回傳AgentEnvelope：

- execution_id、requirement_version原樣傳遞，agent為discovery。
- `result.listings`：標準Listing字典清單，包含raw_text與missing_fields。
- `result.constraint_status_by_listing`：每筆候選的pass或pending；fail已排除。
- `result.pending_fields_by_listing`：每筆未確認的條件。
- `result.matched_count`、`returned_count`、`excluded_after_query`：篩選與回傳數量。
- `missing_fields`：以listing_id為前綴的待確認欄位；`errors`：查詢或個別資料錯誤。
- `status`：completed／partial／needs_input／failed；無符合房源是completed搭配空清單，不是假造房源。

`agents.discovery_agent.discovery_node`提供既有State介接。需要保留詳細篩選結果時，由E1使用完整Envelope或協調Shared State擴充；本次沒有單方面增加State欄位。

## W5進度盤點

| 工作 | 狀態 | 證據／範圍 |
| --- | --- | --- |
| 公開資料取得、清理、去重、標準化與SQLite匯入 | 已完成 | 9～11 月共 3,435 筆快照的固定版本、來源metadata、可重建流程 |
| E3需求搜尋、硬條件初篩、未知資訊與例外處理 | 已完成 | 既有Discovery及新獨立驗收 |
| 歷史行情交付 | 已完成 | 16組分組行情、可重現統計及E3→E5價格介接 |
| 合成房源文字測試素材 | 已完成 | 30筆、獨立來源，僅供測試 |
| 真實房源敘述蒐集 | 待補 | 目前公開資料公開資料仍缺原文，raw_text保留null；後續另取得可使用且可追溯的真實描述 |
| 原始欄位對照文件 | 已完成 | e3_listing_field_mapping.md |
| E3測試介面與獨立驗收準備 | 已完成 | 合成測試資料、9種獨立驗收及呼叫契約；仍需真實資料驗證 |
| E5文字風險標準答案與語意驗證 | 待E5接續 | 情境設計不代替E5人工審核或Gemini實際檢查 |
| E2→E3→E4/E5→E6→Decision Report | 待共同整合驗收 | E1主導；本次無法以E3獨立測試宣稱全流程已完成 |

## 未來接入真實資料的步驟

1. 取得有使用依據的真實刊登文字，同時保存來源網址或文件、物件識別、資料期間與取得時間。若標題也是原始刊登內容，依證據設定title_origin。
2. 使用同一物件、相符期間的原文與結構化資料；不把新物件原文填入舊歷史房源，也不把合成案例改標成真實。另建來源metadata與資料檔，保留測試素材供回歸測試。
3. 用Listing及來源模型驗證後匯入獨立資料庫。現有source_type僅支援open_dataset與synthetic；若來源是另行授權的平台刊登而非開放資料集，應先協調擴充來源類型，避免誤標。
4. 沿用discover_listings或discovery_node介面，接入後續Agent；與E5確認原文證據與標準答案，價格比較也須有適用來源及期間的行情。
5. 待其他Agent可用後，由E1串接並以真實資料驗證完整workflow和Decision Report。現有verify_e3_handoff仍專用於固定合成案例，不作為真實資料驗收工具。

驗證指令：

```bash
uv run --frozen python validate_examples.py
uv run --frozen pytest
```

2026-11-25本次實測：23份JSON格式驗證通過、165項pytest通過、9個獨立交付案例通過，30筆資料匯入與讀回完全一致。既有真實CSV及來源metadata仍符合manifest原有SHA-256；完整行情重建測試亦通過。

全部測試通過代表目前實作與案例的驗證通過，不代表尚未串接的其他Agent已完成。
