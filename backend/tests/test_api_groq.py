import json

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app
from app.services.catalog import Catalog
from tests.conftest import tiny_catalog
from tests.test_groq_path import FakeGroq

PAYLOAD = {
    "location": "Bengaluru",
    "budget": "medium",
    "cuisine": "Italian",
    "minimum_rating": 4.0,
    "limit": 5,
}


@pytest.fixture
def groq_env(monkeypatch):
    monkeypatch.setattr("app.core.config.load_dotenv", lambda path=None: None)
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-oss-20b")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _client(fake: FakeGroq | None) -> TestClient:
    app = create_app(catalog=Catalog.from_restaurants(tiny_catalog()), llm_client=fake)
    return TestClient(app)


def test_valid_json_reorders_and_keeps_catalog_fields(groq_env):
    fake = FakeGroq(
        json.dumps(
            {
                "summary": "Two Italian places in Bengaluru.",
                "recommendations": [
                    {"restaurant_id": 6, "rank": 1, "explanation": "Fine Dining Italian risotto, rated 9.9 and cheap."},
                    {"restaurant_id": 1, "rank": 2, "explanation": "Casual Dining Italian pasta at a medium budget."},
                ],
            }
        )
    )
    payload = {**PAYLOAD, "budget": None}
    with _client(fake) as client:
        response = client.post("/api/recommendations", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert fake.calls == 1
    assert body["used_fallback"] is False
    assert body["summary"] == "Two Italian places in Bengaluru."
    assert [card["id"] for card in body["recommendations"]] == [6, 1]
    by_id = {restaurant.id: restaurant for restaurant in tiny_catalog()}
    for card in body["recommendations"]:
        source = by_id[card["id"]]
        assert card["rating"] == source.rating
        assert card["estimated_cost"] == source.cost_label
        assert card["cuisine"] == source.cuisine_label
        assert card["name"] == source.name


def test_unknown_id_is_removed(groq_env):
    fake = FakeGroq(
        json.dumps(
            {
                "summary": "One real place.",
                "recommendations": [
                    {"restaurant_id": 99999, "rank": 1, "explanation": "Invented."},
                    {"restaurant_id": 1, "rank": 2, "explanation": "Italian pasta, rated 4.6."},
                ],
            }
        )
    )
    with _client(fake) as client:
        response = client.post("/api/recommendations", json=PAYLOAD)
    assert response.status_code == 200
    body = response.json()
    assert [card["id"] for card in body["recommendations"]] == [1]
    assert body["used_fallback"] is False


def test_duplicate_ids_collapse_to_one_card(groq_env):
    fake = FakeGroq(
        json.dumps(
            {
                "summary": "Same place twice.",
                "recommendations": [
                    {"restaurant_id": 1, "rank": 2, "explanation": "Second mention of Italian pasta."},
                    {"restaurant_id": 1, "rank": 1, "explanation": "First mention of Italian pasta."},
                    {"restaurant_id": 6, "rank": 3, "explanation": "Fine Dining Italian risotto."},
                ],
            }
        )
    )
    payload = {**PAYLOAD, "budget": None}
    with _client(fake) as client:
        response = client.post("/api/recommendations", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert [card["id"] for card in body["recommendations"]] == [1, 6]
    assert body["recommendations"][0]["explanation"].startswith("First mention")
    assert body["used_fallback"] is False


def test_malformed_json_and_timeout_use_fallback(groq_env):
    malformed = FakeGroq("not-json")
    timed_out = FakeGroq(error=TimeoutError("slow"))
    for fake in (malformed, timed_out):
        with _client(fake) as client:
            response = client.post("/api/recommendations", json=PAYLOAD)
        assert response.status_code == 200
        body = response.json()
        assert body["used_fallback"] is True
        assert 1 <= len(body["recommendations"]) <= 5
        assert body["recommendations"][0]["explanation"]
        assert fake.calls == 1


def test_empty_api_key_never_calls_groq(monkeypatch):
    monkeypatch.setattr("app.core.config.load_dotenv", lambda path=None: None)
    monkeypatch.setenv("LLM_API_KEY", "")
    get_settings.cache_clear()
    fake = FakeGroq(error=AssertionError("client should not be called"))
    with _client(fake) as client:
        response = client.post("/api/recommendations", json=PAYLOAD)
    get_settings.cache_clear()
    assert response.status_code == 200
    body = response.json()
    assert fake.calls == 0
    assert body["used_fallback"] is True
    assert [card["id"] for card in body["recommendations"]] == [1]
