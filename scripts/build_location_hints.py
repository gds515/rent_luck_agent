"""由約略座標推估房源所在路段，供前端展示。

只輸出到「路／街＋段」：原始座標本身是約略位置，不推估巷弄與門牌。
結果另存 location_hints.json，不改動 Listing、清理後 CSV 或 SQLite。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

from schemas.listing import ListingLocationHint
from scripts.clean_listings import MONTHLY_OUTPUT as CLEAN_CSV, read_clean_csv
from scripts.geo import Point, segment_distance, to_meters
from services.location_hints import HINTS_PATH

# 路段名稱只保留到「段」；捨棄巷弄，避免呈現座標不足以支持的精度。
ROAD_NAME = re.compile(r"^(.+?[路街](?:[一二三四五六七八九十]+段)?)")
NOT_ADDRESS_ROAD = re.compile(r"高速|快速|高架|匝道|維修|步道|自行車")
# 一般門牌不會編在這些道路類型上。
SKIPPED_HIGHWAYS = {
    "motorway", "motorway_link", "trunk", "trunk_link", "footway", "path",
    "steps", "track", "cycleway", "proposed", "rest_area",
}
MAX_ROAD_DISTANCE_M = 150


def load_road_segments(overpass: dict) -> list[tuple[str, Point, Point]]:
    segments = []
    for way in overpass["elements"]:
        tags = way["tags"]
        match = ROAD_NAME.match(tags["name"])
        if not match or tags["highway"] in SKIPPED_HIGHWAYS or NOT_ADDRESS_ROAD.search(tags["name"]):
            continue
        points = [to_meters(p["lat"], p["lon"]) for p in way["geometry"]]
        segments += [(match[1], a, b) for a, b in zip(points, points[1:])]
    if not segments:
        raise ValueError("道路資料沒有可用路段")
    return segments


def build_hints(
    listings: list[dict], segments: list[tuple[str, Point, Point]],
) -> list[ListingLocationHint]:
    """座標缺漏，或最近路段超過距離門檻時保留 null。"""
    hints = []
    for listing in listings:
        location = listing["location"]
        address = road_m = None
        if location["latitude"] is not None and location["longitude"] is not None:
            point = to_meters(location["latitude"], location["longitude"])
            distance, road = min((segment_distance(point, a, b), name) for name, a, b in segments)
            if distance <= MAX_ROAD_DISTANCE_M:
                address = f"{location['city']}{location['district']}{road}"
                road_m = round(distance)
        hints.append(ListingLocationHint(
            listing_id=listing["listing_id"], approximate_address=address, road_distance_m=road_m,
        ))
    return hints


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--roads", type=Path, required=True, help="Overpass 匯出的文山區道路 JSON")
    parser.add_argument("--input", type=Path, default=CLEAN_CSV)
    parser.add_argument("--output", type=Path, default=HINTS_PATH)
    args = parser.parse_args()
    segments = load_road_segments(json.loads(args.roads.read_text(encoding="utf-8")))
    hints = build_hints(read_clean_csv(args.input), segments)
    # 一筆一行，方便檢視差異。
    lines = ",\n".join(json.dumps(h.model_dump(), ensure_ascii=False) for h in hints)
    args.output.write_text(f"[\n{lines}\n]\n", encoding="utf-8")
    print(f"共 {len(hints)} 筆；有推估路段 {sum(h.approximate_address is not None for h in hints)} 筆")


if __name__ == "__main__":
    main()
