# Requirement 標註規則 v1（E2）

`requirement_ground_truth.json` 的標準答案依照這份規則標註。之後新增題目、或 Requirement Agent 的 prompt，都以這份為準。

更新日期：2026-11-04（v1.1：新增 Q041–Q050 相關規則）

## 1. 基本原則

- 使用者沒提到的欄位填 `null`（清單填 `[]`），不要猜。
- 金額一律轉成整數（新臺幣）：`2w`、`12k`、`15,000`、`1.2萬`、`萬五`、`一萬伍`、`1萬8`、`一萬二千五` 都要轉成數字。
- 一句話裡前後矛盾時，該欄位填 `null`，並在 `clarification_questions` 追問。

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
| 最好、希望、有更好、加分、不行也沒關係、沒有也可以接受 | `nice_to_have` | Q017「有冰箱的話更好，有陽台加分」 |
| 有沒有都沒差、都可以 | 兩邊都不放 | Q048「冰箱有沒有都沒差」 |

設備用詞：`washing_machine` 洗衣機、`air_conditioner` 冷氣、`refrigerator` 冰箱、`elevator` 電梯、`balcony` 陽台、`cooking_allowed` 可開伙。

清單以外的條件（停車位、不要頂樓加蓋、網路、想住的區域…）不放進 `must_have`／`nice_to_have`；Agent 會在共用外殼的 `errors` 留一行警告「無法對應的條件已略過：…」，`status` 不變（Q045）。用詞清單之後配合 E3、E6 擴充（待討論 A3）。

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

## 6. 通勤

- `commute_max_minutes`：轉成分鐘，「半小時」→ 30。
- `commute_is_hard_constraint`：「一定要、必須、不能超過」→ `true`；「希望、最好」→ `false`。
- `transport_mode`：公車、捷運 → `transit`；走路 → `walk`；腳踏車 → `bicycle`；開車 → `drive`；沒提 → `null`。
- 騎車、騎機車 → `null`，通勤時間和硬條件照記（Q046）。schema 目前沒有機車選項，**待討論 A1**，加了再改成 scooter。
- `destination`：政大、政大附近、離政大近、上學（政大學生）→ `"NCCU"`。只說「政大附近」沒說時間 → `destination` 有值，`commute_max_minutes` 為 `null`。
- `destination` 只記要通勤去的地方。想住的區域（Q042「木柵一帶都可以」）不是目的地 → `null`。schema 目前沒有地區欄位，**待討論 A2**。
- 有通勤時間但沒說目的地 → `missing_required_fields: ["destination"]` + 追問（Q025）。**待 E2 定案**：可能改成預設 `NCCU`。
- 目的地不是政大（Q023 台北車站、Q035 信義區）→ 目前照原文記錄。**待 E2 定案**：MVP 只查到政大的通勤。

## 7. 房型

| 使用者說法 | `room_type` |
| --- | --- |
| 套房、獨立套房 | `independent_studio` |
| 分租套房 | `shared_suite` |
| 雅房（獨立臥室、共用衛浴） | `private_room_shared_bathroom` |
| 整層、整層住家 | `entire_home` |
| 好幾種都可以（Q036「套房雅房都可以」） | `null` |

房型與 E3 公開房源使用相同允許值；2026-11-07 起雅房不再與分租套房共用分類。

## 8. 追問

- 有缺漏或矛盾時才寫 `clarification_questions`。
- 順序：先問矛盾，再問缺漏（Q033）。
- 測試只檢查「有沒有產生追問」，不比對文字是否完全相同。
