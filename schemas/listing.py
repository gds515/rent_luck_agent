"""Typed data contracts; centralized, do not redefine fields in agents."""
from __future__ import annotations
from typing import Any, Literal
from pydantic import Field, model_validator
from .base import StrictModel, AvailabilityStatus, PetPolicy, RoomType, SourceType, TitleOrigin
from .nested import *

class MarketReferenceRecord(StrictModel):
    reference_id: str
    district: str
    room_type: RoomType
    sample_size: int = Field(ge=0)
    median_rent: int | None = Field(ge=0)
    median_rent_per_ping: float | None = Field(ge=0)
    period: str
    source_id: str
    notes: str

class SampleListingsRecord(StrictModel):
    listing_id: str
    # 來源資料集的識別碼；舊樣本未提供時仍可驗證。
    source_id: str | None = None
    source_record_id: str | None
    title: str
    title_origin: TitleOrigin = "unknown"
    source_type: SourceType
    source_name: str
    source_url: str | None
    source_date: str
    availability_status: AvailabilityStatus
    location: Samplelistingsrecordlocation
    rent: int | None = Field(ge=0) # None允許未知、ge=0若有金額須大於等於0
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

class SourceMetadataRecord(StrictModel):
    source_id: str
    source_name: str
    source_type: SourceType
    url: str | None
    dataset_period: str
    downloaded_at: str | None
    license: str
    notes: str


class Listing(StrictModel):
    listing_id: str
    source_id: str | None = None
    source_record_id: str | None = None
    title: str
    title_origin: TitleOrigin = "unknown"
    source_type: SourceType
    source_name: str
    source_url: str | None = None
    source_date: str | None = None
    availability_status: AvailabilityStatus = "unknown"
    location: Samplelistingsrecordlocation | None = None
    rent: int | None = Field(default=None, ge=0)
    management_fee: int | None = Field(default=None, ge=0)
    deposit: int | None = Field(default=None, ge=0)
    size_ping: float | None = Field(default=None, ge=0)
    room_type: RoomType = "unknown"
    pet_policy: PetPolicy = "unknown"
    equipment: list[str] = Field(default_factory=list)
    electricity_fee: int | None = Field(default=None, ge=0)
    water_fee: int | None = Field(default=None, ge=0)
    raw_text: str | None = None
    missing_fields: list[str] = Field(default_factory=list)
