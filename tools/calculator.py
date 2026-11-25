"""E4 租屋成本計算工具：全程確定性計算，未知費用保留為未知，不當成 0。"""
from __future__ import annotations

from schemas.cost_commute import CostResult


def calculate_cost(
    listing_id: str,
    *,
    rent: int | None,
    management_fee: int | None,
    deposit: int | None,
    electricity_fee: int | None = None,
    water_fee: int | None = None,
    transportation_cost: int | None = None,
) -> CostResult:
    """
    已知月支出 = 已知每月費用加總；押金不計入月支出。
    入住資金 = 押金 + 第一個月已知月支出。

    None 表示未知，列入 unknown_cost_items；0 表示確定免費，照常加總。
    """
    monthly = {
        "rent": rent,
        "management_fee": management_fee,
        "electricity_fee": electricity_fee,
        "water_fee": water_fee,
        "transportation_cost": transportation_cost,
    }
    unknown = [name for name, value in monthly.items() if value is None]
    known_monthly_cost = sum(value for value in monthly.values() if value is not None)
    if deposit is None:
        unknown.append("deposit")
    return CostResult(
        listing_id=listing_id,
        known_monthly_cost=known_monthly_cost,
        move_in_funds_known=known_monthly_cost + (deposit or 0),
        unknown_cost_items=unknown,
    )
