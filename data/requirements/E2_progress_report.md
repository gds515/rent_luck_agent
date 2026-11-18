# E2 Requirement 進度報告

2026-11-18（W3＋W4）

W3 的核心功能、pytest，和 W4 的 Gemini 串接、缺漏處理、例外狀態都做完了。實際呼叫 Gemini 跑全部 53 題，結果是 **53/53（100%）**。成功案例和失敗案例都實際跑過，整理在下面。E2 的單元測試 175 個全部通過。

## Requirement Agent 怎麼運作

Gemini 負責讀懂使用者的話，填進 Requirement 的欄位；Python 負責照標註規則整理和檢查，結果固定，不靠 Gemini。

```
句子 → Python 檢查句子 ─(沒給、空白、超過 1000 字)→ needs_input
          ↓
        Gemini 填格式 ─(沒回答：額度、逾時、憑證…)→ Python 判斷錯誤種類 → failed
          ↓
        Python 照規則整理＋留警告（用詞、目的地、地區）
          ↓
        缺預算？ ─(有缺)→ needs_input＋追問
          ↓ (沒缺)
        completed
          ↓
     包成 AgentEnvelope 交回給 E1，由 E1 決定下一步
```

| `status` | 什麼時候 | `result` |
| --- | --- | --- |
| `completed` | 資料完整。`errors` 可能有警告，例如條件對不上，但不影響流程 | `Requirement` |
| `needs_input` | 缺預算（`missing_fields: ["rent_budget_max"]`，追問在 `result.clarification_questions`） | `Requirement` |
| `needs_input` | 沒給句子，或句子超過 1000 字（`missing_fields: ["raw_input"]`） | `null` |
| `failed` | Gemini 出錯，種類見下表 | `null` |

## 例外狀態

Gemini 出錯時不會讓流程停下來，外殼會回傳 `status: "failed"`，`errors` 只有一行，格式是：

```
需求解析失敗（種類）：給人看的說明。原始錯誤：Gemini 的錯誤訊息（GCP 專案 ID 已遮掉）
```

| 種類 | 什麼時候 | 稍後重試有沒有用 |
| --- | --- | --- |
| `quota` | 額度用完（429） | 有 |
| `unavailable` | 伺服器忙碌（500、503） | 有 |
| `timeout` | 超過 60 秒沒回應 | 有 |
| `auth` | 金鑰或憑證有問題（401、403、`vertex.json` 壞掉） | 沒有，要修設定 |
| `not_found` | 模型名稱打錯（404） | 沒有，要修設定 |
| `bad_output` | Gemini 有回應，但沒有填出正確格式 | 可能有 |
| `unknown` | 其他 | 不一定 |

`gemini_client` 預設會試 6 次，額度用完時要等很久才回報，所以 E2 呼叫時自己改成最多 3 次、每次 60 秒。這是在 E2 的程式裡設定的，沒有改 `services/gemini_client.py`。

## 實測結果（實際呼叫 Gemini）

模型：`gemini-3.5-flash`（`gemini_client` 的預設），透過 Vertex AI。Q001–Q053 全部和標準答案一致，**53/53（100%）**。「一致」是指全部欄位都對：must/nice 不看順序，追問只看有沒有產生，不比文字。

### 成功案例

| 輸入 | `status` | 重點 |
| --- | --- | --- |
| 房租一萬五以下，一定要有冷氣，最好可以養貓，騎車到政大二十分鐘內 | `completed` | 15000、冷氣必要、養貓偏好、機車 20 分鐘到 `NCCU` |
| 想找木柵附近的套房，要有洗衣機 | `needs_input` | 缺預算，追問「請問每月房租預算上限是多少？」；地區記成 `木柵站` |
| 租金一萬六以下，要有電梯和停車位，想住興隆路那邊 | `completed` | 電梯照記並警告「房源資料沒有電梯的資訊」；停車位、興隆路對不上，略過並警告 |

### 失敗案例

| 情境 | 怎麼測 | 結果 |
| --- | --- | --- |
| 模型名稱打錯 | 實際呼叫，`GEMINI_MODEL=gemini-not-a-model` | `failed`，`not_found` |
| 憑證錯誤 | 實際呼叫，憑證指向壞掉的檔案 | `failed`，`auth` |
| 句子超過 1000 字 | 實際執行，不會呼叫 Gemini | `needs_input`，「需求文字太長（1400 字）…」 |
| 額度用完、伺服器忙碌、逾時 | pytest 模擬（實際很難故意觸發） | `failed`，`quota`／`unavailable`／`timeout` |
| Gemini 回傳空的或格式不對 | pytest 模擬 | `failed`，`bad_output` |
| 沒給句子、只有空白 | pytest | `needs_input`，`missing_fields: ["raw_input"]` |

## 怎麼跑

```bash
uv run python -m agents.requirement_agent "房租一萬五以下，一定要有冷氣，最好可以養貓"
uv run python -m agents.requirement_agent --eval                       # 全部案例和標準答案比對
uv run python -m agents.requirement_agent --eval --output 某個資料夾      # 另外存 .md／.json 結果檔
uv run pytest tests/test_requirement.py                                 # 單元測試，不呼叫 Gemini
RUN_LLM_TESTS=1 EVAL_DELAY=0 uv run pytest tests/test_requirement.py -k llm_accuracy -s   # 實際呼叫 Gemini
```

## 需要各位知道的事

| 對象 | 內容 |
| --- | --- |
| 全組 | 動到 3 個共用 schema 檔：`schemas/base.py` 的 `TransportMode` 加 `scooter`；`schemas/requirement.py` 和 `schemas/nested.py` 加 `preferred_areas: list[str]`。 |
| 全組 | 合併 main 後全組 pytest 有 1 個失敗：`data/sample_comparison_cases.json`（PR #7）在 `validate_examples.py` 沒有對應的格式，main 上本來就會失敗，和 E2 無關。 |
| E1 | 用 `to_state_update(envelope)` 可以轉成 state 的 `requirement`、`clarification_questions`。`needs_input` 時追問使用者；`failed` 時看錯誤種類，`quota`／`unavailable`／`timeout` 可以稍後重試。 |
| E1、E6 | `completed` 時 `errors` 也可能有警告（條件對不上、目的地預設政大…），建議顯示給使用者看。 |
| E3、E6 | `preferred_areas` 存捷運站名（例：`["萬芳社區站", "萬芳醫院站"]`），只是偏好，要用房源經緯度和捷運站的距離來比對，距離還沒定。 |
| E3、E6 | `must_have`／`nice_to_have` 的設備詞和 `discovery_agent.py` 的 `EQUIPMENT` 一致，另外多了 `elevator`、`balcony`、`cooking_allowed`（房源沒有這些資料）。 |
| E3、E6 | 有些需求只有總支出預算、沒有房租預算，篩選時要決定用什麼當上限。 |
| E6 | 硬條件看 `must_have`，不要看 `pet_requirement`。 |
| E4 | `transport_mode` 可能是 `scooter`（Routes 的 TWO_WHEELER）或 `null`；`destination` 用 `"NCCU"`。 |

## 還沒做

- [ ] 請沒看過標註規則的人寫幾句需求，當作真正沒看過的驗收題。
- [ ] W5 和 E1 一起把 `graph/workflow.py` 的 `requirement_node` 從假資料換成 E2。
