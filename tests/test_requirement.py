"""
E2 - Requirement Agent Tests

測試項目：
1. 測試自然語言租屋需求是否能正確解析為結構化資料。
2. 測試租金預算、地區、房型、坪數等條件是否正確擷取。
3. 測試 Hard Constraints（必要條件）與 Soft Preferences（偏好條件）是否正確分類。
4. 測試缺少必要資訊時，是否能辨識缺漏欄位並提出澄清問題。
5. 測試模糊或矛盾的租屋需求是否能正確處理。
6. 測試 Agent 輸出是否符合 Requirement Pydantic Schema。
7. 使用 data/ 中的需求案例，比對實際解析結果與人工標註答案。

TODO:
- E2 完成 Requirement Agent 後補上 pytest 測試。
"""