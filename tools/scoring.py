from typing import Optional
import re
from schemas.comparison import DimensionScores, ScoringWeights
from schemas.listing import Listing
from schemas.requirement import Requirement


PREFERENCE_LABELS = {
    "washing_machine": "洗衣機", "air_conditioner": "冷氣", "refrigerator": "冰箱",
    "bed": "床", "desk": "書桌", "chair": "椅子", "wardrobe": "衣櫃",
    "water_heater": "熱水器", "internet": "網路", "television": "電視",
    "cable_tv": "第四台", "sofa": "沙發", "natural_gas": "天然瓦斯",
    "elevator": "電梯", "balcony": "陽台", "cooking_allowed": "可開伙",
}


def score_information_completeness(listing: Listing) -> float:
    """十個房源欄位等權計分；設備僅部分已知時給半分。

    水電費與管理費的 0 元視為已知；寵物須議也是已知的刊登狀態。
    設備清單有資料但標為待確認時給半分，不推定未列設備不存在。
    矛盾與其他風險由 Risk Agent 個別呈現，不重複扣完整度。
    """
    known = [listing.rent is not None, listing.room_type != "unknown", listing.size_ping is not None,
             listing.management_fee is not None, listing.deposit is not None,
             listing.electricity_fee is not None, listing.water_fee is not None,
             listing.pet_policy != "unknown", bool(listing.location and listing.location.address)]
    equipment = 0.5 if listing.equipment and "equipment" in listing.missing_fields else (
        1.0 if listing.equipment else 0.0
    )
    return round((sum(known) + equipment) * 10.0, 2)


def score_preferences(listing: Listing, requirement: Optional[Requirement]):
    """依提出的條件等權評分；未確認的條件不視為不符合。

    尚未提供個人條件時沿用原有坪數分數。設備清單只代表已確認有的設備，
    沒列出的設備不代表沒有，因此不能將其計為零分。
    """
    preferences = list(dict.fromkeys((requirement.must_have + requirement.nice_to_have) if requirement else []))
    if requirement and requirement.pet_requirement in ("pets_allowed", "cats_allowed") and not ({"pets_allowed", "cats_allowed"} & set(preferences)):
        preferences.append(requirement.pet_requirement)
    scores = []
    matched, unmatched, unknown = [], [], []
    if not preferences:
        if listing.size_ping is None:
            return None, matched, unmatched, ["實際坪數未填寫，建議現場確認空間大小"]
        return min(100.0, max(30.0, float(listing.size_ping) * 10.0)), matched, unmatched, unknown
    for preference in preferences:
        label = PREFERENCE_LABELS.get(preference, preference)
        if preference in PREFERENCE_LABELS:
            if preference in listing.equipment:
                scores.append(100.0)
                matched.append(f"符合需求：{label}")
            else:
                unknown.append(f"尚未確認是否提供{label}")
        elif preference in ("pets_allowed", "cats_allowed"):
            label = "可養貓" if preference == "cats_allowed" else "可養寵物"
            if listing.pet_policy == "allowed":
                scores.append(100.0)
                matched.append(f"符合需求：{label}")
            elif listing.pet_policy == "not_allowed":
                scores.append(0.0)
                unmatched.append(f"不符合偏好：{label}")
            else:
                unknown.append(f"尚未確認是否{label}")
        elif re.search(r"坪|空間|寬敞|大一點|大一點的", preference):
            if listing.size_ping is None:
                unknown.append("尚未確認坪數及空間需求")
            else:
                threshold = re.search(r"(\d+(?:\.\d+)?)\s*坪", preference)
                if threshold and re.search(r"以上|至少|不小於", preference):
                    score = 100.0 if listing.size_ping >= float(threshold.group(1)) else 0.0
                else:
                    score = min(100.0, max(30.0, float(listing.size_ping) * 10.0))
                scores.append(score)
                matched.append(f"空間評分：{listing.size_ping:g} 坪，{score:g} 分")
        else:
            unknown.append(f"尚無資料判斷需求：{label}")
    if unknown:
        return None, matched, unmatched, unknown
    return round(sum(scores) / len(scores), 2), matched, unmatched, unknown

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
