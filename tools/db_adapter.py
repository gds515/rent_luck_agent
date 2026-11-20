"""E6 資料庫對接模組：完全依據 schemas.comparison 與 tools.scoring 規格規範實作。"""
from __future__ import annotations
from typing import Any, List, Optional

from schemas.listing import Listing
from schemas.comparison import (
    DimensionScores,
    ScoringWeights,
    HardConstraintStatus,
    ListingCategory,
    ComparisonItemResult,
)
from services.database import query_listings
from tools.scoring import (
    normalize_cost,
    normalize_commute,
    calculate_mcda_score,
)

ROOM_TYPE_LABELS = {
    "independent_studio": "獨立套房",
    "shared_suite": "分租套房",
    "private_room_shared_bathroom": "雅房",
    "entire_home": "整層住家",
    "other": "其他房型",
    "unknown": "未標示",
}


def evaluate_listing(
    listing: Listing,
    budget: float,
    room_type: Optional[str] = None,
    weights: ScoringWeights = ScoringWeights(),
    simulated_commute_min: Optional[int] = None,
) -> ComparisonItemResult:
    """依據 E6 合約規範評估單一房源，產生推薦、待核實與排除三分類結果。"""
    status = HardConstraintStatus.PASS
    unconfirmed: List[str] = []
    disadvantages: List[str] = []
    advantages: List[str] = []

    # 1. 預算硬約束檢查
    if listing.rent is not None and listing.rent > budget:
        status = HardConstraintStatus.FAIL
        disadvantages.append(f"租金 NT${listing.rent:,} 超出預算上限 NT${int(budget):,}")
    elif listing.rent is None:
        status = HardConstraintStatus.PENDING
        unconfirmed.append("租金未提供（面議或未詳），需向房東確認")

    # 2. 房型硬約束檢查
    if room_type and room_type != "unknown":
        req_label = ROOM_TYPE_LABELS.get(room_type, room_type)
        if not listing.room_type or listing.room_type == "unknown":
            if status != HardConstraintStatus.FAIL:
                status = HardConstraintStatus.PENDING
            unconfirmed.append(f"房型格局未標示，需確認是否為「{req_label}」")
        elif listing.room_type != room_type:
            status = HardConstraintStatus.FAIL
            cur_label = ROOM_TYPE_LABELS.get(listing.room_type, listing.room_type)
            disadvantages.append(f"房型不符（需求：{req_label}，房源：{cur_label}）")

    cost_score = normalize_cost(float(listing.rent) if listing.rent is not None else None, budget)

    # 3. 通勤維度檢查
    commute_score = normalize_commute(simulated_commute_min)
    if simulated_commute_min is None:
        if status != HardConstraintStatus.FAIL:
            status = HardConstraintStatus.PENDING
        unconfirmed.append("通勤時間未經地圖模組計算，需確認實際交通耗時")
    else:
        advantages.append(f"預估通勤時間約 {simulated_commute_min} 分鐘")

    # 4. 偏好與坪數檢查（坪數缺失觸發 Null Defense）
    pref_score: Optional[float] = None
    if listing.size_ping is not None and listing.size_ping > 0:
        pref_score = min(100.0, max(20.0, float(listing.size_ping) * 10.0))
        if listing.size_ping >= 8.0:
            advantages.append(f"室內空間充裕（{listing.size_ping} 坪）")
    else:
        if status != HardConstraintStatus.FAIL:
            status = HardConstraintStatus.PENDING
        unconfirmed.append("實際坪數未填寫或為 0，需現場丈量或向房東確認")

    # 5. 資訊完整度檢查
    info_score: float = 100.0
    if listing.missing_fields:
        info_score = max(20.0, 100.0 - len(listing.missing_fields) * 15.0)
        unconfirmed.extend([f"缺漏欄位: {f}" for f in listing.missing_fields[:3]])

    scores = DimensionScores(
        cost=cost_score,
        commute=commute_score,
        preferences=pref_score,
        information_quality=round(info_score, 2),
    )

    total_score = calculate_mcda_score(scores, weights)

    if status == HardConstraintStatus.FAIL:
        category = ListingCategory.EXCLUDED
        reason = "違反硬約束條件，直接排除。"
    elif status == HardConstraintStatus.PENDING or total_score is None:
        category = ListingCategory.NEEDS_CONFIRMATION
        reason = "關鍵欄位缺失，依嚴格防禦原則歸入待確認清單。"
    else:
        category = ListingCategory.RECOMMENDED
        reason = f"條件符合且各維度平衡良好，MCDA 綜合評分 {total_score:.1f} 分。"

    return ComparisonItemResult(
        listing_id=listing.listing_id,
        hard_constraint_status=status,
        unconfirmed_constraints=unconfirmed,
        scores=scores,
        total_score=total_score,
        category=category,
        advantages=advantages,
        disadvantages=disadvantages,
        recommendation_reason=reason,
    )


def fetch_evaluated_listings_from_db(
    city: str = "臺北市",
    district: str = "文山區",
    budget: float = 20000.0,
    room_type: str | None = None,
    weights: ScoringWeights = ScoringWeights(),
    simulated_commute_min: Optional[int] = None,
) -> list[dict[str, Any]]:
    """從 SQLite 讀取完整行政區房源並分流為推薦、待確認與排除三類清單。"""
    # 不在 SQL 層直接截斷預算與房型，交由 evaluate_listing 完整分類
    listings = query_listings(
        city=city,
        district=district,
    )

    results = []
    for item in listings:
        eval_result = evaluate_listing(
            item,
            budget=budget,
            room_type=room_type,
            weights=weights,
            simulated_commute_min=simulated_commute_min,
        )

        addr = ""
        if item.location:
            raw_addr = getattr(item.location, "raw_address", None)
            if raw_addr:
                addr = raw_addr
            else:
                c = item.location.city or ""
                d = item.location.district or ""
                addr = f"{c}{d}"

        results.append({
            "id": item.listing_id,
            "title": item.title or f"{item.room_type} - {addr}",
            "rent": item.rent,
            "size_ping": float(item.size_ping) if item.size_ping is not None else None,
            "address": addr,
            "url": item.source_url or "",
            "mcda_score": eval_result.total_score,
            "category": eval_result.category.value,
            "exclusion_reasons": eval_result.disadvantages,
            "pending_checks": eval_result.unconfirmed_constraints,
            "scores": eval_result.scores.model_dump(),
        })

    return results
