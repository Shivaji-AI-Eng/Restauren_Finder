"""Validate a model ranking and hydrate cards from the catalog."""

from __future__ import annotations

import json
from typing import Any

from app.domain.models import RecommendationCard, Restaurant
from app.domain.ranker import fallback_explanation


def coerce_restaurant_id(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if text.isdigit() or (text.startswith("-") and text[1:].isdigit()):
            return int(text)
        try:
            as_float = float(text)
        except ValueError:
            return None
        if as_float.is_integer():
            return int(as_float)
    return None


def parse_model_payload(raw: str) -> dict | None:
    try:
        payload = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    recommendations = payload.get("recommendations")
    if not isinstance(recommendations, list):
        return None
    return payload


def hydrate_card(restaurant: Restaurant, explanation: str) -> RecommendationCard:
    return RecommendationCard(
        id=restaurant.id,
        name=restaurant.name,
        cuisine=restaurant.cuisine_label,
        rating=restaurant.rating,
        estimated_cost=restaurant.cost_label,
        restaurant_type=restaurant.restaurant_type,
        avg_delivery_minutes=restaurant.avg_delivery_minutes,
        sample_dishes=list(restaurant.sample_dishes),
        explanation=explanation,
    )


def fallback_cards(candidates: list[Restaurant], limit: int) -> list[RecommendationCard]:
    return [hydrate_card(restaurant, fallback_explanation(restaurant)) for restaurant in candidates[:limit]]


def guard_model_ranking(
    raw: str,
    candidates: list[Restaurant],
    limit: int,
) -> tuple[str | None, list[RecommendationCard]] | None:
    payload = parse_model_payload(raw)
    if payload is None:
        return None

    by_id = {restaurant.id: restaurant for restaurant in candidates}
    chosen: dict[int, tuple[int, str]] = {}
    for item in payload["recommendations"]:
        if not isinstance(item, dict):
            continue
        restaurant_id = coerce_restaurant_id(item.get("restaurant_id"))
        if restaurant_id is None or restaurant_id not in by_id:
            continue
        explanation = item.get("explanation")
        if not isinstance(explanation, str) or not explanation.strip():
            continue
        try:
            rank = int(item.get("rank"))
        except (TypeError, ValueError):
            continue
        previous = chosen.get(restaurant_id)
        if previous is None or rank < previous[0]:
            chosen[restaurant_id] = (rank, explanation.strip())

    if not chosen:
        return None

    ordered_ids = sorted(chosen, key=lambda restaurant_id: (chosen[restaurant_id][0], restaurant_id))
    cards = [
        hydrate_card(by_id[restaurant_id], chosen[restaurant_id][1])
        for restaurant_id in ordered_ids[:limit]
    ]
    summary = payload.get("summary")
    if summary is None:
        summary_text = None
    elif isinstance(summary, str):
        summary_text = summary.strip() or None
    else:
        return None
    return summary_text, cards
