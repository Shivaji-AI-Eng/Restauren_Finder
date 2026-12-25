"""Slug helpers shared by stored catalog values and incoming preferences."""

from __future__ import annotations

CITY_ALIASES = {"bangalore": "bengaluru"}
ANY_TOKENS = {"", "any"}


def normalize_slug(value: object) -> str:
    """Trim, lowercase, and turn spaces or hyphens into a snake-case slug."""
    if value is None:
        return ""
    text = str(value).strip().lower().replace("-", " ").replace("_", " ")
    slug = "_".join(part for part in text.split() if part)
    return CITY_ALIASES.get(slug, slug)


def normalize_location(value: object) -> str:
    return normalize_slug(value)


def normalize_optional_slug(value: object) -> str | None:
    slug = normalize_slug(value)
    if slug in ANY_TOKENS:
        return None
    return slug


def normalize_budget(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in ANY_TOKENS:
        return None
    return text
