    builder = StateGraph(RentalState)
    builder.add_node("start", start)
    builder.add_node("requirement", partial(requirement_node, extractor=extractor))
    builder.add_node("discovery", partial(discovery_node, db_path=db_path))
    builder.add_node("cost_commute", cost_node)
    builder.add_node("risk", partial(risk_node, market_reference_path=market_reference_path, policy=policy))
    builder.add_node("comparison", comparison_node)
    builder.add_node("finish", finish)
    builder.add_edge(START, "start")
    builder.add_edge("start", "requirement")
    builder.add_conditional_edges("requirement", route_requirement, {"discovery": "discovery", "finish": "finish"})
    builder.add_conditional_edges("discovery", route_discovery, ["cost_commute", "risk", "finish"])
    builder.add_edge(["cost_commute", "risk"], "comparison")
    builder.add_edge("comparison", "finish")
    builder.add_edge("finish", END)
    return builder.compile()


def build_database_graph(
    *, db_path: Path | str, market_reference_path: Path | str = DEFAULT_MARKET_PATH,
    policy: PriceAnomalyPolicy | None = None, limit: int = 10,
):
    """串接實際 E3 與 E5；E2 須由呼叫端提供需求，E4/E6 尚未完成。"""
    from agents.discovery_agent import discovery_node as sqlite_discovery_node

    def database_start(state):
        updates = start(state, structured=True)
        updates.update(listings=[], risk_results=[], clarification_questions=[])
        return updates

    def structured_requirement(state):
        try:
            requirement = Requirement.model_validate(state.get("requirement"))
        except ValueError as error:
            return {
                "current_agent": "requirement", "workflow_status": "needs_input",
                "clarification_questions": ["請先提供符合 Requirement 格式的結構化租屋需求。"],
                "errors": [*state.get("errors", []), str(error)],
            }
        if requirement.missing_required_fields:
            return {
                "requirement": requirement, "current_agent": "requirement",
                "workflow_status": "needs_input",
                "clarification_questions": requirement.clarification_questions or ["請補齊租屋必要需求。"],
            }
        return {
            "requirement": requirement, "current_agent": "requirement",
            "completed_agents": ["requirement"],
            "pending_agents": ["discovery", "cost_commute", "risk", "comparison"],
        }

    def discover(state):
        updates = sqlite_discovery_node(state, db_path=db_path, limit=limit)
        if updates.get("workflow_status") not in ("failed", "needs_input"):
            updates["completed_agents"] = [*state.get("completed_agents", []), "discovery"]
            updates["pending_agents"] = [name for name in state["pending_agents"] if name != "discovery"]
        return updates

    def historical_risk(state):
        envelope = risk_agent.analyze_risks(
            state.get("listings", []), execution_id=state["execution_id"],
            requirement_version=state["requirement_version"],
            market_reference_path=market_reference_path, policy=policy,
        )
        updates = {
            "risk_results": [RiskResult.model_validate(r) for r in envelope.result["risk_results"]],
            "current_agent": "risk",
            "errors": [*state.get("errors", []), *envelope.errors],
            "risk_errors": envelope.errors,
            "risk_status": {"risk": envelope.status},
        }
        if envelope.status != "completed":
            updates["workflow_status"] = envelope.status
        if envelope.status != "failed":
            updates["completed_agents"] = list(dict.fromkeys([*state.get("completed_agents", []), "risk"]))
            updates["pending_agents"] = [name for name in state.get("pending_agents", []) if name != "risk"]
        return updates

    def finish(state):
        return {
            "current_agent": "supervisor",
            "workflow_status": state["workflow_status"] if state["workflow_status"] in (
                "failed", "needs_input",
            ) else "partial",
        }

    def proceed(state):
        return "supervisor_finish" if state["workflow_status"] in ("failed", "needs_input") else "continue"

    builder = StateGraph(RentalState)
    builder.add_node("supervisor_start", database_start)
    builder.add_node("requirement", structured_requirement)
    builder.add_node("discovery", discover)
    builder.add_node("risk", historical_risk)
    builder.add_node("supervisor_finish", finish)
    builder.add_edge(START, "supervisor_start")
    builder.add_edge("supervisor_start", "requirement")
    builder.add_conditional_edges("requirement", proceed, {
        "continue": "discovery", "supervisor_finish": "supervisor_finish",
    })
    builder.add_conditional_edges("discovery", proceed, {
        "continue": "risk", "supervisor_finish": "supervisor_finish",
    })
    builder.add_edge("risk", "supervisor_finish")
    builder.add_edge("supervisor_finish", END)
    return builder.compile()


if __name__ == "__main__":
    graph = build_graph()

    initial_state: RentalState = {
        "execution_id": "RUN001",
        "requirement_version": 1,
        "raw_input": "我想找政大附近月租10000元以下的套房",
    }

    result = graph.invoke(initial_state)

    print("Execution ID:", result["execution_id"])
    print("Workflow Status:", result["workflow_status"])
    print("Requirement:", result["requirement"])
    print("Listing Count:", len(result["listings"]))
    print("Completed:", result["completed_agents"])
    print("Pending:", result["pending_agents"])