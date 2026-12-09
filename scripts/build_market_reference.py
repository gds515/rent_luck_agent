"""從指定版本的完整 SQLite 房源唯讀計算行情，驗證後原子寫入 JSON。"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import date
import json
from math import isfinite
import os
from pathlib import Path
import sqlite3
from statistics import median
import tempfile

from schemas.dataset import DatasetManifest
from schemas.listing import Listing, MarketReferenceRecord, SourceMetadataRecord
from scripts.listing_fingerprints import content_sha256
from scripts.verify_listings import verify_database
from services.database import DEFAULT_DB_PATH, PROJECT_ROOT, connect

DEFAULT_OUTPUT = PROJECT_ROOT / "data/listings/market_reference.json"
DEFAULT_MANIFEST = PROJECT_ROOT / "config/listing_datasets.json"
SIZE_BINS = ((0.0, 6.0), (6.0, 9.0), (9.0, 13.0), (13.0, None))


def calculate_references(listings: list[Listing]) -> list[MarketReferenceRecord]:
    """只統計公開資料中租金、坪數為正且地區、日期、來源明確的房源。"""
    groups = defaultdict(list)
    seen = set()
    for listing in listings:
        if listing.listing_id in seen:
            raise ValueError(f"重複 listing_id：{listing.listing_id}")
        seen.add(listing.listing_id)
        location = listing.location
        if (listing.source_type != "open_dataset" or not listing.source_id
                or not location or not location.city or not location.district
                or listing.room_type == "unknown" or not listing.source_date
                or listing.rent is None or listing.rent <= 0
                or listing.size_ping is None or not isfinite(listing.size_ping) or listing.size_ping <= 0):
            continue
        period = listing.source_date[:7]
        # 不讓無法辨識期間的資料混入月份行情。
        date.fromisoformat(period + "-01")
        lower, upper = next(
            (lo, hi) for lo, hi in SIZE_BINS
            if lo <= listing.size_ping and (hi is None or listing.size_ping < hi)
        )
        key = (location.city.replace("台北", "臺北"), location.district,
               listing.room_type, period, listing.source_id, lower)
        groups[key].append((listing, upper))
    references = []
    for index, (key, items) in enumerate(sorted(groups.items()), 1):
        city, district, room_type, period, source_id, lower = key
        records = [item[0] for item in items]
        references.append(MarketReferenceRecord(
            reference_id=f"MR-{period}-{index:03d}", city=city, district=district,
            room_type=room_type, size_min=lower, size_max=items[0][1],
            sample_size=len(records), median_rent=median([r.rent for r in records]),
            median_rent_per_ping=round(median([r.rent / r.size_ping for r in records]), 6),
            period=period, source_id=source_id,
            notes="歷史刊登行情；坪數含下限、不含上限，null 上限表示無上限。"
                  "僅含正租金與正坪數，純月租金不含管理費、停車費。"
                  "每坪中位數為逐筆 rent/size_ping 後取中位數；候選房源可能包含於統計母體。",
        ))
    return references


def build_market_reference(
    db_path: Path | str = DEFAULT_DB_PATH, output_path: Path | str = DEFAULT_OUTPUT,
    *, dataset: str = "wenshan_clean_202609_202611", manifest_path: Path | str = DEFAULT_MANIFEST,
) -> list[MarketReferenceRecord]:
    manifest = DatasetManifest.model_validate_json(Path(manifest_path).read_text(encoding="utf-8"))
    if dataset not in manifest.datasets:
        raise ValueError(f"未知資料版本：{dataset}")
    profile = manifest.datasets[dataset]
    destination = Path(output_path).resolve()
    protected = {Path(db_path).resolve(), Path(manifest_path).resolve()}
    for entry in manifest.datasets.values():
        protected.add((PROJECT_ROOT / entry.input_file).resolve())
        protected.add((PROJECT_ROOT / entry.sources_file).resolve())
    if destination in protected or destination.suffix.lower() != ".json":
        raise ValueError("輸出須為獨立 JSON，不可覆寫資料庫、版本設定或輸入資料")
    verification = verify_database(
        db_path, expected_count=profile.expected_count,
        expected_content_sha256=profile.expected_content_sha256,
    )
    if verification["status"] != "passed":
        raise ValueError("資料庫未通過指定版本驗證，請先依操作指南重建完整資料庫")
    with connect(db_path, readonly=True) as db:
        db.execute("BEGIN")
        listings = [Listing.model_validate_json(row[0]) for row in db.execute(
            "SELECT payload_json FROM listings ORDER BY listing_id"
        )]
        sources = [SourceMetadataRecord.model_validate_json(row[0]) for row in db.execute(
            "SELECT payload_json FROM sources ORDER BY source_id"
        )]
    # 核對實際用來統計的快照，避免驗證與讀取之間資料庫變更。
    fingerprint = content_sha256(
        [r.model_dump(mode="json") for r in listings],
        [r.model_dump(mode="json") for r in sources],
    )
    if len(listings) != profile.expected_count or fingerprint != profile.expected_content_sha256:
        raise ValueError("統計快照與指定資料版本不一致")
    references = calculate_references(listings)
    if not references:
        raise ValueError("沒有可建立行情的有效公開房源")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=destination.parent,
            prefix=f".{destination.name}.", suffix=".tmp", delete=False,
        ) as stream:
            temporary = Path(stream.name)
            json.dump([r.model_dump(mode="json") for r in references], stream,
                      ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
        os.replace(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return references


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--dataset", default="wenshan_clean_202609_202611")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args()
    try:
        records = build_market_reference(args.db, args.output, dataset=args.dataset, manifest_path=args.manifest)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"行情產生失敗：{error}\n")
    print(f"已產生 {len(records)} 組行情，納入 {sum(r.sample_size for r in records)} 筆房源：{args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
