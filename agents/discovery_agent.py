"""E3 Discovery Agent 原型：依固定規則查詢 SQLite，全程不呼叫LLM。"""
from __future__ import annotations

import argparse
from pathlib import Path
import sqlite3
from typing import TYPE_CHECKING, Literal, get_args

from schemas.base import RoomType, PetRequirement
from schemas.common import AgentEnvelope
from schemas.listing import Listing
from schemas.requirement import Requirement
from services.database import DEFAULT_DB_PATH, query_listings
from services.road_matching import requested_roads, match_road

if TYPE_CHECKING:
    from graph.state import RentalState

EQUIPMENT = frozenset({
    "bed", "desk", "chair", "television", "water_heater", "air_conditioner",
    "sofa", "washing_machine", "wardrobe", "refrigerator", "internet",
    "cable_tv", "natural_gas",
})

# 判斷租金、房型、寵物、設備與未知資訊
def check_constraints(
    listing: Listing, requirement: Requirement, *, city: str, district: str,
) -> tuple[Literal["pass", "pending", "fail"], list[str]]:
    """
    資訊未知時列為待確認，明確違反條件時才排除。

    通過表示符合 E3 的初步篩選條件，最終推薦分類由 E6 決定。
    總月支出及硬性通勤條件交由 E4 後續檢查。
    """
    pending = []
    location = listing.location
    for field, expected in (("city", city), ("district", district)):
        value = getattr(location, field, None)
        if not value:
            pending.append(f"location.{field}")
        elif value.replace("台北", "臺北") != expected.replace("台北", "臺北"):
            return "fail", []
    if listing.availability_status == "confirmed_unavailable":
        return "fail", []
    if requirement.rent_budget_min is not None or requirement.rent_budget_max is not None:
        if listing.rent is None:
            pending.append("rent")
        elif ((requirement.rent_budget_min is not None and listing.rent < requirement.rent_budget_min)
              or (requirement.rent_budget_max is not None and listing.rent > requirement.rent_budget_max)):
            return "fail", []
    if requirement.room_type not in (None, "unknown"):
        if listing.room_type == "unknown":
            pending.append("room_type")
        elif listing.room_type != requirement.room_type:
            return "fail", []

    must_have = set(requirement.must_have)
    pet_terms = {"cats_allowed", "pets_allowed"}
    needs_pet = bool(must_have & pet_terms) or (
        requirement.pet_requirement in pet_terms and not (set(requirement.nice_to_have) & pet_terms)
    )
    if needs_pet:
        if listing.pet_policy == "not_allowed":
            return "fail", []
        if listing.pet_policy != "allowed":
            pending.append("pet_policy")
    for item in sorted(must_have - {"cats_allowed", "pets_allowed"}):
        if item in EQUIPMENT:
            if item not in listing.equipment:
                # 設備未列入清單時，仍需確認是否提供。
                pending.append(f"equipment.{item}")
        else:
            # 保留目前尚無法判斷的必要條件，供後續確認。
            pending.append(f"must_have.{item}")
    if requirement.total_monthly_budget_max is not None:
        pending.append("total_monthly_cost")
    if requirement.commute_is_hard_constraint:
        pending.append("commute")
    return ("pending" if pending else "pass"), pending

# 排序、限制筆數、整理回傳與錯誤
def discover_listings(
    requirement: Requirement | dict | None,
    *,
    execution_id: str,
    requirement_version: int,
    db_path: Path | str = DEFAULT_DB_PATH,
    city: str = "臺北市",
    district: str = "文山區",
    limit: int | None = 10,
) -> AgentEnvelope:
    result = {
        "listings": [],
        "constraint_status_by_listing": {},
        "pending_fields_by_listing": {},
        "matched_count": 0,
        "returned_count": 0,
        "excluded_after_query": 0,
        "message": "",
        "note": "歷史資料，非即時空房；E3 僅做初步篩選，最終分類由 E6 完成。",
    }
    envelope = AgentEnvelope(
        execution_id=execution_id,
        requirement_version=requirement_version,
        agent="discovery",
        status="completed",
        result=result,
    )

    assert envelope.result is not None
    result = envelope.result

    if requirement is None:
        envelope.status = "needs_input"
        envelope.missing_fields = ["requirement"]
        result["message"] = "請先提供結構化租屋需求。"
        return envelope
    try:
        requirement = Requirement.model_validate(requirement)
        if requirement.missing_required_fields:
            envelope.status = "needs_input"
            envelope.missing_fields = list(requirement.missing_required_fields)
            result["clarification_questions"] = requirement.clarification_questions
            result["message"] = "需求尚有必填資訊待補，請先完成澄清。"
            return envelope
        if limit is not None and limit <= 0:
            raise ValueError("limit 必須大於 0")
        errors: list[str] = []
        candidates = query_listings(
            db_path, city=city, district=district,
            rent_budget_max=requirement.rent_budget_max,
            room_type=requirement.room_type, errors=errors,
        )
        roads = requested_roads(requirement.raw_input)
        matches = []
        for listing in candidates:
            status, pending = check_constraints(listing, requirement, city=city, district=district)
            if status == "fail":
                result["excluded_after_query"] += 1
                continue
            matches.append((listing, status, pending))
        # 路段只做約略排序，不以推估位置排除房源。
        matches.sort(key=lambda match: (
            (0 if match_road(match[0], roads) == "match" else 1) if roads else 0,
            match[1] != "pass", match[0].rent is None,
            match[0].rent if match[0].rent is not None else 0,
            match[0].listing_id,
        ))
        selected = matches if limit is None else matches[:limit]
        result["matched_count"] = len(matches)
        result["returned_count"] = len(selected)
        result["requested_roads"] = roads
        result["road_matches"] = {listing.listing_id: match_road(listing, roads)
                                  for listing, _, _ in selected} if roads else {}
        result["listings"] = [listing.model_dump(mode="json") for listing, _, _ in selected]
        result["constraint_status_by_listing"] = {
            listing.listing_id: status for listing, status, _ in selected
        }
        result["pending_fields_by_listing"] = {
            listing.listing_id: pending for listing, _, pending in selected if pending
        }
        envelope.missing_fields = [
            f"{listing.listing_id}.{field}"
            for listing, _, pending in selected for field in pending
        ]
        envelope.errors = errors
        if errors or envelope.missing_fields:
            envelope.status = "failed" if errors and not candidates else "partial"
        result["message"] = (
            f"找到 {len(matches)} 筆候選房源，回傳 {len(selected)} 筆。"
            if matches else "查無符合初步篩選的房源。"
        )
        if errors and not candidates:
            result["message"] = "查詢到的房源均無法驗證，請檢查資料庫。"
    except (OSError, sqlite3.Error, ValueError) as error:
        envelope.status = "failed"
        envelope.errors = [f"Discovery 查詢失敗：{error}"]
        if isinstance(error, (OSError, sqlite3.Error)):
            path = Path(db_path).resolve()
            envelope.errors[0] += (
                f"資料庫路徑：{path}；檔案{'存在' if path.is_file() else '不存在'}。"
                "請檢查啟動的專案位置與檔案讀取權限。"
            )
        result["message"] = "無法完成房源查詢，請檢查需求及 SQLite 初始化／匯入結果。"
    return envelope


def discovery_node(
    state: RentalState, *, db_path: Path | str = DEFAULT_DB_PATH, limit: int = 10,
) -> dict:
    """提供 E1 串接流程的節點，可用 functools.partial 預先指定 db_path。

    E1 既有的模擬流程可獨立執行，無須連接本機資料庫。
    此節點只回傳需要更新的狀態，並保留執行識別碼與需求版本。
    """
    envelope = discover_listings(
        state.get("requirement"), execution_id=state["execution_id"],
        requirement_version=state["requirement_version"], db_path=db_path, limit=limit,
    )
    updates = {
        "current_agent": "discovery",
        "listings": [Listing.model_validate(item) for item in envelope.result["listings"]],
        "errors": [*state.get("errors", []), *envelope.errors],
    }
    if envelope.status != "completed":
        updates["workflow_status"] = envelope.status
    if envelope.status == "needs_input":
        updates["clarification_questions"] = envelope.result.get(
            "clarification_questions", ["請先提供結構化租屋需求。"],
        )
    return updates


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--rent-max", type=int)
    parser.add_argument("--room-type", choices=get_args(RoomType))
    parser.add_argument("--pet", choices=get_args(PetRequirement))
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()
    envelope = discover_listings(
        {"requirement_id": "CLI-E3", "raw_input": "CLI 結構化需求",
         "rent_budget_max": args.rent_max, "room_type": args.room_type,
         "pet_requirement": args.pet},
        execution_id="RUN-E3-DEMO", requirement_version=1,
        db_path=args.db, limit=args.limit,
    )
    print(envelope.model_dump_json(indent=2))
    return int(envelope.status == "failed")


if __name__ == "__main__":
    raise SystemExit(main())
