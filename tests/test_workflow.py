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

def test_workflow_filters_rent_range(db, extracted, initial, monkeypatch):
    monkeypatch.setenv('RISK_AGENT_USE_LLM', '0')
    monkeypatch.delenv('GOOGLE_MAPS_API_KEY', raising=False)
    extracted.rent_budget_min = 8000
    extracted.rent_budget_max = 10000
    extracted.room_type = None
    initial['raw_input'] = '月租 8000～10000 元，房型不限'
    result = build_graph(db_path=db, extractor=lambda _: extracted).invoke(initial)
    assert result['requirement'].rent_budget_min == 8000
    assert result['requirement'].rent_budget_max == 10000
    assert {listing.rent for listing in result['listings']} == {8900, 9000, 10000}

def test_missing_budget_asks_before_search(db, extracted, initial):
    extracted.rent_budget_max = None
    result = build_graph(db_path=db, extractor=lambda _: extracted).invoke(initial)
    assert result['workflow_status'] == 'needs_input'
    assert result['clarification_questions'] and not result['listings']

def test_asks_room_type_and_commute_before_search_and_accepts_unrestricted(db, extracted, initial, monkeypatch):
    monkeypatch.setenv('RISK_AGENT_USE_LLM', '0')
    monkeypatch.delenv('GOOGLE_MAPS_API_KEY', raising=False)
    extracted.room_type = None
    extracted.commute_max_minutes = None
    extracted.transport_mode = None
    initial['raw_input'] = '月租 15000 以內'
    graph = build_graph(db_path=db, extractor=lambda _: extracted)
    first = graph.invoke(initial)
    assert first['workflow_status'] == 'needs_input' and not first['listings']
    assert len(first['clarification_questions']) == 2
    assert any('房型' in q for q in first['clarification_questions'])
    assert any('通勤' in q for q in first['clarification_questions'])
    initial['raw_input'] += '\n房型不限，通勤不限'
    result = graph.invoke(initial)
    assert result['workflow_status'] in ('completed', 'partial')
    assert result['listings'] and not result['clarification_questions']

def test_asks_only_for_missing_preference(db, extracted, initial):
    extracted.commute_max_minutes = None
    extracted.transport_mode = None
    result = build_graph(db_path=db, extractor=lambda _: extracted).invoke(initial)
    assert result['workflow_status'] == 'needs_input'
    assert len(result['clarification_questions']) == 1 and '通勤' in result['clarification_questions'][0]

def test_chat_clarifies_preferences_over_multiple_turns(db, extracted, monkeypatch):
    from streamlit.testing.v1 import AppTest
    import graph.workflow as workflow
    monkeypatch.setenv('RISK_AGENT_USE_LLM', '0')
    monkeypatch.delenv('GOOGLE_MAPS_API_KEY', raising=False)
    original = workflow.build_graph
    def extract(raw):
        return extracted.model_copy(update={'room_type': 'independent_studio' if '獨立套房' in raw else None,
                                            'commute_max_minutes': None, 'transport_mode': None})
    monkeypatch.setattr(workflow, 'build_graph', lambda: original(db_path=db, extractor=extract))
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=30).run()
    app.chat_input[0].set_value('月租 15000 以內').run()
    assert app.session_state['lg_result']['workflow_status'] == 'needs_input'
    assert len(app.session_state['lg_result']['clarification_questions']) == 2
    assert sum('為了繼續分析，請幫我補充' in m.value for m in app.markdown) == 1
    app.run()
    assert sum('為了繼續分析，請幫我補充' in m.value for m in app.markdown) == 1
    app.chat_input[0].set_value('獨立套房').run()
    assert app.session_state['lg_result']['workflow_status'] == 'needs_input'
    assert len(app.session_state['lg_result']['clarification_questions']) == 1
    app.chat_input[0].set_value('不限').run()
    assert not app.exception
    assert app.session_state['lg_result']['workflow_status'] in ('completed', 'partial')
    assert app.session_state['lg_result']['requirement'].room_type == 'independent_studio'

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

def test_risk_checks_all_listings_but_limits_gemini(monkeypatch):
    from graph import workflow
    from schemas.risk import RiskResult
    seen = []
    monkeypatch.setattr(workflow.risk_agent, 'load_rules', lambda: [])
    monkeypatch.setattr(workflow.risk_agent, 'get_llm_or_none', lambda: object())
    monkeypatch.setattr(workflow.risk_agent, 'load_market_references', lambda: None)
    def analyze(listing, rules, requirement, llm):
        seen.append(llm is not None)
        return RiskResult(listing_id=listing['listing_id'], risk_level='low', risk_score=0)
    monkeypatch.setattr(workflow.risk_agent, 'run_risk_agent', analyze)
    listings = [Listing(listing_id=f'L{i}', title='房源', source_type='open_dataset', source_name='test') for i in range(5)]
    result = workflow.risk_node({'listings': listings, 'requirement': None})
    assert seen == [True, True, True, False, False]
    assert len(result['risk_results']) == 5
    assert result['risk_rules_only_count'] == 2

def test_streamlit_submission_runs_workflow(db, extracted, monkeypatch):
    from streamlit.testing.v1 import AppTest
    import graph.workflow as workflow
    import tools.db_adapter as db_adapter
    monkeypatch.setenv('RISK_AGENT_USE_LLM', '0')
    monkeypatch.delenv('GOOGLE_MAPS_API_KEY', raising=False)
    original = workflow.build_graph
    monkeypatch.setattr(db_adapter, 'fetch_evaluated_listings_from_db', lambda **kwargs: [])
    monkeypatch.setattr(workflow, 'build_graph', lambda: original(db_path=db, extractor=lambda _: extracted))
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=30).run()
    assert len(app.chat_input) == 1 and len(app.text_area) == 0
    assert not app.sidebar.radio and not app.sidebar.slider and not app.sidebar.checkbox
    assert len(app.sidebar.number_input) == 4
    assert [widget.label for widget in app.sidebar.selectbox] == ['單頁顯示筆數上限']
    app.chat_input[0].set_value('月租 15000 以下獨立套房').run()
    assert not app.exception
    assert len(app.tabs) == 2
    assert app.session_state['lg_result']['workflow_status'] in ('completed', 'partial')
    app.chat_input[0].set_value('改成月租 18000 以下').run()
    assert not app.exception
    assert '月租 15000 以下獨立套房\n改成月租 18000 以下' == app.session_state['lg_result']['raw_input']
    assert [message['role'] for message in app.session_state['chat_messages']] == [
        'assistant', 'user', 'user']
    chat_area = app.expander[0]
    assert len(chat_area.children[0].children) == 4
    assert chat_area.children[1].type == 'chat_input'
