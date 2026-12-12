"""E4 Cost & Commute Agent：計算費用並查詢到政大的通勤時間，全程不呼叫 LLM。"""
from __future__ import annotations

from typing import TYPE_CHECKING
from concurrent.futures import ThreadPoolExecutor

from pydantic import ValidationError

from schemas.base import TransportMode
from schemas.common import AgentEnvelope
from schemas.cost_commute import CommuteResult, CostResult
from schemas.listing import Listing
from tools.calculator import calculate_cost
from tools.routes_tool import TRAVEL_MODES, query_commute

if TYPE_CHECKING:
    from graph.state import RentalState


def analyze_cost_commute(
    listings: list[Listing | dict],
    *,
    execution_id: str,
    requirement_version: int,
    mode: TransportMode | None = None,
    api_key: str | None = None,
    destination: str | None = None,
    max_route_listings: int | None = None,
    route_query=None,
) -> AgentEnvelope:
    """
    逐筆分析房源；單一房源失敗不中斷其他房源。

    mode 為 None（使用者未指定交通方式）時，每間房源查詢所有交通方式，
    commute_results 同一個 listing_id 會有多筆，以 mode 區分。
    """
    route_query = route_query or query_commute
    modes = [mode] if mode else list(TRAVEL_MODES)
    cost_results: list[CostResult] = []
    commute_results: list[CommuteResult] = []
    missing_fields: list[str] = []
    errors: list[str] = []
    route_jobs = []
    if mode and mode not in TRAVEL_MODES:
        errors.append(f"不支援交通方式 {mode} 的路線查詢，請選擇其他方式。")
        modes = []
    if destination not in (None, "NCCU"):
        errors.append("目前僅支援查詢至政治大學的通勤，其他目的地無法計算。")
        modes = []

    for index, item in enumerate(listings):
        try:
            listing = Listing.model_validate(item)
        except ValidationError as error:
            listing_id = item.get("listing_id") if isinstance(item, dict) else None
            errors.append(f"{listing_id or '未知房源'} 資料格式錯誤：{error.error_count()} 個欄位不符")
            continue

        listing_id = listing.listing_id
        # 房源資料沒有交通費欄位，calculate_cost 會將其列為未知。
        cost = calculate_cost(
            listing_id,
            rent=listing.rent,
            management_fee=listing.management_fee,
            deposit=listing.deposit,
            electricity_fee=listing.electricity_fee,
            water_fee=listing.water_fee,
        )
        location = listing.location
        if max_route_listings is not None:
            route_jobs.append((listing_id, location, index < max_route_listings))
            commutes = []
        else:
            commutes = [
            route_query(
                listing_id,
                address=location.address if location else None,
                latitude=location.latitude if location else None,
                longitude=location.longitude if location else None,
                precision=location.location_precision if location else "unknown",
                mode=travel_mode,
                api_key=api_key,
                errors=errors,
            )
            for travel_mode in modes
            ]
        cost_results.append(cost)
        commute_results += commutes
        missing_fields += [f"{listing_id}.{name}" for name in cost.unknown_cost_items]
        # 至少一種交通方式查到時間，才算有通勤資料。
        if max_route_listings is None and not any(commute.status == "completed" for commute in commutes):
            missing_fields.append(f"{listing_id}.commute")

    if max_route_listings is not None:
        # 在單次分析中，同座標、精度和交通方式共用查詢；不同房源保留各自 ID。
        def fetch(location, travel_mode):
            route_errors = []
            result = route_query("route", address=location.address if location else None,
                latitude=location.latitude if location else None, longitude=location.longitude if location else None,
                precision=location.location_precision if location else "unknown", mode=travel_mode,
                api_key=api_key, errors=route_errors)
            return result, route_errors

        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = {}
            pending = []
            for listing_id, location, enabled in route_jobs:
                for travel_mode in modes:
                    if not enabled:
                        pending.append((listing_id, travel_mode, None))
                        continue
                    key = (location.address, location.latitude, location.longitude, location.location_precision, travel_mode) if location else (None, None, None, "unknown", travel_mode)
                    if key not in futures:
                        futures[key] = pool.submit(fetch, location, travel_mode)
                    pending.append((listing_id, travel_mode, futures[key]))
            by_listing = {listing_id: [] for listing_id, _, _ in route_jobs}
            for listing_id, travel_mode, future in pending:
                if future is None:
                    commute = CommuteResult(listing_id=listing_id, status="not_queried", mode=travel_mode)
                else:
                    result, route_errors = future.result()
                    commute = result.model_copy(update={"listing_id": listing_id})
                    errors.extend(message.replace("route 通勤", f"{listing_id} 通勤") for message in route_errors)
                commute_results.append(commute)
                by_listing[listing_id].append(commute)
            for listing_id, commutes in by_listing.items():
                if not any(commute.status == "completed" for commute in commutes):
                    missing_fields.append(f"{listing_id}.commute")

    if errors and not cost_results:
        status = "failed"
    elif errors or missing_fields:
        status = "partial"
    else:
        status = "completed"
    return AgentEnvelope(
        execution_id=execution_id,
        requirement_version=requirement_version,
        agent="cost_commute",
        status=status,
        result={
            "cost_results": [cost.model_dump(mode="json") for cost in cost_results],
            "commute_results": [commute.model_dump(mode="json") for commute in commute_results],
        },
        missing_fields=missing_fields,
        errors=errors,
    )


def cost_commute_node(state: RentalState) -> dict:
    """提供 E1 串接流程的節點，只回傳需要更新的狀態。"""
    requirement = state.get("requirement")
    mode = requirement.transport_mode if requirement else None
    envelope = analyze_cost_commute(
        state.get("listings", []),
        execution_id=state["execution_id"],
        requirement_version=state["requirement_version"],
        mode=mode,
    )
    return {
        "current_agent": "cost_commute",
        "cost_results": [CostResult.model_validate(c) for c in envelope.result["cost_results"]],
        "commute_results": [CommuteResult.model_validate(c) for c in envelope.result["commute_results"]],
        "errors": [*state.get("errors", []), *envelope.errors],
    }
