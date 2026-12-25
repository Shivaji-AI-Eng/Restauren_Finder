"""Filter, pre-rank, and hydrate recommendation cards."""

from __future__ import annotations

import logging

from app.core.config import Settings, get_settings
from app.domain.filters import filter_restaurants
from app.domain.guard import fallback_cards, guard_model_ranking
from app.domain.models import Preferences, RecommendationResponse, Restaurant
from app.domain.prompt import build_messages
from app.domain.ranker import pre_rank
from app.services.llm import LLMClient, LLMError, client_from_settings

logger = logging.getLogger(__name__)


def recommend(
    restaurants: list[Restaurant],
    preferences: Preferences,
    *,
    settings: Settings | None = None,
    llm_client: LLMClient | None = None,
    use_llm: bool = True,
) -> RecommendationResponse:
    current = settings or get_settings()
    filtered = filter_restaurants(restaurants, preferences)
    if filtered.unknown_city:
        return RecommendationResponse(
            summary=None,
            relaxed_cuisine=False,
            used_fallback=True,
            message=filtered.message,
            recommendations=[],
            unknown_city=True,
            known_cities=filtered.known_cities,
        )
    if not filtered.restaurants:
        return RecommendationResponse(
            summary=None,
            relaxed_cuisine=False,
            used_fallback=True,
            message=filtered.message,
            recommendations=[],
            known_cities=filtered.known_cities,
        )

    candidates = pre_rank(filtered.restaurants, preferences.notes, current.candidate_limit)
    limit = min(preferences.limit, current.result_limit)
    logger.debug("Candidate ids: %s", [restaurant.id for restaurant in candidates])

    api_key = current.llm_api_key.strip()
    if not use_llm or not api_key:
        return _fallback_response(candidates, preferences, filtered.relaxed_cuisine, limit)

    client = llm_client if llm_client is not None else client_from_settings(current)
    if client is None:
        return _fallback_response(candidates, preferences, filtered.relaxed_cuisine, limit)

    messages = build_messages(preferences, candidates, current.candidate_limit)
    try:
        raw = client.complete(messages)
    except (LLMError, TimeoutError, Exception):
        logger.info("Groq ranking failed; using deterministic fallback")
        return _fallback_response(candidates, preferences, filtered.relaxed_cuisine, limit)

    guarded = guard_model_ranking(raw, candidates, limit)
    if guarded is None:
        return _fallback_response(candidates, preferences, filtered.relaxed_cuisine, limit)

    summary, cards = guarded
    return RecommendationResponse(
        summary=summary,
        relaxed_cuisine=filtered.relaxed_cuisine,
        used_fallback=False,
        message=None,
        recommendations=cards,
        known_cities=filtered.known_cities,
    )


def recommend_deterministic(
    restaurants: list[Restaurant],
    preferences: Preferences,
    *,
    settings: Settings | None = None,
) -> RecommendationResponse:
    """Template explanations only. The HTTP path uses recommend() so Groq can rank."""
    return recommend(restaurants, preferences, settings=settings, use_llm=False)


def _fallback_response(
    candidates: list[Restaurant],
    preferences: Preferences,
    relaxed_cuisine: bool,
    limit: int,
) -> RecommendationResponse:
    cards = fallback_cards(candidates, limit)
    summary = None
    if cards:
        summary = (
            f"{len(cards)} restaurant{'s' if len(cards) != 1 else ''} in {preferences.location}, "
            "ordered by rating and popularity."
        )
    return RecommendationResponse(
        summary=summary,
        relaxed_cuisine=relaxed_cuisine,
        used_fallback=True,
        message=None,
        recommendations=cards,
    )
