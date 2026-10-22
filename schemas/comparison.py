"""Typed data contracts; centralized, do not redefine fields in agents."""
from __future__ import annotations
from typing import Any, Literal
from pydantic import Field, model_validator
from .base import StrictModel, Category, HardConstraintStatus, ScoreDimension
from .nested import *

class ComparisonCasesRecord(StrictModel):
    case_id: str
    requirement_id: str
    listing_ids: list[str]
    weights: dict[ScoreDimension, float]
    fixture_cost_result_ids: list[str]
    fixture_risk_result_ids: list[str]

class ComparisonGroundTruthRecord(StrictModel):
    case_id: str
    expected_categories: dict[str, Category]
    expected_hard_constraint_status: dict[str, HardConstraintStatus]
    expected_ranking: list[str]
    notes: str

class ScoringConfigConfig(StrictModel):
    weights: dict[ScoreDimension, float]
    score_range: Scoringconfigconfigscorerange
    unknown_policy: str
    ranking_policy: str
    notes: str


class ComparisonResult(StrictModel):
    listing_id: str
    hard_constraint_status: HardConstraintStatus
    category: Category
    total_score: float | None = Field(default=None, ge=0, le=100)
    rank: int | None = Field(default=None, ge=1)
    reasons: list[str] = Field(default_factory=list)
    pending_questions: list[str] = Field(default_factory=list)
