"""集中定義房源與來源資料模型，各 Agent 統一沿用此處的欄位規格。"""
from __future__ import annotations
from typing import Any, Literal
from pydantic import Field, model_validator
from .base import StrictModel, AvailabilityStatus, PetPolicy, RoomType, SourceType, TitleOrigin
from .nested import *

class MarketReferenceRecord(StrictModel):
    reference_id: str
    city: str = "臺北市"
    district: str
    room_type: RoomType
    # 舊資料未提供下限時視為未分組，E5 不用它判定價格異常。
    size_min: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    size_max: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    sample_size: int = Field(ge=0)
    median_rent: float | None = Field(ge=0, allow_inf_nan=False)
    median_rent_per_ping: float | None = Field(ge=0, allow_inf_nan=False)
    period: str
    source_id: str
    notes: str

    @model_validator(mode="after")
    def validate_size_range(self):
        if self.size_max is not None and (
            self.size_min is None or self.size_max <= self.size_min
        ):
            raise ValueError("坪數區間須提供下限，且上限必須大於下限")
        if self.sample_size == 0 and (
            self.median_rent is not None or self.median_rent_per_ping is not None
        ):
            raise ValueError("沒有樣本時不可填入租金中位數")
        return self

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
    rent: int | None = Field(ge=0) # None 表示未知；已知金額須大於等於 0。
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


class ListingLocationHint(StrictModel):
    """由約略座標推估的展示資訊；不回填 Listing.location.address。"""
    listing_id: str
    approximate_address: str | None
    road_distance_m: int | None = Field(ge=0)
