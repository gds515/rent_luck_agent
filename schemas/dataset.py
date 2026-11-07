"""定義 E3 資料版本與建庫驗收設定，與 Agent 的輸入輸出模型分開管理。"""
from typing import Literal

from pydantic import Field

from .base import StrictModel
from .requirement import Requirement


class DiscoveryBuildCheck(StrictModel):
    name: str = Field(min_length=1)
    requirement: Requirement
    expected_count: int = Field(ge=0)
    expected_status: Literal["completed", "partial", "needs_input"] = "completed"
    expected_ids: list[str] | None = None


class DatasetProfile(StrictModel):
    data_version: str = Field(min_length=1)
    input_format: Literal["json", "raw_csv", "clean_csv"]
    input_file: str = Field(min_length=1)
    input_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    sources_file: str = Field(min_length=1)
    sources_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected_count: int = Field(gt=0)
    expected_content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    discovery_checks: list[DiscoveryBuildCheck] = Field(min_length=1)


class DatasetManifest(StrictModel):
    manifest_version: Literal[1]
    datasets: dict[str, DatasetProfile] = Field(min_length=1)
