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
from rasterio.errors import RasterioIOError
from shapely.geometry import MultiPoint, box, mapping
from tarn_data.elevation import paths as elevation
from tarn_data.elevation.datasets import DatasetId, get_dataset
from tarn_data.elevation.paths import read_elevations, search_path
from tarn_data.elevation.sampling import FloatArray, Grid
from tarn_data.elevation.store import StoredRaster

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


def test_converts_feet_and_skips_files_that_are_gone(monkeypatch: pytest.MonkeyPatch) -> None:
    in_feet, gone = "MO_BooneCo_2009-dtm_native-2m-0-0", "gone"

    def search(*_: object) -> list[Item]:
        return [item(gone, 0, 3), item(in_feet, 0, 3)]

    def sample(href: str, *_: object) -> FloatArray:
        if href == gone:
            raise RasterioIOError("HTTP response code: 404")
        return np.full(4, 100.0)

    store(monkeypatch, {"IL_Peoria_2008-dtm_native-2m-0-0": [10, NAN, NAN, NAN]})
    monkeypatch.setattr(elevation, "search_items", search)
    monkeypatch.setattr(elevation, "sample_raster", sample)
    result = read()
    np.testing.assert_allclose(result.values_m, [3.048, 30.48, 30.48, 30.48])
    assert result.remote_item_ids == [in_feet]


def test_the_search_covers_every_bend_of_a_path() -> None:
    along = np.linspace(0, 1, 1001)
    longitudes, latitudes = -105 + along / 4, 40 + 0.001 * np.sin(along * 80 * np.pi)
    area = search_path(longitudes, latitudes)
    assert area.covers(MultiPoint(np.column_stack((longitudes, latitudes))))
    # Small enough to send, and no wider than the bends.
    assert len(mapping(area)["coordinates"][0]) < 1000
    assert area.bounds[3] < 40.003
