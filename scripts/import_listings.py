"""將標準 CSV 或 JSON 驗證後，以單一交易執行 UPSERT 並匯入 SQLite。"""
"""
去重寫入目前的資料
"""
import argparse
import json
from pathlib import Path

from schemas.listing import SampleListingsRecord
from scripts.clean_listings import DEFAULT_OUTPUT, read_clean_csv
from services.database import DEFAULT_DB_PATH, PROJECT_ROOT, count_listings, upsert_listings

DEFAULT_SOURCES = PROJECT_ROOT / "data/listings/source_metadata.json"


def import_listings(
    input_path: Path | str,
    db_path: Path | str = DEFAULT_DB_PATH,
    sources_path: Path | str = DEFAULT_SOURCES,
) -> int:
    path = Path(input_path)
    if path.suffix.lower() == ".csv":
        records = read_clean_csv(path)
    elif path.suffix.lower() == ".json":
        records = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(records, list):
            raise ValueError("房源 JSON 最外層必須為陣列")
    else:
        raise ValueError("僅支援清理後 CSV 或標準房源 JSON")
    if not records:
        raise ValueError("沒有可匯入的房源")
    listings = [SampleListingsRecord.model_validate(item).model_dump(mode="json") for item in records]
    sources = json.loads(Path(sources_path).read_text(encoding="utf-8"))
    return upsert_listings(listings, sources, db_path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--sources", type=Path, default=DEFAULT_SOURCES)
    args = parser.parse_args()
    imported = import_listings(args.input, args.db, args.sources)
    print(f"本批新增或更新 {imported} 筆；資料庫共 {count_listings(args.db)} 筆：{args.db}")


if __name__ == "__main__":
    main()
