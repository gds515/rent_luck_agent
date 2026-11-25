"""E4 Google Routes API 工具：查不到就回報狀態，不捏造通勤時間。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import math
import os
import time
import urllib.error
import urllib.request

from dotenv import load_dotenv

from schemas.base import LocationPrecision, TransportMode
from schemas.cost_commute import CommuteResult

load_dotenv()

ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
NCCU_ADDRESS = "臺北市文山區指南路二段64號"  # 國立政治大學
PROVIDER = "google_routes"
TRAVEL_MODES = {"transit": "TRANSIT", "walk": "WALK", "drive": "DRIVE", "bicycle": "BICYCLE"}
# 可查詢的定位精度 → 結果是否為近似值；district／unknown 不足以查詢。
QUERYABLE_PRECISION = {"exact": False, "approximate": True, "street": True}
TAIPEI = timezone(timedelta(hours=8))
RETRY_DELAY = 1.0  # 暫時性錯誤重試前等待的秒數


def _post(url: str, body: dict, headers: dict, timeout: float) -> dict:
    request = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _post_with_retry(url: str, body: dict, headers: dict, timeout: float) -> dict:
    """5xx、連線失敗或逾時重試一次；4xx 為金鑰或請求錯誤，重試無效，直接拋出。"""
    try:
        return _post(url, body, headers, timeout)
    except urllib.error.HTTPError as error:
        if error.code < 500:
            raise
    except (urllib.error.URLError, TimeoutError):
        pass
    time.sleep(RETRY_DELAY)
    return _post(url, body, headers, timeout)


def next_weekday_morning(now: datetime | None = None) -> datetime:
    """下一個平日早上 8:00（臺北時間），讓每間房源都用同一個通勤時段比較。"""
    now = (now or datetime.now(TAIPEI)).astimezone(TAIPEI)
    candidate = now.replace(hour=8, minute=0, second=0, microsecond=0)
    if candidate <= now:
        candidate += timedelta(days=1)
    while candidate.weekday() >= 5:
        candidate += timedelta(days=1)
    return candidate


def _departure(departure_time: str | None) -> str:
    """Routes API 不接受過去的時間；未指定、格式錯誤或已過去時改用下一個平日早上。"""
    try:
        requested = datetime.fromisoformat(departure_time) if departure_time else None
        if requested and requested > datetime.now(TAIPEI):
            return requested.isoformat()
    except (ValueError, TypeError):  # 格式錯誤或未帶時區
        pass
    return next_weekday_morning().isoformat()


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
    errors: list[str] | None = None,
) -> CommuteResult:
    """
    查詢房源到政大的通勤時間。

    地址不足時不呼叫 API；沒有金鑰時回報 not_queried；
    API 錯誤、逾時或回應不完整回報 failed；查無路線回報 no_route。
    失敗原因會加入 errors（若有提供）。
    """
    def result(status, **fields) -> CommuteResult:
        return CommuteResult(listing_id=listing_id, status=status, provider=PROVIDER, mode=mode, **fields)

    def fail(message: str) -> CommuteResult:
        if errors is not None:
            errors.append(f"{listing_id} 通勤查詢失敗：{message}")
        return result("failed", is_approximate=is_approximate)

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
    # 大眾運輸班次依時段而異，固定出發時間才能公平比較；其他交通方式不受影響。
    if mode == "transit":
        body["departureTime"] = _departure(departure_time)
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": "routes.duration,routes.distanceMeters",
    }
    try:
        data = _post_with_retry(ROUTES_URL, body, headers, timeout)
    except urllib.error.HTTPError as error:
        if error.code < 500:
            return fail(f"HTTP {error.code}，請檢查 GOOGLE_MAPS_API_KEY 及 Routes API 是否啟用（重試無效）")
        return fail(f"HTTP {error.code}，Google 端暫時性錯誤，已自動重試一次，可稍後重試")
    except (urllib.error.URLError, TimeoutError) as error:
        return fail(f"連線失敗或逾時（{error}），已自動重試一次，可稍後重試")
    except ValueError:
        return fail("回應不是有效的 JSON")

    routes = data.get("routes") or []
    if not routes:
        return result("no_route", is_approximate=is_approximate)
    route = routes[0]
    duration = route.get("duration")
    if not duration:  
        return fail("回應缺少通勤時間")
    try:
        seconds = int(duration.rstrip("s"))
    except ValueError:
        return fail(f"無法解析通勤時間 {duration!r}")
    return result(
        "completed",
        duration_minutes=math.ceil(seconds / 60),
        distance_meters=route.get("distanceMeters"),
        is_approximate=is_approximate,
    )
