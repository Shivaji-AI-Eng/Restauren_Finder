from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app
from app.services.catalog import Catalog
from tests.conftest import tiny_catalog


def test_health_reports_process_up():
    get_settings.cache_clear()
    app = create_app(catalog=Catalog.from_restaurants(tiny_catalog()))
    with TestClient(app) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["catalog_loaded"] is True
    assert isinstance(body["llm_configured"], bool)
    assert "llm_api_key" not in body
    assert "LLM_API_KEY" not in response.text
