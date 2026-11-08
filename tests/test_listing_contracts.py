"""E3 房源契約：確認新舊資料都能跨 Agent 與 Shared State 傳遞。"""
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from schemas.common import SharedStateExampleConfig
from schemas.cost_commute import CommuteCasesRecord
from schemas.listing import Listing, SampleListingsRecord, SourceMetadataRecord
from schemas.nested import Sharedstateexampleconfiglistingsitem
from schemas.requirement import Requirement
from scripts.convert_listing_samples import SOURCE_ID, convert_row


DATA = Path(__file__).resolve().parents[1] / "data"
MODELS = [SampleListingsRecord, Listing, Sharedstateexampleconfiglistingsitem]
PRIVATE_ROOM = "private_room_shared_bathroom"


def read_json(relative):
    return json.loads((DATA / relative).read_text(encoding="utf-8"))


@pytest.mark.parametrize("model", MODELS)
def test_legacy_listing_can_omit_new_fields(model):
    """舊版資料沒有新增欄位時，三種房源模型都應提供相同預設值。"""
    sample = read_json("listings/sample_listings.json")[0]
    sample.pop("source_id")
    sample.pop("title_origin")

    parsed = model.model_validate(sample)
    assert parsed.source_id is None
    assert parsed.title_origin == "unknown"


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("origin", ["original", "generated", "unknown"])
def test_title_origin_values_are_shared(model, origin):
    sample = read_json("listings/sample_listings.json")[0]
    sample["title_origin"] = origin
    assert model.model_validate(sample).title_origin == origin


@pytest.mark.parametrize("model", MODELS)
def test_unrecognized_title_origin_is_rejected(model):
    sample = read_json("listings/sample_listings.json")[0]
    sample["title_origin"] = "made_up_origin"
    with pytest.raises(ValidationError):
        model.model_validate(sample)


def test_new_listings_round_trip_through_shared_state():
    """完整傳遞十筆新版房源，避免單筆通過但 Shared State 拒絕欄位。"""
    samples = read_json("listings/processed/sample_listings_202609.json")
    state = read_json("evaluation/shared_state_example.json")
    state["listings"] = samples

    restored = SharedStateExampleConfig.model_validate(state).model_dump(mode="json")
    assert restored["listings"] == samples
    for sample in restored["listings"]:
        assert Listing.model_validate(sample).source_id == SOURCE_ID


def test_listing_sources_resolve_to_metadata():
    """來源 ID 必須能找到紀錄，且名稱、類型與資料期間一致。"""
    metadata = read_json("listings/source_metadata.json")
    assert len({item["source_id"] for item in metadata}) == len(metadata)
    sources = {
        item["source_id"]: SourceMetadataRecord.model_validate(item)
        for item in metadata
    }
    samples = read_json("listings/sample_listings.json")
    samples += read_json("listings/processed/sample_listings_202609.json")
    samples += read_json("evaluation/shared_state_example.json")["listings"]
    for sample in samples:
        source = sources[sample["source_id"]]
        assert sample["source_name"] == source.source_name
        assert sample["source_type"] == source.source_type
        assert sample["source_date"].startswith(source.dataset_period)


def test_private_room_label_matches_requirement_and_shared_state():
    """Q010 的雅房需求必須和 L002 的雅房分類一致。"""
    expected = next(
        item["expected"]
        for item in read_json("requirements/requirement_ground_truth.json")
        if item["case_id"] == "Q010"
    )
    requirement = Requirement.model_validate({
        "requirement_id": "Q010",
        "raw_input": "月租1.2萬以下，想找雅房。",
        **expected,
    })
    assert requirement.room_type == PRIVATE_ROOM
    for samples in [
        read_json("listings/sample_listings.json"),
        read_json("evaluation/shared_state_example.json")["listings"],
    ]:
        sample = next(item for item in samples if item["listing_id"] == "L002")
        assert Listing.model_validate(sample).room_type == requirement.room_type


def test_commute_case_accepts_approximate_origin():
    case = read_json("commute/commute_cases.json")[0]
    case.update({
        "origin": "24.99,121.55",
        "origin_precision": "approximate",
        "expected_is_approximate": True,
    })
    assert CommuteCasesRecord.model_validate(case).origin_precision == "approximate"


@pytest.fixture
def csv_row():
    # 使用合成輸入，測試不依賴未提交 Git 的本地原始 CSV。
    return {
        "最大物件編號": "TEST001",
        "縣市": "17",
        "鄉鎮市區": "1709",
        "物件類型": "3",
        "常見約略地點_x": "24.99",
        "常見約略地點_y": "121.55",
        "月租金": "9000",
        "月管理費": "0",
        "押金金額": "-",
        "坪數": "7",
    }


def test_conversion_preserves_id_and_marks_provenance(csv_row):
    sample = convert_row(csv_row)
    assert sample["listing_id"] == "OPEN-202609-TEST001"
    assert sample["source_record_id"] == "TEST001"
    assert sample["source_id"] == SOURCE_ID
    assert sample["title_origin"] == "generated"
    assert sample["room_type"] == PRIVATE_ROOM
    assert sample["location"]["location_precision"] == "approximate"
    assert sample["location"]["latitude"] == 24.99
    assert sample["location"]["longitude"] == 121.55
    # 零元與未知金額的差異也必須在轉換後保留。
    assert sample["management_fee"] == 0
    assert sample["deposit"] is None
    assert "deposit" in sample["missing_fields"]


@pytest.mark.parametrize("missing", [
    ("常見約略地點_x",),
    ("常見約略地點_y",),
    ("常見約略地點_x", "常見約略地點_y"),
])
def test_incomplete_coordinates_fall_back_to_district(csv_row, missing):
    for field in missing:
        csv_row[field] = "-"
    sample = convert_row(csv_row)
    assert sample["location"]["location_precision"] == "district"
    for field, target in [
        ("常見約略地點_x", "latitude"),
        ("常見約略地點_y", "longitude"),
    ]:
        if field in missing:
            assert sample["location"][target] is None
            assert f"location.{target}" in sample["missing_fields"]


@pytest.mark.parametrize("field,value", [
    ("常見約略地點_x", "121.55"),
    ("常見約略地點_y", "181"),
])
def test_invalid_coordinates_are_rejected(csv_row, field, value):
    csv_row[field] = value
    with pytest.raises(ValueError):
        convert_row(csv_row)
