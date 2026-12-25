"""Load the restaurant catalog into memory."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from app.core.config import BACKEND_ROOT, get_settings
from app.domain.models import Restaurant
from app.domain.normalize import normalize_location, normalize_slug

REPO_ROOT = BACKEND_ROOT.parent
REQUIRED_COLUMNS = (
    "id",
    "name",
    "city",
    "cuisine",
    "cuisine_label",
    "price_tier",
    "budget_band",
    "cost_label",
    "rating",
    "restaurant_type",
    "online_order",
    "is_chain",
    "avg_delivery_minutes",
    "avg_orders_per_day",
    "sample_dishes",
    "session_count",
)
BUDGET_BAND_ORDER = ("low", "medium", "high")


class CatalogLoadError(Exception):
    """The catalog file is missing, unreadable, or incomplete."""


def resolve_catalog_path(path_str: str | None = None) -> Path:
    raw = path_str if path_str is not None else get_settings().catalog_path
    path = Path(raw)
    if path.is_absolute():
        return path
    return REPO_ROOT / path


def _as_list(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value else []
    try:
        return [str(item) for item in list(value) if str(item).strip()]
    except TypeError:
        return []


def _optional_int(value: object) -> int | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    try:
        if pd.isna(value):
            return None
    except TypeError:
        pass
    return int(value)


def _optional_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except TypeError:
        pass
    return float(value)


def restaurant_from_record(record: dict) -> Restaurant:
    city = normalize_location(record.get("city"))
    cuisine = normalize_slug(record.get("cuisine"))
    return Restaurant(
        id=int(record["id"]),
        name=str(record["name"]),
        city=city,
        cuisine=cuisine,
        cuisine_label=str(record.get("cuisine_label") or cuisine),
        price_tier=int(record["price_tier"]),
        budget_band=str(record["budget_band"]),
        cost_label=str(record["cost_label"]),
        rating=float(record["rating"]),
        restaurant_type=None if record.get("restaurant_type") in (None, "") else str(record["restaurant_type"]),
        online_order=bool(record.get("online_order")),
        is_chain=bool(record.get("is_chain")),
        avg_delivery_minutes=_optional_int(record.get("avg_delivery_minutes")),
        avg_orders_per_day=_optional_float(record.get("avg_orders_per_day")),
        sample_dishes=_as_list(record.get("sample_dishes")),
        session_count=int(record.get("session_count") or 0),
    )


class Catalog:
    def __init__(self, restaurants: list[Restaurant]):
        self._restaurants = list(restaurants)

    @classmethod
    def from_restaurants(cls, restaurants: list[Restaurant]) -> Catalog:
        return cls(restaurants)

    @classmethod
    def from_parquet(cls, path: str | Path | None = None) -> Catalog:
        catalog_path = Path(path) if path is not None else resolve_catalog_path()
        if not catalog_path.is_file():
            raise CatalogLoadError(f"Catalog file is missing: {catalog_path}")
        try:
            frame = pd.read_parquet(catalog_path)
        except Exception as exc:
            raise CatalogLoadError(f"Catalog file is unreadable: {catalog_path}") from exc
        missing = [column for column in REQUIRED_COLUMNS if column not in frame.columns]
        if missing:
            raise CatalogLoadError(f"Catalog is missing columns: {', '.join(missing)}")
        try:
            restaurants = [restaurant_from_record(record) for record in frame.to_dict(orient="records")]
        except Exception as exc:
            raise CatalogLoadError(f"Catalog rows could not be read: {catalog_path}") from exc
        if not restaurants:
            raise CatalogLoadError(f"Catalog is empty: {catalog_path}")
        return cls(restaurants)

    def all(self) -> list[Restaurant]:
        return list(self._restaurants)

    def cities(self) -> list[str]:
        return sorted({restaurant.city for restaurant in self._restaurants})

    def cuisines(self) -> list[str]:
        return sorted({restaurant.cuisine for restaurant in self._restaurants})

    def filter_metadata(self) -> dict:
        ratings = [restaurant.rating for restaurant in self._restaurants]
        return {
            "cities": self.cities(),
            "cuisines": self.cuisines(),
            "budget_bands": [
                band for band in BUDGET_BAND_ORDER if any(restaurant.budget_band == band for restaurant in self._restaurants)
            ],
            "rating_min": min(ratings) if ratings else None,
            "rating_max": max(ratings) if ratings else None,
        }
