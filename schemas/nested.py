"""Nested Pydantic data contracts shared across fixture and agent models."""
from __future__ import annotations
from typing import Any
from pydantic import Field
from .base import (
    StrictModel, AvailabilityStatus, LocationPrecision, PetPolicy, PetRequirement, RoomType, SourceType, TitleOrigin, TransportMode,
)

class Requirementgroundtruthrecordexpected(StrictModel):
    rent_budget_min: int | None = Field(default=None, ge=0)
    rent_budget_max: int | None = Field(ge=0)
    total_monthly_budget_max: int | None = Field(ge=0)
    room_type: RoomType | None
    pet_requirement: PetRequirement | None
    commute_max_minutes: int | None = Field(ge=0)
    commute_is_hard_constraint: bool
    transport_mode: TransportMode | None
    destination: str | None
    preferred_areas: list[str]
    must_have: list[str]
    nice_to_have: list[str]
    missing_required_fields: list[str]
    clarification_questions: list[str]

class Samplelistingsrecordlocation(StrictModel):
    city: str
    district: str
    address: str | None
    latitude: float | None
    longitude: float | None
    location_precision: LocationPrecision

class Scoringconfigconfigscorerange(StrictModel):
    min: int
    max: int

class Agentenvelopeexampleconfigresult(StrictModel):
    requirement_id: str
    raw_input: str
    rent_budget_max: int | None = Field(ge=0)
    total_monthly_budget_max: int | None = Field(ge=0)
    room_type: RoomType | None
    pet_requirement: PetRequirement | None
    commute_max_minutes: int | None = Field(ge=0)
    commute_is_hard_constraint: bool
    transport_mode: TransportMode | None
    destination: str | None
    must_have: list[str]
    nice_to_have: list[str]
    missing_required_fields: list[str]
    clarification_questions: list[str]

class Expectedresultsrecordexpectedrequirement(StrictModel):
    rent_budget_max: int | None = Field(ge=0)
    pet_requirement: PetRequirement | None

class Sharedstateexampleconfigrequirement(StrictModel):
    requirement_id: str
    raw_input: str
    rent_budget_max: int | None = Field(ge=0)
    total_monthly_budget_max: int | None = Field(ge=0)
    room_type: RoomType | None
    pet_requirement: PetRequirement | None
    commute_max_minutes: int | None = Field(ge=0)
    commute_is_hard_constraint: bool
    transport_mode: TransportMode | None
    destination: str | None
    must_have: list[str]
    nice_to_have: list[str]
    missing_required_fields: list[str]
    clarification_questions: list[str]

class Sharedstateexampleconfiglistingsitem(StrictModel):
    listing_id: str
    source_id: str | None = None
    source_record_id: str | None
    title: str
    title_origin: TitleOrigin = "unknown"
    source_type: SourceType
    source_name: str
    source_url: str | None
    source_date: str
    availability_status: AvailabilityStatus
    location: Sharedstateexampleconfiglistingsitemlocation
    rent: int | None = Field(ge=0)
    management_fee: int | None = Field(ge=0)
    deposit: int | None = Field(ge=0)
    size_ping: float | None = Field(ge=0)
    room_type: RoomType
    pet_policy: PetPolicy
    equipment: list[str]
    electricity_fee: int | None = Field(ge=0)
    water_fee: int | None = Field(ge=0)
    raw_text: str | None
    missing_fields: list[str]

class Sharedstateexampleconfiglistingsitemlocation(StrictModel):
    city: str
    district: str
    address: str | None
    latitude: float | None
    longitude: float | None
    location_precision: LocationPrecision
