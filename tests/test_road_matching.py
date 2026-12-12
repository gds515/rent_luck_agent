from types import SimpleNamespace

from agents.discovery_agent import discover_listings
from schemas.listing import Listing
from schemas.requirement import Requirement
from services import road_matching


def test_road_request_normalises_section_and_allows_later_change(monkeypatch):
    monkeypatch.setattr(road_matching, '_road_names', lambda: ['興隆路', '木柵路'])
    assert road_matching.requested_roads('希望住興隆路3段附近') == ['興隆路三段']
    assert road_matching.requested_roads('興隆路三段\n改成木柵路二段') == ['木柵路二段']
    assert road_matching.requested_roads('興隆路三段\n路段不限') == []
    assert road_matching.requested_roads('不要住興隆路') == []


def test_discovery_prioritises_approximate_road_without_excluding_others(monkeypatch):
    monkeypatch.setattr(road_matching, '_road_names', lambda: ['興隆路'])
    monkeypatch.setattr(road_matching, '_load', lambda: {
        'near': SimpleNamespace(approximate_address='臺北市文山區興隆路三段'),
        'other': SimpleNamespace(approximate_address='臺北市文山區興隆路二段')})
    def listing(listing_id, rent):
        return Listing(listing_id=listing_id, title='房源', source_type='open_dataset', source_name='test', rent=rent)
    monkeypatch.setattr('agents.discovery_agent.query_listings', lambda *args, **kwargs: [listing('other', 5000), listing('near', 9000), listing('unknown', 4000)])
    req = Requirement(requirement_id='R', raw_input='月租一萬內，想住興隆路3段', rent_budget_max=10000)
    result = discover_listings(req, execution_id='E', requirement_version=1, limit=None).result
    assert result['requested_roads'] == ['興隆路三段']
    assert [item['listing_id'] for item in result['listings']][0] == 'near'
    assert {item['listing_id'] for item in result['listings']} == {'near', 'other', 'unknown'}
    assert result['road_matches'] == {'near': 'match', 'other': 'other', 'unknown': 'unknown'}
