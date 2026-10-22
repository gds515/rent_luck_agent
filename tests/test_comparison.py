"""
E6 - Comparison Agent Tests

測試項目：
1. 測試是否能正確整合 Requirement、Listing、Cost、Risk 資料。
2. 測試 Hard Constraints 是否能正確排除不符合條件的房源。
3. 測試 Soft Preferences 是否能正確納入評分。
4. 測試 MCDA 多準則決策分析的加權分數是否計算正確。
5. 測試各評分權重與總分是否符合預先定義的公式。
6. 測試房源是否依照最終分數正確排序。
7. 測試分數相同時，是否依照既定規則處理排名。
8. 測試缺少成本、通勤或風險資訊時，是否正確處理評分。
9. 測試沒有符合條件的房源時，是否回傳適當結果。
10. 測試推薦結果是否包含排名、分數及推薦理由。
11. 測試 Agent 輸出是否符合 Comparison Pydantic Schema。
12. 使用 data/ 中的比較案例，比對實際排序與人工預期結果。

TODO:
- E6 完成 Comparison Agent 後補上 pytest 測試。
- MCDA 權重、正規化方式及排序規則應與專案文件一致。
"""