"""Build a restaurant catalog from Zomato cart-session rows.

The source file has one row per cart session. This module keeps one row per
restaurant and writes data/catalog.parquet plus data/catalog_meta.json.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import pandas as pd

from app.core.config import BACKEND_ROOT, get_settings
from app.domain.normalize import normalize_slug

REPO_ROOT = BACKEND_ROOT.parent
SOURCE_ID = "jason1966/abdullahsafwan333_zomato-cart-add-on-sessions-dataset"
RAW_CSV = REPO_ROOT / "data" / "raw" / "csao_session_dataset.csv"

REQUIRED_COLUMNS = (
    "restaurant_id",
    "restaurant_name",
    "restaurant_city",
    "restaurant_cuisine",
    "restaurant_price_tier",
    "restaurant_rating",
    "restaurant_type",
    "restaurant_online_order",
    "restaurant_is_chain",
    "restaurant_delivery_time_avg",
    "restaurant_avg_orders_per_day",
    "base_cart_item_names",
)

CATALOG_COLUMNS = (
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

BUDGET_BANDS = {1: "low", 2: "medium", 3: "high"}
COST_LABELS = {1: "Low (tier 1)", 2: "Medium (tier 2)", 3: "High (tier 3)"}


class CatalogBuildError(Exception):
    """The catalog could not be built. Existing outputs stay untouched."""


def to_slug(value: object) -> str:
    if is_missing(value):
        return ""
    return normalize_slug(value)


def cuisine_label(slug: str) -> str:
    return " ".join(part.capitalize() for part in slug.split("_") if part)


def is_missing(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, float) and math.isnan(value):
        return True
    return False


def parse_restaurant_id(value: object) -> int | None:
    if is_missing(value):
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def parse_tier(value: object) -> int | None:
    if is_missing(value):
        return None
    try:
        tier = int(float(value))
    except (TypeError, ValueError):
        return None
    if tier in BUDGET_BANDS:
        return tier
    return None


def parse_rating(value: object) -> float | None:
    if is_missing(value):
        return None
    try:
        rating = float(value)
    except (TypeError, ValueError):
        return None
    if 0 <= rating <= 5:
        return rating
    return None


def parse_float(value: object) -> float | None:
    if is_missing(value):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_online_order(value: object) -> bool:
    if is_missing(value):
        return False
    return str(value).strip().lower() == "yes"


def parse_is_chain(value: object) -> bool:
    if is_missing(value):
        return False
    try:
        return int(float(value)) == 1
    except (TypeError, ValueError):
        return str(value).strip() == "1"


def round_half_up(value: Decimal, places: int) -> Decimal:
    quant = Decimal("1") if places == 0 else Decimal("1").scaleb(-places)
    return value.quantize(quant, rounding=ROUND_HALF_UP)


def mean_half_up(values: list[float], places: int) -> float | int | None:
    if not values:
        return None
    total = sum((Decimal(str(value)) for value in values), Decimal("0"))
    mean = total / Decimal(len(values))
    rounded = round_half_up(mean, places)
    if places == 0:
        return int(rounded)
    return float(rounded)


def mode_label(values: list[str]) -> str | None:
    cleaned = [value for value in values if value]
    if not cleaned:
        return None
    counts = Counter(cleaned)
    best = max(counts.values())
    winners = sorted(label for label, count in counts.items() if count == best)
    return winners[0]


def mode_bool(values: list[bool]) -> bool:
    true_count = sum(values)
    return true_count > (len(values) - true_count)


def sample_dishes(raw_values: list[object], limit: int = 5) -> list[str]:
    counts: Counter[str] = Counter()
    spellings: dict[str, Counter[str]] = {}
    for raw in raw_values:
        if is_missing(raw):
            continue
        for part in str(raw).split("|"):
            name = part.strip()
            if not name or name.lower() == "none":
                continue
            key = name.casefold()
            counts[key] += 1
            spellings.setdefault(key, Counter())[name] += 1

    def display_name(key: str) -> str:
        options = spellings[key]
        best = max(options.values())
        return sorted(name for name, count in options.items() if count == best)[0]

    ranked = sorted(counts, key=lambda key: (-counts[key], display_name(key).casefold(), display_name(key)))
    return [display_name(key) for key in ranked[:limit]]


def _column(group: pd.DataFrame, name: str) -> list[object]:
    if name not in group.columns:
        return []
    return group[name].tolist()


def aggregate_group(restaurant_id: int, group: pd.DataFrame) -> dict | None:
    name = mode_label(
        ["" if is_missing(value) else str(value).strip() for value in _column(group, "restaurant_name")]
    )
    city = mode_label([to_slug(value) for value in _column(group, "restaurant_city")])
    cuisine = mode_label([to_slug(value) for value in _column(group, "restaurant_cuisine")])
    tier = mode_label(["" if (parsed := parse_tier(value)) is None else str(parsed) for value in _column(group, "restaurant_price_tier")])
    ratings = [parsed for value in _column(group, "restaurant_rating") if (parsed := parse_rating(value)) is not None]
    if name is None or city is None or cuisine is None or tier is None or not ratings:
        return None

    price_tier = int(tier)
    restaurant_type = mode_label(
        ["" if is_missing(value) else str(value).strip() for value in _column(group, "restaurant_type")]
    )
    delivery_values = [
        parsed for value in _column(group, "restaurant_delivery_time_avg") if (parsed := parse_float(value)) is not None
    ]
    order_values = [
        parsed for value in _column(group, "restaurant_avg_orders_per_day") if (parsed := parse_float(value)) is not None
    ]
    return {
        "id": restaurant_id,
        "name": name,
        "city": city,
        "cuisine": cuisine,
        "cuisine_label": cuisine_label(cuisine),
        "price_tier": price_tier,
        "budget_band": BUDGET_BANDS[price_tier],
        "cost_label": COST_LABELS[price_tier],
        "rating": mean_half_up(ratings, 2),
        "restaurant_type": restaurant_type,
        "online_order": mode_bool([parse_online_order(value) for value in _column(group, "restaurant_online_order")]),
        "is_chain": mode_bool([parse_is_chain(value) for value in _column(group, "restaurant_is_chain")]),
        "avg_delivery_minutes": mean_half_up(delivery_values, 0),
        "avg_orders_per_day": mean_half_up(order_values, 4),
        "sample_dishes": sample_dishes(_column(group, "base_cart_item_names")),
        "session_count": int(len(group)),
    }


def build_catalog(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    missing = [column for column in REQUIRED_COLUMNS if column not in frame.columns]
    if missing:
        raise CatalogBuildError(f"Missing required columns: {', '.join(missing)}")

    source_row_count = int(len(frame))
    parsed_ids = [parse_restaurant_id(value) for value in frame["restaurant_id"].tolist()]
    dropped_null_id_rows = sum(restaurant_id is None for restaurant_id in parsed_ids)
    work = frame.copy()
    work["_id"] = parsed_ids
    work = work[work["_id"].notna()]

    records: list[dict] = []
    dropped_restaurants = 0
    for restaurant_id, group in work.groupby("_id", sort=True):
        record = aggregate_group(int(restaurant_id), group)
        if record is None:
            dropped_restaurants += 1
        else:
            records.append(record)

    catalog = pd.DataFrame.from_records(records, columns=list(CATALOG_COLUMNS))
    if not catalog.empty:
        catalog["id"] = catalog["id"].astype("int64")
        catalog["price_tier"] = catalog["price_tier"].astype("int64")
        catalog["session_count"] = catalog["session_count"].astype("int64")
        catalog["avg_delivery_minutes"] = pd.array(catalog["avg_delivery_minutes"], dtype="Int64")

    cities = sorted(catalog["city"].unique().tolist()) if not catalog.empty else []
    cuisines = sorted(catalog["cuisine"].unique().tolist()) if not catalog.empty else []
    tier_counts = {str(tier): 0 for tier in (1, 2, 3)}
    if not catalog.empty:
        for tier, count in catalog["price_tier"].value_counts().items():
            tier_counts[str(int(tier))] = int(count)

    stats = {
        "source_id": SOURCE_ID,
        "source_row_count": source_row_count,
        "restaurant_count": int(len(catalog)),
        "dropped_count": dropped_restaurants,
        "dropped_null_id_rows": dropped_null_id_rows,
        "cities": cities,
        "cuisines": cuisines,
        "tier_counts": tier_counts,
    }
    return catalog, stats


def resolve_output_path(path_str: str) -> Path:
    path = Path(path_str)
    if path.is_absolute():
        return path
    return REPO_ROOT / path


def publish_catalog(catalog: pd.DataFrame, stats: dict, catalog_path: Path, meta_path: Path) -> dict:
    if stats["restaurant_count"] == 0:
        raise CatalogBuildError("Every restaurant was dropped. Refusing to publish an empty catalog.")

    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        **stats,
        "build_time": datetime.now(timezone.utc).isoformat(),
    }
    parquet_tmp = catalog_path.with_suffix(catalog_path.suffix + ".partial")
    meta_tmp = meta_path.with_suffix(meta_path.suffix + ".partial")
    try:
        catalog.to_parquet(parquet_tmp, index=False)
        meta_tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(parquet_tmp, catalog_path)
        os.replace(meta_tmp, meta_path)
    except Exception:
        for temporary in (parquet_tmp, meta_tmp):
            if temporary.exists():
                temporary.unlink()
        raise
    return payload


def read_sessions(source_csv: Path) -> pd.DataFrame:
    if not source_csv.is_file() or source_csv.stat().st_size == 0:
        raise CatalogBuildError(f"Session file is missing or empty: {source_csv}")
    try:
        frame = pd.read_csv(source_csv)
    except Exception as exc:
        raise CatalogBuildError(f"Could not read session file: {exc}") from exc
    frame.columns = [str(column).strip() for column in frame.columns]
    return frame


def ingest_file(source_csv: Path, catalog_path: Path, meta_path: Path) -> dict:
    catalog, stats = build_catalog(read_sessions(source_csv))
    return publish_catalog(catalog, stats, catalog_path, meta_path)


def fetch_csv_file() -> Path:
    """Download the session CSV from Hugging Face and return the cached file."""
    from huggingface_hub import hf_hub_download

    downloaded = hf_hub_download(
        repo_id=SOURCE_ID,
        filename="csao_session_dataset.csv",
        repo_type="dataset",
    )
    return Path(downloaded)


def download_sessions(destination: Path) -> Path:
    import shutil

    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_suffix(".csv.partial")
    try:
        source = fetch_csv_file()
        if not source.is_file() or source.stat().st_size == 0:
            raise CatalogBuildError("Dataset download returned an empty file.")
        shutil.copyfile(source, partial)
        os.replace(partial, destination)
    except CatalogBuildError:
        if partial.exists():
            partial.unlink()
        raise
    except Exception as exc:
        if partial.exists():
            partial.unlink()
        raise CatalogBuildError(f"Dataset download failed: {exc}") from exc
    return destination


def ensure_sessions(raw_csv: Path = RAW_CSV) -> Path:
    if raw_csv.is_file() and raw_csv.stat().st_size > 0:
        return raw_csv
    return download_sessions(raw_csv)


def log_stats(stats: dict) -> None:
    print(
        f"source_rows={stats['source_row_count']} restaurants={stats['restaurant_count']} "
        f"dropped={stats['dropped_count']} null_id_rows={stats['dropped_null_id_rows']} "
        f"cities={','.join(stats['cities'])} cuisines={','.join(stats['cuisines'])} "
        f"tiers={stats['tier_counts']}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the restaurant catalog from Zomato sessions.")
    parser.add_argument("--source", type=Path, default=None, help="Existing session CSV. Downloads when omitted.")
    parser.add_argument("--catalog", type=Path, default=None, help="Output Parquet path.")
    args = parser.parse_args(argv)
    catalog_path = args.catalog or resolve_output_path(get_settings().catalog_path)
    meta_path = catalog_path.parent / "catalog_meta.json"
    try:
        source = args.source if args.source is not None else ensure_sessions()
        stats = ingest_file(source, catalog_path, meta_path)
    except CatalogBuildError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    log_stats(stats)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
