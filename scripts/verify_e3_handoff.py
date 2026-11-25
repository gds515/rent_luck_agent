"""使用合成測試素材與暫存 SQLite 驗證 E3 介面；真實原文與完整流程仍待驗證。"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import tempfile

from agents.discovery_agent import discover_listings
from schemas.listing import Listing, SourceMetadataRecord
from scripts.import_listings import import_listings
from services.database import PROJECT_ROOT, connect, query_listings, upsert_listings

DEFAULT_LISTINGS = PROJECT_ROOT / "data/listings/synthetic_text_listings.json"
DEFAULT_SOURCES = PROJECT_ROOT / "data/listings/synthetic_text_sources.json"


def verify_e3_handoff(
    listings_path: Path | str = DEFAULT_LISTINGS, sources_path: Path | str = DEFAULT_SOURCES,
) -> dict:
    report = {
        "scope": "E3 standalone; synthetic fixtures; downstream agents not executed",
        "data_role": "synthetic_test_material",
        "real_description_collection": "pending",
        "downstream_workflow_validation": "pending",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "failed", "fixture_count": 0, "roundtrip_passed": False,
        "cases": [], "errors": [],
    }
    try:
        raw_records = json.loads(Path(listings_path).read_text(encoding="utf-8"))
        raw_sources = json.loads(Path(sources_path).read_text(encoding="utf-8"))
        if not isinstance(raw_records, list) or not isinstance(raw_sources, list):
            raise ValueError("房源與來源 JSON 最外層必須為陣列")
        records = [Listing.model_validate(item) for item in raw_records]
        sources = [SourceMetadataRecord.model_validate(item) for item in raw_sources]
        if not 20 <= len(records) <= 30:
            raise ValueError("房源文字測試資料須有20～30筆")
        if len({r.listing_id for r in records}) != len(records):
            raise ValueError("房源 listing_id 重複")
        if any(r.source_type != "synthetic" or not r.raw_text or not r.raw_text.strip() for r in records):
            raise ValueError("文字案例須全部標示 synthetic 且有非空描述")
        if any(s.source_type != "synthetic" for s in sources):
            raise ValueError("測試來源須全部標示 synthetic")
        by_id = {r.listing_id: r for r in records}
        report["fixture_count"] = len(records)
        # 固定的 E3 行為預期；不宣稱是 E5 的語意風險標準答案。
        cases = [
            ("normal", ["001"], {"rent_budget_max": 13000, "pet_requirement": "cats_allowed"}, "completed", ["001"], [], 0),
            ("unknown_rent", ["008"], {"rent_budget_max": 15000}, "partial", ["008"], ["SYN-TEXT-008.rent"], 0),
            ("unknown_pet", ["010"], {"pet_requirement": "cats_allowed"}, "partial", ["010"], ["SYN-TEXT-010.pet_policy"], 0),
            ("unknown_equipment", ["030"], {"must_have": ["washing_machine"]}, "partial", ["030"], ["SYN-TEXT-030.equipment.washing_machine"], 0),
            ("no_match", ["001"], {"rent_budget_max": 1}, "completed", [], [], 0),
            ("pet_excluded", ["002"], {"pet_requirement": "pets_allowed"}, "completed", [], [], 0),
            ("needs_input", ["001"], None, "needs_input", [], ["requirement"], 0),
            ("missing_database", [], {}, "failed", [], [], 1),
            ("corrupt_record", ["001", "002"], {}, "partial", ["001"], [], 1),
        ]
        with tempfile.TemporaryDirectory(prefix="e3-handoff-") as directory:
            folder = Path(directory)
            complete_db = folder / "fixtures.db"
            import_listings(listings_path, complete_db, sources_path)
            restored = {r.listing_id: r for r in query_listings(complete_db)}
            if restored != by_id:
                raise ValueError("房源匯入與讀回後內容不一致")
            report["roundtrip_passed"] = True
            for name, selected, conditions, expected_status, expected, pending, error_count in cases:
                database = folder / f"{name}.db"
                if selected:
                    upsert_listings([by_id[f"SYN-TEXT-{suffix}"] for suffix in selected], sources, database)
                if name == "corrupt_record":
                    with connect(database) as db:
                        db.execute("UPDATE listings SET payload_json=? WHERE listing_id=?",
                                   ("invalid-json", "SYN-TEXT-002"))
                requirement = None if conditions is None else {
                    "requirement_id": f"E3-HANDOFF-{name}", "raw_input": "E3 合成資料獨立驗收",
                    "room_type": "independent_studio", **conditions,
                }
                envelope = discover_listings(
                    requirement, execution_id="E3-HANDOFF", requirement_version=1,
                    db_path=database, limit=10,
                )
                actual_ids = sorted(r["listing_id"] for r in envelope.result["listings"])
                expected_ids = sorted(f"SYN-TEXT-{suffix}" for suffix in expected)
                passed = (
                    envelope.status == expected_status and actual_ids == expected_ids
                    and set(pending).issubset(envelope.missing_fields)
                    and len(envelope.errors) == error_count
                    and envelope.execution_id == "E3-HANDOFF" and envelope.requirement_version == 1
                )
                report["cases"].append({
                    "name": name, "passed": passed, "expected_status": expected_status,
                    "actual_status": envelope.status, "expected_ids": expected_ids,
                    "actual_ids": actual_ids, "missing_fields": envelope.missing_fields,
                    "errors": envelope.errors,
                })
            report["status"] = "passed" if all(c["passed"] for c in report["cases"]) else "failed"
    except (OSError, ValueError, KeyError, sqlite3.Error) as error:
        report["errors"].append(f"{type(error).__name__}: {error}")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--listings", type=Path, default=DEFAULT_LISTINGS)
    parser.add_argument("--sources", type=Path, default=DEFAULT_SOURCES)
    args = parser.parse_args()
    report = verify_e3_handoff(args.listings, args.sources)
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    return int(report["status"] != "passed")


if __name__ == "__main__":
    raise SystemExit(main())
