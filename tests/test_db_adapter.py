"""E6 整合測試：驗證 SQLite 房源讀取與三色燈號評分邏輯。"""
import pytest
from schemas.comparison import ListingCategory, HardConstraintStatus, ScoringWeights
from tools.db_adapter import fetch_evaluated_listings_from_db


def test_db_adapter_null_defense_without_commute():
    """驗證在無通勤時間輸入時，所有具備有效預算的房源應全部觸發 Null Defense 歸入待確認（黃燈）。"""
    results = fetch_evaluated_listings_from_db(
        city="臺北市",
        district="文山區",
        budget=20000.0,
        simulated_commute_min=None,
    )
    assert len(results) > 0
    for r in results:
        # 若未超出預算且缺少通勤，必須歸入 needs_confirmation
        if r["rent"] is not None and r["rent"] <= 20000:
            assert r["category"] == ListingCategory.NEEDS_CONFIRMATION.value
            assert r["mcda_score"] is None
            assert any("通勤時間" in c for c in r["pending_checks"])


def test_db_adapter_with_simulated_commute():
    """驗證當模擬注入通勤時間時，資料齊全者應成功評分並產生推薦（綠燈）。"""
    results = fetch_evaluated_listings_from_db(
        city="臺北市",
        district="文山區",
        budget=20000.0,
        simulated_commute_min=20,
    )
    assert len(results) > 0
    rec_items = [r for r in results if r["category"] == ListingCategory.RECOMMENDED.value]
    assert len(rec_items) > 0
    for r in rec_items:
        assert r["mcda_score"] is not None
        assert 0.0 <= r["mcda_score"] <= 100.0
        assert r["rent"] <= 20000


def test_db_adapter_budget_filtering():
    """驗證超低預算時的篩選與邊界行為。"""
    results = fetch_evaluated_listings_from_db(
        city="臺北市",
        district="文山區",
        budget=5000.0,
        simulated_commute_min=20,
    )
    # 租金低於 5000 的筆數極少或沒有，但函式必須穩定回傳 list 且不拋出例外
    assert isinstance(results, list)
