"""實際 SQLite → E3 → E5 的流程與失敗分支。"""
import json
from pathlib import Path

import pytest

from graph.workflow import build_database_graph
from schemas.requirement import Requirement
from scripts.import_listings import import_listings

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "sample.db"
    import_listings(ROOT / "data/listings/processed/sample_listings_202609.json", path)
    return path


def state(**requirement_changes):
    return {
        "execution_id": "INTEGRATION", "requirement_version": 3,
        "raw_input": "文山區獨立套房，租金一萬五以下",
        "requirement": Requirement(requirement_id="REQ", raw_input="測試需求",
                                   rent_budget_max=15000, room_type="independent_studio",
                                   **requirement_changes),
    }


def test_real_discovery_then_risk(database):
    result = build_database_graph(db_path=database).invoke(state())
    assert len(result["listings"]) == len(result["risk_results"]) == 2
    assert {r.listing_id for r in result["risk_results"]} == {r.listing_id for r in result["listings"]}
    assert result["completed_agents"] == ["requirement", "discovery", "risk"]
    assert result["pending_agents"] == ["cost_commute", "comparison"]
    assert result["workflow_status"] == "partial"
    assert result["execution_id"] == "INTEGRATION"
    assert result["requirement_version"] == 3
    assert not result["errors"]


def test_missing_requirement_stops_before_database(tmp_path):
    path = tmp_path / "absent.db"
    result = build_database_graph(db_path=path).invoke({
        "execution_id": "RUN", "requirement_version": 1, "raw_input": "我要找房子",
    })
    assert result["workflow_status"] == "needs_input"
    assert result["clarification_questions"]
    assert result["listings"] == result["risk_results"] == []
    assert not path.exists()


def test_incomplete_requirement_stops_before_database(tmp_path):
    result = build_database_graph(db_path=tmp_path / "absent.db").invoke(state(
        missing_required_fields=["destination"], clarification_questions=["通勤目的地？"],
    ))
    assert result["workflow_status"] == "needs_input"
    assert result["clarification_questions"] == ["通勤目的地？"]


def test_discovery_failure_skips_risk(tmp_path):
    result = build_database_graph(db_path=tmp_path / "absent.db").invoke(state())
    assert result["workflow_status"] == "failed"
    assert result["risk_results"] == []
    assert result["completed_agents"] == ["requirement"]


def test_risk_failure_is_preserved(database, tmp_path):
    result = build_database_graph(db_path=database, market_reference_path=tmp_path / "absent.json").invoke(state())
    assert result["workflow_status"] == "failed"
    assert result["errors"]
    assert "risk" in result["pending_agents"]


def test_no_candidates_does_not_read_market_file(database, tmp_path):
    initial = state()
    initial["requirement"].rent_budget_max = 1
    result = build_database_graph(db_path=database, market_reference_path=tmp_path / "absent.json").invoke(initial)
    assert result["listings"] == result["risk_results"] == []
    assert not result["errors"]
    assert "risk" in result["completed_agents"]
