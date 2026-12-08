"""行情分組、統計、版本驗證與發布資料可重現性。"""
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from schemas.listing import Listing, MarketReferenceRecord
from scripts.build_market_reference import build_market_reference, calculate_references
from scripts.import_listings import import_listings
from scripts.listing_fingerprints import file_sha256
from tools.risk_rules import load_market_references

ROOT = Path(__file__).resolve().parents[1]


def listing(index=1, **changes):
    data = {
        "listing_id": f"TEST-{index}", "title": "統計測試",
        "source_type": "open_dataset", "source_name": "測試公開資料",
        "source_id": "SOURCE", "source_date": "2026-09",
        "room_type": "independent_studio", "rent": 10000, "size_ping": 7,
        "location": {"city": "臺北市", "district": "文山區", "address": None,
                     "latitude": None, "longitude": None, "location_precision": "district"},
    }
    data.update(changes)
    return Listing.model_validate(data)


def test_boundary_groups_and_exact_medians():
    refs = calculate_references([
        listing(1, size_ping=5.9), listing(2, size_ping=6, rent=10001),
        listing(3, size_ping=8, rent=20000), listing(4, size_ping=9),
        listing(5, size_ping=13),
    ])
    assert [(r.size_min, r.size_max, r.sample_size) for r in refs] == [
        (0, 6, 1), (6, 9, 2), (9, 13, 1), (13, None, 1),
    ]
    assert refs[1].median_rent == 15000.5
    assert refs[1].median_rent_per_ping == pytest.approx((10001 / 6 + 20000 / 8) / 2)


@pytest.mark.parametrize("changes", [
    {"rent": None}, {"rent": 0}, {"size_ping": None}, {"size_ping": 0},
    {"source_type": "synthetic"}, {"source_id": None}, {"source_date": None},
    {"room_type": "unknown"}, {"location": None}, {"size_ping": float("inf")},
])
def test_invalid_or_incomparable_records_are_excluded(changes):
    assert calculate_references([listing(**changes)]) == []


def test_groups_do_not_mix_period_source_room_type_or_city():
    alternate_location = listing().location.model_dump()
    alternate_location["city"] = "新北市"
    records = [listing(), listing(2, source_date="2026-10"), listing(3, source_id="OTHER"),
               listing(4, room_type="entire_home"), listing(5, location=alternate_location)]
    assert len(calculate_references(records)) == 5
    assert calculate_references(records) == calculate_references(list(reversed(records)))
    with pytest.raises(ValueError, match="重複"):
        calculate_references([listing(), listing()])


@pytest.mark.parametrize("changes", [
    {"size_min": -1}, {"size_max": 0}, {"size_min": 9, "size_max": 9},
    {"size_min": None, "size_max": 9}, {"size_min": float("inf")},
    {"median_rent": float("inf")}, {"sample_size": 0},
])
def test_invalid_reference_is_rejected(changes):
    record = calculate_references([listing()])[0].model_dump()
    record.update(changes)
    with pytest.raises(ValidationError):
        MarketReferenceRecord.model_validate(record)


@pytest.mark.parametrize("failure", ["duplicate", "overlap", "open_upper"])
def test_reference_file_rejects_ambiguous_groups(tmp_path, failure):
    first = calculate_references([listing()])[0].model_dump()
    second = {**first, "reference_id": "SECOND"}
    if failure == "duplicate":
        second["reference_id"] = first["reference_id"]
    elif failure == "open_upper":
        first["size_max"] = None
        second.update(size_min=13, size_max=None)
    path = tmp_path / "references.json"
    path.write_text(json.dumps([first, second]))
    with pytest.raises(ValueError, match="重複|重疊"):
        load_market_references(path)


def test_published_reference_rebuilds_from_tracked_csv(tmp_path):
    database = tmp_path / "complete.db"
    import_listings(ROOT / "data/listings/processed/clean_listings_202609_202611.csv", database)
    before = file_sha256(database)
    output = tmp_path / "references.json"
    refs = build_market_reference(database, output)
    assert sum(r.sample_size for r in refs) == 3435
    assert output.read_bytes() == (ROOT / "data/listings/market_reference.json").read_bytes()
    assert file_sha256(database) == before
    assert load_market_references(output) == refs


def test_failed_build_preserves_existing_output(tmp_path):
    database = tmp_path / "sample.db"
    import_listings(ROOT / "data/listings/processed/sample_listings_202609.json", database)
    output = tmp_path / "references.json"
    output.write_text("existing output")
    with pytest.raises(ValueError, match="版本驗證"):
        build_market_reference(database, output)
    assert output.read_text() == "existing output"
    with pytest.raises(ValueError, match="不可覆寫"):
        build_market_reference(database, database)
    absent = tmp_path / "missing.db"
    with pytest.raises(ValueError):
        build_market_reference(absent, output)
    assert not absent.exists()
