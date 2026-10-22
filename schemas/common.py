"""Typed data contracts; centralized, do not redefine fields in agents."""
from __future__ import annotations
from typing import Any, Literal
from pydantic import Field, model_validator
from .base import StrictModel, AgentName, AgentStatus, Category, WorkflowStatus
from .nested import *

class AgentEnvelopeExampleConfig(StrictModel):
    execution_id: str
    requirement_version: int = Field(ge=1)
    agent: AgentName
    status: AgentStatus
    listing_id: str | None
    result: Agentenvelopeexampleconfigresult
    missing_fields: list[str]
    errors: list[str]

class E2eCasesRecord(StrictModel):
    case_id: str
    raw_input: str
    fixture_listing_ids: list[str]
    expected_category_by_listing: dict[str, Category]
    is_synthetic: bool

class EvaluationReportConfig(StrictModel):
    report_id: str
    generated_at: str | None
    run_count: int = Field(ge=0)
    requirement_accuracy: float | None = Field(ge=0, le=1)
    hard_constraint_accuracy: float | None = Field(ge=0, le=1)
    cost_accuracy: float | None = Field(ge=0, le=1)
    notes: str

class ExpectedResultsRecord(StrictModel):
    case_id: str
    expected_requirement: Expectedresultsrecordexpectedrequirement
    expected_categories: dict[str, Category]
    should_generate_fabricated_commute: bool

class SharedStateExampleConfig(StrictModel):
    execution_id: str
    requirement_version: int = Field(ge=1)
    workflow_status: WorkflowStatus
    current_agent: AgentName | None
    requirement: Sharedstateexampleconfigrequirement
    listings: list[Sharedstateexampleconfiglistingsitem]
    cost_results: list[dict[str, Any]]
    risk_results: list[dict[str, Any]]
    comparison_result: dict[str, Any] | None
    completed_agents: list[AgentName]
    pending_agents: list[AgentName]
    clarification_questions: list[str]
    errors: list[str]


class AgentEnvelope(StrictModel):
    execution_id: str
    requirement_version: int = Field(ge=1)
    agent: AgentName
    status: AgentStatus
    listing_id: str | None = None
    result: dict[str, Any] | None = None
    missing_fields: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class AgentInput(StrictModel):
    execution_id: str
    requirement_version: int = Field(ge=1)
    listing_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
