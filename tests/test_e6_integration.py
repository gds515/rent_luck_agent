"""E6 Comparison Agent, LangGraph Node 與自然語言解析端對端測試。"""
from agents.comparison_agent import comparison_node
from schemas.comparison import HardConstraintStatus, ListingCategory
from schemas.cost_commute import CommuteResult, CostResult
from schemas.listing import Listing
from schemas.requirement import Requirement
from schemas.risk import RiskFinding, RiskResult
from tools.nl_parser import parse_rental_chat_prompt


def test_nl_parser_multi_turn_follow_up():
    turn1 = parse_rental_chat_prompt("我想找 1.5 萬以內的房子")
    assert turn1["budget_max"] == 15000
    assert "budget" in turn1["confirmed_slots"]
    assert "房型" in turn1["reply"]

    turn2 = parse_rental_chat_prompt("獨立套房，15分鐘內，省錢優先", turn1["confirmed_slots"])
    assert turn2["room_type"] == "independent_studio"
    assert turn2["commute_mins"] == 15
    assert turn2["weights"]["cost"] == 0.50
    assert len(turn2["confirmed_slots"]) == 4


def test_comparison_node_end_to_end_with_null_defense():
    req = Requirement(
        requirement_id="REQ_E6_01",
        raw_input="政大附近 18000 以下獨立套房",
        rent_budget_max=18000,
        room_type="independent_studio",
        commute_max_minutes=25,
        commute_is_hard_constraint=True,
    )

    listings = [
        Listing(
            listing_id="L1",
            source_type="open_dataset", source_name="test_dataset",
            title="指南路精品獨立套房",
            room_type="independent_studio",
            rent=14000,
            size_ping=9.0,
        ),
        Listing(
            listing_id="L2",
            source_type="open_dataset", source_name="test_dataset",
            title="木柵路陽光套房",
            room_type="independent_studio",
            rent=13000,
            size_ping=8.0,
        ),
        Listing(
            listing_id="L3",
            source_type="open_dataset", source_name="test_dataset",
            title="平價分租雅房",
            room_type="private_room_shared_bathroom",
            rent=9000,
            size_ping=5.0,
        ),
    ]

    state = {
        "requirement": req,
        "listings": listings,
        "cost_results": [
            CostResult(listing_id="L1", known_monthly_cost=14500, move_in_funds_known=43000),
            CostResult(listing_id="L2", known_monthly_cost=13000, move_in_funds_known=39000),
            CostResult(listing_id="L3", known_monthly_cost=9000, move_in_funds_known=27000),
        ],
        "commute_results": [
            CommuteResult(listing_id="L1", status="completed", duration_minutes=12, is_approximate=False),
            CommuteResult(listing_id="L3", status="completed", duration_minutes=10, is_approximate=False),
        ],
        "risk_results": [
            RiskResult(
                listing_id="L1",
                risk_level="low", risk_score=1,
                findings=[RiskFinding(type="needs_confirmation", severity="low", field="electricity", message="電費計價未明")],
                verification_questions=["請確認一度電多少錢？"],
            )
        ],
        "completed_agents": ["requirement", "discovery", "cost_commute", "risk"],
        "pending_agents": ["comparison"],
    }

    output = comparison_node(state)
    resp = output["comparison_result"]
    by_id = {r.listing_id: r for r in resp.results}

    assert output["current_agent"] == "comparison"
    assert "comparison" in output["completed_agents"]
    assert by_id["L1"].category == ListingCategory.RECOMMENDED
    assert by_id["L1"].rank == 1
    assert by_id["L2"].category == ListingCategory.NEEDS_CONFIRMATION
    assert by_id["L2"].total_score is None
    assert by_id["L3"].category == ListingCategory.EXCLUDED
    assert by_id["L3"].hard_constraint_status == HardConstraintStatus.FAIL
    assert by_id["L3"].exclusion_reasons == ["房型不符（需求：獨立套房，房源：雅房）"]


def test_exclusion_reasons_are_distinct_from_other_disadvantages():
    from agents.comparison_agent import run_comparison

    requirement = Requirement(requirement_id="R", raw_input="月租至少一萬", rent_budget_min=10000,
                              nice_to_have=["pets_allowed"])
    listing = Listing(listing_id="L", title="測試房源", source_type="open_dataset", source_name="test",
                      rent=8000, size_ping=8, pet_policy="not_allowed")
    result = run_comparison([listing], requirement).results[0]
    assert result.exclusion_reasons == ["月租 NT$8,000 低於租金下限 NT$10,000"]
    assert "不符合偏好：可養寵物" in result.disadvantages


def test_excluded_listing_is_not_shown_in_candidates():
    from pathlib import Path
    from streamlit.testing.v1 import AppTest
    from agents.comparison_agent import run_comparison

    req = Requirement(requirement_id="R", raw_input="月租至少一萬", rent_budget_min=10000)
    listing = Listing(listing_id="L", title="測試房源", source_type="open_dataset", source_name="test", rent=8000)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30)
    app.session_state["lg_result"] = {"comparison_result": run_comparison([listing], req), "listings": [listing]}
    app.run()
    assert not app.exception
    assert not any('class="mag-card"' in m.value for m in app.markdown)


def test_candidate_card_shows_known_facts_and_confirmation_checklist():
    from pathlib import Path
    from streamlit.testing.v1 import AppTest
    from agents.comparison_agent import run_comparison

    req = Requirement(requirement_id="R", raw_input="一萬以內", rent_budget_max=10000)
    listing = Listing(listing_id="L", title="測試房源", source_type="open_dataset", source_name="test",
                      rent=9000, management_fee=0, deposit=18000, equipment=["washing_machine", "refrigerator"],
                      pet_policy="unknown", missing_fields=["equipment", "electricity_fee"])
    internal_message = "行情 MR-2026-10-032 樣本不足或參考租金無效；樣本 2 筆，至少需要 20 筆，請補充行情。"
    risk = RiskResult(listing_id="L", risk_level="medium", risk_score=2,
                      findings=[RiskFinding(type="needs_confirmation", severity="low", field="market_reference", message=internal_message)],
                      verification_questions=["是否可以養貓？", "電費如何計價？每度多少元？", "水費如何計算？", internal_message])
    comparison = run_comparison([listing], req, risk_results=[risk])
    assert comparison.results[0].category == ListingCategory.NEEDS_CONFIRMATION
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30)
    app.session_state["lg_result"] = {"comparison_result": comparison, "listings": [listing], "risk_results": [risk]}
    app.run()
    assert not app.exception
    card = next(m.value for m in app.markdown if 'class="mag-card"' in m.value)
    assert all(value in card for value in ("部分條件待確認", "管理費", "NT$ 0", "NT$ 18,000", "洗衣機", "冰箱", "待確認清單", "未知項目", "向房東詢問", "是否可以養貓？"))
    assert '推薦順位' not in card
    assert card.index("房源資料") < card.index("待確認清單")
    assert "電費如何計價？每度多少元？" in card and "電費如何計算？" not in card
    assert "是否可以養貓？" in card and "是否可以養寵物？有什麼限制？" not in card
    assert card.count("水費如何計算？") == 1
    assert internal_message not in card
    assert risk.findings[0].message == internal_message
    assert '<th scope="row">租屋補助</th><td>未提供</td>' in card
    assert '<span class="check-tag">租屋補助</span>' in card
    assert card.count("是否可以申請租屋補助？") == 1


def test_candidates_are_limited_to_twenty_and_display_limit_is_configurable():
    from pathlib import Path
    from streamlit.testing.v1 import AppTest
    from agents.comparison_agent import run_comparison

    req = Requirement(requirement_id="R", raw_input="一萬以內", rent_budget_max=10000)
    listings = [Listing(listing_id=f"L{i}", title=f"房源{i}", source_type="open_dataset",
                        source_name="test", rent=9000) for i in range(25)]
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30)
    app.session_state["lg_result"] = {"comparison_result": run_comparison(listings, req), "listings": listings}
    app.run()
    assert not app.exception
    assert app.sidebar.selectbox[0].options == ["5", "10", "20"]
    assert len([m for m in app.markdown if 'class="mag-card"' in m.value]) == 20
    assert len(app.multiselect[0].options) == 20
    app.sidebar.selectbox[0].select(5).run()
    assert len([m for m in app.markdown if 'class="mag-card"' in m.value]) == 5


def test_comparison_advice_uses_selected_facts_and_clears_on_selection_change(monkeypatch):
    from pathlib import Path
    from streamlit.testing.v1 import AppTest
    from agents.comparison_agent import run_comparison
    from services.comparison_advice import ComparisonAdvice
    import services.comparison_advice as advice_service

    calls = []
    def fake_advice(requirement, listings):
        calls.append((requirement, listings))
        return ComparisonAdvice(summary="比較建議測試", limitations=["水費未提供"])
    monkeypatch.setattr(advice_service, 'generate_comparison_advice', fake_advice)
    req = Requirement(requirement_id="R", raw_input="一萬以內", rent_budget_max=10000)
    listings = [Listing(listing_id=f"L{i}", title=f"房源{i}", source_type="open_dataset",
                        source_name="test", rent=9000) for i in range(3)]
    costs = [CostResult(listing_id="L0", known_monthly_cost=9000, move_in_funds_known=27000,
                        unknown_cost_items=["water_fee"])]
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30)
    app.session_state["lg_result"] = {"comparison_result": run_comparison(listings, req, cost_results=costs),
                                      "requirement": req, "listings": listings, "cost_results": costs}
    app.run()
    assert not app.exception and app.multiselect[0].max_selections == 3
    assert '分類狀態' not in app.dataframe[0].value.index
    chart = next(m.value for m in app.markdown if 'class="cost-chart"' in m.value)
    assert '選項 1：房源0（L0）' in chart and 'NT$ 9,000' in chart
    assert chart.count('class="cost-chart-row"') == 1  # 沒有費用資料的房源不畫成零元。
    assert not calls
    app.button(key="generate_comparison_advice").click().run()
    assert len(calls) == 1 and len(calls[0][1]) == 3
    assert calls[0][1][0]['known_monthly_cost'] == 9000
    assert calls[0][1][1]['known_monthly_cost'] is None
    assert any('比較建議測試' in m.value for m in app.markdown)
    assert any('水費未提供' in m.value for m in app.markdown)
    app.multiselect[0].set_value(app.multiselect[0].options[:2]).run()
    assert not any('比較建議測試' in m.value for m in app.markdown)


def test_commute_details_show_each_mode_and_unknown_status():
    from pathlib import Path
    from streamlit.testing.v1 import AppTest
    from agents.comparison_agent import run_comparison

    req = Requirement(requirement_id="R", raw_input="月租一萬", rent_budget_max=10000)
    listing = Listing(listing_id="L", title="房源", source_type="open_dataset", source_name="test", rent=9000)
    routes = [CommuteResult(listing_id="L", status="completed", mode="walk", duration_minutes=75, is_approximate=True),
              CommuteResult(listing_id="L", status="completed", mode="bicycle", duration_minutes=12),
              CommuteResult(listing_id="L", status="completed", mode="scooter", duration_minutes=8),
              CommuteResult(listing_id="L", status="no_route", mode="drive"),
              CommuteResult(listing_id="L", status="not_queried", mode="transit")]
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30)
    app.session_state["lg_result"] = {"comparison_result": run_comparison([listing], req, commute_results=routes),
                                      "listings": [listing], "commute_results": routes}
    app.run()
    assert not app.exception
    card = next(m.value for m in app.markdown if 'class="commute-details"' in m.value)
    assert all(text in card for text in ("步行", "腳踏車", "機車", "汽車", "大眾運輸", "約 1 小時 15 分鐘", "12 分鐘", "8 分鐘", "查無路線", "尚未查詢"))
    assert card.index("腳踏車") < card.index("機車") < card.index("汽車")


def test_specified_transport_mode_is_used_for_hard_constraint():
    from agents.comparison_agent import run_comparison
    req = Requirement(requirement_id="R", raw_input="走路15分鐘", transport_mode="walk",
                      commute_max_minutes=15, commute_is_hard_constraint=True)
    listing = Listing(listing_id="L", title="房源", source_type="open_dataset", source_name="test", rent=9000)
    routes = [CommuteResult(listing_id="L", status="completed", mode="walk", duration_minutes=25),
              CommuteResult(listing_id="L", status="completed", mode="drive", duration_minutes=5)]
    item = run_comparison([listing], req, commute_results=routes).results[0]
    assert item.category == ListingCategory.EXCLUDED
    assert any("25" in reason for reason in item.exclusion_reasons)
