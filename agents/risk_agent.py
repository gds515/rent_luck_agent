"""E5 歷史價格異常檢查；其他文字矛盾與缺漏規則仍待擴充。"""
from pathlib import Path
from typing import TYPE_CHECKING

from schemas.common import AgentEnvelope
from schemas.listing import Listing
from schemas.risk import PriceAnomalyPolicy, RiskResult
from tools.risk_rules import DEFAULT_MARKET_PATH, assess_price, load_market_references

if TYPE_CHECKING:
    from graph.state import RentalState


def analyze_risks(
    listings: list[Listing | dict], *, execution_id: str, requirement_version: int,
    market_reference_path: Path | str = DEFAULT_MARKET_PATH,
    policy: PriceAnomalyPolicy | None = None,
) -> AgentEnvelope:
    envelope = AgentEnvelope(
        execution_id=execution_id, requirement_version=requirement_version,
        agent="risk", status="completed", result={"risk_results": [], "scope": "historical_price_only"},
    )
    try:
        candidates = [Listing.model_validate(item) for item in listings]
        references = load_market_references(market_reference_path) if candidates else []
        results = [assess_price(item, references, policy) for item in candidates]
        envelope.result["risk_results"] = [result.model_dump(mode="json") for result in results]
        envelope.missing_fields = [
            f"{result.listing_id}.{finding.field}" for result in results
            for finding in result.findings if finding.type == "needs_confirmation"
        ]
        if envelope.missing_fields:
            envelope.status = "partial"
    except (OSError, ValueError) as error:
        envelope.status = "failed"
        envelope.errors = [f"行情價格檢查失敗：{error}"]
    return envelope


def risk_node(
    state: "RentalState", *, market_reference_path: Path | str = DEFAULT_MARKET_PATH,
    policy: PriceAnomalyPolicy | None = None,
) -> dict:
    envelope = analyze_risks(
        state.get("listings", []), execution_id=state["execution_id"],
        requirement_version=state["requirement_version"],
        market_reference_path=market_reference_path, policy=policy,
    )
    updates = {
        "current_agent": "risk",
        "risk_results": [RiskResult.model_validate(r) for r in envelope.result["risk_results"]],
        "errors": [*state.get("errors", []), *envelope.errors],
    }
    if envelope.status != "completed":
        updates["workflow_status"] = envelope.status
    if envelope.status != "failed":
        updates["completed_agents"] = list(dict.fromkeys([*state.get("completed_agents", []), "risk"]))
        updates["pending_agents"] = [name for name in state.get("pending_agents", []) if name != "risk"]
    return updates
