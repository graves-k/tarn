# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false
from contextlib import nullcontext
from datetime import UTC, datetime
from typing import cast

import numpy as np
import pytest
from psycopg_pool import ConnectionPool
from pystac import Asset, Item
from rasterio.crs import CRS
from shapely.geometry import box, mapping
from tarn_stac import elevation
from tarn_stac.elevation import read_elevations
from tarn_stac.sampling import FloatArray, Grid
from tarn_stac.store import StoredRaster
from tarn_terrain.datasets import DatasetId, get_dataset

DATASET = get_dataset(DatasetId.NASADEM)
LONGITUDES = np.array([0.0, 1.0, 2.0, 3.0])
LATITUDES = np.zeros(4)
NAN = float("nan")


class FakePool:
    def connection(self) -> nullcontext[None]:
        return nullcontext()


def item(item_id: str, west: float, east: float) -> Item:
    area = box(west, -1, east, 1)
    result = Item(item_id, mapping(area), list(area.bounds), datetime(2020, 1, 1, tzinfo=UTC), {})
    result.add_asset(DATASET.asset_key, Asset(item_id))
    return result


@pytest.fixture
def requests(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace the catalog. Returns a log of the requests made to it."""
    log: list[str] = []

    def search(*_: object) -> list[Item]:
        log.append("search")
        return [item("stored", 0, 3), item("new", 2.5, 3), item("elsewhere", 0, 0.5)]

    def sample(href: str, *_: object) -> FloatArray:
        log.append(href)
        return np.array([9.0, 9.0, 9.0, 9.0])

    monkeypatch.setattr(elevation, "search_items", search)
    monkeypatch.setattr(elevation, "sample_raster", sample)
    return log


def store(monkeypatch: pytest.MonkeyPatch, rasters: dict[str, list[float]]) -> None:
    grid = Grid(CRS.from_epsg(4326), (1, 0, 0, 0, -1, 0), 1, 1)

    def find(*_: object) -> list[StoredRaster]:
        return [StoredRaster(index, item_id, grid) for index, item_id in enumerate(rasters)]

    def sample(connection: object, raster: StoredRaster, *_: object) -> FloatArray:
        return np.array(rasters[raster.item_id])

    monkeypatch.setattr(elevation, "find_rasters", find)
    monkeypatch.setattr(elevation, "sample_stored", sample)


def read() -> elevation.Elevations:
    return read_elevations(cast(ConnectionPool, FakePool()), DATASET, LONGITUDES, LATITUDES)


def test_stored_rasters_avoid_the_catalog(
    monkeypatch: pytest.MonkeyPatch, requests: list[str]
) -> None:
    store(monkeypatch, {"newer": [1, 1, NAN, NAN], "older": [2, 2, 2, 2], "unused": [3, 3, 3, 3]})
    result = read()
    assert result.values_m.tolist() == [1, 1, 2, 2]
    assert (result.item_ids, result.remote_item_ids) == (["newer", "older"], [])
    assert requests == []


def test_the_catalog_fills_only_what_is_missing(
    monkeypatch: pytest.MonkeyPatch, requests: list[str]
) -> None:
    store(monkeypatch, {"stored": [1, 1, 1, NAN]})
    result = read()
    assert result.values_m.tolist() == [1, 1, 1, 9]
    assert (result.item_ids, result.remote_item_ids) == (["stored", "new"], ["new"])
    assert requests == ["search", "new"]
