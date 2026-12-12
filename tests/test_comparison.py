import pytest
from tools.scoring import normalize_cost, normalize_commute, calculate_mcda_score
from schemas.comparison import DimensionScores
from schemas.listing import Listing
from schemas.requirement import Requirement
from tools.scoring import score_preferences

def test_information_completeness_counts_known_values_without_double_penalty():
    from tools.scoring import score_information_completeness
    from agents.comparison_agent import run_comparison
    from schemas.risk import RiskFinding, RiskResult
    listing = Listing(listing_id="L", title="房源", source_type="open_dataset", source_name="test",
                      rent=10000, management_fee=0, room_type="independent_studio", size_ping=8,
                      pet_policy="allowed", equipment=["bed"], missing_fields=["equipment", "water_fee"])
    assert score_information_completeness(listing) == 55.0
    more_complete = listing.model_copy(update={"deposit": 20000})
    assert score_information_completeness(more_complete) == 65.0
    missing = RiskFinding(type="missing_information", severity="medium", field="water_fee", message="水費未提供")
    contradiction = RiskFinding(type="inconsistency", severity="high", field="rent", message="租金資訊矛盾")
    risk = RiskResult(listing_id="L", risk_level="high", risk_score=5, findings=[missing, contradiction])
    result = run_comparison([listing], risk_results=[risk]).results[0]
    assert result.scores.information_quality == 55.0
    assert any("租金資訊矛盾" in message for message in result.disadvantages)

def test_cost_normalization_linear():
    budget = 20000.0
    assert normalize_cost(20000, budget) == 60.0
    assert normalize_cost(10000, budget) == 80.0
    assert normalize_cost(0, budget) == 100.0
    assert normalize_cost(25000, budget) == 0.0
    assert normalize_cost(None, budget) is None

def test_commute_normalization_10min_intervals():
    # 0 ~ 10 分鐘
    assert normalize_commute(0) == 100.0
    assert normalize_commute(10) == 90.0
    # 10 ~ 20 分鐘
    assert normalize_commute(20) == 75.0
    # 20 ~ 30 分鐘
    assert normalize_commute(30) == 50.0
    # 30 ~ 40 分鐘
    assert normalize_commute(40) == 20.0
    # 40 ~ 50 分鐘
    assert normalize_commute(50) == 0.0
    assert normalize_commute(60) == 0.0
    # 未知資料
    assert normalize_commute(None) is None

def test_mcda_null_handling():
    scores = DimensionScores(cost=80.0, commute=None, preferences=90.0, information_quality=80.0)
    assert calculate_mcda_score(scores) is None

def test_mcda_complete_score():
    scores = DimensionScores(cost=80.0, commute=75.0, preferences=80.0, information_quality=80.0)
    # 0.35*80 + 0.30*75 + 0.20*80 + 0.15*80 = 28 + 22.5 + 16 + 12 = 78.5
    assert calculate_mcda_score(scores) == 78.5


def test_personal_preferences_include_size_equipment_and_pet():
    req = Requirement(requirement_id="R", raw_input="", nice_to_have=["空間大", "washing_machine", "pets_allowed"])
    listing = Listing(listing_id="L", title="房源", source_type="open_dataset", source_name="test",
                      size_ping=8, equipment=["washing_machine"], pet_policy="not_allowed")
    score, matched, unmatched, unknown = score_preferences(listing, req)
    assert score == 60.0  # 空間 80、洗衣機 100、寵物明確不允許 0
    assert len(matched) == 2 and len(unmatched) == 1 and not unknown
    allowed = listing.model_copy(update={"pet_policy": "allowed"})
    assert score_preferences(allowed, req)[0] == pytest.approx(93.33)


def test_unlisted_equipment_and_unknown_pet_are_not_treated_as_absent():
    req = Requirement(requirement_id="R", raw_input="", nice_to_have=["washing_machine", "cats_allowed"])
    listing = Listing(listing_id="L", title="房源", source_type="open_dataset", source_name="test")
    score, _, _, unknown = score_preferences(listing, req)
    assert score is None
    assert len(unknown) == 2


def test_unsupported_preference_is_not_silently_dropped():
    req = Requirement(requirement_id="R", raw_input="", nice_to_have=["可以申請租金補貼"])
    listing = Listing(listing_id="L", title="房源", source_type="open_dataset", source_name="test", size_ping=10)
    score, _, _, unknown = score_preferences(listing, req)
    assert score is None and "租金補貼" in unknown[0]
