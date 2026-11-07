# Pydantic 資料契約（全組唯一來源）

`schemas/base.py` 為嚴格驗證基類；`schemas/registry.py` 為每個 data JSON 對應的 Pydantic Model；`schemas/nested.py` 收納巢狀結構。各 E1–E6 的 `common.py`, `requirement.py`, `listing.py`, `cost_commute.py`, `risk.py`, `comparison.py` 已含資料模型及部分 Agent 輸出模型。Agent 不可自行重新命名欄位。

使用 `uv sync`（重新產生 uv.lock）及 `uv run python validate_examples.py` 驗證全部樣本。

**注意**：合成案例只是格式和開發樣本，不是真實租屋資料，也不代表已完成正確性評估。`None` 為未知、`0` 為已知零。跨 Agent 靠 listing_id、execution_id、requirement_version 串接。修改契約須 PR 檢查影響。

2026-11-07 房源契約擴充：雅房使用 `private_room_shared_bathroom`、約略定位使用 `approximate`；三種房源模型同步支援可選的 `source_id` 與 `title_origin`，舊資料省略時預設為 `None`、`unknown`。詳細對照、遷移及各 Agent 的配合事項見 [房源資料契約補充](../docs/schemas.md)。
