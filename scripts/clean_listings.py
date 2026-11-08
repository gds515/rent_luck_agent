"""將 2026-09 原始 CSV 清理為通過驗證、可供其他組員匯入的標準房源 CSV。"""
from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path
import tempfile

from schemas.listing import SampleListingsRecord
from scripts.convert_listing_samples import PROJECT_ROOT, convert_row

DEFAULT_INPUT = PROJECT_ROOT / "data/listings/raw/2026-09/tw-rental-data/202609-deduplicated.csv"
DEFAULT_OUTPUT = PROJECT_ROOT / "data/listings/processed/clean_listings_202609.csv"
JSON_FIELDS = {"location", "equipment", "missing_fields"}
REQUIRED_COLUMNS = {
    "最大物件編號", "縣市", "鄉鎮市區", "物件類型", "月租金",
    "月管理費", "押金金額", "坪數",
}


def clean_listings(input_path: Path | str, output_path: Path | str) -> dict[str, int]:
    """保留文山區資料，逐筆驗證並依識別碼去重，完成後再替換輸出檔。

    遇到無效資料或同一識別碼內容衝突時，停止整批處理並保留先前的輸出。
    只匯出符合共用資料模型的標準欄位。
    """
    input_path, output_path = Path(input_path), Path(output_path)
    if input_path.resolve() == output_path.resolve():
        raise ValueError("輸出路徑不可覆寫原始 CSV")
    report = {"input_rows": 0, "outside_district": 0, "duplicates": 0, "output_rows": 0}
    records = {}
    with input_path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        columns = ["".join(c.split()).replace("？", "?") for c in (reader.fieldnames or [])]
        if len(columns) != len(set(columns)):
            raise ValueError("欄位名稱正規化後發生重複")
        missing = REQUIRED_COLUMNS - set(columns)
        if missing:
            raise ValueError(f"CSV 缺少必要欄位：{', '.join(sorted(missing))}")
        reader.fieldnames = columns
        for row in reader:
            report["input_rows"] += 1
            if None in row:
                raise ValueError(f"CSV 第 {reader.line_num} 行欄位數不符")
            row = {key: (value or "").strip() for key, value in row.items()}
            if row["縣市"] != "17" or row["鄉鎮市區"] != "1709":
                report["outside_district"] += 1
                continue
            try:
                listing = convert_row(row)
            except (ValueError, KeyError, ArithmeticError) as error:
                raise ValueError(f"CSV 第 {reader.line_num} 行無法轉換：{error}") from error
            listing_id = listing["listing_id"]
            if listing_id in records:
                if records[listing_id] != listing:
                    raise ValueError(f"同一 listing_id 的內容衝突：{listing_id}")
                report["duplicates"] += 1
            else:
                records[listing_id] = listing
    if not records:
        raise ValueError("CSV 沒有可匯出的文山區房源；保留既有輸出")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8-sig", newline="", dir=output_path.parent,
            prefix=output_path.name + ".", suffix=".tmp", delete=False,
        ) as stream:
            temporary = Path(stream.name)
            writer = csv.DictWriter(stream, fieldnames=list(SampleListingsRecord.model_fields))
            writer.writeheader()
            for listing_id in sorted(records):
                listing = records[listing_id]
                writer.writerow({
                    key: json.dumps(value, ensure_ascii=False, allow_nan=False)
                    if key in JSON_FIELDS else value
                    for key, value in listing.items()
                })
        os.replace(temporary, output_path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    report["output_rows"] = len(records)
    return report


def read_clean_csv(path: Path | str) -> list[dict]:
    """還原儲存在 CSV 儲存格中的巢狀 JSON，並保留未知金額與零元的差異。"""
    listings = []
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if None in row:
                raise ValueError("清理後 CSV 的欄位數不符")
            decoded = {
                key: json.loads(value) if key in JSON_FIELDS and value else
                (None if value in (None, "") else value)
                for key, value in row.items()
            }
            listings.append(SampleListingsRecord.model_validate(decoded).model_dump(mode="json"))
    return listings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    report = clean_listings(args.input, args.output)
    print(json.dumps(report, ensure_ascii=False))
    print(f"標準房源 CSV 已儲存至：{args.output}")


if __name__ == "__main__":
    main()
