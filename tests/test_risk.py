    data = json.loads(SAMPLE_LISTINGS.read_text(encoding="utf-8"))
    return [Listing.model_validate(item) for item in data]


def test_risk_node_reads_listing_models_and_returns_only_risk_results():
    listings = _listing_models()
    output = risk_node({"listings": listings})
    assert set(output) == {"risk_results"}          # 只更新自己負責的欄位
    results = output["risk_results"]
    assert [r.listing_id for r in results] == [x.listing_id for x in listings]
    assert all(isinstance(r, RiskResult) for r in results)


def test_risk_node_without_listings():
    assert risk_node({}) == {"risk_results": []}


def test_risk_node_runs_in_parallel_with_cost_in_langgraph():
    """用 E1 的 RentalState 建一個小流程，Risk 與假的 Cost 節點同時執行。"""
    from langgraph.graph import END, START, StateGraph

    from graph.state import RentalState

    def fake_cost_node(state):
        return {"cost_results": []}

    builder = StateGraph(RentalState)
    builder.add_node("cost_commute", fake_cost_node)
    builder.add_node("risk", risk_node)
    builder.add_edge(START, "cost_commute")
    builder.add_edge(START, "risk")
    builder.add_edge("cost_commute", END)
    builder.add_edge("risk", END)

    listings = _listing_models()
    result = builder.compile().invoke({"listings": listings})
    assert len(result["risk_results"]) == len(listings)


# ---------------------------------------------------------------------------
# E3 歷史租金行情檢查（合成案例，不代表門檻已完成市場校準）
# ---------------------------------------------------------------------------
def reference(**changes):
    data = {
        "reference_id": "REF", "city": "臺北市", "district": "文山區",
        "room_type": "independent_studio", "size_min": 6, "size_max": 9,
        "sample_size": 30, "median_rent": 10000, "median_rent_per_ping": 1400,
        "period": "2026-09", "source_id": "SOURCE", "notes": "合成測試行情",
    }
    data.update(changes)
    return MarketReferenceRecord.model_validate(data)


@pytest.mark.parametrize("rent, anomalous", [
    (10000, False), (5000, True), (17000, True),
    (6000, False), (16000, False), (5999, True), (16001, True),
])
def test_price_thresholds_and_evidence(rent, anomalous):
    result = assess_price(listing(rent=rent), [reference()])
    assert bool(result.findings) == anomalous
    if anomalous:
        finding = result.findings[0]
        assert finding.type == "price_anomaly"
        assert "reference_id=REF" in finding.evidence
        assert "sample_size=30" in finding.evidence
        assert f"rent={rent}" in finding.evidence
        assert result.verification_questions


@pytest.mark.parametrize("listing_changes, reference_changes", [
    ({"size_ping": None}, {}), ({"size_ping": 0}, {}), ({"rent": None}, {}),
    ({"rent": 0}, {}), ({"location": None}, {}), ({"source_date": None}, {}),
    ({"source_date": "2026-10"}, {}), ({"source_id": "OTHER"}, {}),
    ({"room_type": "shared_suite"}, {}), ({"size_ping": 9}, {}),
    ({}, {"sample_size": 19}), ({}, {"median_rent": None}),
    ({}, {"size_min": None, "size_max": None}), ({}, {"city": "新北市"}),
    ({"size_ping": float("inf")}, {}), ({"source_type": "synthetic"}, {}),
])
def test_insufficient_or_mismatched_data_needs_confirmation(listing_changes, reference_changes):
    changes = {"rent": 1000, **listing_changes}
    result = assess_price(listing(**changes), [reference(**reference_changes)])
    assert [f.type for f in result.findings] == ["needs_confirmation"]


def test_custom_policy_and_open_upper_boundary():
    policy = PriceAnomalyPolicy(min_sample_size=40, low_ratio=0.5, high_ratio=2)
    assert assess_price(listing(rent=1000), [reference()], policy).findings[0].type == "needs_confirmation"
    result = assess_price(listing(size_ping=73, rent=5000), [reference(size_min=13, size_max=None)],
                          PriceAnomalyPolicy(low_ratio=0.5))
    assert result.findings == []
    result = assess_price(listing(size_ping=6, rent=10000), [
        reference(reference_id="SMALL", size_min=0, size_max=6, median_rent=20000), reference(),
    ])
    assert result.findings == []


def test_agent_and_state_adapter_preserve_input(tmp_path):
    path = tmp_path / "references.json"
    path.write_text(json.dumps([reference().model_dump()]), encoding="utf-8")
    state = {
        "execution_id": "RUN", "requirement_version": 2,
        "listings": [listing(rent=1000)], "errors": ["既有訊息"],
        "completed_agents": ["requirement", "discovery"], "pending_agents": ["risk", "comparison"],
    }
    before = copy.deepcopy(state)
    updates = risk_node(state, market_reference_path=path)
    assert state == before
    assert set(updates) == {"risk_results"}
    result = updates["risk_results"][0]
    assert any(f.type == "price_anomaly" for f in result.findings)
    assert result.risk_score == sum(
        {"high": 3, "medium": 2, "low": 1}[f.severity] for f in result.findings
    )
    assert len(result.verification_questions) == len(result.findings)
    envelope = analyze_risks([listing(size_ping=None)], execution_id="RUN", requirement_version=2,
                             market_reference_path=path)
    assert envelope.status == "partial"
    assert envelope.missing_fields == ["TEST-1.size_ping"]


@pytest.mark.parametrize("content", [None, "bad json", "{}"])
def test_missing_or_invalid_file_fails_explicitly(tmp_path, content):
    path = tmp_path / "references.json"
    if content is not None:
        path.write_text(content)
    result = analyze_risks([listing()], execution_id="RUN", requirement_version=1,
                           market_reference_path=path)
    assert result.status == "failed"
