from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field

class HardConstraintStatus(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    PENDING = "pending"

class ListingCategory(str, Enum):
    RECOMMENDED = "recommended"
    NEEDS_CONFIRMATION = "needs_confirmation"
    EXCLUDED = "excluded"

class DimensionScores(BaseModel):
    cost: Optional[float] = Field(None, ge=0.0, le=100.0, description="成本分數 (0-100)")
    commute: Optional[float] = Field(None, ge=0.0, le=100.0, description="通勤分數 (0-100)")
    preferences: Optional[float] = Field(None, ge=0.0, le=100.0, description="偏好符合度分數 (0-100)")
    information_quality: Optional[float] = Field(None, ge=0.0, le=100.0, description="資訊完整度分數 (0-100)")

class ComparisonItemResult(BaseModel):
    listing_id: str
    hard_constraint_status: HardConstraintStatus
    unconfirmed_constraints: List[str] = Field(default_factory=list)
    scores: DimensionScores
    total_score: Optional[float] = Field(None, ge=0.0, le=100.0)
    rank: Optional[int] = None
    category: ListingCategory
    advantages: List[str] = Field(default_factory=list)
    disadvantages: List[str] = Field(default_factory=list)
    exclusion_reasons: List[str] = Field(default_factory=list)
    recommendation_reason: str

class ScoringWeights(BaseModel):
    cost: float = 0.35
    commute: float = 0.30
    preferences: float = 0.20
    information_quality: float = 0.15

class ComparisonResponse(BaseModel):
    requirement_id: str
    weights: ScoringWeights = ScoringWeights()
    results: List[ComparisonItemResult]


class SampleComparisonItem(ComparisonItemResult):
    title: str


# ============================================================
# Comparison Dataset Validation Models
# 用於驗證 data/comparison/ 中的 JSON 測試資料
# ============================================================

from schemas.base import StrictModel
from schemas.nested import Scoringconfigconfigscorerange


class ComparisonCasesRecord(StrictModel):
    """E6 房源比較測試案例。"""

    case_id: str
    requirement_id: str
    listing_ids: list[str]
    weights: ScoringWeights
    fixture_cost_result_ids: list[str]
    fixture_risk_result_ids: list[str]


class ComparisonGroundTruthRecord(StrictModel):
    """E6 房源比較的人工標準答案。"""

    case_id: str
    expected_categories: dict[str, ListingCategory]
    expected_hard_constraint_status: dict[
        str, HardConstraintStatus
    ]
    expected_ranking: list[str]
    notes: str


class ScoringConfigConfig(StrictModel):
    """E6 MCDA 評分設定。"""

    weights: ScoringWeights
    score_range: Scoringconfigconfigscorerange
    unknown_policy: str
    ranking_policy: str
    notes: str
