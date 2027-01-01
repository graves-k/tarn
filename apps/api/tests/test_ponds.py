# Rasterio has no type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false
from contextlib import nullcontext
from uuid import UUID, uuid4

import numpy as np
import pytest
from fastapi.testclient import TestClient
from rasterio.crs import CRS
from tarn_api import ponds
from tarn_api.database import get_pool
from tarn_api.main import app
from tarn_data.elevation.areas import Terrain
from tarn_data.elevation.mosaic import AreaTooLargeError
from tarn_data.elevation.sampling import Grid

client = TestClient(app)
app.dependency_overrides[get_pool] = lambda: None
REQUEST = {
    "wkt": "POLYGON((-105.3 39.9, -105.2 39.9, -105.2 40, -105.3 39.9))",
    "dataset": "3dep-seamless",
}


def test_no_data(monkeypatch: pytest.MonkeyPatch) -> None:
    def read(*_: object) -> None:
        return None

    monkeypatch.setattr(ponds, "read_terrain", read)
    response = client.post(
        "/api/pond-searches", json=REQUEST | {"dataset": "3dep-lidar-dtm-native"}
    )
    assert response.status_code == 404
    assert "or USGS 3DEP seamless (10 m)" in response.json()["detail"]


def test_too_large(monkeypatch: pytest.MonkeyPatch) -> None:
    def read(*_: object) -> None:
        raise AreaTooLargeError(80e6)

    monkeypatch.setattr(ponds, "read_terrain", read)
    response = client.post("/api/pond-searches", json=REQUEST)
    assert response.status_code == 400
    assert "smaller" in response.json()["detail"]


@pytest.mark.parametrize(
    "change",
    [
        {"dataset": "nasadem"},
        {"min_area_m2": 500, "max_area_m2": 400},
        {"min_depth_m": 2, "max_depth_m": 1},
        {"max_dam_height_m": 4.5},
        {"rainfall_mm": 0},
        {"wkt": "LINESTRING(0 0, 1 1)"},
    ],
)
def test_bad_requests(change: dict[str, object]) -> None:
    assert client.post("/api/pond-searches", json=REQUEST | change).status_code == 422


class FakePool:
    def connection(self) -> nullcontext[None]:
        return nullcontext()


def test_describes_the_area(monkeypatch: pytest.MonkeyPatch) -> None:
    elevations = np.full((60, 60), 5, dtype=np.float32)
    elevations[10:30] = 7
    elevations[30:40] = np.nan
    elevations[0] = 99  # Outside the area.
    inside = np.zeros((60, 60), dtype=np.bool_)
    inside[10:50, 10:50] = True
    grid = Grid(CRS.from_epsg(32613), (2.0, 0.0, 5e5, 0.0, -2.0, 4.4e6), 60, 60)
    search_id = uuid4()

    def read(*_: object) -> Terrain:
        return Terrain(grid, elevations, inside, ["a"], [])

    def save(*_: object) -> UUID:
        return search_id

    started: list[UUID] = []
    monkeypatch.setattr(ponds, "read_terrain", read)
    monkeypatch.setattr(ponds, "save_search", save)
    monkeypatch.setattr(ponds, "enqueue_search", started.append)
    monkeypatch.setitem(app.dependency_overrides, get_pool, FakePool)
    search = client.post("/api/pond-searches", json=REQUEST).json()
    assert (search["min_elevation_m"], search["max_elevation_m"]) == (5, 7)
    assert search["coverage_percent"] == 75
    assert search["preview"]["url"] == f"/api/pond-searches/{search_id}/preview.png"
    assert search["preview"]["west"] < search["preview"]["east"]
    assert search["preview"]["south"] < search["preview"]["north"]
    assert started == [search_id]
