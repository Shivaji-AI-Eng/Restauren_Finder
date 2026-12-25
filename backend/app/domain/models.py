"""Catalog records, preference input, and recommendation cards."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from app.domain.normalize import normalize_budget, normalize_location, normalize_optional_slug

BUDGETS = ("low", "medium", "high")
NOTES_MAX_LENGTH = 500
LIMIT_MAX = 5


class Restaurant(BaseModel):
    id: int
    name: str
    city: str
    cuisine: str
    cuisine_label: str
    price_tier: int
    budget_band: str
    cost_label: str
    rating: float
    restaurant_type: str | None = None
    online_order: bool = False
    is_chain: bool = False
    avg_delivery_minutes: int | None = None
    avg_orders_per_day: float | None = None
    sample_dishes: list[str] = Field(default_factory=list)
    session_count: int = 0


class Preferences(BaseModel):
    location: str
    budget: str | None = None
    cuisine: str | None = None
    minimum_rating: float = 0
    notes: str | None = None
    limit: int = 5

    @field_validator("location", mode="before")
    @classmethod
    def require_location(cls, value: Any) -> str:
        if value is None or not str(value).strip():
            raise ValueError("location is required")
        return str(value)

    @field_validator("budget", mode="before")
    @classmethod
    def parse_budget(cls, value: Any) -> str | None:
        budget = normalize_budget(value)
        if budget is None:
            return None
        if budget not in BUDGETS:
            raise ValueError("budget must be low, medium, or high")
        return budget

    @field_validator("cuisine", mode="before")
    @classmethod
    def parse_cuisine(cls, value: Any) -> str | None:
        if value is None:
            return None
        return normalize_optional_slug(value)

    @field_validator("minimum_rating", mode="before")
    @classmethod
    def parse_rating(cls, value: Any) -> float:
        if value is None or value == "":
            return 0
        try:
            rating = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("minimum_rating must be a number from 0 to 5") from exc
        if rating < 0 or rating > 5:
            raise ValueError("minimum_rating must be a number from 0 to 5")
        return rating

    @field_validator("notes", mode="before")
    @classmethod
    def parse_notes(cls, value: Any) -> str | None:
        if value is None:
            return None
        text = str(value)
        if len(text) > NOTES_MAX_LENGTH:
            raise ValueError(f"notes must be at most {NOTES_MAX_LENGTH} characters")
        return text

    @field_validator("limit", mode="before")
    @classmethod
    def parse_limit(cls, value: Any) -> int:
        if value is None or value == "":
            return LIMIT_MAX
        try:
            limit = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("limit must be an integer from 1 to 5") from exc
        if limit < 1 or limit > LIMIT_MAX:
            raise ValueError("limit must be an integer from 1 to 5")
        return limit

    @model_validator(mode="after")
    def normalize_fields(self) -> Preferences:
        self.location = normalize_location(self.location)
        if not self.location:
            raise ValueError("location is required")
        if self.notes is not None and not self.notes.strip():
            self.notes = None
        return self


class RecommendationCard(BaseModel):
    id: int
    name: str
    cuisine: str
    rating: float
    estimated_cost: str
    restaurant_type: str | None = None
    avg_delivery_minutes: int | None = None
    sample_dishes: list[str] = Field(default_factory=list)
    explanation: str


class RecommendationResponse(BaseModel):
    summary: str | None = None
    relaxed_cuisine: bool = False
    used_fallback: bool = True
    message: str | None = None
    recommendations: list[RecommendationCard] = Field(default_factory=list)
    unknown_city: bool = False
    known_cities: list[str] = Field(default_factory=list)
