import pytest
from tools.scoring import normalize_cost, normalize_commute, calculate_mcda_score
from schemas.comparison import DimensionScores

def test_cost_normalization():
    # 支出剛好等於預算
    assert normalize_cost(20000, 20000) == 70.0
    # 支出極低（達到滿分 100）
    assert normalize_cost(10000, 20000) == 100.0
    # 未知費用必須保留 None
    assert normalize_cost(None, 20000) is None

def test_commute_normalization():
    assert normalize_commute(0) == 100.0
    assert normalize_commute(20) == 50.0
    assert normalize_commute(None) is None

def test_mcda_score_null_handling():
    # 任一維度缺少資料時，總分必須是 None，不能擅自算成 0 分
    scores = DimensionScores(cost=80.0, commute=None, preferences=90.0, information_quality=80.0)
    assert calculate_mcda_score(scores) is None

def test_mcda_score_complete():
    scores = DimensionScores(cost=80.0, commute=50.0, preferences=90.0, information_quality=80.0)
    # 0.35*80 + 0.30*50 + 0.20*90 + 0.15*80 = 28 + 15 + 18 + 12 = 73.0
    assert calculate_mcda_score(scores) == 73.0
