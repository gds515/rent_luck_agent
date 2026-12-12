"""E3 房源位置與街景；約略路段供顯示及優先排序，不作精確地址或排除依據。"""
from __future__ import annotations

from functools import lru_cache
import json
import os
from urllib.parse import urlencode

from schemas.listing import Listing, ListingLocationHint, Samplelistingsrecordlocation
from services.database import PROJECT_ROOT

HINTS_PATH = PROJECT_ROOT / "data/listings/location_hints.json"
# Embed API 預設只找 50 公尺內的街景，找不到會整片黑；一律取最近的一張，放寬不影響原本找得到者。
STREET_VIEW_RADIUS_M = 200


@lru_cache(maxsize=1)
def _load() -> dict[str, ListingLocationHint]:
    hints = [ListingLocationHint.model_validate(x) for x in json.loads(HINTS_PATH.read_text(encoding="utf-8"))]
    return {h.listing_id: h for h in hints}


def _street_view(location: Samplelistingsrecordlocation | None) -> dict | None:
    """座標位置的 Google 街景；座標為約略值，畫面不一定是該房屋。

    內嵌網址會把 key 送到瀏覽器，因此使用獨立的 GOOGLE_MAPS_EMBED_API_KEY，
    不共用後端 Routes API 的 GOOGLE_MAPS_API_KEY。
    """
    if location is None or location.latitude is None or location.longitude is None:
        return None
    point = f"{location.latitude},{location.longitude}"
    key = os.getenv("GOOGLE_MAPS_EMBED_API_KEY", "").strip()
    return {
        "link_url": "https://www.google.com/maps/@?" + urlencode(
            {"api": 1, "map_action": "pano", "viewpoint": point}),
        "embed_url": "https://www.google.com/maps/embed/v1/streetview?" + urlencode(
            {"key": key, "location": point, "radius": STREET_VIEW_RADIUS_M,
             "source": "outdoor", "language": "zh-TW"}) if key else None,
    }


def location_display(listing: Listing) -> dict:
    """回傳 address 與 street_view；有來源地址時直接採用，推估路段一律標示約略。"""
    hint = _load().get(listing.listing_id)
    location = listing.location
    area = f"{location.city}{location.district}" if location else "地點未提供"
    if location and location.address:
        address = location.address if location.address.startswith(location.city) else area + location.address
    elif hint and hint.approximate_address:
        address = f"{hint.approximate_address}一帶（約略位置）"
    else:
        address = f"{area}（未提供詳細地址）" if location else area
    return {"address": address, "street_view": _street_view(location)}
