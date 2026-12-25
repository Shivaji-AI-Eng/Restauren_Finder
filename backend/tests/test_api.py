from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app
from app.services.catalog import Catalog, CatalogLoadError
from tests.conftest import make_restaurant, tiny_catalog


@pytest.fixture
def api_client(monkeypatch):
    monkeypatch.setattr("app.core.config.load_dotenv", lambda path=None: None)
    for key in (
        "LLM_API_KEY",
        "ADMIN_TOKEN",
        "CORS_ORIGINS",
        "RESULT_LIMIT",
        "CATALOG_PATH",
    ):
        monkeypatch.delenv(key, raising=False)
    get_settings.cache_clear()
    app = create_app(catalog=Catalog.from_restaurants(tiny_catalog()))
    with TestClient(app) as client:
        yield client
    get_settings.cache_clear()


def test_health_and_filters(api_client):
    health = api_client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["catalog_loaded"] is True
    assert "llm_api_key" not in health.text

    filters = api_client.get("/api/filters")
    assert filters.status_code == 200
    body = filters.json()
    assert body["cities"] == ["bengaluru", "delhi"]
    assert "italian" in body["cuisines"]
    assert body["budget_bands"] == ["low", "medium", "high"]
    assert body["rating_min"] == 3.2
    assert body["rating_max"] == 4.8


def test_matching_request_returns_in_constraint_cards(api_client):
    payload = {
        "location": "Bengaluru",
        "budget": "medium",
        "cuisine": "Italian",
        "minimum_rating": 4.0,
        "notes": "Family-friendly, not too slow",
        "limit": 5,
    }
    first = api_client.post("/api/recommendations", json=payload)
    second = api_client.post("/api/recommendations", json=payload)
    assert first.status_code == 200
    body = first.json()
    assert body["used_fallback"] is True
    assert body["relaxed_cuisine"] is False
    assert 1 <= len(body["recommendations"]) <= 5
    assert [card["id"] for card in body["recommendations"]] == [1]
    card = body["recommendations"][0]
    assert card["name"] == "Gino"
    assert card["cuisine"] == "Italian"
    assert card["rating"] == 4.6
    assert card["estimated_cost"] == "Medium (tier 2)"
    assert "Italian" in card["explanation"]
    assert isinstance(card["id"], int)
    assert isinstance(card["sample_dishes"], list)
    assert "score" not in card
    assert "llm_api_key" not in first.text
    assert first.json()["recommendations"] == second.json()["recommendations"]


def test_limit_cannot_exceed_result_limit(api_client, monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("RESULT_LIMIT", "3")
    get_settings.cache_clear()
    catalog = [
        make_restaurant(id=index, name=f"Place {index}", rating=4.0 + index * 0.01, price_tier=2)
        for index in range(1, 8)
    ]
    app = create_app(catalog=Catalog.from_restaurants(catalog))
    with TestClient(app) as client:
        response = client.post(
            "/api/recommendations",
            json={"location": "Bengaluru", "minimum_rating": 4.0, "limit": 5},
        )
    assert response.status_code == 200
    assert len(response.json()["recommendations"]) == 3


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"location": "  "},
        {"location": "Bengaluru", "budget": "cheap"},
        {"location": "Bengaluru", "minimum_rating": 5.1},
        {"location": "Bengaluru", "notes": "x" * 501},
        {"location": "Bengaluru", "limit": 6},
    ],
)
def test_invalid_requests_are_400(api_client, payload):
    response = api_client.post("/api/recommendations", json=payload)
    assert response.status_code == 400


def test_non_object_body_is_400(api_client):
    response = api_client.post("/api/recommendations", json=["Bengaluru"])
    assert response.status_code == 400


def test_unknown_fields_are_ignored(api_client):
    response = api_client.post(
        "/api/recommendations",
        json={"location": "Bengaluru", "cuisine": "Italian", "budget": "medium", "minimum_rating": 4.0, "extra": True},
    )
    assert response.status_code == 200
    assert [card["id"] for card in response.json()["recommendations"]] == [1]


def test_unknown_city_is_404_with_known_cities(api_client):
    response = api_client.post("/api/recommendations", json={"location": "Jaipur"})
    assert response.status_code == 404
    body = response.json()
    assert "bengaluru" in body["known_cities"]
    assert "delhi" in body["known_cities"]


def test_empty_result_names_the_constraint(api_client):
    response = api_client.post(
        "/api/recommendations",
        json={"location": "Bengaluru", "minimum_rating": 5.0},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["recommendations"] == []
    assert "minimum rating" in body["message"]


def test_unknown_cuisine_relaxes(api_client):
    response = api_client.post(
        "/api/recommendations",
        json={"location": "Bengaluru", "cuisine": "Thai", "minimum_rating": 4.0},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["relaxed_cuisine"] is True
    assert body["recommendations"]
    assert all(card["rating"] >= 4.0 for card in body["recommendations"])


def test_missing_budget_band_is_omitted_and_empty_when_requested(monkeypatch):
    monkeypatch.setattr("app.core.config.load_dotenv", lambda path=None: None)
    monkeypatch.setenv("LLM_API_KEY", "")
    get_settings.cache_clear()
    catalog = [
        make_restaurant(id=1, price_tier=1, rating=4.5),
        make_restaurant(id=2, price_tier=2, rating=4.4),
    ]
    app = create_app(catalog=Catalog.from_restaurants(catalog))
    with TestClient(app) as client:
        filters = client.get("/api/filters").json()
        assert filters["budget_bands"] == ["low", "medium"]
        response = client.post(
            "/api/recommendations",
            json={"location": "Bengaluru", "budget": "high", "minimum_rating": 4.0},
        )
    get_settings.cache_clear()
    assert response.status_code == 200
    body = response.json()
    assert body["recommendations"] == []
    assert "budget" in body["message"]


def test_missing_key_keeps_template_explanations(api_client):
    response = api_client.post(
        "/api/recommendations",
        json={"location": "Bengaluru", "cuisine": "Italian", "budget": "medium", "minimum_rating": 4.0},
    )
    assert response.status_code == 200
    assert response.json()["used_fallback"] is True
    assert "rated" in response.json()["recommendations"][0]["explanation"]


def test_reload_is_404_when_token_unset(api_client):
    response = api_client.post("/api/admin/reload-catalog")
    assert response.status_code == 404


def test_reload_rejects_wrong_token_and_keeps_catalog(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("app.core.config.load_dotenv", lambda path=None: None)
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("ADMIN_TOKEN", "secret-token")
    catalog_path = tmp_path / "catalog.parquet"
    pd.DataFrame([row.model_dump() for row in tiny_catalog()]).to_parquet(catalog_path, index=False)
    monkeypatch.setenv("CATALOG_PATH", str(catalog_path))
    get_settings.cache_clear()
    app = create_app()
    with TestClient(app) as client:
        denied = client.post("/api/admin/reload-catalog", headers={"X-Admin-Token": "wrong"})
        blank = client.post("/api/admin/reload-catalog", headers={"X-Admin-Token": ""})
        assert denied.status_code == 401
        assert blank.status_code == 401
        health = client.get("/api/health")
        assert health.json()["catalog_loaded"] is True
        before = client.post("/api/recommendations", json={"location": "Bengaluru", "cuisine": "Italian", "budget": "medium", "minimum_rating": 4.0})
        assert [card["id"] for card in before.json()["recommendations"]] == [1]


def test_reload_reads_replaced_parquet_and_keeps_old_catalog_if_file_missing(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("app.core.config.load_dotenv", lambda path=None: None)
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("ADMIN_TOKEN", "secret-token")
    catalog_path = tmp_path / "catalog.parquet"
    pd.DataFrame([row.model_dump() for row in tiny_catalog()]).to_parquet(catalog_path, index=False)
    monkeypatch.setenv("CATALOG_PATH", str(catalog_path))
    get_settings.cache_clear()
    app = create_app()
    with TestClient(app) as client:
        replacement = [make_restaurant(id=99, name="New Place", city="bengaluru", cuisine="italian", price_tier=2, rating=4.9)]
        pd.DataFrame([row.model_dump() for row in replacement]).to_parquet(catalog_path, index=False)
        reloaded = client.post("/api/admin/reload-catalog", headers={"X-Admin-Token": "secret-token"})
        assert reloaded.status_code == 200
        after = client.post(
            "/api/recommendations",
            json={"location": "Bengaluru", "cuisine": "Italian", "budget": "medium", "minimum_rating": 4.0},
        )
        assert [card["id"] for card in after.json()["recommendations"]] == [99]

        catalog_path.unlink()
        failed = client.post("/api/admin/reload-catalog", headers={"X-Admin-Token": "secret-token"})
        assert failed.status_code == 500
        still = client.post(
            "/api/recommendations",
            json={"location": "Bengaluru", "cuisine": "Italian", "budget": "medium", "minimum_rating": 4.0},
        )
        assert [card["id"] for card in still.json()["recommendations"]] == [99]


def test_startup_fails_when_catalog_is_missing(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("app.core.config.load_dotenv", lambda path=None: None)
    monkeypatch.setenv("CATALOG_PATH", str(tmp_path / "missing.parquet"))
    get_settings.cache_clear()
    app = create_app()
    with pytest.raises(CatalogLoadError):
        with TestClient(app):
            pass


def test_startup_fails_when_catalog_is_unreadable(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("app.core.config.load_dotenv", lambda path=None: None)
    bad = tmp_path / "catalog.parquet"
    bad.write_text("not parquet", encoding="utf-8")
    monkeypatch.setenv("CATALOG_PATH", str(bad))
    get_settings.cache_clear()
    app = create_app()
    with pytest.raises(CatalogLoadError):
        with TestClient(app):
            pass


def test_cors_allows_configured_origin(monkeypatch):
    monkeypatch.setattr("app.core.config.load_dotenv", lambda path=None: None)
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173")
    get_settings.cache_clear()
    app = create_app(catalog=Catalog.from_restaurants(tiny_catalog()))
    with TestClient(app) as client:
        response = client.get("/api/filters", headers={"Origin": "http://localhost:5173"})
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"
    get_settings.cache_clear()
