"""Exercise the protocol boundaries without calling external services."""
import asyncio

from mcp.shared.memory import create_connected_server_and_client_session

from protocols.a2a import SupervisorProtocol
from protocols.mcp_server import call_tool_async, create_server
from schemas.cost_commute import CommuteResult
from schemas.listing import Listing
from schemas.requirement import Requirement


def test_mcp_discovers_five_tools_and_routes_through_protocol(monkeypatch, tmp_path):
    seen = []

    def query(listing_id, *, mode, errors=None, **kwargs):
        seen.append((listing_id, mode))
        return CommuteResult(listing_id=listing_id, status="completed", mode=mode, duration_minutes=12)

    monkeypatch.setattr("tools.routes_tool.query_commute", query)
    server = create_server(tmp_path / "unused.db")

    async def exercise():
        async with create_connected_server_and_client_session(server) as client:
            tools = await client.list_tools()
        assert {tool.name for tool in tools.tools} == {
            "search_listings", "calculate_rental_cost", "get_commute_time",
            "check_rental_risk", "calculate_mcda_score",
        }
        result = await call_tool_async(server, "get_commute_time", {
            "arguments": {"listing_id": "L1", "mode": "walk"},
        })
        assert result["result"]["duration_minutes"] == 12
        assert result["errors"] == []

    asyncio.run(exercise())
    assert seen == [("L1", "walk")]


def test_a2a_transport_failure_is_reported_in_workflow_state(monkeypatch, tmp_path):
    supervisor = SupervisorProtocol(tmp_path / "unused.db")

    async def fail(*args):
        raise RuntimeError("service unavailable")

    monkeypatch.setattr(supervisor, "_delegate", fail)
    result = supervisor.delegate("risk", {})
    assert result["risk_status"] == {"risk": "failed"}
    assert "service unavailable" in result["risk_errors"][0]


def test_a2a_cost_agent_uses_mcp_commute_tool(monkeypatch, tmp_path):
    modes = []

    def query(listing_id, *, mode, errors=None, **kwargs):
        modes.append(mode)
        return CommuteResult(listing_id=listing_id, status="completed", mode=mode, duration_minutes=12)

    monkeypatch.setattr("tools.routes_tool.query_commute", query)
    supervisor = SupervisorProtocol(tmp_path / "unused.db")
    state = {"execution_id": "run-1", "requirement_version": 1,
             "requirement": Requirement(requirement_id="req-1", raw_input="test"),
             "listings": [Listing(listing_id="L1", title="test", source_type="open_dataset",
                                  source_name="test", rent=9000)]}
    result = supervisor.delegate("cost_commute", state)
    assert result["cost_results"][0].known_monthly_cost == 9000
    assert {item.mode for item in result["commute_results"]} == set(modes)
    assert set(modes) == {"walk", "bicycle", "scooter", "drive", "transit"}
