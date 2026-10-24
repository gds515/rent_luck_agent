import pytest
from tools.scoring import normalize_cost, normalize_commute, calculate_mcda_score
from schemas.comparison import DimensionScores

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
