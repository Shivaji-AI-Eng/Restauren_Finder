"""Prompt text for the Groq ranking call."""

from __future__ import annotations

import json

from app.domain.models import Preferences, Restaurant

SYSTEM_MESSAGE = (
    "You recommend restaurants only from the candidate list. "
    "Rank by fit to the user's preferences. "
    "Every restaurant_id you return must appear in the candidate list. "
    "Explanations cite concrete fields: cuisine, rating, budget band, type, delivery time, or sample dishes. "
    "Do not invent discounts, addresses, or dishes that are not in the candidate. "
    "Tone is concise and specific. One or two sentences per restaurant."
)

RESPONSE_SCHEMA = {
    "name": "restaurant_recommendations",
    "strict": True,
    "schema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "summary": {"type": "string"},
            "recommendations": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "restaurant_id": {"type": "integer"},
                        "rank": {"type": "integer"},
                        "explanation": {"type": "string"},
                    },
                    "required": ["restaurant_id", "rank", "explanation"],
                },
            },
        },
        "required": ["summary", "recommendations"],
    },
}


def candidate_payload(restaurant: Restaurant) -> dict:
    return {
        "id": restaurant.id,
        "name": restaurant.name,
        "cuisine_label": restaurant.cuisine_label,
        "budget_band": restaurant.budget_band,
        "cost_label": restaurant.cost_label,
        "rating": restaurant.rating,
        "restaurant_type": restaurant.restaurant_type,
        "online_order": restaurant.online_order,
        "avg_delivery_minutes": restaurant.avg_delivery_minutes,
        "sample_dishes": list(restaurant.sample_dishes),
    }


def build_messages(
    preferences: Preferences,
    candidates: list[Restaurant],
    candidate_limit: int = 20,
) -> list[dict[str, str]]:
    limited = candidates[:candidate_limit]
    preference_payload = {
        "location": preferences.location,
        "budget": preferences.budget,
        "cuisine": preferences.cuisine,
        "minimum_rating": preferences.minimum_rating,
        "notes": preferences.notes or "",
        "limit": preferences.limit,
    }
    user_message = (
        "Normalized preferences:\n"
        f"{json.dumps(preference_payload, ensure_ascii=True)}\n\n"
        "Candidates:\n"
        f"{json.dumps([candidate_payload(restaurant) for restaurant in limited], ensure_ascii=True)}\n\n"
        f"Return at most {preferences.limit} restaurants, best first, plus a one-paragraph summary of the set. "
        "Use only ids from the candidate list."
    )
    return [
        {"role": "system", "content": SYSTEM_MESSAGE},
        {"role": "user", "content": user_message},
    ]
