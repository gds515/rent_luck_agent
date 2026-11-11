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


def evaluate_listing(
    listing: Listing,
    budget: float,
    weights: ScoringWeights = ScoringWeights(),
    simulated_commute_min: Optional[int] = None,
) -> ComparisonItemResult:
    """依據 E6 合約規範評估單一房源。"""
    unconfirmed: List[str] = []
    disadvantages: List[str] = []
    advantages: List[str] = []

    if listing.rent is not None and listing.rent > budget:
        status = HardConstraintStatus.FAIL
        disadvantages.append(f"租金 NT${listing.rent:,} 超出預算 NT${int(budget):,}")
    elif listing.rent is None:
        status = HardConstraintStatus.PENDING
        unconfirmed.append("租金未提供（面議或未詳），需向房東確認")
    else:
        status = HardConstraintStatus.PASS

    cost_score = normalize_cost(float(listing.rent) if listing.rent is not None else None, budget)

    commute_score = normalize_commute(simulated_commute_min)
    if simulated_commute_min is None:
        unconfirmed.append("通勤時間未經地圖模組計算，需確認實際交通耗時")
    else:
        advantages.append(f"預估通勤時間約 {simulated_commute_min} 分鐘")

    pref_score: Optional[float] = None
    if listing.size_ping is not None:
        pref_score = min(100.0, max(20.0, float(listing.size_ping) * 10.0))
        if listing.size_ping >= 8.0:
            advantages.append(f"室內空間充裕（{listing.size_ping} 坪）")
    else:
        unconfirmed.append("實際坪數未填寫，需現場丈量或洽詢")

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
    """從 SQLite 讀取並回傳符合前端卡片展示格式的評估結果。"""
    listings = query_listings(
        city=city,
        district=district,
        rent_budget_max=int(budget),
        room_type=room_type,
    )

    results = []
    for item in listings:
        eval_result = evaluate_listing(
            item,
            budget=budget,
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
