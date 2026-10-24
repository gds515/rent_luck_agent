from typing import Optional
from schemas.comparison import DimensionScores, ScoringWeights

def normalize_cost(known_cost: Optional[float], budget: Optional[float], base_score: float = 60.0) -> Optional[float]:
    """
    全域線性連續租金評分:
    - 支出 0 元得 100 分
    - 支出等於預算得 base_score (預設 60.0 分)
    - 0 與預算之間純線性連續映射: Score = 100 - (known_cost / budget) * (100 - base_score)
    - 超出預算給 0.0 分 (硬約束應由外層過濾)
    - 缺少資料回傳 None
    """
    if known_cost is None or budget is None or budget <= 0:
        return None
    if known_cost > budget:
        return 0.0
    
    ratio = known_cost / budget
    score = 100.0 - ratio * (100.0 - base_score)
    return round(score, 2)

def normalize_commute(duration_min: Optional[int]) -> Optional[float]:
    """
    每 10 分鐘一區間通勤評分:
    - 0 ~ 10 分鐘:  100 -> 90 分 (每增加 1 分鐘扣 1.0 分)
    - 10 ~ 20 分鐘: 90 -> 75 分  (每增加 1 分鐘扣 1.5 分)
    - 20 ~ 30 分鐘: 75 -> 50 分  (每增加 1 分鐘扣 2.5 分)
    - 30 ~ 40 分鐘: 50 -> 20 分  (每增加 1 分鐘扣 3.0 分)
    - 40 ~ 50 分鐘: 20 -> 0 分   (每增加 1 分鐘扣 2.0 分)
    - > 50 分鐘: 0 分
    - 缺少資料回傳 None
    """
    if duration_min is None:
        return None
    if duration_min < 0:
        return 0.0

    t = duration_min
    if t <= 10:
        score = 100.0 - (t / 10.0) * 10.0
    elif t <= 20:
        score = 90.0 - ((t - 10) / 10.0) * 15.0
    elif t <= 30:
        score = 75.0 - ((t - 20) / 10.0) * 25.0
    elif t <= 40:
        score = 50.0 - ((t - 30) / 10.0) * 30.0
    elif t <= 50:
        score = 20.0 - ((t - 40) / 10.0) * 20.0
    else:
        score = 0.0

    return round(max(0.0, min(100.0, score)), 2)

def calculate_mcda_score(
    scores: DimensionScores,
    weights: ScoringWeights = ScoringWeights()
) -> Optional[float]:
    """
    MCDA 加權總分計算:
    關鍵維度任一項為 None 時，總分回傳 None。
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
