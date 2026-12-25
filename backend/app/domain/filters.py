"""Hard filters. Notes never remove a restaurant."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.domain.models import Preferences, Restaurant
from app.domain.normalize import normalize_location


@dataclass
class FilterResult:
    restaurants: list[Restaurant]
    relaxed_cuisine: bool = False
    unknown_city: bool = False
    message: str | None = None
    constraint: str | None = None
    known_cities: list[str] = field(default_factory=list)


def catalog_cities(restaurants: list[Restaurant]) -> list[str]:
    return sorted({normalize_location(restaurant.city) for restaurant in restaurants if restaurant.city})


def _matches_location(restaurant: Restaurant, location: str) -> bool:
    return normalize_location(restaurant.city) == location


def _matches_rating(restaurant: Restaurant, minimum_rating: float) -> bool:
    return restaurant.rating >= minimum_rating


def _matches_budget(restaurant: Restaurant, budget: str | None) -> bool:
    if budget is None:
        return True
    return restaurant.budget_band == budget


def _matches_cuisine(restaurant: Restaurant, cuisine: str | None) -> bool:
    if cuisine is None:
        return True
    return restaurant.cuisine == cuisine


def _apply(
    restaurants: list[Restaurant],
    preferences: Preferences,
    *,
    cuisine: str | None,
) -> list[Restaurant]:
    kept: list[Restaurant] = []
    for restaurant in restaurants:
        if not _matches_location(restaurant, preferences.location):
            continue
        if not _matches_rating(restaurant, preferences.minimum_rating):
            continue
        if not _matches_budget(restaurant, preferences.budget):
            continue
        if not _matches_cuisine(restaurant, cuisine):
            continue
        kept.append(restaurant)
    return kept


def _empty_message(preferences: Preferences, restaurants: list[Restaurant]) -> tuple[str, str]:
    in_city = [row for row in restaurants if _matches_location(row, preferences.location)]
    rated = [row for row in in_city if _matches_rating(row, preferences.minimum_rating)]
    if not rated:
        return (
            "rating",
            f"No restaurants in {preferences.location} meet the minimum rating of {preferences.minimum_rating}.",
        )
    budgeted = [row for row in rated if _matches_budget(row, preferences.budget)]
    if preferences.budget is not None and not budgeted:
        return (
            "budget",
            f"No restaurants in {preferences.location} match the {preferences.budget} budget "
            f"at rating {preferences.minimum_rating} or above.",
        )
    if preferences.cuisine is not None:
        return (
            "cuisine",
            f"No {preferences.cuisine} restaurants in {preferences.location} match the current filters.",
        )
    return (
        "filters",
        f"No restaurants in {preferences.location} match the current filters.",
    )


def filter_restaurants(restaurants: list[Restaurant], preferences: Preferences) -> FilterResult:
    known = catalog_cities(restaurants)
    if preferences.location not in known:
        return FilterResult(
            restaurants=[],
            unknown_city=True,
            constraint="location",
            message=f"Unknown location '{preferences.location}'.",
            known_cities=known,
        )

    strict = _apply(restaurants, preferences, cuisine=preferences.cuisine)
    if strict:
        return FilterResult(restaurants=strict, known_cities=known)

    if preferences.cuisine is not None:
        relaxed = _apply(restaurants, preferences, cuisine=None)
        if relaxed:
            return FilterResult(
                restaurants=relaxed,
                relaxed_cuisine=True,
                known_cities=known,
            )

    constraint, message = _empty_message(preferences, restaurants)
    return FilterResult(
        restaurants=[],
        constraint=constraint,
        message=message,
        known_cities=known,
    )
