"""驗證 E3 文字資料可獨立交付、保留描述並且不進入真實行情。"""
import json

import pytest

from schemas.listing import SampleListingsRecord
from scripts.build_market_reference import calculate_references
from scripts.verify_e3_handoff import DEFAULT_LISTINGS, DEFAULT_SOURCES, verify_e3_handoff
from schemas.listing import Listing


def test_text_corpus_provenance_and_market_separation():
    records = json.loads(DEFAULT_LISTINGS.read_text(encoding="utf-8"))
    assert len(records) == len({r["listing_id"] for r in records}) == 30
    sources = json.loads(DEFAULT_SOURCES.read_text(encoding="utf-8"))
    source = sources[0]
    for record in records:
        SampleListingsRecord.model_validate(record)
        assert record["source_type"] == source["source_type"] == "synthetic"
        assert record["source_id"] == source["source_id"]
        assert record["source_name"] == source["source_name"]
        assert record["source_date"].startswith(source["dataset_period"])
        assert record["raw_text"].startswith("【合成測試資料，非真實刊登】")
        assert record["source_url"] is None
        assert all(record["location"][field] is None for field in ("address", "latitude", "longitude"))
    assert len({r["raw_text"] for r in records}) == 30
    assert calculate_references([Listing.model_validate(r) for r in records]) == []
    by_id = {r["listing_id"]: r for r in records}
    # 每度6元是費率，不能充當每月6元的電費。
    assert "每度6元" in by_id["SYN-TEXT-007"]["raw_text"]
    assert by_id["SYN-TEXT-007"]["electricity_fee"] is None
    assert by_id["SYN-TEXT-020"]["management_fee"] == 0
    assert by_id["SYN-TEXT-020"]["water_fee"] == 0


def test_standalone_acceptance_runs_real_sqlite_cases():
    report = verify_e3_handoff()
    assert report["status"] == "passed", report
    assert report["data_role"] == "synthetic_test_material"
    assert report["real_description_collection"] == "pending"
    assert report["downstream_workflow_validation"] == "pending"
    assert report["fixture_count"] == 30
    assert report["roundtrip_passed"]
    assert len(report["cases"]) == 9
    assert all(case["passed"] for case in report["cases"])
    assert not report["errors"]


@pytest.mark.parametrize("failure", ["duplicate", "missing_text", "real_source", "wrong_source", "few_records"])
def test_invalid_corpus_fails_before_handoff(tmp_path, failure):
    records = json.loads(DEFAULT_LISTINGS.read_text(encoding="utf-8"))
    if failure == "duplicate":
        records[1] = records[0]
    elif failure == "missing_text":
        records[0]["raw_text"] = " "
    elif failure == "real_source":
        records[0]["source_type"] = "open_dataset"
    elif failure == "wrong_source":
        records[0]["source_id"] = "UNKNOWN"
    else:
        records = records[:2]
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
    report = verify_e3_handoff(path)
    assert report["status"] == "failed"
    assert report["errors"]


def test_missing_file_is_reported(tmp_path):
    report = verify_e3_handoff(tmp_path / "missing.json")
    assert report["status"] == "failed"
    assert report["errors"]
