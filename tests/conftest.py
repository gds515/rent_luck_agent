"""Tests never load personal service account credentials."""
import pytest

@pytest.fixture(autouse=True)
def isolate_routes_credentials(monkeypatch, tmp_path):
    from tools import routes_tool
    monkeypatch.setattr(routes_tool, 'VERTEX_CREDENTIALS_PATH', tmp_path / 'vertex.json')
    routes_tool._service_credentials.cache_clear()
    yield
    routes_tool._service_credentials.cache_clear()
