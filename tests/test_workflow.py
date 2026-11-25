"""End-to-end workflow tests using real agents and an isolated SQLite database."""
import json
from pathlib import Path
import pytest
from graph.workflow import build_graph
from schemas.nested import Requirementgroundtruthrecordexpected
from schemas.listing import Listing
from services.database import initialize_database, upsert_listings

ROOT = Path(__file__).resolve().parents[1]

@pytest.fixture
def extracted():
    data = json.loads((ROOT / 'data/requirements/requirement_ground_truth.json').read_text(encoding='utf-8'))[0]['expected']
    data.update(rent_budget_max=15000, total_monthly_budget_max=None, room_type='independent_studio',
                pet_requirement=None, commute_is_hard_constraint=False, preferred_areas=[], must_have=[], nice_to_have=[], clarification_questions=[])
    return Requirementgroundtruthrecordexpected.model_validate(data)

@pytest.fixture
def db(tmp_path):
    path = tmp_path / 'listings.db'
    initialize_database(path)
    raw = json.loads((ROOT / 'data/listings/processed/sample_listings_202609.json').read_text(encoding='utf-8'))
    sources = json.loads((ROOT / 'data/listings/source_metadata.json').read_text(encoding='utf-8'))
    upsert_listings([Listing.model_validate(x) for x in raw], sources, db_path=path)
    return path

@pytest.fixture
def initial():
    return {'execution_id': 'test', 'requirement_version': 1, 'raw_input': '月租 15000 以下獨立套房'}

def test_full_workflow(db, extracted, initial, monkeypatch):
    monkeypatch.setenv('RISK_AGENT_USE_LLM', '0')
    monkeypatch.delenv('GOOGLE_MAPS_API_KEY', raising=False)
    result = build_graph(db_path=db, extractor=lambda _: extracted).invoke(initial)
    assert result['workflow_status'] in ('completed', 'partial')
    assert set(result['completed_agents']) == {'requirement', 'discovery', 'cost_commute', 'risk', 'comparison'}
    ids = {x.listing_id for x in result['listings']}
    assert ids and ids == {x.listing_id for x in result['cost_results']} == {x.listing_id for x in result['risk_results']}
    assert ids == {x.listing_id for x in result['comparison_result'].results}
    assert all(x.total_score is None for x in result['comparison_result'].results)
    assert result['decision_report']['listing_count'] == len(ids)

def test_missing_budget_asks_before_search(db, extracted, initial):
    extracted.rent_budget_max = None
    result = build_graph(db_path=db, extractor=lambda _: extracted).invoke(initial)
    assert result['workflow_status'] == 'needs_input'
    assert result['clarification_questions'] and not result['listings']

def test_missing_database_reports_failure(tmp_path, extracted, initial):
    result = build_graph(db_path=tmp_path / 'missing.db', extractor=lambda _: extracted).invoke(initial)
    assert result['workflow_status'] == 'failed' and result['errors']
    assert 'comparison' in result['pending_agents']

def test_no_matches_ends_normally(db, extracted, initial):
    extracted.rent_budget_max = 1
    result = build_graph(db_path=db, extractor=lambda _: extracted).invoke(initial)
    assert not result['listings'] and result['comparison_result'] is None
    assert result['workflow_status'] == 'completed'

def test_gemini_failure_is_reported(db, initial):
    def fail(_):
        raise RuntimeError('model unavailable')
    result = build_graph(db_path=db, extractor=fail).invoke(initial)
    assert result['workflow_status'] == 'failed' and result['errors']

def test_empty_input_raises(initial):
    initial['raw_input'] = ''
    with pytest.raises(ValueError, match='raw_input'):
        build_graph().invoke(initial)

def test_risk_failure_keeps_results_pending(db, extracted, initial, monkeypatch):
    monkeypatch.setenv('RISK_AGENT_USE_LLM', '0')
    def fail(*args, **kwargs):
        raise RuntimeError('risk unavailable')
    monkeypatch.setattr('agents.risk_agent.run_risk_agent', fail)
    result = build_graph(db_path=db, extractor=lambda _: extracted).invoke(initial)
    assert result['workflow_status'] == 'partial'
    assert result['errors'] and result['comparison_result']
    assert all(x.category.value != 'recommended' for x in result['comparison_result'].results)

def test_streamlit_submission_runs_workflow(db, extracted, monkeypatch):
    from streamlit.testing.v1 import AppTest
    import graph.workflow as workflow
    monkeypatch.setenv('RISK_AGENT_USE_LLM', '0')
    monkeypatch.delenv('GOOGLE_MAPS_API_KEY', raising=False)
    original = workflow.build_graph
    monkeypatch.setattr(workflow, 'build_graph', lambda: original(db_path=db, extractor=lambda _: extracted))
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=30).run()
    app.text_area[0].input('月租 15000 以下獨立套房')
    app.button[0].click().run()
    assert not app.exception
    assert len(app.tabs) == 4
    assert any('分析狀態' in heading.value for heading in app.subheader)
