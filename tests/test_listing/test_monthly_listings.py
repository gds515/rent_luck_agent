"""E3 多月份資料：月份編號、591 原刊登網址，以及同一物件跨月份只顯示最新一筆。"""
import csv
import json

import pytest

from schemas.listing import Listing
from scripts.clean_listings import MONTHLY_OUTPUT, clean_monthly_listings, read_clean_csv
from scripts.convert_listing_samples import convert_row
from services.database import PROJECT_ROOT, query_listings, upsert_listings

SOURCES = json.loads((PROJECT_ROOT / "data/listings/source_metadata.json").read_text(encoding="utf-8"))


def raw_row(record_id="22433375", **changes):
    return {
        "最大物件編號": record_id, "縣市": "17", "鄉鎮市區": "1709", "租屋平台": "591 租屋網",
        "物件類型": "1", "月租金": "12000", "月管理費": "0", "押金金額": "-", "坪數": "10",
        "常見約略地點_x": "24.99", "常見約略地點_y": "121.55", **changes,
    }


def test_month_sets_ids_source_and_591_url():
    listing = convert_row(raw_row(), "2026-11")
    assert listing["listing_id"] == "OPEN-202611-22433375"
    assert listing["source_id"] == "SRC-OPEN-202611-DEDUP"
    assert listing["source_date"] == "2026-11"
    assert listing["source_url"] == "https://rent.591.com.tw/22433375"
    assert "source_url" not in listing["missing_fields"]


def test_unknown_platform_has_no_url_and_bad_month_fails():
    assert convert_row(raw_row(**{"租屋平台": "其他平台"}), "2026-10")["source_url"] is None
    with pytest.raises(ValueError, match="YYYY-MM"):
        convert_row(raw_row(), "2026-13")


def write_raw(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def test_monthly_cleaning_keeps_one_snapshot_per_month(tmp_path):
    september, october = tmp_path / "09.csv", tmp_path / "10.csv"
    write_raw(september, [raw_row("A"), raw_row("B")])
    write_raw(october, [raw_row("A", **{"月租金": "13000"})])
    output = tmp_path / "clean.csv"
    report = clean_monthly_listings([(september, "2026-09"), (october, "2026-10")], output)
    assert report["output_rows"] == 3
    assert [x["listing_id"] for x in read_clean_csv(output)] == ["OPEN-202609-A", "OPEN-202609-B", "OPEN-202610-A"]
    with pytest.raises(ValueError, match="同一資料月份"):
        clean_monthly_listings([(september, "2026-09"), (october, "2026-09")], output)


def test_query_returns_latest_month_before_filtering(tmp_path):
    db = tmp_path / "listings.db"
    upsert_listings([
        convert_row(raw_row("A", **{"月租金": "9000"}), "2026-09"),
        convert_row(raw_row("A", **{"月租金": "16000"}), "2026-11"),
        convert_row(raw_row("B"), "2026-09"),
    ], SOURCES, db)
    assert [x.listing_id for x in query_listings(db)] == ["OPEN-202609-B", "OPEN-202611-A"]
    # 11 月已漲到 16000，不可因 9 月的 9000 而通過預算篩選。
    assert [x.listing_id for x in query_listings(db, rent_budget_max=15000)] == ["OPEN-202609-B"]
    assert len(query_listings(db, latest_only=False)) == 3


def test_records_without_source_id_are_not_merged(tmp_path):
    db = tmp_path / "listings.db"
    base = {"title": "t", "source_type": "synthetic", "source_name": "s", "source_record_id": None}
    upsert_listings([Listing(listing_id=i, **base) for i in ("S1", "S2")], [], db)
    assert len(query_listings(db)) == 2


def test_published_monthly_csv_covers_three_months_with_links():
    listings = read_clean_csv(MONTHLY_OUTPUT)
    assert {x["source_date"] for x in listings} == {"2026-09", "2026-10", "2026-11"}
    assert all(x["source_url"] == f"https://rent.591.com.tw/{x['source_record_id']}" for x in listings)
    assert all(x["location"]["latitude"] and x["location"]["longitude"] for x in listings)
