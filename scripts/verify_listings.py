"""唯讀驗證 SQLite，可由命令列單獨執行，也可供建庫入口呼叫。"""
import argparse
import json
from pathlib import Path
import sqlite3

from schemas.listing import Listing, SourceMetadataRecord
from scripts.listing_fingerprints import content_sha256
from services.database import DEFAULT_DB_PATH, connect


def verify_database(
    db_path: Path | str = DEFAULT_DB_PATH,
    *,
    expected_count: int | None = None,
    expected_content_sha256: str | None = None,
) -> dict:
    path = Path(db_path).resolve()
    result = {
        "status": "failed", "database_path": str(path),
        "listing_count": None, "source_count": None,
        "expected_count": expected_count, "content_sha256": None,
        "expected_content_sha256": expected_content_sha256,
        "room_type_counts": {}, "checks": {}, "errors": [],
        "integrity_results": [], "foreign_key_errors": [],
        "payload_errors": [], "source_errors": [], "index_errors": [],
    }
    try:
        with connect(path, readonly=True) as db:
            integrity = [row[0] for row in db.execute("PRAGMA integrity_check")]
            foreign_keys = [dict(row) for row in db.execute("PRAGMA foreign_key_check")]
            rows = db.execute("SELECT * FROM listings ORDER BY listing_id").fetchall()
            source_rows = db.execute("SELECT * FROM sources ORDER BY source_id").fetchall()
            groups = db.execute(
                "SELECT room_type, COUNT(*) AS count FROM listings "
                "GROUP BY room_type ORDER BY room_type"
            ).fetchall()

        sources = {}
        for row in source_rows:
            try:
                source = SourceMetadataRecord.model_validate_json(row["payload_json"])
                if source.source_id != row["source_id"]:
                    raise ValueError("來源資料表 ID 與 JSON ID 不一致")
                sources[source.source_id] = source
            except ValueError as error:
                result["source_errors"].append({"source_id": row["source_id"], "error": str(error)})

        listings = []
        for row in rows:
            try:
                listing = Listing.model_validate_json(row["payload_json"])
                if listing.listing_id != row["listing_id"]:
                    raise ValueError("房源資料表 ID 與 JSON ID 不一致")
                if listing.source_id is not None:
                    source = sources.get(listing.source_id)
                    if source is None or (
                        listing.source_name != source.source_name
                        or listing.source_type != source.source_type
                        or not listing.source_date
                        or not listing.source_date.startswith(source.dataset_period)
                    ):
                        raise ValueError("房源來源名稱、類型或期間與來源紀錄不一致")
                location = listing.location
                indexed = {
                    "source_id": listing.source_id,
                    "source_record_id": listing.source_record_id,
                    "source_date": listing.source_date,
                    "city": location.city.replace("台北", "臺北") if location else None,
                    "district": location.district if location else None,
                    "rent": listing.rent, "room_type": listing.room_type,
                    "availability_status": listing.availability_status,
                }
                mismatches = [key for key, value in indexed.items() if row[key] != value]
                if mismatches:
                    result["index_errors"].append({
                        "listing_id": listing.listing_id, "fields": mismatches,
                    })
                listings.append(listing.model_dump(mode="json"))
            except ValueError as error:
                result["payload_errors"].append({"listing_id": row["listing_id"], "error": str(error)})

        fingerprint = None
        if not result["payload_errors"] and not result["source_errors"]:
            fingerprint = content_sha256(
                listings, [source.model_dump(mode="json") for source in sources.values()],
            )
        checks = {
            "database_integrity": integrity == ["ok"],
            "foreign_keys": not foreign_keys,
            "has_listings": len(rows) > 0,
            "expected_count": expected_count is None or len(rows) == expected_count,
            "listing_payloads": not result["payload_errors"],
            "source_payloads": not result["source_errors"],
            "search_fields_match_payloads": not result["index_errors"],
            "expected_content": expected_content_sha256 is None or fingerprint == expected_content_sha256,
        }
        result.update({
            "status": "passed" if all(checks.values()) else "failed",
            "listing_count": len(rows), "source_count": len(source_rows),
            "room_type_counts": {row["room_type"]: row["count"] for row in groups},
            "checks": checks, "integrity_results": integrity,
            "foreign_key_errors": foreign_keys, "content_sha256": fingerprint,
        })
    except (OSError, sqlite3.Error, ValueError, KeyError, IndexError) as error:
        result["errors"].append(f"{type(error).__name__}: {error}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--expected-count", type=int)
    parser.add_argument("--expected-content-sha256")
    args = parser.parse_args()
    result = verify_database(
        args.db, expected_count=args.expected_count,
        expected_content_sha256=args.expected_content_sha256,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
