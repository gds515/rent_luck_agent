"""E4 Google Routes API 工具：查不到就回報狀態，不捏造通勤時間。"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import math
import os
import urllib.error
import urllib.request

from dotenv import load_dotenv

from schemas.base import LocationPrecision, TransportMode
from schemas.cost_commute import CommuteResult

load_dotenv()
logger = logging.getLogger(__name__)

ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
NCCU_ADDRESS = "臺北市文山區指南路二段64號"  # 國立政治大學
PROVIDER = "google_routes"
TRAVEL_MODES = {"transit": "TRANSIT", "walk": "WALK", "drive": "DRIVE", "bicycle": "BICYCLE"}
# 可查詢的定位精度 → 結果是否為近似值；district／unknown 不足以查詢。
QUERYABLE_PRECISION = {"exact": False, "approximate": True, "street": True}


def _post(url: str, body: dict, headers: dict, timeout: float) -> dict:
    request = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _is_future(departure_time: str | None) -> bool:
    if not departure_time:
        return False
    try:
        return datetime.fromisoformat(departure_time) > datetime.now(timezone.utc)
    except (ValueError, TypeError):  # 格式錯誤或未帶時區
        return False


def query_commute(
    listing_id: str,
    *,
    address: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    precision: LocationPrecision = "unknown",
    mode: TransportMode = "transit",
    destination: str = NCCU_ADDRESS,
    departure_time: str | None = None,
    api_key: str | None = None,
    timeout: float = 10,
) -> CommuteResult:
    """
    查詢房源到政大的通勤時間。

    地址不足時不呼叫 API；沒有金鑰時回報 not_queried；
    API 錯誤或逾時回報 failed；查無路線回報 no_route。
    """
    def result(status, **fields) -> CommuteResult:
        return CommuteResult(listing_id=listing_id, status=status, provider=PROVIDER, **fields)

    if latitude is not None and longitude is not None:
        origin = {"location": {"latLng": {"latitude": latitude, "longitude": longitude}}}
    elif address:
        origin = {"address": address}
    else:
        origin = None
    if origin is None or precision not in QUERYABLE_PRECISION:
        return result("insufficient_address")
    is_approximate = QUERYABLE_PRECISION[precision]

    api_key = api_key or os.getenv("GOOGLE_MAPS_API_KEY")
    if not api_key:
        return result("not_queried", is_approximate=is_approximate)

    body = {
        "origin": origin,
        "destination": {"address": destination},
        "travelMode": TRAVEL_MODES[mode],
        "languageCode": "zh-TW",
    }
    # Routes API 不接受過去的出發時間；過去或未指定時以查詢當下為準。
    if mode == "transit" and _is_future(departure_time):
        body["departureTime"] = departure_time
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": "routes.duration,routes.distanceMeters",
    }
    try:
        data = _post(ROUTES_URL, body, headers, timeout)
    except (urllib.error.URLError, TimeoutError, ValueError) as error:
        logger.warning("Routes API 查詢失敗 %s：%s", listing_id, error)
        return result("failed", is_approximate=is_approximate)

    routes = data.get("routes") or []
    if not routes:
        return result("no_route", is_approximate=is_approximate)
    route = routes[0]
    seconds = int(route.get("duration", "0s").rstrip("s"))
    return result(
        "completed",
        duration_minutes=math.ceil(seconds / 60),
        distance_meters=route.get("distanceMeters"),
        is_approximate=is_approximate,
    )
