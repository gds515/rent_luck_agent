# E2 Requirement 進度報告

2026-11-04（W2）

Requirement Agent 第一版完成，可以實際呼叫 Gemini 把一句需求轉成 `Requirement`，結果包在共用外殼裡。需求案例從 40 題擴充到 50 題，標註規則更新為 v1.1。

## 完成項目

| 項目 | 狀態 | 說明 |
| --- | --- | --- |
| 需求案例 | 完成 | 50 題（Q001–Q050），總規劃目標 30–50 題 |
| 人工標準答案 | 完成 | 50 題，每筆都通過 Pydantic 格式驗證 |
| 標註規則 | v1.1 | 新增合租每人預算、騎車、想住的區域、清單外條件等規則 |
| Requirement Agent | 第一版完成 | `agents/requirement_agent.py` |
| 單元測試 | 119 個通過 | `tests/test_requirement.py`，不呼叫 Gemini |
| 實際呼叫 Gemini 的自動測試 | 未開始 | W3 完成 |

## Requirement Agent 怎麼運作

```
使用者的句子
   ↓
Gemini：讀懂句子，填預算、房型、寵物、通勤、必要／偏好條件，矛盾時寫追問
   ↓
Python：照標註規則整理用詞、檢查必填欄位、補缺漏追問（結果固定，不靠 Gemini）
   ↓
共用外殼 AgentEnvelope（result 是 Requirement）
```

| `status` | 什麼時候 |
| --- | --- |
| `completed` | 資料完整 |
| `needs_input` | 缺預算或缺通勤目的地（`missing_fields` 會列出來），或沒收到句子 |
| `failed` | Gemini 出錯（額度用完、伺服器忙碌等），原因寫在 `errors`，流程不會中斷 |

自己試試看：

```bash
uv run python -m agents.requirement_agent "房租一萬五以下，一定要有冷氣，最好可以養貓"
uv run python -m agents.requirement_agent --eval --delay 13     # 跑全部案例並和標準答案比對
```

Gemini 的呼叫目前先寫在 E2 自己的程式裡，等 E1 的 `services/gemini_client.py` 完成後改用它。

## 實測結果（實際呼叫 Gemini）

| 範圍 | 結果 | 說明 |
| --- | --- | --- |
| Q001–Q040 | 37/38 | 另外 2 題遇到 Google 伺服器忙碌，補跑後也都答對。唯一錯的 Q033 已修正 prompt |
| Q041–Q050 | 9/10 | 錯的是 Q043，見下方「已知問題」 |

模型是 `gemini-3.1-flash-lite`，中途遇到伺服器忙碌時有部分題目改用 `gemini-3.5-flash-lite` 補跑，還沒用同一個模型一次跑完全部 50 題。

**已知問題**：Q043「我對貓過敏，但想找可以養貓的地方給室友」被誤判成矛盾。原因是為了修 Q033「沒有養寵物，但一定要可以養貓」加了範例，模型就過度套用。W3 處理。

## 新增案例 Q041–Q050

| 題號 | 測什麼 |
| --- | --- |
| Q041、Q042 | 「12k」「15,000」寫法；Q042 的「木柵一帶」是想住的區域，不是通勤目的地 |
| Q043 | 看起來矛盾、其實不矛盾（貓是室友的） |
| Q044 | 合租「每人一萬」→ 整間 20000 |
| Q045 | 停車位、頂加、網路等清單外的條件 |
| Q046 | 「騎車」（機車） |
| Q047 | 英文輸入 |
| Q048 | 「有沒有都沒差」 |
| Q049 | 「一小時內」、沒說目的地 |
| Q050 | 必要和偏好混在同一句 |

## 標註規則重點

完整規則見 `data/requirements/labeling_rules.md`，這次新增的：

- **合租每人預算**：乘上人數，記整間的租金（Q044）。
- **有沒有都沒差**：必要和偏好都不放（Q048）。
- **清單外的條件**：不放進 `must_have`／`nice_to_have`，在外殼的 `errors` 留一行警告，`status` 不變（Q045）。
- **騎車（機車）**：`transport_mode` 填 `null`，通勤時間照記（Q046）。
- **想住的區域**：不是目的地，`destination` 填 `null`（Q042）。

原本的規則不變：「一定、必須」→ 必要，「最好、希望」→ 偏好；房租或總支出預算至少要有一個；`pet_requirement` 只記養什麼，硬不硬看在 `must_have` 還是 `nice_to_have`；政大一律寫 `"NCCU"`。

## 需要各位知道的事

| 對象 | 內容 |
| --- | --- |
| E1 | `status` 是 `needs_input` 時要追問使用者，題目在 `result.clarification_questions`。 |
| E1、E6 | `status` 是 `completed` 時 `errors` 也可能有內容，例如「無法對應的條件已略過：停車位、不要頂樓加蓋、網路」，建議顯示給使用者看。 |
| E1 | Gemini 免費額度很少：`gemini-3.5-flash` 每分鐘 5 次、每天 20 次，整組做整合測試一定不夠，需要決定用哪個模型、要不要付費金鑰。 |
| E3、E6 | 目前 `main` 上的 `tests/test_data_schemas.py` 和 `validate_examples.py` 跑不起來：`schemas/comparison.py` 改寫後，`schemas/registry.py` 還在 import 舊的 `ComparisonCasesRecord` 等 class。 |
| 全組 | 待討論的欄位有了實際例子：機車選項（A1，Q046）、地區欄位（A2，Q042）、設備用詞（A3，Q045）。 |
| E3、E6 | 有些需求只有總支出預算、沒有房租預算（如 Q004），篩選時要決定用什麼當上限。 |
| E6 | 判斷硬條件請看 `must_have`，不要看 `pet_requirement`（Q012「最好可以養貓」只是偏好）。 |
| E4 | `transport_mode` 可能是 `null`；`destination` 用 `"NCCU"`，目前 `commute_cases` 寫的是「國立政治大學」。 |

## E2 還在定的規則

| 情況 | 目前做法 | 可能調整 |
| --- | --- | --- |
| 有通勤時間、沒說目的地（Q025、Q049） | 追問目的地 | 直接預設政大 |
| 目的地不是政大（Q023、Q035） | 照原文記錄 | 追問或說明 MVP 只支援政大 |
| 提案示範句「可以養貓」 | 尚未收錄 | 加成一題，決定算必要還是偏好 |

## 下一步（W3，11/6–11/12）

- [ ] 寫實際呼叫 Gemini、比對全部案例的 pytest。
- [ ] 修正 Q043 的過度判斷矛盾，並用同一個模型完整跑一輪 50 題。
- [ ] 請沒看過標註規則的人寫幾句需求，當作真正沒看過的驗收題。
- [ ] 定案上表三條規則。
- [ ] E1 的 `gemini_client` 完成後改用它。
