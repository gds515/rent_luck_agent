"""One strict, common Pydantic validation policy for the project."""
from typing import Literal
from pydantic import BaseModel, ConfigDict

class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)

# Shared allowed values; fixture and agent models must both use these.
AgentName = Literal["supervisor", "requirement", "discovery", "cost_commute", "risk", "comparison"]
AgentStatus = Literal["completed", "partial", "needs_input", "failed"]
WorkflowStatus = Literal["running", "completed", "partial", "needs_input", "failed"]

PetRequirement = Literal["cats_allowed", "pets_allowed", "none", "unknown"]
TransportMode = Literal["transit", "walk", "drive", "bicycle", "scooter"]
RoomType = Literal[
    "independent_studio",
    "shared_suite",
    "private_room_shared_bathroom",  # 雅房：獨立臥室、共用衛浴。
    "entire_home",
    "other",
    "unknown",
]

SourceType = Literal["open_dataset", "synthetic"]
TitleOrigin = Literal["original", "generated", "unknown"]
AvailabilityStatus = Literal["unknown", "confirmed_available", "confirmed_unavailable"]
PetPolicy = Literal["allowed", "not_allowed", "negotiable", "unknown"]
LocationPrecision = Literal["exact", "approximate", "street", "district", "unknown"]

CommuteStatus = Literal["completed", "failed", "not_queried", "no_route", "insufficient_address"]

RiskType = Literal["missing_information", "inconsistency", "needs_confirmation", "price_anomaly", "potential_risk"]
Severity = Literal["low", "medium", "high"]

HardConstraintStatus = Literal["pass", "pending", "fail"]
Category = Literal["recommended", "needs_confirmation", "excluded"]
ScoreDimension = Literal["cost", "commute", "preferences", "information_quality"]
