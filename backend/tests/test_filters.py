import ast
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.domain.filters import filter_restaurants
from app.domain.models import Preferences
from app.domain.normalize import normalize_location, normalize_slug
from app.domain.ranker import fallback_explanation, pre_rank
from tests.conftest import make_restaurant, prefs, tiny_catalog

DOMAIN = Path(__file__).resolve().parents[1] / "app" / "domain"


def _ids(result) -> list[int]:
    return [restaurant.id for restaurant in result.restaurants]


def test_city_cuisine_budget_and_rating_keep_only_matching_ids():
    result = filter_restaurants(
        tiny_catalog(),
        prefs(cuisine="Italian", budget="medium", minimum_rating=4.0),
    )
    assert _ids(result) == [1]
    assert result.relaxed_cuisine is False


@pytest.mark.parametrize("location", ["Bangalore", "bengaluru", " Bengaluru ", "BANGALORE"])
def test_bangalore_matches_bengaluru(location):
    result = filter_restaurants(tiny_catalog(), prefs(location=location, cuisine="italian", budget="medium", minimum_rating=4.0))
    assert _ids(result) == [1]


def test_unknown_cuisine_relaxes_and_keeps_rating():
    result = filter_restaurants(
        tiny_catalog(),
        prefs(cuisine="thai", minimum_rating=4.0),
    )
    assert result.relaxed_cuisine is True
    assert set(_ids(result)) == {1, 2, 3, 6, 7}
    assert all(restaurant.rating >= 4.0 for restaurant in result.restaurants)
    assert all(restaurant.city == "bengaluru" for restaurant in result.restaurants)


def test_rating_floor_can_empty_a_known_city():
    result = filter_restaurants(tiny_catalog(), prefs(minimum_rating=5.0))
    assert result.restaurants == []
    assert result.relaxed_cuisine is False
    assert result.constraint == "rating"
    assert "minimum rating" in (result.message or "")


def test_notes_do_not_remove_restaurants():
    plain = filter_restaurants(tiny_catalog(), prefs(minimum_rating=4.0))
    noted = filter_restaurants(tiny_catalog(), prefs(minimum_rating=4.0, notes="quick service"))
    assert set(_ids(plain)) == set(_ids(noted))


def test_quick_service_reorders_by_delivery_and_keeps_hard_filters():
    catalog = [
        make_restaurant(id=10, name="Slow Medium", rating=4.5, avg_orders_per_day=50, avg_delivery_minutes=50, restaurant_type="Casual Dining", price_tier=2),
        make_restaurant(id=11, name="Fast Medium", rating=4.5, avg_orders_per_day=50, avg_delivery_minutes=20, restaurant_type="Quick Bites", price_tier=2),
        make_restaurant(id=12, name="Cheap Fast", rating=4.5, avg_orders_per_day=50, avg_delivery_minutes=15, restaurant_type="Delivery", price_tier=1),
        make_restaurant(id=13, name="Low Rated Fast", rating=3.1, avg_orders_per_day=90, avg_delivery_minutes=10, restaurant_type="Quick Bites", price_tier=2),
    ]
    filtered = filter_restaurants(catalog, prefs(budget="medium", minimum_rating=4.0, notes="quick service"))
    assert set(_ids(filtered)) == {10, 11}
    ranked = pre_rank(filtered.restaurants, "quick service", candidate_limit=20)
    assert [restaurant.id for restaurant in ranked] == [11, 10]


def test_candidate_list_is_capped_at_20():
    catalog = [
        make_restaurant(id=index, name=f"Place {index}", rating=4.0 + (index % 5) * 0.1, avg_orders_per_day=10 + index)
        for index in range(1, 26)
    ]
    filtered = filter_restaurants(catalog, prefs(minimum_rating=0))
    ranked = pre_rank(filtered.restaurants, None, candidate_limit=20)
    assert len(filtered.restaurants) == 25
    assert len(ranked) == 20


def test_missing_location_fails_validation():
    with pytest.raises(ValidationError):
        Preferences(location="  ")


def test_unknown_city_is_distinct_from_rating_floor():
    unknown = filter_restaurants(tiny_catalog(), prefs(location="jaipur", minimum_rating=4.0))
    empty = filter_restaurants(tiny_catalog(), prefs(minimum_rating=5.0))
    assert unknown.unknown_city is True
    assert unknown.restaurants == []
    assert empty.unknown_city is False
    assert empty.constraint == "rating"


def test_budget_miss_does_not_relax_cuisine():
    catalog = [
        make_restaurant(id=1, cuisine="italian", price_tier=1, rating=4.5),
        make_restaurant(id=2, cuisine="chinese", price_tier=1, rating=4.6),
    ]
    result = filter_restaurants(catalog, prefs(cuisine="italian", budget="high", minimum_rating=4.0))
    assert result.restaurants == []
    assert result.relaxed_cuisine is False
    assert result.constraint == "budget"


def test_normalize_cuisine_and_city_slugs():
    assert normalize_location("North-Indian") == "north_indian"
    assert normalize_slug("south indian") == "south_indian"
    result = filter_restaurants(
        [make_restaurant(id=8, cuisine="north_indian", cuisine_label="North Indian")],
        prefs(cuisine="North-Indian"),
    )
    assert _ids(result) == [8]


def test_family_notes_do_not_treat_slow_as_speed():
    catalog = [
        make_restaurant(id=1, restaurant_type="Delivery", rating=4.5, avg_orders_per_day=40, avg_delivery_minutes=20),
        make_restaurant(id=2, restaurant_type="Casual Dining", rating=4.5, avg_orders_per_day=40, avg_delivery_minutes=40),
    ]
    ranked = pre_rank(catalog, "Family-friendly, not too slow")
    assert ranked[0].id == 2


def test_veg_notes_boost_but_do_not_drop_other_rows():
    catalog = [
        make_restaurant(id=1, rating=4.5, avg_orders_per_day=40, sample_dishes=["Butter Chicken"]),
        make_restaurant(id=2, rating=4.5, avg_orders_per_day=40, sample_dishes=["Paneer Tikka"]),
    ]
    ranked = pre_rank(catalog, "vegetarian")
    assert [restaurant.id for restaurant in ranked] == [2, 1]


def test_fallback_explanation_uses_catalog_fields():
    restaurant = make_restaurant()
    text = fallback_explanation(restaurant)
    assert "Italian" in text
    assert "4.40" in text
    assert "Medium (tier 2)" in text


def test_filters_and_ranker_do_not_import_fastapi_or_llm():
    for name in ("filters.py", "ranker.py"):
        tree = ast.parse((DOMAIN / name).read_text(encoding="utf-8"))
        imported: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.append(node.module)
        assert not any(module == "fastapi" or module.startswith("fastapi.") for module in imported)
        assert not any(module == "openai" or module.endswith(".llm") or module.endswith("services.llm") for module in imported)
