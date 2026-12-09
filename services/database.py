"""E3 SQLite 資料服務：保存已驗證的完整房源，並為搜尋欄位建立索引。"""
from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from typing import Iterable

from schemas.listing import Listing, SourceMetadataRecord

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = PROJECT_ROOT / "data/listings/listings.db"


@contextmanager
def connect(db_path: Path | str, *, readonly: bool = False):
    path = Path(db_path).resolve()
    if readonly:
        # 使用 mode=ro 唯讀開啟，避免路徑誤植或尚未初始化時意外建立空資料庫。
        connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_database(db_path: Path | str = DEFAULT_DB_PATH) -> None:
    with connect(db_path) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS sources (
                source_id TEXT PRIMARY KEY NOT NULL,
                payload_json TEXT NOT NULL
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS listings (
                listing_id TEXT PRIMARY KEY NOT NULL,
                source_id TEXT REFERENCES sources(source_id),
                source_record_id TEXT,
                source_date TEXT,
                city TEXT,
                district TEXT,
                rent INTEGER CHECK (rent IS NULL OR rent >= 0),
                room_type TEXT NOT NULL,
                availability_status TEXT NOT NULL,
                payload_json TEXT NOT NULL
            )
        """)
        db.execute("""
            CREATE INDEX IF NOT EXISTS listings_search
            ON listings(city, district, room_type, rent)
        """)
        db.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS listings_source_record
            ON listings(source_id, source_record_id, source_date)
            WHERE source_id IS NOT NULL AND source_record_id IS NOT NULL
                AND source_date IS NOT NULL
        """)


def upsert_listings(
    listings: Iterable[Listing | dict],
    sources: Iterable[SourceMetadataRecord | dict],
    db_path: Path | str = DEFAULT_DB_PATH,
) -> int:
    """先驗證整批資料，再以單一交易新增或更新，保留未出現在輸入中的既有房源。"""
    metadata = {}
    for item in sources:
        source = SourceMetadataRecord.model_validate(item)
        if source.source_id in metadata:
            raise ValueError(f"重複 source_id：{source.source_id}")
        metadata[source.source_id] = source

    records = {}
    for item in listings:
        listing = Listing.model_validate(item)
        if not listing.listing_id.strip():
            raise ValueError("listing_id 不可為空白")
        if listing.source_id is not None:
            source = metadata.get(listing.source_id)
            if source is None:
                raise ValueError(f"{listing.listing_id} 找不到來源：{listing.source_id}")
            if (listing.source_type != source.source_type
                    or listing.source_name != source.source_name
                    or not listing.source_date
                    or not listing.source_date.startswith(source.dataset_period)):
                raise ValueError(f"{listing.listing_id} 的來源名稱、類型或期間不一致")
        previous = records.get(listing.listing_id)
        if previous is not None and previous != listing:
            raise ValueError(f"同批資料有衝突的 listing_id：{listing.listing_id}")
        records[listing.listing_id] = listing

    initialize_database(db_path)
    with connect(db_path) as db:
        for source in metadata.values():
            db.execute("""
                INSERT INTO sources(source_id, payload_json) VALUES (?, ?)
                ON CONFLICT(source_id) DO UPDATE SET payload_json=excluded.payload_json
            """, (source.source_id, source.model_dump_json()))
        for listing in records.values():
            location = listing.location
            db.execute("""
                INSERT INTO listings VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(listing_id) DO UPDATE SET
                    source_id=excluded.source_id,
                    source_record_id=excluded.source_record_id,
                    source_date=excluded.source_date,
                    city=excluded.city, district=excluded.district,
                    rent=excluded.rent, room_type=excluded.room_type,
                    availability_status=excluded.availability_status,
                    payload_json=excluded.payload_json
            """, (
                listing.listing_id, listing.source_id, listing.source_record_id,
                listing.source_date,
                location.city.replace("台北", "臺北") if location else None,
                location.district if location else None,
                listing.rent, listing.room_type, listing.availability_status,
                json.dumps(listing.model_dump(mode="json"), ensure_ascii=False, allow_nan=False),
            ))
    return len(records)


def count_listings(db_path: Path | str = DEFAULT_DB_PATH) -> int:
    with connect(db_path, readonly=True) as db:
        return db.execute("SELECT COUNT(*) FROM listings").fetchone()[0]


def query_listings(
    db_path: Path | str = DEFAULT_DB_PATH,
    *,
    city: str = "臺北市",
    district: str = "文山區",
    rent_budget_max: int | None = None,
    room_type: str | None = None,
    errors: list[str] | None = None,
    latest_only: bool = True,
) -> list[Listing]:
    """排除已知不符條件的房源，保留未知資訊供後續確認。

    同一來源物件（來源名稱＋source_record_id）出現在多個月份時，latest_only 只取最新月份，
    並在篩選前去重，避免以較舊月份的租金通過篩選。

    呼叫端若提供 errors 清單，可記錄個別房源的驗證錯誤並繼續處理其他房源。
    所有篩選值均透過 SQL 參數綁定傳入。
    """
    clauses = [
        "(city IS NULL OR city = '' OR city = ?)",
        "(district IS NULL OR district = '' OR district = ?)",
        "availability_status != 'confirmed_unavailable'",
    ]
    params: list = [city.replace("台北", "臺北"), district]
    if rent_budget_max is not None:
        if rent_budget_max < 0:
            raise ValueError("租金上限不可為負數")
        clauses.append("(rent IS NULL OR rent <= ?)")
        params.append(rent_budget_max)
    if room_type not in (None, "unknown"):
        clauses.append("room_type IN (?, 'unknown')")
        params.append(room_type)

    if latest_only:
        clauses.append("""listing_id IN (
            SELECT listing_id FROM (
                SELECT listing_id, ROW_NUMBER() OVER (
                    PARTITION BY CASE WHEN source_record_id IS NULL THEN listing_id
                        ELSE json_extract(payload_json, '$.source_name') || char(31) || source_record_id END
                    ORDER BY source_date DESC, listing_id DESC
                ) AS rank FROM listings
            ) WHERE rank = 1)""")
    with connect(db_path, readonly=True) as db:
        rows = db.execute(
            "SELECT listing_id, payload_json FROM listings WHERE "
            + " AND ".join(clauses)
            + " ORDER BY rent IS NULL, rent, listing_id",
            params,
        ).fetchall()
    listings = []
    for row in rows:
        try:
            listing = Listing.model_validate_json(row["payload_json"])
            if listing.listing_id != row["listing_id"]:
                raise ValueError("payload 與資料表的 listing_id 不一致")
            listings.append(listing)
        except ValueError as error:
            if errors is None:
                raise
            errors.append(f"{row['listing_id']}：房源資料無法驗證（{type(error).__name__}）")
    return listings
