"""Typed data contracts; centralized, do not redefine fields in agents."""
from __future__ import annotations
from typing import Any, Literal
from pydantic import Field, model_validator
from .base import StrictModel, CommuteStatus, LocationPrecision, TransportMode
from .nested import *

class CostCasesRecord(StrictModel):
    case_id: str
    listing_id: str
    rent: int = Field(ge=0)
    management_fee: int = Field(ge=0)
    deposit: int = Field(ge=0)
    electricity_fee: int | None = Field(ge=0)
    water_fee: int | None = Field(ge=0)
    transportation_cost: int | None = Field(ge=0)

class CostGroundTruthRecord(StrictModel):
    case_id: str
    known_monthly_cost: int = Field(ge=0)
    move_in_funds_known: int = Field(ge=0)
    unknown_cost_items: list[str]

class CommuteCasesRecord(StrictModel):
    case_id: str
    listing_id: str
    origin: str | None
    origin_precision: LocationPrecision
    destination: str
    mode: TransportMode
    departure_time: str
    expected_status: CommuteStatus
    expected_is_approximate: bool

class TestRoutesRecord(StrictModel):
    case_id: str
    status: CommuteStatus
    duration_minutes: int | None = Field(ge=0)
    distance_meters: int | None = Field(ge=0)
    is_approximate: bool
    queried_at: str | None
    provider: str
    notes: str


class CostResult(StrictModel):
    listing_id: str
    known_monthly_cost: int = Field(ge=0)
    move_in_funds_known: int = Field(ge=0)
    unknown_cost_items: list[str] = Field(default_factory=list)


class CommuteResult(StrictModel):
    listing_id: str
    status: CommuteStatus
    duration_minutes: int | None = Field(default=None, ge=0)
    distance_meters: int | None = Field(default=None, ge=0)
    is_approximate: bool = False
    provider: str | None = None
    mode: TransportMode | None = None
