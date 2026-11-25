"""Typed data contracts; centralized, do not redefine fields in agents."""
from __future__ import annotations
from typing import Any, Literal
from pydantic import Field, model_validator
from .base import StrictModel, RiskType, Severity
from .nested import *

class RiskCasesRecord(StrictModel):
    case_id: str
    listing_id: str
    title: str
    raw_text: str | None = None
    fields: dict[str, Any]

class RiskGroundTruthRecord(StrictModel):
    case_id: str
    expected_types: list[RiskType]
    expected_fields: list[str]
    verification_questions: list[str]

class RiskRulesRecord(StrictModel):
    rule_id: str
    field: str
    condition: str
    type: RiskType
    severity: Severity
    message: str


class RiskFinding(StrictModel):
    type: RiskType
    severity: Severity
    field: str
    message: str
    evidence: str | None = None


class RiskResult(StrictModel):
    listing_id: str
    risk_level: Severity  # 整體風險等級（low / medium / high），給使用者看
    risk_score: int = Field(ge=0)  # 風險總分：high 3、medium 2、low 1 加總，越高風險越多；供 E6 換算資訊完整度
    findings: list[RiskFinding] = Field(default_factory=list)
    verification_questions: list[str] = Field(default_factory=list)


class PriceAnomalyPolicy(StrictModel):
    """可調整的初始啟發式門檻，並非已校準的市場標準。"""
    min_sample_size: int = Field(default=20, ge=1)
    low_ratio: float = Field(default=0.6, gt=0, lt=1, allow_inf_nan=False)
    high_ratio: float = Field(default=1.6, gt=1, allow_inf_nan=False)
