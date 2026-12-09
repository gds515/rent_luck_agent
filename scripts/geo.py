"""文山區範圍內的平面距離與行政界線判斷。"""
from __future__ import annotations

from functools import lru_cache
import json
import math

from services.database import PROJECT_ROOT

# [緯度, 經度] 依序排列、首尾相同；© OpenStreetMap contributors，ODbL 1.0（relation 2881105）。
BOUNDARY_PATH = PROJECT_ROOT / "config/wenshan_boundary.json"
# 來源座標是約略值，界線旁的房源可能略為超出；超過此距離才視為座標錯誤。
BOUNDARY_TOLERANCE_M = 150

Point = tuple[float, float]


def to_meters(latitude: float, longitude: float) -> Point:
    """以文山區為中心的平面近似；區內距離的誤差可忽略。"""
    return (
        (longitude - 121.56) * 111_320 * math.cos(math.radians(24.99)),
        (latitude - 24.99) * 111_320,
    )


def segment_distance(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dy * dy
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length)) if length else 0.0
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


@lru_cache(maxsize=1)
def _boundary() -> list[tuple[Point, Point]]:
    ring = [to_meters(*p) for p in json.loads(BOUNDARY_PATH.read_text(encoding="utf-8"))]
    return list(zip(ring, ring[1:]))


def in_wenshan(latitude: float, longitude: float) -> bool:
    """座標在文山區內，或在界線外的容許誤差以內。"""
    p = to_meters(latitude, longitude)
    inside = False
    for a, b in _boundary():
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]:
            inside = not inside
    return inside or min(segment_distance(p, a, b) for a, b in _boundary()) <= BOUNDARY_TOLERANCE_M
