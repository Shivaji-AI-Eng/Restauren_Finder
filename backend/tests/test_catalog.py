from pathlib import Path

import pandas as pd

from app.services.catalog import Catalog
from tests.conftest import make_restaurant, tiny_catalog


def test_in_memory_catalog_exposes_filter_metadata():
    catalog = Catalog.from_restaurants(tiny_catalog())
    metadata = catalog.filter_metadata()
    assert metadata["cities"] == ["bengaluru", "delhi"]
    assert "italian" in metadata["cuisines"]
    assert metadata["budget_bands"] == ["low", "medium", "high"]
    assert metadata["rating_min"] == 3.2
    assert metadata["rating_max"] == 4.8


def test_parquet_round_trip(tmp_path: Path):
    rows = [restaurant.model_dump() for restaurant in tiny_catalog()]
    path = tmp_path / "catalog.parquet"
    pd.DataFrame(rows).to_parquet(path, index=False)
    loaded = Catalog.from_parquet(path)
    assert {restaurant.id for restaurant in loaded.all()} == {restaurant.id for restaurant in tiny_catalog()}
    sample = next(restaurant for restaurant in loaded.all() if restaurant.id == 1)
    assert sample.sample_dishes == make_restaurant().sample_dishes
