"""E3 推估路段與街景：精度不誇大、未知保留 null、key 不混用。"""
import json

import pytest

from schemas.listing import Listing
from scripts.build_location_hints import build_hints, load_road_segments
from scripts.clean_listings import MONTHLY_OUTPUT, read_clean_csv
from services.location_hints import HINTS_PATH, location_display

LAT, LON = 24.99, 121.56


def way(name, offset_m, highway="residential"):
    """在基準點北方 offset_m 公尺建立一條東西向道路。"""
    lat = LAT + offset_m / 111_320
    return {"tags": {"name": name, "highway": highway},
            "geometry": [{"lat": lat, "lon": LON - 0.01}, {"lat": lat, "lon": LON + 0.01}]}


def record(latitude=LAT, longitude=LON, address=None):
    return {"listing_id": "L1", "location": {
        "city": "臺北市", "district": "文山區", "address": address,
        "latitude": latitude, "longitude": longitude, "location_precision": "approximate"}}


def hint_for(ways, *, listing=None):
    segments = load_road_segments({"elements": ways})
    return build_hints([listing or record()], segments)[0]


def test_nearest_road_drops_lane_detail():
    hint = hint_for([way("興隆路三段112巷5弄", 10), way("木柵路一段", 60)])
    assert hint.approximate_address == "臺北市文山區興隆路三段"
    assert hint.road_distance_m == 10


def test_non_address_roads_are_ignored():
    hint = hint_for([way("福爾摩沙高速公路", 1, "motorway"), way("貓纜維修路", 2, "service"),
                     way("仙岩路5巷", 3, "steps"), way("樟樹步道", 4), way("萬壽路", 50)])
    assert hint.approximate_address == "臺北市文山區萬壽路"


def test_too_far_or_missing_coordinates_stay_unknown():
    far = hint_for([way("萬壽路", 151)])
    missing = hint_for([way("萬壽路", 1)], listing=record(None, None))
    for hint in (far, missing):
        assert hint.approximate_address is None and hint.road_distance_m is None


def test_unusable_roads_fail():
    with pytest.raises(ValueError, match="沒有可用路段"):
        load_road_segments({"elements": [way("樟樹步道", 1)]})


def test_committed_hints_match_clean_listings():
    listings = {x["listing_id"]: x for x in read_clean_csv(MONTHLY_OUTPUT)}
    hints = json.loads(HINTS_PATH.read_text(encoding="utf-8"))
    assert len(hints) == len(listings) and {h["listing_id"] for h in hints} == set(listings)
    assert all(x["location"]["address"] is None for x in listings.values())
    for hint in hints:
        assert "巷" not in (hint["approximate_address"] or "")


def listing(listing_id, location):
    return Listing(listing_id=listing_id, title="t", source_type="open_dataset", source_name="s", location=location)


def test_display_marks_estimates_and_prefers_source_address():
    known = next(h for h in json.loads(HINTS_PATH.read_text(encoding="utf-8")) if h["approximate_address"])
    shown = location_display(listing(known["listing_id"], record()["location"]))
    assert shown["address"] == known["approximate_address"] + "一帶（約略位置）"

    sourced = location_display(listing(known["listing_id"], record(address="指南路二段1號")["location"]))
    assert sourced["address"] == "臺北市文山區指南路二段1號"

    unknown = location_display(listing("NOT-IN-HINTS", record(None, None)["location"]))
    assert unknown == {"address": "臺北市文山區（未提供詳細地址）", "street_view": None}
    assert location_display(listing("NO-LOCATION", None))["address"] == "地點未提供"


def test_street_view_embeds_only_with_its_own_key(monkeypatch):
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "server-secret")
    monkeypatch.setenv("GOOGLE_MAPS_EMBED_API_KEY", "")
    view = location_display(listing("L1", record()["location"]))["street_view"]
    assert view["embed_url"] is None
    assert "map_action=pano" in view["link_url"] and "viewpoint=24.99%2C121.56" in view["link_url"]

    monkeypatch.setenv("GOOGLE_MAPS_EMBED_API_KEY", "browser-key")
    view = location_display(listing("L1", record()["location"]))["street_view"]
    assert "key=browser-key" in view["embed_url"] and "location=24.99%2C121.56" in view["embed_url"]
    assert "radius=200" in view["embed_url"]  # 預設 50 公尺會讓部分房源黑屏
    assert "server-secret" not in str(view)


@pytest.mark.parametrize("embed_key", ["", "browser-key"])
@pytest.mark.parametrize("credential_mode", ["api_key", "vertex"])
def test_langgraph_cards_show_address_and_street_view_with_gemini_key(tmp_path, monkeypatch, embed_key, credential_mode):
    """Gemini key 或 Vertex 憑證都應使用 Gemini 流程，卡片顯示推估路段與街景。"""
    from streamlit.testing.v1 import AppTest
    import graph.workflow as workflow
    from schemas.nested import Requirementgroundtruthrecordexpected
    from services.database import PROJECT_ROOT, upsert_listings

    data = PROJECT_ROOT / "data"
    db = tmp_path / "listings.db"
    upsert_listings(
        json.loads((data / "listings/processed/sample_listings_202609.json").read_text(encoding="utf-8")),
        json.loads((data / "listings/source_metadata.json").read_text(encoding="utf-8")), db)
    expected = json.loads((data / "requirements/requirement_ground_truth.json").read_text(encoding="utf-8"))[0]["expected"]
    expected.update(rent_budget_max=15000, total_monthly_budget_max=None, room_type="independent_studio",
                    pet_requirement=None, must_have=[], nice_to_have=[], clarification_questions=[])
    requirement = Requirementgroundtruthrecordexpected.model_validate(expected)
    original = workflow.build_graph
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    if credential_mode == "api_key":
        monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    else:
        monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", str(tmp_path / "vertex.json"))
    monkeypatch.setenv("RISK_AGENT_USE_LLM", "0")
    monkeypatch.setenv("GOOGLE_MAPS_EMBED_API_KEY", embed_key)
    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)
    monkeypatch.setattr("tools.routes_tool.VERTEX_CREDENTIALS_PATH", tmp_path / "missing.json")
    monkeypatch.setattr(workflow, "build_graph", lambda: original(db_path=db, extractor=lambda _: requirement))

    app = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)
    app.run()
    app.chat_input[0].set_value("月租 15000 以下獨立套房").run()
    assert not app.exception
    cards = [m.value for m in app.markdown if 'class="mag-card"' in m.value]
    assert len(cards) == 2
    assert all("約略位置" in card and "非房屋實照" in card and "map_action=pano" in card for card in cards)
    assert all(("<iframe" in card) == bool(embed_key) for card in cards)
