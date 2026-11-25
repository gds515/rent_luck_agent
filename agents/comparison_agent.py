"""E6 Comparison Agent — 多屬性決策分析 (MCDA) 與嚴格 Null Defense 節點。"""
from __future__ import annotations

from typing import Dict, List, Optional

from graph.state import RentalState
from schemas.comparison import (
    ComparisonItemResult,
    ComparisonResponse,
    DimensionScores,
    HardConstraintStatus,
    ListingCategory,
    ScoringWeights,
)
from schemas.cost_commute import CommuteResult, CostResult
from schemas.listing import Listing
from schemas.requirement import Requirement
from schemas.risk import RiskResult
from tools.scoring import (
    calculate_mcda_score,
    normalize_commute,
    normalize_cost,
)

ROOM_TYPE_LABELS = {
    "independent_studio": "獨立套房",
    "shared_suite": "分租套房",
    "private_room_shared_bathroom": "雅房",
    "entire_home": "整層住家",
    "other": "其他房型",
    "unknown": "未標示",
}


def _evaluate_single_item(
    listing: Listing,
    requirement: Optional[Requirement],
    cost_res: Optional[CostResult],
    commute_res: Optional[CommuteResult],
    risk_res: Optional[RiskResult],
    weights: ScoringWeights,
) -> ComparisonItemResult:
    """整合 E2~E5 輸出，對單一房源執行硬約束檢查與 MCDA 評分。"""
    status = HardConstraintStatus.PASS
    unconfirmed: List[str] = []
    advantages: List[str] = []
    disadvantages: List[str] = []

    # 1. 解析預算與成本 (優先採用 E4 CostResult，否則降級使用 Listing.rent)
    budget: Optional[float] = None
    if requirement:
        raw_budget = requirement.total_monthly_budget_max or requirement.rent_budget_max
        if raw_budget is not None:
            budget = float(raw_budget)

    known_cost: Optional[float] = None
    if cost_res is not None:
        known_cost = float(cost_res.known_monthly_cost)
        if cost_res.unknown_cost_items:
            unconfirmed.append(f"未知費用項目需確認: {', '.join(cost_res.unknown_cost_items)}")
    elif listing.rent is not None:
        known_cost = float(listing.rent)

    constraint_cost = (known_cost if requirement and requirement.total_monthly_budget_max is not None
                       else listing.rent)
    if requirement and requirement.total_monthly_budget_max is not None and cost_res and cost_res.unknown_cost_items:
        if status != HardConstraintStatus.FAIL:
            status = HardConstraintStatus.PENDING
        unconfirmed.append("總月支出尚有未知項目，無法確認是否符合總預算")
    if budget is not None:
        if constraint_cost is None:
            if status != HardConstraintStatus.FAIL:
                status = HardConstraintStatus.PENDING
            unconfirmed.append("月租金/總月支出未提供，需向房東確認")
        elif constraint_cost > budget:
            status = HardConstraintStatus.FAIL
            disadvantages.append(f"費用 NT${int(constraint_cost):,} 超出預算上限 NT${int(budget):,}")
        else:
            advantages.append(f"費用 NT${int(constraint_cost):,} 符合預算上限")

    cost_score = normalize_cost(known_cost, budget) if budget is not None else (
        80.0 if known_cost is not None else None
    )

    # 2. 解析通勤時間 (E4 CommuteResult)
    duration_min: Optional[int] = None
    if commute_res is not None and commute_res.duration_minutes is not None:
        duration_min = commute_res.duration_minutes
        if commute_res.is_approximate:
            unconfirmed.append("通勤時間為估算值（地址精度受限），建議確認確切門牌")
        else:
            advantages.append(f"預估通勤時間約 {duration_min} 分鐘")

        if (
            requirement
            and requirement.commute_is_hard_constraint
            and requirement.commute_max_minutes is not None
            and duration_min > requirement.commute_max_minutes
        ):
            status = HardConstraintStatus.FAIL
            disadvantages.append(
                f"通勤 {duration_min} 分鐘超過硬上限 {requirement.commute_max_minutes} 分鐘"
            )
    else:
        if status != HardConstraintStatus.FAIL:
            status = HardConstraintStatus.PENDING
        unconfirmed.append("通勤時間尚未計算，需確認至目的地之實際交通耗時")

    commute_score = normalize_commute(duration_min)

    # 3. 格局與寵物硬約束檢查 (依 schemas/base.py Literal 定義)
    if requirement and requirement.room_type and requirement.room_type != "unknown":
        req_rt_label = ROOM_TYPE_LABELS.get(requirement.room_type, requirement.room_type)
        if not listing.room_type or listing.room_type == "unknown":
            if status != HardConstraintStatus.FAIL:
                status = HardConstraintStatus.PENDING
            unconfirmed.append(f"房型格局未標示，需確認是否為「{req_rt_label}」")
        elif listing.room_type != requirement.room_type:
            status = HardConstraintStatus.FAIL
            cur_rt_label = ROOM_TYPE_LABELS.get(listing.room_type, listing.room_type)
            disadvantages.append(f"房型不符（需求：{req_rt_label}，房源：{cur_rt_label}）")
        else:
            advantages.append(f"房型符合需求（{req_rt_label}）")

    if (requirement and requirement.pet_requirement in ("pets_allowed", "cats_allowed")
            and not ({"pets_allowed", "cats_allowed"} & set(requirement.nice_to_have))):
        pet_policy = getattr(listing, "pet_policy", "unknown")
        if pet_policy == "not_allowed":
            status = HardConstraintStatus.FAIL
            disadvantages.append("房源明確禁止養寵物")
        elif pet_policy in ("unknown", "negotiable", None):
            if status != HardConstraintStatus.FAIL:
                status = HardConstraintStatus.PENDING
            unconfirmed.append("寵物政策未明確標示或需另議，需致電確認")
        else:
            advantages.append("可養寵物")

    # 4. 偏好符合度分數 (坪數)
    pref_score: Optional[float] = None
    if listing.size_ping is not None:
        pref_score = min(100.0, max(30.0, float(listing.size_ping) * 10.0))
        if listing.size_ping >= 8.0:
            advantages.append(f"室內空間充裕（{listing.size_ping} 坪）")
    else:
        unconfirmed.append("實際坪數未填寫，建議現場確認空間大小")

    # 5. 資訊完整度與風險檢查 (E5 RiskResult)
    info_score = 100.0
    if listing.missing_fields:
        info_score -= len(listing.missing_fields) * 12.0
        unconfirmed.extend([f"缺漏欄位: {f}" for f in listing.missing_fields[:3]])

    if risk_res is not None:
        for finding in risk_res.findings:
            if finding.severity == "high":
                info_score -= 20.0
                disadvantages.append(f"高風險警示：{finding.message}")
            else:
                info_score -= 8.0
                unconfirmed.append(f"風險提醒：{finding.message}")
        for q in risk_res.verification_questions:
            if q not in unconfirmed:
                unconfirmed.append(q)
    else:
        unconfirmed.append("風險分析結果缺失，需確認房源資訊")
        if status != HardConstraintStatus.FAIL:
            status = HardConstraintStatus.PENDING

    info_score = round(max(10.0, min(100.0, info_score)), 2) if risk_res is not None else None

    scores = DimensionScores(
        cost=cost_score,
        commute=commute_score,
        preferences=pref_score,
        information_quality=info_score,
    )
    total_score = calculate_mcda_score(scores, weights)

    # 6. 嚴格三分類決策與 Null Defense
    if status == HardConstraintStatus.FAIL:
        category = ListingCategory.EXCLUDED
        reason = "違反硬約束條件，直接排除。"
    elif status == HardConstraintStatus.PENDING or total_score is None:
        category = ListingCategory.NEEDS_CONFIRMATION
        reason = "關鍵條件或評分維度資訊未詳，依嚴格 Null Defense 歸入待確認清單。"
    else:
        category = ListingCategory.RECOMMENDED
        reason = f"硬約束全數通過且各維度均衡，MCDA 綜合評分 {total_score:.1f} 分。"

    return ComparisonItemResult(
        listing_id=listing.listing_id,
        hard_constraint_status=status,
        unconfirmed_constraints=unconfirmed,
        scores=scores,
        total_score=total_score,
        rank=None,
        category=category,
        advantages=advantages,
        disadvantages=disadvantages,
        recommendation_reason=reason,
    )


def run_comparison(
    listings: List[Listing],
    requirement: Optional[Requirement] = None,
    cost_results: Optional[List[CostResult]] = None,
    commute_results: Optional[List[CommuteResult]] = None,
    risk_results: Optional[List[RiskResult]] = None,
    weights: ScoringWeights = ScoringWeights(),
) -> ComparisonResponse:
    """執行批次房源比價與排序，產出標準 ComparisonResponse。"""
    cost_map: Dict[str, CostResult] = {c.listing_id: c for c in (cost_results or [])}
    commute_map: Dict[str, CommuteResult] = {}
    for commute in commute_results or []:
        previous = commute_map.get(commute.listing_id)
        if previous is None or (commute.duration_minutes is not None and
                (previous.duration_minutes is None or commute.duration_minutes < previous.duration_minutes)):
            commute_map[commute.listing_id] = commute
    risk_map: Dict[str, RiskResult] = {r.listing_id: r for r in (risk_results or [])}

    evaluated: List[ComparisonItemResult] = []
    for item in listings:
        res = _evaluate_single_item(
            listing=item,
            requirement=requirement,
            cost_res=cost_map.get(item.listing_id),
            commute_res=commute_map.get(item.listing_id),
            risk_res=risk_map.get(item.listing_id),
            weights=weights,
        )
        evaluated.append(res)

    # 僅對 RECOMMENDED 房源進行降序排名
    recommended = [r for r in evaluated if r.category == ListingCategory.RECOMMENDED]
    recommended.sort(key=lambda x: x.total_score or 0.0, reverse=True)
    for idx, item in enumerate(recommended, start=1):
        item.rank = idx

    needs_conf = [r for r in evaluated if r.category == ListingCategory.NEEDS_CONFIRMATION]
    excluded = [r for r in evaluated if r.category == ListingCategory.EXCLUDED]

    req_id = requirement.requirement_id if requirement else "REQ_DEFAULT"
    return ComparisonResponse(
        requirement_id=req_id,
        weights=weights,
        results=recommended + needs_conf + excluded,
    )


def comparison_node(state: RentalState) -> dict:
    """E6 LangGraph Node：讀取共享 State 中的房源與評估結果，回傳 comparison_result。"""
    listings = state.get("listings") or []
    requirement = state.get("requirement")
    cost_results = state.get("cost_results") or []
    commute_results = state.get("commute_results") or []
    risk_results = state.get("risk_results") or []

    response = run_comparison(
        listings=listings,
        requirement=requirement,
        cost_results=cost_results,
        commute_results=commute_results,
        risk_results=risk_results,
    )

    completed = list(state.get("completed_agents") or [])
    if "comparison" not in completed:
        completed.append("comparison")

    pending = [a for a in (state.get("pending_agents") or []) if a != "comparison"]

    return {
        "comparison_result": response,
        "current_agent": "comparison",
        "completed_agents": completed,
        "pending_agents": pending,
    }
