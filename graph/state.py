
"""
E1 - Shared State for Rent Luck Multi-Agent System.

所有 Agent 共用的 LangGraph State。
Agent 應只回傳自己要更新的欄位，不應覆蓋整個 State。

正式資料模型統一使用 schemas/ 中的 Pydantic Models。
"""

from typing import TypedDict

from schemas.base import AgentName, WorkflowStatus
from schemas.requirement import Requirement
from schemas.listing import Listing
from schemas.cost_commute import CostResult, CommuteResult
from schemas.risk import RiskResult
from schemas.comparison import ComparisonResponse


class RentalState(TypedDict, total=False):
    # E1 - 執行識別
    execution_id: str
    requirement_version: int

    # E1 - 工作流程管理
    workflow_status: WorkflowStatus
    current_agent: AgentName | None
    completed_agents: list[AgentName]
    pending_agents: list[AgentName]
    errors: list[str]

    # 使用者原始輸入
    raw_input: str

    # E2 - Requirement Agent
    requirement: Requirement | None
    clarification_questions: list[str]

    # E3 - Discovery Agent
    listings: list[Listing]
    requested_roads: list[str]
    road_matches: dict[str, str]

    # E4 - Cost & Commute Agent
    cost_results: list[CostResult]
    commute_results: list[CommuteResult]
    route_deferred_count: int

    # E5 - Risk Agent
    risk_results: list[RiskResult]
    risk_rules_only_count: int

    # E6 - Comparison Agent
    comparison_result: ComparisonResponse | None
    agent_statuses: dict[str, str]
    cost_status: dict[str, str]
    risk_status: dict[str, str]
    cost_errors: list[str]
    risk_errors: list[str]
    decision_report: dict
    discovery_pending: dict[str, list[str]]
