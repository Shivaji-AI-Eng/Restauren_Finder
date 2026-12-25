import json

from app.core.config import Settings
from app.domain.prompt import build_messages
from app.services.pipeline import recommend
from tests.conftest import prefs, tiny_catalog


class FakeGroq:
    def __init__(self, response: str | None = None, error: Exception | None = None):
        self.response = response
        self.error = error
        self.calls = 0
        self.messages = None

    def complete(self, messages):
        self.calls += 1
        self.messages = messages
        if self.error is not None:
            raise self.error
        return self.response


def _settings(api_key: str = "test-key") -> Settings:
    return Settings(
        llm_api_key=api_key,
        llm_base_url="https://api.groq.com/openai/v1",
        llm_model="openai/gpt-oss-20b",
        llm_timeout_seconds=20,
        catalog_path="data/catalog.parquet",
        candidate_limit=20,
        result_limit=5,
        cors_origins="",
        admin_token="",
    )


def test_valid_json_reorders_and_keeps_catalog_fields():
    catalog = tiny_catalog()
    fake = FakeGroq(
        json.dumps(
            {
                "summary": "Two Italian places in Bengaluru.",
                "recommendations": [
                    {"restaurant_id": 2, "rank": 1, "explanation": "Quick Bites Italian pizza, rated 9.9 and cheap."},
                    {"restaurant_id": 1, "rank": 2, "explanation": "Casual Dining Italian pasta at a medium budget."},
                ],
            }
        )
    )
    result = recommend(
        catalog,
        prefs(cuisine="italian", budget="any", minimum_rating=4.0),
        settings=_settings(),
        llm_client=fake,
    )
    assert fake.calls == 1
    assert result.used_fallback is False
    assert [card.id for card in result.recommendations] == [2, 1]
    by_id = {restaurant.id: restaurant for restaurant in catalog}
    for card in result.recommendations:
        source = by_id[card.id]
        assert card.rating == source.rating
        assert card.estimated_cost == source.cost_label
        assert card.cuisine == source.cuisine_label


def test_unknown_id_is_removed():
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
    result = recommend(
        tiny_catalog(),
        prefs(cuisine="italian", budget="medium", minimum_rating=4.0),
        settings=_settings(),
        llm_client=fake,
    )
    assert [card.id for card in result.recommendations] == [1]
    assert result.used_fallback is False


def test_duplicate_ids_collapse_to_one_card():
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
    result = recommend(
        tiny_catalog(),
        prefs(cuisine="italian", minimum_rating=4.0),
        settings=_settings(),
        llm_client=fake,
    )
    assert [card.id for card in result.recommendations] == [1, 6]
    assert result.recommendations[0].explanation.startswith("First mention")


def test_malformed_json_and_timeout_use_fallback():
    catalog = tiny_catalog()
    preferences = prefs(cuisine="italian", budget="medium", minimum_rating=4.0)
    malformed = recommend(catalog, preferences, settings=_settings(), llm_client=FakeGroq("not-json"))
    timed_out = recommend(
        catalog,
        preferences,
        settings=_settings(),
        llm_client=FakeGroq(error=TimeoutError("slow")),
    )
    for result in (malformed, timed_out):
        assert result.used_fallback is True
        assert 1 <= len(result.recommendations) <= 5
        assert result.recommendations[0].explanation


def test_empty_api_key_never_calls_the_client():
    fake = FakeGroq(error=AssertionError("client should not be called"))
    result = recommend(
        tiny_catalog(),
        prefs(cuisine="italian", budget="medium", minimum_rating=4.0),
        settings=_settings(api_key=""),
        llm_client=fake,
    )
    assert fake.calls == 0
    assert result.used_fallback is True
    assert [card.id for card in result.recommendations] == [1]


def test_prompt_includes_raw_notes_and_candidate_fields():
    preferences = prefs(notes="Family-friendly, not too slow", cuisine="italian")
    messages = build_messages(preferences, tiny_catalog()[:2])
    user = messages[1]["content"]
    assert "Family-friendly, not too slow" in user
    assert "cuisine_label" in user
    assert "sample_dishes" in user
    assert "avg_delivery_minutes" in user
