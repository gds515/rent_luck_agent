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
