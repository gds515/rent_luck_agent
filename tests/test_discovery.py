"""
E3 - Discovery Agent Tests

測試項目：
1. 測試 SQLite 資料庫是否能正確讀取房源資料。
2. 測試租金、地區、房型等條件是否能正確篩選房源。
3. 測試 Hard Constraints 是否確實排除不符合條件的房源。
4. 測試查詢結果是否包含正確的 listing_id 與房源資訊。
5. 測試房源資料缺少部分欄位時，是否能正確處理。
6. 測試沒有符合條件的房源時，是否回傳空結果與適當訊息。
7. 測試重複房源是否能正確辨識與處理。
8. 測試 Agent 輸出是否符合 Listing Pydantic Schema。

TODO:
- E3 完成 Discovery Agent 與 SQLite 整合後補上 pytest 測試。
"""