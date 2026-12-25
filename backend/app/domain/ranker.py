"""Deterministic pre-rank and the fallback explanation."""

from __future__ import annotations

import math
import statistics

from app.domain.models import Restaurant

DELIVERY_BONUS = 0.45
SPEED_TYPE_BONUS = 0.25
FAMILY_BONUS = 0.35
VEG_BONUS = 0.2

SPEED_WORDS = ("quick", "fast", "hurry")
FAMILY_WORDS = ("family",)
VEG_WORDS = ("veg", "vegetarian")
SPEED_TYPES = {"quick bites", "delivery"}
FAMILY_TYPES = {"casual dining", "fine dining"}
VEG_DISH_HINTS = (
    "veg",
    "vegetarian",
    "paneer",
    "dal",
    "aloo",
    "gobi",
    "chole",
    "rajma",
    "idli",
    "dosa",
    "vada",
    "upma",
    "poha",
    "palak",
    "mushroom",
    "tofu",
)


def _notes_text(notes: str | None) -> str:
    return (notes or "").strip().lower()


def wants_speed(notes: str | None) -> bool:
    text = _notes_text(notes)
    return any(word in text for word in SPEED_WORDS)


def wants_family(notes: str | None) -> bool:
    text = _notes_text(notes)
    return any(word in text for word in FAMILY_WORDS)


def wants_veg(notes: str | None) -> bool:
    text = _notes_text(notes)
    return any(word in text for word in VEG_WORDS)


def _type_key(restaurant: Restaurant) -> str:
    return (restaurant.restaurant_type or "").strip().lower()


def _looks_vegetarian(restaurant: Restaurant) -> bool:
    for dish in restaurant.sample_dishes:
        name = dish.lower()
        if any(hint in name for hint in VEG_DISH_HINTS):
            return True
    return False


def _delivery_median(restaurants: list[Restaurant]) -> float | None:
    values = [
        restaurant.avg_delivery_minutes
        for restaurant in restaurants
        if restaurant.avg_delivery_minutes is not None
    ]
    if not values:
        return None
    return float(statistics.median(values))


def score_restaurant(
    restaurant: Restaurant,
    notes: str | None,
    delivery_median: float | None,
) -> float:
    orders = restaurant.avg_orders_per_day or 0
    if orders < 0:
        orders = 0
    score = (restaurant.rating * 2) + (math.log1p(orders) / 5)

    if wants_speed(notes):
        if (
            delivery_median is not None
            and restaurant.avg_delivery_minutes is not None
            and restaurant.avg_delivery_minutes < delivery_median
        ):
            score += DELIVERY_BONUS
        if _type_key(restaurant) in SPEED_TYPES:
            score += SPEED_TYPE_BONUS

    if wants_family(notes) and _type_key(restaurant) in FAMILY_TYPES:
        score += FAMILY_BONUS

    if wants_veg(notes) and _looks_vegetarian(restaurant):
        score += VEG_BONUS

    return score


def pre_rank(
    restaurants: list[Restaurant],
    notes: str | None,
    candidate_limit: int = 20,
) -> list[Restaurant]:
    if candidate_limit < 1:
        return []
    median = _delivery_median(restaurants)
    ranked = sorted(
        restaurants,
        key=lambda restaurant: (-score_restaurant(restaurant, notes, median), restaurant.id),
    )
    return ranked[:candidate_limit]


def fallback_explanation(restaurant: Restaurant) -> str:
    cuisine = restaurant.cuisine_label or restaurant.cuisine
    return (
        f"{restaurant.name} is a {cuisine} restaurant rated {restaurant.rating:.2f} "
        f"with estimated cost {restaurant.cost_label}."
    )
