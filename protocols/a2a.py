"""Supervisor-to-specialist A2A delegation over an in-process ASGI transport."""
from __future__ import annotations

import asyncio
from uuid import uuid4

import httpx
from a2a.client import A2AClient
from a2a.server.agent_execution import AgentExecutor
from a2a.server.apps import A2AStarletteApplication
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
from a2a.types import (AgentCapabilities, AgentCard, AgentSkill, DataPart, Message,
                       MessageSendConfiguration, MessageSendParams, Part, Role,
                       SendMessageRequest, SendMessageSuccessResponse, Task, TaskState)
from a2a.utils import new_task
from pydantic_core import to_jsonable_python

from protocols.mcp_server import _state_adapter, call_tool_async, create_server

TOOLS = {"discovery": "search_listings", "cost_commute": "calculate_rental_cost",
         "risk": "check_rental_risk", "comparison": "calculate_mcda_score"}
AGENT_NAMES = ("requirement", "discovery", "cost_commute", "risk", "comparison")


class SpecialistExecutor(AgentExecutor):
    def __init__(self, name, server, extractor):
        self.name, self.server, self.extractor = name, server, extractor

    async def execute(self, context, event_queue):
        message = context.message
        task = new_task(message)
        await event_queue.enqueue_event(task)
        updater = TaskUpdater(event_queue, task.id, task.context_id)
        await updater.start_work()
        try:
            data = next(part.root.data for part in message.parts if isinstance(part.root, DataPart))
            state = _state_adapter.validate_python(data["state"])
            if self.name == "requirement":
                from graph.workflow import requirement_node
                update = await asyncio.to_thread(requirement_node, state, extractor=self.extractor)
                update = to_jsonable_python(update)
            else:
                update = await call_tool_async(self.server, TOOLS[self.name], {"state": data["state"]})
            await updater.add_artifact([Part(root=DataPart(data={"update": update}))], name=f"{self.name}_result")
            await updater.complete()
        except Exception as exc:
            await updater.failed(message=updater.new_agent_message(parts=[], metadata={"error": str(exc)}))

    async def cancel(self, context, event_queue):
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)
        await updater.cancel()


class SupervisorProtocol:
    def __init__(self, db_path, extractor=None):
        self.server = create_server(db_path)
        self.apps = {}
        for name in AGENT_NAMES:
            skill = AgentSkill(id=name, name=name, description=f"Rental {name} analysis", tags=["rental"])
            card = AgentCard(name=name, description=f"Rent Luck {name} specialist", url="http://agent.local/",
                             version="1.0", capabilities=AgentCapabilities(), skills=[skill],
                             defaultInputModes=["application/json"], defaultOutputModes=["application/json"])
            handler = DefaultRequestHandler(agent_executor=SpecialistExecutor(name, self.server, extractor),
                                            task_store=InMemoryTaskStore())
            self.apps[name] = A2AStarletteApplication(agent_card=card, http_handler=handler).build()

    async def _delegate(self, name, state):
        transport = httpx.ASGITransport(app=self.apps[name])
        async with httpx.AsyncClient(transport=transport, base_url="http://agent.local") as http:
            card_response = await http.get("/.well-known/agent-card.json")
            card_response.raise_for_status()
            card = AgentCard.model_validate(card_response.json())
            if not any(skill.id == name for skill in card.skills):
                raise RuntimeError(f"A2A agent does not advertise {name}")
            client = A2AClient(http, agent_card=card)
            message = Message(role=Role.user, messageId=str(uuid4()), contextId=state["execution_id"],
                              parts=[Part(root=DataPart(data={"state": to_jsonable_python(state)}))])
            request = SendMessageRequest(id=str(uuid4()), params=MessageSendParams(
                message=message, configuration=MessageSendConfiguration(blocking=True)))
            response = (await client.send_message(request)).root
            if not isinstance(response, SendMessageSuccessResponse) or not isinstance(response.result, Task):
                raise RuntimeError(f"A2A {name} returned an invalid response: {response}")
            task = response.result
            if task.status.state != TaskState.completed or not task.artifacts:
                raise RuntimeError(f"A2A {name} task ended with status {task.status}")
            data = next(part.root.data for artifact in task.artifacts for part in artifact.parts
                        if isinstance(part.root, DataPart))
            return _state_adapter.validate_python(data["update"])

    def delegate(self, name, state):
        try:
            return asyncio.run(self._delegate(name, state))
        except Exception as exc:
            error = f"{name} A2A delegation failed: {exc}"
            if name in ("cost_commute", "risk"):
                prefix = "cost" if name == "cost_commute" else "risk"
                empty = {"cost_results": [], "commute_results": []} if name == "cost_commute" else {"risk_results": []}
                return {**empty, f"{prefix}_errors": [error], f"{prefix}_status": {name: "failed"}}
            return {"current_agent": name, "agent_statuses": {**state.get("agent_statuses", {}), name: "failed"},
                    "errors": [*state.get("errors", []), error],
                    "workflow_status": "partial" if name == "comparison" else "failed"}
