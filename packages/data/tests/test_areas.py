# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false
from typing import cast

import numpy as np
import pytest
from psycopg_pool import ConnectionPool
from rasterio.crs import CRS
from rasterio.io import MemoryFile
from shapely.geometry import Polygon, box
from tarn_data.elevation import areas
from tarn_data.elevation.areas import Terrain, draw_area, pack, read_terrain, unpack, utm_zone
from tarn_data.elevation.datasets import Dataset, DatasetId, get_dataset
from tarn_data.elevation.mosaic import AreaTooSmallError, Mosaic, start_mosaic
from tarn_data.elevation.sampling import Grid


def test_terrain_survives_storage() -> None:
    grid = Grid(CRS.from_epsg(32615), (2.0, 0.0, 500_000.0, 0.0, -2.0, 4_400_000.0), 3, 2)
    terrain = Terrain(grid, np.arange(6, dtype=np.float32).reshape(2, 3), np.eye(2, 3) > 0, [], [])
    copy = unpack(pack(terrain))
    assert copy.grid == terrain.grid
    np.testing.assert_array_equal(copy.elevations_m, terrain.elevations_m)
    np.testing.assert_array_equal(copy.inside, terrain.inside)


@pytest.mark.parametrize(
    ("longitude", "latitude", "epsg"), [(-105.2, 40, 32613), (151, -33, 32756)]
)
def test_utm_zones(longitude: float, latitude: float, epsg: int) -> None:
    area = box(longitude, latitude, longitude + 0.01, latitude + 0.01)
    assert utm_zone(area).to_epsg() == epsg


def test_areas_smaller_than_a_cell_are_too_small(monkeypatch: pytest.MonkeyPatch) -> None:
    def build(_: object, dataset: Dataset, area: Polygon, cell_m: float) -> Mosaic:
        utm = Grid(CRS.from_epsg(26913), (10, 0, 300_000, 0, -10, 4_600_000), 1, 1)
        mosaic = start_mosaic(utm, area)
        mosaic.fill("a", (slice(None), slice(None)), np.ones(mosaic.inside.shape, np.float32))
        return mosaic

    monkeypatch.setattr(areas, "build_mosaic", build)
    pool, dataset = cast(ConnectionPool, None), get_dataset(DatasetId.SEAMLESS_3DEP)
    with pytest.raises(AreaTooSmallError):
        read_terrain(pool, dataset, box(-105.25, 39.95, -105.24998, 39.95002))
    assert read_terrain(pool, dataset, box(-105.25, 39.95, -105.249, 39.951)) is not None


def test_pictures_show_detail_that_searches_leave_out(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[float] = []

    def build(_: object, dataset: Dataset, area: Polygon, cell_m: float) -> Mosaic:
        asked.append(cell_m)
        mosaic = start_mosaic(Grid(CRS.from_epsg(26913), (1, 0, 3e5, 0, -1, 46e5), 1, 1), area)
        mosaic.fill("a", (slice(None), slice(None)), np.ones(mosaic.inside.shape, np.float32))
        return mosaic

    monkeypatch.setattr(areas, "build_mosaic", build)
    pool, area = cast(ConnectionPool, None), box(-105.25, 39.95, -105.245, 39.953)
    terrain = read_terrain(pool, get_dataset(DatasetId.LIDAR_DTM), area)
    assert terrain is not None and terrain.cell_m == 2

    def draw(dataset_id: DatasetId) -> int:
        picture, _ = draw_area(pool, get_dataset(dataset_id), area, terrain)
        with MemoryFile(picture) as file, file.open() as image:
            return image.width

    asked.clear()
    assert draw(DatasetId.LIDAR_DTM) == pytest.approx(214, abs=3)
    assert asked == []  # The terrain is already as detailed as its data.
    assert draw(DatasetId.LIDAR_1M) == pytest.approx(427, abs=3)
    assert asked == [1]
