# Requirement 標註規則 v1.5（E2）

`requirement_ground_truth.json` 的標準答案依照這份規則標註。之後新增題目、或 Requirement Agent 的 prompt，都以這份為準。

更新日期：2026-11-12

## 1. 基本原則

- 使用者沒提到的欄位填 `null`（清單填 `[]`），不要猜。
- 金額一律轉成整數（新臺幣）：`2w`、`12k`、`15,000`、`1.2萬`、`萬五`、`一萬伍`、`1萬8`、`一萬二千五` 都要轉成數字。
- 一句話裡前後矛盾時，該欄位填 `null`，並在 `clarification_questions` 追問（寵物見 §5）。

## 2. 預算

| 使用者說法 | 欄位 | 例子 |
| --- | --- | --- |
| 房租、租金、月租、預算 | `rent_budget_max` | Q006「預算大概兩萬左右」→ 20000 |
| 全部加起來、含水電管理費、總支出、每個月總共 | `total_monthly_budget_max` | Q004「房租加水電網路全部不要超過一萬八」→ 18000 |
| 合租時的「總租金」「兩人合計」 | `rent_budget_max`（整間的租金） | Q028「總租金四萬五以下」→ 45000 |
| 合租時的「每人」 | `rent_budget_max`，乘上人數記整間的租金 | Q044「兩個人合租，每人負擔一萬以內」→ 20000 |
| 「左右」「大概」 | 直接取該數字 | Q006 → 20000 |
| 範圍（A 到 B） | 取上限，下限不記錄 | Q007「一萬二到一萬五」→ 15000 |
| 上下限矛盾 | `null` + 追問 | Q032「最多一萬，但最低也要一萬二」 |

「預算」沒有特別說明時，一律當成房租預算。

## 3. 必填欄位

- 房租預算（`rent_budget_max`）或每月總支出預算（`total_monthly_budget_max`）至少要有一個。
- 兩個都沒有：`missing_required_fields: ["rent_budget_max"]`，追問「請問每月房租預算上限是多少？」（Q029–Q031）。
- 只有總支出預算（Q004）視為完整，不追問。

## 4. 必要條件與偏好

| 語氣 | 放哪裡 | 例子 |
| --- | --- | --- |
| 一定、必須、必備、要、房東必須同意、「…就好」 | `must_have` | Q016「一定要有洗衣機和冷氣」、Q031「有洗衣機就好」 |
| 沒有語氣詞、直接列出 | `must_have` | Q051「預算兩萬元…，可以養貓」 |
| 最好、希望、有更好、加分、不行也沒關係、沒有也可以接受 | `nice_to_have` | Q017「有冰箱的話更好，有陽台加分」 |
| 有沒有都沒差、都可以 | 兩邊都不放 | Q048「冰箱有沒有都沒差」 |

設備用詞以 E3 的房源資料為主（和 `agents/discovery_agent.py` 的 `EQUIPMENT` 一致），這 13 個可以直接拿來篩房源：

`washing_machine` 洗衣機、`air_conditioner` 冷氣、`refrigerator` 冰箱、`bed` 床、`desk` 書桌、`chair` 椅子、`wardrobe` 衣櫃、`water_heater` 熱水器、`internet` 網路（含 Wi-Fi）、`television` 電視、`cable_tv` 第四台、`sofa` 沙發、`natural_gas` 天然瓦斯。

另外保留 3 個房源資料目前沒有的條件：`elevator` 電梯、`balcony` 陽台、`cooking_allowed` 可開伙。使用者常提，所以照樣放進 `must_have`／`nice_to_have`，Agent 另外在 `errors` 留警告「目前房源資料沒有電梯的資訊，無法自動篩選，需另外向房東確認」（Q019、Q048、Q050）。

講費用時提到的網路（Q004「房租加水電網路」）不是設備條件，不記錄。

清單以外的條件（停車位、不要頂樓加蓋、想住的區域…）不放進 `must_have`／`nice_to_have`；Agent 會在共用外殼的 `errors` 留一行警告「無法對應的條件已略過：…」，`status` 不變（Q045 的停車位、頂樓加蓋）。

## 5. 寵物

`pet_requirement` 只記「需要哪一種」；是硬條件還是偏好，看它放在 `must_have` 還是 `nice_to_have`。

| 使用者說法 | `pet_requirement` | 例子 |
| --- | --- | --- |
| 養貓 | `cats_allowed` | Q011 |
| 養狗或其他寵物 | `pets_allowed` | Q013 柴犬 |
| 沒養、不需要 | `none`（不放進 must/nice） | Q014、Q040 |
| 不確定、之後可能 | `unknown` | Q015 |
| 前後矛盾 | `unknown` + 追問，不放進 must | Q033 |
| 沒提到 | `null` | — |

例：Q012「最好可以養貓，不行也沒關係」→ `pet_requirement: cats_allowed`、`nice_to_have: ["cats_allowed"]`。

**什麼算矛盾**：同一件事前後提出相反的要求（Q033「我沒有養寵物，但一定要可以養貓」）。只是說明理由、背景，或替同住的人提出的需求，不算矛盾，照需求記錄（Q043「我對貓過敏，但想找可以養貓的地方給室友」→ `cats_allowed` 必要）。

## 6. 通勤

- `commute_max_minutes`：轉成分鐘，「半小時」→ 30。
- `commute_is_hard_constraint`：「一定要、必須、不能超過」→ `true`；「希望、最好」→ `false`。
- `transport_mode`：公車、捷運 → `transit`；走路 → `walk`；騎車、騎機車 → `scooter`（Q046）；腳踏車、YouBike → `bicycle`（Q022）；開車 → `drive`；沒提 → `null`。
- 只說「騎車」當成機車，因為台灣口語的騎車多半指機車；騎腳踏車一般會明講。
- `destination`：政大、政大附近、離政大近、上學（政大學生）→ `"NCCU"`。只說「政大附近」沒說時間 → `destination` 有值，`commute_max_minutes` 為 `null`。
- `destination` 只記要通勤去的地方。想住的區域（Q042「木柵一帶都可以」）不是目的地 → `null`，改記在 `preferred_areas`（見 §9）。
- 有通勤時間但沒說目的地 → 預設 `"NCCU"`，不追問（Q025、Q049）。Agent 會在 `errors` 留警告「沒有說通勤目的地，先以政大計算」。
- 目的地不是政大（Q023 台北車站、Q035 信義區）→ 照原文記錄。MVP 只支援到政大的通勤，Agent 會在 `errors` 留警告「目前只支援到政大的通勤，「台北車站」的通勤時間可能無法查詢」。

## 7. 房型

| 使用者說法 | `room_type` |
| --- | --- |
| 套房、獨立套房 | `independent_studio` |
| 分租套房 | `shared_suite` |
| 雅房（獨立臥室、共用衛浴） | `private_room_shared_bathroom` |
| 整層、整層住家 | `entire_home` |
| 好幾種都可以（Q036「套房雅房都可以」） | `null` |

房型與 E3 公開房源使用相同允許值。

## 8. 追問

- 有缺漏或矛盾時才寫 `clarification_questions`。
- 順序：先問矛盾，再問缺漏（Q033）。
- 測試只檢查「有沒有產生追問」，不比對文字是否完全相同。

## 9. 偏好地區

`preferred_areas` 記使用者想住的地方，目前以文山區的捷運站為主，存的是站名。

| 使用者說法 | `preferred_areas` |
| --- | --- |
| 動物園 | `["動物園站"]` |
| 木柵、木柵一帶（Q042） | `["木柵站"]` |
| 萬芳 | `["萬芳社區站", "萬芳醫院站"]` |
| 萬芳社區、萬芳醫院 | 各自的站 |
| 辛亥 | `["辛亥站"]` |
| 景美 | `["景美站"]` |
| 萬隆 | `["萬隆站"]` |

- 說好幾個地方就全部列出（Q052）。
- 不在上表的地方（Q053「興隆路那邊」）→ 不記錄，`preferred_areas` 為 `[]`。Agent 會在 `errors` 留警告「偏好地區目前以捷運站為主，「興隆路」無法比對，已略過」。
- 上班、上學的地方和「政大附近」是通勤目的地，記在 `destination`，不放這裡。
- 目前都當成偏好，就算說「一定要住木柵」也不算硬性條件。
