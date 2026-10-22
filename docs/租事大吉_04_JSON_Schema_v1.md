租事大吉｜E1–E6 JSON Schema v1

ZIP 壓縮檔｜20 個 JSON 資料範例＋20 個正式 JSON Schema＋驗證程式

已驗證 20 個範例檔案均符合各自的 JSON Schema。所有房源皆為合成示範資料，不是真實可租物件。

## **一、E1～E6 各自有哪些檔案？**

| 組員 | 負責資料夾 | JSON 檔案 | 用途 |
| ----- | ----- | ----- | ----- |
| E1 | `data/evaluation/` | `shared_state_example.json` | LangGraph 共用狀態 |
| E1 | `data/evaluation/` | `agent_envelope_example.json` | Agent 統一輸出格式 |
| E1 | `data/evaluation/` | `e2e_cases.json` | 完整流程測試題目 |
| E1 | `data/evaluation/` | `expected_results.json` | 完整流程預期答案 |
| E1 | `data/evaluation/` | `evaluation_report.json` | 系統評估結果 |
| E2 | `data/requirements/` | `requirement_cases.json` | 租屋需求題目 |
| E2 | `data/requirements/` | `requirement_ground_truth.json` | 需求解析標準答案 |
| E3 | `data/listings/` | `sample_listings.json` | 標準化房源資料 |
| E3 | `data/listings/` | `source_metadata.json` | 房源來源與資料日期 |
| E4 | `data/costs/` | `cost_cases.json` | 成本計算題目 |
| E4 | `data/costs/` | `cost_ground_truth.json` | 成本計算標準答案 |
| E4 | `data/commute/` | `commute_cases.json` | 通勤測試題目 |
| E4 | `data/commute/` | `test_routes.json` | 通勤測試紀錄 |
| E5 | `data/risks/` | `risk_cases.json` | 風險測試題目 |
| E5 | `data/risks/` | `risk_ground_truth.json` | 風險標準答案 |
| E5 | `data/risks/` | `risk_rules.json` | 資訊風險規則 |
| E6 | `data/comparison/` | `comparison_cases.json` | 比較測試情境 |
| E6 | `data/comparison/` | `comparison_ground_truth.json` | 分類與排名標準答案 |
| E6 | `data/comparison/` | `scoring_config.json` | MCDA 權重與評分設定 |

## **二、每個 JSON 檔案都包含什麼？**

我用三個比較重要的檔案示範，完整版本已放在 ZIP 中。

### **E2：需求測試題目**

`data/requirements/requirement_cases.json`

\[

  {

    "case\_id": "Q001",

    "raw\_input": "房租兩萬元以下，一定要能養貓，希望搭公車到政大20分鐘內，最好有洗衣機。"

  }

\]

對應的 `requirement_ground_truth.json` 會記錄人工標準答案，包含租金上限、寵物需求、通勤偏好等。

### **E3：標準房源資料**

`data/listings/sample_listings.json`

以下展示一筆房源的部分欄位：

\[

  {

    "listing\_id": "SYN-L001",

    "title": "示範：文山區獨立套房",

    "source\_type": "synthetic",

    "rent": 15000,

    "management\_fee": 1000,

    "deposit": 30000,

    "size\_ping": 8,

    "room\_type": "independent\_studio",

    "pet\_policy": "negotiable",

    "equipment": \["washing\_machine"\],

    "electricity\_fee": null,

    "water\_fee": null

  }

\]

正式檔案還包含地點、來源日期、原始描述、缺漏欄位等內容。

### **E4：成本測試題目**

`data/costs/cost_cases.json`

\[

  {

    "case\_id": "C001",

    "listing\_id": "SYN-L001",

    "rent": 15000,

    "management\_fee": 1000,

    "deposit": 30000,

    "electricity\_fee": null,

    "water\_fee": null,

    "transportation\_cost": null

  }

\]

相對應的 `cost_ground_truth.json`：

\[

  {

    "case\_id": "C001",

    "known\_monthly\_cost": 16000,

    "move\_in\_funds\_known": 46000,

    "unknown\_cost\_items": \[

      "electricity\_fee",

      "water\_fee",

      "transportation\_cost"

    \]

  }

\]

E4 就可以用這組題目與答案，檢查成本計算程式是否正確。

## **三、ZIP 裡的資料應該怎麼放進 GitHub？**

解壓縮之後，你會看到：

rent-luck-schema-pack/

├── README.md

├── validate\_examples.py

│

├── data/

│   ├── requirements/

│   ├── listings/

│   ├── costs/

│   ├── commute/

│   ├── risks/

│   ├── comparison/

│   └── evaluation/

│

└── json\_schemas/

    ├── requirements/

    ├── listings/

    ├── costs/

    ├── commute/

    ├── risks/

    ├── comparison/

    └── evaluation/

你們只需要把其中的 `data/`、`json_schemas/` 複製到 `rent-luck-agent/` 專案根目錄即可。

其中：

* `data/`： 放各組測試題目、標準答案與示範資料。  
* `json_schemas/`： 定義每個 JSON 檔案允許哪些欄位、資料型別與必填項目。  
* `schemas/*.py`： 仍要由各組員實作對應的 Pydantic Model，提供正式 Python Agent 使用。

要測試 JSON 格式是否正確，可執行：

pip install jsonschema

python validate\_examples.py

## **四、各組員拿到檔案後要做什麼？**

每個人不必重新設計 JSON Schema，而是從這份共用規格開始，完成自己的資料準備與測試。

例如 E4 只需要將 `cost_cases.json` 從目前的 2 組範例擴充到 15–20 組，並同步完成 `cost_ground_truth.json`。E2 則擴充不同自然語言需求，E5 準備更多資訊缺漏與矛盾案例。

有兩件事仍需要全組確認：

1. E3 匯入真正的公開資料集後，哪些房源欄位實際存在、哪些需要保留 `null`。  
2. E6 的成本、通勤及偏好分數如何正規化成 0–100 分。這份規格已設定權重，但尚未替你們決定完整評分公式。

我的建議：先把這份 ZIP 放進 GitHub，當成全組的 JSON Schema v1。 E1 負責管理共用規格，E2～E6 各自擴充測試案例，之後再同步建立 Pydantic Models 與 Agent 程式。

