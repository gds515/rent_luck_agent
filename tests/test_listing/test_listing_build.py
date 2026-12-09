"""驗證 E3 資料清理與匯入、快照替換、檢查碼、失敗報告及資料讀回結果。"""
import copy
import csv
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

from schemas.dataset import DatasetManifest
from schemas.listing import Listing, SourceMetadataRecord
from scripts import build_listings_db as builder
from scripts.clean_listings import clean_listings, read_clean_csv
from scripts.convert_listing_samples import convert_row
from scripts.import_listings import import_listings
from scripts.listing_fingerprints import content_sha256, file_sha256
from scripts.verify_listings import verify_database
from services.database import connect, upsert_listings

ROOT = builder.PROJECT_ROOT
SAMPLE = ROOT / "data/listings/processed/sample_listings_202609.json"
SOURCES = ROOT / "data/listings/source_metadata.json"


@pytest.fixture
def configuration(tmp_path, monkeypatch):
    data = json.loads(builder.DEFAULT_MANIFEST.read_text(encoding="utf-8"))
    for profile in data["datasets"].values():
        for key in ("input_file", "sources_file"):
            profile[key] = str(ROOT / profile[key])
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    # 單元測試驗證完整建庫邏輯；實際從命令列執行時才記錄程式版本與環境。
    monkeypatch.setattr(builder, "_provenance", lambda: {"test": True})
    monkeypatch.setattr(builder, "PROJECT_ROOT", tmp_path)
    return path


def change_profile(path, **values):
    data = json.loads(path.read_text())
    data["datasets"]["sample_202609"].update(values)
    path.write_text(json.dumps(data), encoding="utf-8")


def build(tmp_path, configuration, **kwargs):
    return builder.build_database(
        manifest_path=configuration, db_path=tmp_path / "listings.db",
        report_path=tmp_path / "report.json", **kwargs,
    )


def test_sample_build_is_reproducible_and_removes_stale_rows(tmp_path, configuration):
    first = build(tmp_path, configuration)
    assert first["status"] == "passed", first["errors"]
    assert first["verification"]["listing_count"] == 10
    assert first["repeat_import"] == {"status": "passed", "listing_count": 10}
    assert first["discovery_checks"][0]["matched_count"] == 2
    assert first["discovery_checks"][1]["returned_ids"] == []

    # 新快照應移除固定版本輸入檔中已不存在的舊房源。
    stale = json.loads(SAMPLE.read_text())[0]
    stale.update(listing_id="STALE", source_record_id="STALE")
    upsert_listings([stale], json.loads(SOURCES.read_text()), tmp_path / "listings.db")
    assert verify_database(tmp_path / "listings.db")["listing_count"] == 11
    second = build(tmp_path, configuration)
    assert second["status"] == "passed", second["errors"]
    assert second["verification"]["listing_count"] == 10
    assert second["verification"]["content_sha256"] == first["verification"]["content_sha256"]
    assert json.loads((tmp_path / "report.json").read_text())["status"] == "passed"
    with connect(tmp_path / "listings.db", readonly=True) as db:
        metadata = json.loads(db.execute("SELECT value_json FROM build_metadata").fetchone()[0])
    assert metadata["data_version"] == first["data_version"]
    assert not Path(str(tmp_path / "listings.db") + ".build.lock").exists()
    assert not list(tmp_path.glob(".listings-build-*"))


@pytest.mark.parametrize("failure", ["input_hash", "sources_hash", "missing_input", "count", "content", "agent", "schema"])
def test_failed_build_preserves_database_and_writes_report(tmp_path, configuration, failure):
    assert build(tmp_path, configuration)["status"] == "passed"
    previous = file_sha256(tmp_path / "listings.db")
    if failure == "input_hash":
        change_profile(configuration, input_sha256="0" * 64)
    elif failure == "sources_hash":
        change_profile(configuration, sources_sha256="0" * 64)
    elif failure == "missing_input":
        change_profile(configuration, input_file=str(tmp_path / "missing.json"))
    elif failure == "count":
        change_profile(configuration, expected_count=11)
    elif failure == "content":
        change_profile(configuration, expected_content_sha256="0" * 64)
    elif failure == "agent":
        data = json.loads(configuration.read_text())
        data["datasets"]["sample_202609"]["discovery_checks"][0]["expected_count"] = 3
        configuration.write_text(json.dumps(data))
    else:
        change_profile(configuration, expected_count=-1)
    report = build(tmp_path, configuration)
    assert report["status"] == "failed"
    assert not report["database_replaced"]
    assert report["errors"]
    assert file_sha256(tmp_path / "listings.db") == previous
    assert json.loads((tmp_path / "report.json").read_text())["status"] == "failed"


def test_failure_before_first_build_does_not_create_database(tmp_path, configuration):
    change_profile(configuration, input_sha256="0" * 64)
    report = build(tmp_path, configuration)
    assert report["status"] == "failed"
    assert not (tmp_path / "listings.db").exists()
    assert (tmp_path / "report.json").exists()


def test_report_cannot_overwrite_an_input(tmp_path, configuration):
    before = file_sha256(configuration)
    report = builder.build_database(
        manifest_path=configuration, db_path=tmp_path / "listings.db", report_path=configuration,
    )
    assert report["status"] == "failed"
    assert file_sha256(configuration) == before
    assert Path(report["report_path"]).is_file()


def test_missing_manifest_is_reported_without_creating_database(tmp_path, configuration):
    report = builder.build_database(
        manifest_path=tmp_path / "absent.json", db_path=tmp_path / "listings.db",
    )
    assert report["status"] == "failed"
    assert not (tmp_path / "listings.db").exists()
    assert Path(report["report_path"]).is_file()


@pytest.mark.parametrize("suffix", [".build.lock", "-wal", "-shm", "-journal"])
def test_active_database_is_not_replaced(tmp_path, configuration, suffix):
    assert build(tmp_path, configuration)["status"] == "passed"
    previous = file_sha256(tmp_path / "listings.db")
    blocker = Path(str(tmp_path / "listings.db") + suffix)
    blocker.write_text("active")
    report = build(tmp_path, configuration)
    assert report["status"] == "failed"
    assert file_sha256(tmp_path / "listings.db") == previous
    assert blocker.exists()


def test_final_report_error_restores_previous_database(tmp_path, configuration, monkeypatch):
    assert build(tmp_path, configuration)["status"] == "passed"
    previous = file_sha256(tmp_path / "listings.db")
    original = builder._write_report

    def fail_success_report(path, report):
        if report["status"] == "passed":
            raise OSError("simulated disk error")
        original(path, report)

    monkeypatch.setattr(builder, "_write_report", fail_success_report)
    report = build(tmp_path, configuration)
    assert report["status"] == "failed"
    assert not report["database_replaced"]
    assert file_sha256(tmp_path / "listings.db") == previous


def test_verify_detects_corrupt_search_fields_and_source_payload(tmp_path):
    db_path = tmp_path / "listings.db"
    import_listings(SAMPLE, db_path)
    with connect(db_path) as db:
        db.execute("UPDATE listings SET rent=1 WHERE listing_id='OPEN-202609-21756608'")
        db.execute("UPDATE sources SET payload_json='{}' WHERE source_id='SRC-OPEN-202609-DEDUP'")
    report = verify_database(db_path, expected_count=10)
    assert report["status"] == "failed"
    assert report["source_errors"]
    assert report["payload_errors"]
    # 先還原有效資料，再單獨修改搜尋用租金欄位，確認可以抓到內容不一致。
    import_listings(SAMPLE, db_path)
    with connect(db_path) as db:
        db.execute("UPDATE listings SET rent=1 WHERE listing_id='OPEN-202609-21756608'")
    report = verify_database(db_path, expected_count=10)
    assert report["checks"]["listing_payloads"]
    assert not report["checks"]["search_fields_match_payloads"]
    assert report["index_errors"][0]["fields"] == ["rent"]


def test_verify_missing_database_never_creates_file(tmp_path):
    path = tmp_path / "missing.db"
    report = verify_database(path)
    assert report["status"] == "failed"
    assert report["errors"]
    assert not path.exists()


def test_upsert_rolls_back_whole_batch_on_duplicate_source_identity(tmp_path):
    records = json.loads(SAMPLE.read_text())[:2]
    records[1]["source_record_id"] = records[0]["source_record_id"]
    db_path = tmp_path / "listings.db"
    with pytest.raises(sqlite3.IntegrityError):
        upsert_listings(records, json.loads(SOURCES.read_text()), db_path)
    with connect(db_path, readonly=True) as db:
        assert db.execute("SELECT COUNT(*) FROM listings").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM sources").fetchone()[0] == 0


def raw_row(record_id="TEST001", **kwargs):
    return {
        "最大物件編號": record_id, "縣市": "17", "鄉鎮市區": "1709",
        "物件類型": "1", "月租金": "10000", "月管理費": "0",
        "押金金額": "-", "坪數": "8",
        "常見約略地點_x": "24.99", "常見約略地點_y": "121.55",
        **kwargs,
    }


def write_raw(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


@pytest.mark.parametrize("input_format", ["raw_csv", "clean_csv"])
def test_csv_build_filters_deduplicates_and_preserves_null_zero(tmp_path, configuration, input_format):
    rows = [raw_row(), raw_row(), raw_row("TEST002", **{"物件類型": "3", "月租金": "6000"}), raw_row("OUTSIDE", **{"鄉鎮市區": "1701"}),
            raw_row("NOCOORD", **{"常見約略地點_x": "-", "常見約略地點_y": "-"}),
            raw_row("FAR", **{"常見約略地點_x": "25.0174177", "常見約略地點_y": "121.5314237"}),  # 公館，距界線約 860 公尺
            raw_row("NEAR", **{"物件類型": "3", "常見約略地點_x": "25.0114815", "常見約略地點_y": "121.5377838"})]  # 界線外約 80 公尺，保留
    raw = tmp_path / "raw.csv"
    write_raw(raw, rows)
    clean = tmp_path / "clean.csv"
    clean_listings(raw, clean)
    input_path = raw if input_format == "raw_csv" else clean
    listings = [Listing.model_validate(convert_row(row)).model_dump(mode="json") for row in (rows[0], rows[2], rows[6])]
    sources = [SourceMetadataRecord.model_validate(x).model_dump(mode="json") for x in json.loads(SOURCES.read_text())]
    data = json.loads(configuration.read_text())
    checks = copy.deepcopy(data["datasets"]["sample_202609"]["discovery_checks"])
    checks[0].update(expected_count=1, expected_ids=["OPEN-202609-TEST001"])
    change_profile(
        configuration, input_format=input_format, input_file=str(input_path),
        input_sha256=file_sha256(input_path), expected_count=3,
        expected_content_sha256=content_sha256(listings, sources), discovery_checks=checks,
    )
    report = build(tmp_path, configuration)
    assert report["status"] == "passed", report["errors"]
    if input_format == "raw_csv":
        assert report["etl"] == {"input_rows": 7, "outside_district": 1, "missing_coordinates": 1, "outside_boundary": 1, "duplicates": 1, "output_rows": 3}
    else:
        assert "etl" not in report
    assert report["verification"]["content_sha256"] == content_sha256(listings, sources)
    restored = read_clean_csv(clean)
    assert restored[0]["management_fee"] == 0
    assert restored[0]["deposit"] is None


def test_csv_error_keeps_previous_output(tmp_path):
    raw, clean = tmp_path / "raw.csv", tmp_path / "clean.csv"
    write_raw(raw, [raw_row()])
    clean_listings(raw, clean)
    before = clean.read_bytes()
    write_raw(raw, [raw_row(), raw_row(**{"月租金": "12000"})])
    with pytest.raises(ValueError, match="內容衝突"):
        clean_listings(raw, clean)
    assert clean.read_bytes() == before


@pytest.mark.parametrize("failure", ["missing_column", "negative_rent", "conflicting_id"])
def test_csv_build_failure_keeps_existing_database(tmp_path, configuration, failure):
    assert build(tmp_path, configuration)["status"] == "passed"
    before = file_sha256(tmp_path / "listings.db")
    row = raw_row()
    if failure == "missing_column":
        row.pop("月租金")
    elif failure == "negative_rent":
        row["月租金"] = "-100"
    rows = [row]
    if failure == "conflicting_id":
        rows.append(raw_row(**{"月租金": "12000"}))
    raw = tmp_path / "invalid.csv"
    write_raw(raw, rows)
    change_profile(configuration, input_format="raw_csv", input_file=str(raw), input_sha256=file_sha256(raw))
    report = build(tmp_path, configuration)
    assert report["status"] == "failed"
    assert report["phase"] == "import"
    assert file_sha256(tmp_path / "listings.db") == before


def test_cli_unknown_dataset_exits_nonzero_and_saves_failure(tmp_path, configuration):
    report_path = tmp_path / "cli-report.json"
    result = subprocess.run(
        [sys.executable, "-m", "scripts.build_listings_db", "--dataset", "unknown",
         "--manifest", str(configuration), "--db", str(tmp_path / "listings.db"),
         "--report", str(report_path)],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert result.returncode == 1, result.stderr
    assert json.loads(result.stdout)["status"] == "failed"
    assert json.loads(report_path.read_text())["status"] == "failed"
    assert not (tmp_path / "listings.db").exists()


def test_verifier_import_has_no_database_side_effect(tmp_path):
    code = (
        "import sys; sys.path.insert(0, " + repr(str(ROOT)) + "); "
        "import scripts.verify_listings; print('imported')"
    )
    result = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "imported"
    assert not list(tmp_path.rglob("*.db"))


def test_manifest_matches_checked_in_sample():
    manifest = DatasetManifest.model_validate_json(builder.DEFAULT_MANIFEST.read_text())
    profile = manifest.datasets["sample_202609"]
    assert profile.input_sha256 == file_sha256(SAMPLE)
    assert profile.sources_sha256 == file_sha256(SOURCES)
    listings = [Listing.model_validate(x).model_dump(mode="json") for x in json.loads(SAMPLE.read_text())]
    sources = [SourceMetadataRecord.model_validate(x).model_dump(mode="json") for x in json.loads(SOURCES.read_text())]
    assert content_sha256(listings, sources) == profile.expected_content_sha256


def test_published_clean_csv_matches_manifest_and_full_dataset():
    """交付 CSV 可獨立還原完整資料，內容與原始 CSV 版本一致。"""
    manifest = DatasetManifest.model_validate_json(builder.DEFAULT_MANIFEST.read_text())
    clean_profile = manifest.datasets["wenshan_clean_202609"]
    raw_profile = manifest.datasets["wenshan_202609"]
    path = ROOT / clean_profile.input_file
    assert clean_profile.input_format == "clean_csv"
    assert file_sha256(path) == clean_profile.input_sha256
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    listings = [Listing.model_validate(x).model_dump(mode="json") for x in read_clean_csv(path)]
    sources = [SourceMetadataRecord.model_validate(x).model_dump(mode="json") for x in json.loads(SOURCES.read_text())]
    assert len(listings) == clean_profile.expected_count == 1282
    assert len({item["listing_id"] for item in listings}) == 1282
    assert all(item["location"]["district"] == "文山區" for item in listings)
    assert all(item["location"]["latitude"] and item["location"]["longitude"] for item in listings)
    assert content_sha256(listings, sources) == clean_profile.expected_content_sha256 == raw_profile.expected_content_sha256


def test_invalid_clean_csv_keeps_existing_database(tmp_path, configuration):
    """清理後 CSV 的巢狀欄位無法解碼時，仍保留先前成功的資料庫。"""
    assert build(tmp_path, configuration)["status"] == "passed"
    before = file_sha256(tmp_path / "listings.db")
    path = tmp_path / "invalid_clean.csv"
    path.write_text("location\ninvalid-json\n", encoding="utf-8-sig")
    change_profile(configuration, input_format="clean_csv", input_file=str(path), input_sha256=file_sha256(path))
    report = build(tmp_path, configuration)
    assert report["status"] == "failed"
    assert report["phase"] == "import"
    assert file_sha256(tmp_path / "listings.db") == before
