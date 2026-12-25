import json
from pathlib import Path

import pandas as pd
import pytest

from app.ingest.build_catalog import (
    CatalogBuildError,
    build_catalog,
    cuisine_label,
    download_sessions,
    ensure_sessions,
    ingest_file,
    main,
    to_slug,
)

ROOT = Path(__file__).resolve().parents[1]


def session(**overrides) -> dict:
    base = {
        "restaurant_id": 1,
        "restaurant_name": "Cafe Roma",
        "restaurant_city": "delhi",
        "restaurant_cuisine": "italian",
        "restaurant_price_tier": 2,
        "restaurant_rating": 4.0,
        "restaurant_type": "Cafe",
        "restaurant_online_order": "Yes",
        "restaurant_is_chain": 0,
        "restaurant_delivery_time_avg": 30,
        "restaurant_avg_orders_per_day": 10,
        "base_cart_item_names": "Margherita",
        "base_cart_value": 999,
        "user_id": 7,
        "weather_condition": "Sunny",
    }
    base.update(overrides)
    return base


def frame_of(*rows: dict) -> pd.DataFrame:
    return pd.DataFrame(rows)


def one(frame: pd.DataFrame) -> pd.Series:
    catalog, _stats = build_catalog(frame)
    assert len(catalog) == 1
    return catalog.iloc[0]


def test_slug_and_cuisine_label():
    assert to_slug("  Bengaluru ") == "bengaluru"
    assert to_slug("south-indian") == "south_indian"
    assert to_slug("South Indian") == "south_indian"
    assert to_slug("bangalore") == "bengaluru"
    assert to_slug("Bangalore") == "bengaluru"
    assert cuisine_label("south_indian") == "South Indian"


def test_collapses_sessions_and_drops_cart_fields():
    catalog, stats = build_catalog(
        frame_of(
            session(restaurant_name="Alpha", restaurant_city="mumbai"),
            session(restaurant_name="Alpha", restaurant_city="mumbai"),
            session(restaurant_name="Beta", restaurant_city="pune", restaurant_id=2),
        )
    )
    assert stats["source_row_count"] == 3
    assert stats["restaurant_count"] == 2
    assert stats["restaurant_count"] < stats["source_row_count"]
    assert "base_cart_value" not in catalog.columns
    assert "user_id" not in catalog.columns
    assert "weather_condition" not in catalog.columns


def test_most_common_value_and_session_count():
    row = one(
        frame_of(
            session(restaurant_name="Alpha", restaurant_city="delhi", restaurant_cuisine="italian", restaurant_type="Cafe", restaurant_price_tier=1),
            session(restaurant_name="Alpha", restaurant_city="delhi", restaurant_cuisine="italian", restaurant_type="Cafe", restaurant_price_tier=1),
            session(restaurant_name="Beta", restaurant_city="mumbai", restaurant_cuisine="chinese", restaurant_type="Delivery", restaurant_price_tier=3),
        )
    )
    assert row["name"] == "Alpha"
    assert row["city"] == "delhi"
    assert row["cuisine"] == "italian"
    assert row["restaurant_type"] == "Cafe"
    assert row["price_tier"] == 1
    assert row["session_count"] == 3


def test_tie_breaks_alphabetically():
    row = one(
        frame_of(
            session(restaurant_name="Beta", restaurant_city="pune"),
            session(restaurant_name="Alpha", restaurant_city="delhi"),
        )
    )
    assert row["name"] == "Alpha"
    assert row["city"] == "delhi"


def test_blank_identity_is_dropped():
    _catalog, stats = build_catalog(
        frame_of(
            session(restaurant_name="  "),
            session(restaurant_id=2, restaurant_city=" "),
            session(restaurant_id=3, restaurant_cuisine=None),
            session(restaurant_id=4, restaurant_name="Kept", restaurant_city="chennai"),
        )
    )
    assert stats["restaurant_count"] == 1
    assert stats["dropped_count"] == 3


def test_city_and_cuisine_normalization():
    row = one(frame_of(session(restaurant_city=" Bangalore ", restaurant_cuisine="South Indian")))
    assert row["city"] == "bengaluru"
    assert row["cuisine"] == "south_indian"
    assert row["cuisine_label"] == "South Indian"


def test_invalid_tiers_are_ignored():
    dropped, stats = build_catalog(frame_of(session(restaurant_price_tier=0), session(restaurant_price_tier="high")))
    assert stats["restaurant_count"] == 0
    assert dropped.empty

    row = one(frame_of(session(restaurant_price_tier=1), session(restaurant_price_tier=4), session(restaurant_price_tier=None)))
    assert row["price_tier"] == 1
    assert row["budget_band"] == "low"
    assert row["cost_label"] == "Low (tier 1)"


def test_budget_labels_for_each_tier():
    catalog, _stats = build_catalog(
        frame_of(
            session(restaurant_id=1, restaurant_price_tier=1),
            session(restaurant_id=2, restaurant_price_tier=2),
            session(restaurant_id=3, restaurant_price_tier=3),
        )
    )
    labels = dict(zip(catalog["price_tier"], catalog["cost_label"], strict=True))
    bands = dict(zip(catalog["price_tier"], catalog["budget_band"], strict=True))
    assert bands == {1: "low", 2: "medium", 3: "high"}
    assert labels == {1: "Low (tier 1)", 2: "Medium (tier 2)", 3: "High (tier 3)"}


def test_rating_mean_skips_nulls_and_out_of_range():
    row = one(frame_of(session(restaurant_rating=4.5), session(restaurant_rating=None), session(restaurant_rating=9), session(restaurant_rating=4.75)))
    assert row["rating"] == 4.63

    _catalog, stats = build_catalog(frame_of(session(restaurant_rating=None), session(restaurant_rating=-1)))
    assert stats["restaurant_count"] == 0
    assert stats["dropped_count"] == 1


def test_delivery_half_up_and_null_means():
    row = one(
        frame_of(
            session(restaurant_delivery_time_avg=54.5, restaurant_avg_orders_per_day=None),
            session(restaurant_delivery_time_avg=None, restaurant_avg_orders_per_day=20),
        )
    )
    assert row["avg_delivery_minutes"] == 55
    assert row["avg_orders_per_day"] == 20

    empty = one(frame_of(session(restaurant_delivery_time_avg=None, restaurant_avg_orders_per_day=None)))
    assert pd.isna(empty["avg_delivery_minutes"])
    assert pd.isna(empty["avg_orders_per_day"])


def test_sample_dishes_parsing():
    empty = one(frame_of(session(base_cart_item_names=" | none |  ")))
    assert empty["sample_dishes"].tolist() == [] if hasattr(empty["sample_dishes"], "tolist") else empty["sample_dishes"] == []

    row = one(
        frame_of(
            session(base_cart_item_names=" Pizza | pizza | Pasta "),
            session(base_cart_item_names="Naan|Dosa|Idli|Upma|Vada|Poha"),
        )
    )
    dishes = list(row["sample_dishes"])
    assert dishes == ["Pizza", "Dosa", "Idli", "Naan", "Pasta"]


def test_online_order_and_chain_modes():
    tied = one(
        frame_of(
            session(restaurant_online_order="Yes", restaurant_is_chain=1),
            session(restaurant_online_order="yes", restaurant_is_chain=0),
            session(restaurant_online_order="No", restaurant_is_chain=None),
            session(restaurant_online_order=" ", restaurant_is_chain=0),
        )
    )
    assert tied["online_order"] == False
    assert tied["is_chain"] == False

    majority = one(
        frame_of(
            session(restaurant_online_order="Yes", restaurant_is_chain=1),
            session(restaurant_online_order="Yes", restaurant_is_chain=1),
            session(restaurant_online_order="No", restaurant_is_chain=0),
        )
    )
    assert majority["online_order"] == True
    assert majority["is_chain"] == True


def test_float_id_and_null_id():
    catalog, stats = build_catalog(
        frame_of(
            session(restaurant_id=428.0, restaurant_name="Wall"),
            session(restaurant_id=None, restaurant_name="Missing"),
        )
    )
    assert catalog.iloc[0]["id"] == 428
    assert stats["dropped_null_id_rows"] == 1
    assert 428 in set(catalog["id"])


def test_unicode_name_and_dish():
    row = one(frame_of(session(restaurant_name="Café & Grill", base_cart_item_names="Chole's")))
    assert row["name"] == "Café & Grill"
    assert list(row["sample_dishes"]) == ["Chole's"]


def test_missing_column_names_the_column():
    with pytest.raises(CatalogBuildError, match="restaurant_city"):
        build_catalog(pd.DataFrame([{"restaurant_id": 1}]))


def test_metadata_and_second_run_replace_files(tmp_path: Path):
    source = tmp_path / "sessions.csv"
    pd.DataFrame(
        [
            session(restaurant_city="delhi"),
            session(restaurant_id=2, restaurant_city="bengaluru", restaurant_cuisine="chinese", restaurant_price_tier=3),
        ]
    ).to_csv(source, index=False)
    catalog_path = tmp_path / "catalog.parquet"
    meta_path = tmp_path / "catalog_meta.json"
    first = ingest_file(source, catalog_path, meta_path)
    second = ingest_file(source, catalog_path, meta_path)
    assert first["restaurant_count"] == second["restaurant_count"]
    assert first["source_row_count"] == second["source_row_count"]
    assert list(tmp_path.glob("catalog_meta.json")) == [meta_path]
    payload = json.loads(meta_path.read_text(encoding="utf-8"))
    for key in ("source_id", "build_time", "source_row_count", "restaurant_count", "dropped_count", "cities", "cuisines", "tier_counts"):
        assert key in payload
    stored = pd.read_parquet(catalog_path)
    assert set(stored["city"]) == {"bengaluru", "delhi"}
    assert "base_cart_value" not in stored.columns


def test_empty_catalog_does_not_publish(tmp_path: Path):
    source = tmp_path / "sessions.csv"
    pd.DataFrame([session(restaurant_name=" ")]).to_csv(source, index=False)
    catalog_path = tmp_path / "catalog.parquet"
    catalog_path.write_bytes(b"keep-me")
    meta_path = tmp_path / "catalog_meta.json"
    with pytest.raises(CatalogBuildError):
        ingest_file(source, catalog_path, meta_path)
    assert catalog_path.read_bytes() == b"keep-me"
    assert not meta_path.exists()


def test_bad_csv_leaves_existing_catalog(tmp_path: Path):
    source = tmp_path / "sessions.csv"
    source.write_text("restaurant_id\n1\n", encoding="utf-8")
    catalog_path = tmp_path / "catalog.parquet"
    catalog_path.write_bytes(b"keep-me")
    with pytest.raises(CatalogBuildError, match="restaurant_name"):
        ingest_file(source, catalog_path, tmp_path / "catalog_meta.json")
    assert catalog_path.read_bytes() == b"keep-me"


def test_cached_csv_skips_download(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    raw = tmp_path / "csao_session_dataset.csv"
    raw.write_text("id\n", encoding="utf-8")

    def fail(_destination: Path) -> Path:
        raise AssertionError("download should not run")

    monkeypatch.setattr("app.ingest.build_catalog.download_sessions", fail)
    assert ensure_sessions(raw) == raw


def test_download_failure_does_not_publish(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    catalog_path = tmp_path / "catalog.parquet"
    catalog_path.write_bytes(b"keep-me")

    def fail() -> Path:
        partial = tmp_path / "missing.csv.partial"
        partial.write_text("partial", encoding="utf-8")
        raise RuntimeError("network down")

    monkeypatch.setattr("app.ingest.build_catalog.fetch_csv_file", fail)
    with pytest.raises(CatalogBuildError, match="Dataset download failed"):
        download_sessions(tmp_path / "missing.csv")
    assert catalog_path.read_bytes() == b"keep-me"
    assert not (tmp_path / "missing.csv").exists()
    assert not (tmp_path / "missing.csv.partial").exists()


def test_cli_exit_codes(tmp_path: Path):
    good = tmp_path / "good.csv"
    pd.DataFrame([session(restaurant_city="hyderabad")]).to_csv(good, index=False)
    catalog = tmp_path / "nested" / "catalog.parquet"
    assert main(["--source", str(good), "--catalog", str(catalog)]) == 0
    assert catalog.is_file()
    assert (catalog.parent / "catalog_meta.json").is_file()

    bad = tmp_path / "bad.csv"
    pd.DataFrame([session(restaurant_name=" ")]).to_csv(bad, index=False)
    existing = tmp_path / "existing.parquet"
    existing.write_bytes(b"keep-me")
    assert main(["--source", str(bad), "--catalog", str(existing)]) == 1
    assert existing.read_bytes() == b"keep-me"


REAL_CATALOG = ROOT.parent / "data" / "catalog.parquet"


@pytest.mark.skipif(not REAL_CATALOG.is_file(), reason="real catalog has not been built")
def test_real_catalog_shape():
    catalog = pd.read_parquet(REAL_CATALOG)
    meta = json.loads((REAL_CATALOG.parent / "catalog_meta.json").read_text(encoding="utf-8"))
    assert meta["source_row_count"] > 10_000
    assert meta["restaurant_count"] < 10_000
    assert meta["restaurant_count"] == len(catalog)
    for city in ("delhi", "bengaluru", "mumbai", "hyderabad", "chennai", "pune", "kolkata"):
        assert city in set(catalog["city"])
    assert catalog["name"].notna().all()
    assert catalog["price_tier"].isin([1, 2, 3]).all()
    assert catalog["rating"].between(0, 5).all()
    assert set(catalog["cost_label"]).issubset({"Low (tier 1)", "Medium (tier 2)", "High (tier 3)"})
    assert "base_cart_value" not in catalog.columns
