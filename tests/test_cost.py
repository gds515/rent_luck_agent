"""
E4 - Cost & Commute Agent Tests

測試項目：
1. 測試每月總租屋成本是否正確計算。
2. 測試租金、管理費、水電費、網路費等費用是否正確加總。
3. 測試押金及入住初期所需費用是否正確計算。
4. 測試缺少部分費用資訊時，是否正確標示未知值。
5. 測試已知費用為 0 與未知費用 None 是否正確區分。
6. 測試房源地址或座標是否能正確用於通勤查詢。
7. 測試 Routes API 回傳的通勤時間與距離是否正確處理。
8. 測試 Routes API 失敗、逾時或無路線時的錯誤處理。
9. 測試 Agent 輸出是否符合 Cost & Commute Pydantic Schema。
10. 使用 data/ 中的成本與通勤案例，比對實際結果與預期答案。

TODO:
- E4 完成 Cost & Commute Agent 後補上 pytest 測試。
- Routes API 測試應使用 Mock，避免每次測試都發出真實 API 請求。
"""