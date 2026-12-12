"""One MCP server exposing the five rental analysis tools."""
from __future__ import annotations

import asyncio
import json

from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session
from pydantic import TypeAdapter
from pydantic_core import to_jsonable_python

from graph.state import RentalState
from schemas.cost_commute import CommuteResult

_state_adapter = TypeAdapter(RentalState)


def create_server(db_path):
    """Create one server per workflow; configuration stays in the host process."""
    server = FastMCP("Rent Luck tools")

    async def run_node(node, state, **kwargs):
        result = await asyncio.to_thread(node, _state_adapter.validate_python(state), **kwargs)
        return to_jsonable_python(result)

    @server.tool()
    async def search_listings(state: dict) -> dict:
        """Search and filter the SQLite rental listings."""
        from graph.workflow import discovery_node
        return await run_node(discovery_node, state, db_path=db_path)

    @server.tool()
    async def get_commute_time(arguments: dict) -> dict:
        """Query Google Routes using the existing commute tool."""
        from tools.routes_tool import query_commute
        errors = []
        result = await asyncio.to_thread(query_commute, **arguments, errors=errors)
        return {"result": result.model_dump(mode="json"), "errors": errors}

    def route_query(listing_id, *, errors=None, **kwargs):
        response = call_tool(server, "get_commute_time", {"arguments": {"listing_id": listing_id, **kwargs}})
        if errors is not None:
            errors.extend(response["errors"])
        return CommuteResult.model_validate(response["result"])

    @server.tool()
    async def calculate_rental_cost(state: dict) -> dict:
        """Calculate rental costs and coordinate the commute queries."""
        from graph.workflow import cost_node
        return await run_node(cost_node, state, route_query=route_query)

    @server.tool()
    async def check_rental_risk(state: dict) -> dict:
        """Check rental information and historical price risks."""
        from graph.workflow import risk_node
        return await run_node(risk_node, state)

    @server.tool()
    async def calculate_mcda_score(state: dict) -> dict:
        """Apply existing MCDA scoring and comparison rules."""
        from graph.workflow import comparison_node
        return await run_node(comparison_node, state)

    return server


async def call_tool_async(server, name: str, arguments: dict) -> dict:
    async with create_connected_server_and_client_session(server) as session:
        result = await session.call_tool(name, arguments)
        if result.isError:
            raise RuntimeError(f"MCP tool {name} failed: {result.content}")
        if result.structuredContent is not None:
            return result.structuredContent
        text_parts = [part.text for part in result.content if part.type == "text"]
        if len(text_parts) != 1:
            raise RuntimeError(f"MCP tool {name} returned no JSON result")
        return json.loads(text_parts[0])


def call_tool(server, name: str, arguments: dict) -> dict:
    """Call from synchronous agent worker threads."""
    return asyncio.run(call_tool_async(server, name, arguments))


if __name__ == "__main__":
    from services.database import DEFAULT_DB_PATH
    create_server(DEFAULT_DB_PATH).run(transport="stdio")
