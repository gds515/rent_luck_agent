# MCP 和 A2A 整合

`build_graph()` 保留既有 LangGraph 節點、路由與平行分析，節點由 Supervisor
透過 A2A JSON-RPC 委派給五個專業 Agent。每個 Agent 有自己的 Agent Card，任務使用
`execution_id` 作為 A2A context ID，結果以 Artifact 回傳並在寫回狀態前驗證。
需求解析沿用 Gemini；其餘 Agent 使用同一個 MCP Server 的五個工具：

- `search_listings`：房源搜尋和篩選。
- `calculate_rental_cost`：成本分析，通勤查詢透過 MCP 呼叫 `get_commute_time`。
- `get_commute_time`：沿用 Google Routes 查詢與既有憑證設定。
- `check_rental_risk`：資訊與行情風險分析。
- `calculate_mcda_score`：MCDA 比較與排序。

預設以程序內 ASGI 和 MCP 記憶體傳輸執行實際協定訊息，不需啟動額外服務或更改
Streamlit 指令。這個預設部署不開放跨程序的 A2A 網址；Agent Card 的 `agent.local`
只供程序內傳輸使用。MCP Server 也可用 `uv run python -m protocols.mcp_server`
以 stdio 啟動，供本機 MCP client 使用。Agent Card、工具輸入輸出和服務隔離若需
跨機部署，仍需另行設定可連線網址、認證及資料保護。

協定層失敗時會回報相應 Agent 的失敗狀態，成本或風險失敗不會阻斷其餘分析；
既有未查到路線、資料不完整等狀態仍由原本邏輯處理。
