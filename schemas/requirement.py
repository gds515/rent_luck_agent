"""Typed data contracts; centralized, do not redefine fields in agents."""
from __future__ import annotations
from typing import Any, Literal
from pydantic import Field, model_validator
from .base import StrictModel, PetRequirement, RoomType, TransportMode
from .nested import *

class RequirementCasesRecord(StrictModel):
    case_id: str
    raw_input: str

class RequirementGroundTruthRecord(StrictModel):
    case_id: str
    expected: Requirementgroundtruthrecordexpected


class Requirement(StrictModel):
    requirement_id: str
    raw_input: str
    rent_budget_min: int | None = Field(default=None, ge=0)
    rent_budget_max: int | None = Field(default=None, ge=0)
    total_monthly_budget_max: int | None = Field(default=None, ge=0)
    room_type: RoomType | None = None
    pet_requirement: PetRequirement | None = None
    commute_max_minutes: int | None = Field(default=None, ge=0)
    commute_is_hard_constraint: bool = False
    transport_mode: TransportMode | None = None
    destination: str | None = None
    preferred_areas: list[str] = Field(default_factory=list)
    must_have: list[str] = Field(default_factory=list)
    nice_to_have: list[str] = Field(default_factory=list)
    missing_required_fields: list[str] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
