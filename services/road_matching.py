"""Approximate road matching using the existing location hints, never exact addresses."""
from functools import lru_cache
import re

from services.location_hints import _load

_DIGITS = str.maketrans("１２３４５６７８９123456789", "一二三四五六七八九一二三四五六七八九")


def _normalise(text):
    return re.sub(r"\s+", "", text or "").replace("台", "臺").translate(_DIGITS)


@lru_cache(maxsize=1)
def _road_names():
    names = set()
    for hint in _load().values():
        address = _normalise(hint.approximate_address)
        address = re.sub(r"^.*?[縣市].*?區", "", address)
        match = re.match(r"(.+?[路街])", address)
        if match:
            names.add(match.group(1))
    return sorted(names, key=len, reverse=True)


def requested_roads(raw_input):
    """Find road names from the hint dataset; later turns replace earlier road requests."""
    result = []
    for line in raw_input.splitlines():
        text = _normalise(line)
        if re.search(r"(?:路段|路名|道路).{0,5}(?:不限|不拘|都可以)", text):
            result = []
            continue
        found = []
        for base in _road_names():
            for match in re.finditer(re.escape(base) + r"(?:[一二三四五六七八九十]+段)?", text):
                prefix = text[max(0, match.start() - 6):match.start()]
                if any(word in prefix for word in ("避開", "避免", "不要", "不住", "不想住", "通勤到", "上班到")):
                    continue
                if any(start <= match.start() < end for start, end, _ in found):
                    continue
                found.append((match.start(), match.end(), match.group()))
        if found:
            result = list(dict.fromkeys(road for _, _, road in sorted(found)))
    return result


def match_road(listing, roads):
    """Return match / other / unknown; all road hints are approximate."""
    if not roads:
        return None
    hint = _load().get(listing.listing_id)
    address = listing.location.address if listing.location and listing.location.address else None
    address = _normalise(address or (hint.approximate_address if hint else None))
    if not address:
        return "unknown"
    for road in roads:
        if re.search(re.escape(road) + (r"(?![一二三四五六七八九十]+段)" if road.endswith("段") else ""), address):
            return "match"
    return "other"
