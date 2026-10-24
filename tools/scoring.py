from typing import Optional
from schemas.comparison import DimensionScores, ScoringWeights

def normalize_cost(known_cost: Optional[float], budget: Optional[float]) -> Optional[float]:
    """
    已知月支出評分 (支出越低越好):
    - 若支出為 None 或預算為 None 則回傳 None
    - 等於預算得 70 分
    - 低於預算 70% 得滿分 100 分
    - 超過預算 120% 得 0 分
    """
    if known_cost is None or budget is None or budget <= 0:
        return None
    ratio = known_cost / budget
    score = 100.0 - (ratio - 0.7) * (30.0 / 0.3)
    return round(max(0.0, min(100.0, score)), 2)

def normalize_commute(duration_min: Optional[int], target_min: int = 20) -> Optional[float]:
    """
    通勤時間評分 (時間越短越好):
    - 若 duration_min 為 None 則回傳 None
    - 0 分鐘得 100 分，40 分鐘以上得 0 分
    """
    if duration_min is None:
        return None
    score = 100.0 - (duration_min / 40.0) * 100.0
    return round(max(0.0, min(100.0, score)), 2)

def calculate_mcda_score(
    scores: DimensionScores,
    weights: ScoringWeights = ScoringWeights()
) -> Optional[float]:
    """
    MCDA 加權總分:
    S = 0.35*cost + 0.30*commute + 0.20*preferences + 0.15*information_quality
    關鍵維度任一項為 None 時，總分回傳 None（不補 0，保留待確認）。
    """
    if any(s is None for s in [scores.cost, scores.commute, scores.preferences, scores.information_quality]):
        return None
    
    total = (
        weights.cost * scores.cost +
        weights.commute * scores.commute +
        weights.preferences * scores.preferences +
        weights.information_quality * scores.information_quality
    )
    return round(total, 2)
