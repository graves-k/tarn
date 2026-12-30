# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false
from typing import cast

import numpy as np
import pytest
from psycopg_pool import ConnectionPool
from rasterio.crs import CRS
from rasterio.io import MemoryFile
from shapely.geometry import Polygon, box
from tarn_stac import pond_search
from tarn_stac.mosaic import AreaTooSmallError, Mosaic, start_mosaic
from tarn_stac.pond_search import (
    Terrain,
    draw_soil,
    draw_terrain,
    pack,
    read_terrain,
    search_terrain,
    unpack,
    utm_zone,
)
from tarn_stac.sampling import Grid
from tarn_terrain.datasets import Dataset, DatasetId, get_dataset
from tarn_terrain.ponds import PondCriteria
from tarn_terrain.soil import Rating, SoilMap, SoilUnit

CRITERIA = PondCriteria(
    min_area_m2=800,
    max_area_m2=8000,
    min_depth_m=1,
    max_depth_m=4,
    min_share_in_depth_range=0.25,
    max_dam_height_m=4,
    max_dam_length_m=120,
    max_dig_depth_m=0,
    must_drain=False,
    rainfall_mm=800,
)


def make_valley() -> Terrain:
    rows, columns = np.mgrid[0:300, 0:151]
    elevations = 100 - rows * 0.04 + np.abs(columns - 75) * 0.2
    inside = np.zeros(elevations.shape, dtype=np.bool_)
    inside[50:250, 20:130] = True
    grid = Grid(CRS.from_epsg(32615), (2.0, 0.0, 500_000.0, 0.0, -2.0, 4_400_000.0), 151, 300)
    return Terrain(grid, elevations.astype(np.float32), inside, ["a"], [])


def test_ponds_and_dams_are_in_the_area() -> None:
    terrain = make_valley()
    sites = search_terrain(terrain, CRITERIA)
    assert sites
    _, bounds = draw_terrain(terrain)
    area = box(*bounds).buffer(1e-5)
    for site in sites:
        outline = Polygon([(point.longitude, point.latitude) for point in site.outline])
        assert outline.is_valid
        assert area.contains(outline)
        for dam in site.dams:
            # The dam crosses the valley's middle, at column 75, and is beside its own pond.
            assert (
                min(point.longitude for point in dam)
                < outline.centroid.x
                < max(point.longitude for point in dam)
            )
            assert min(point.latitude for point in dam) < outline.centroid.y


def test_terrain_survives_storage() -> None:
    terrain = make_valley()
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


def read_png(content: bytes) -> np.ndarray:
    with MemoryFile(content) as file, file.open() as image:
        return image.read()


def test_soil_lines_up_with_the_terrain() -> None:
    terrain = make_valley()
    unit_at = np.zeros(terrain.inside.shape, dtype=np.int64)
    unit_at[:, 75:] = 1
    unit_at[150:] = -1
    soil = SoilMap(
        unit_at, [SoilUnit("Clay", Rating(1.0), None), SoilUnit("Sand", Rating(0.0), None)]
    )
    drawn, preview = read_png(draw_soil(terrain, soil)), read_png(draw_terrain(terrain)[0])
    assert drawn.shape == preview.shape
    np.testing.assert_array_equal(drawn[3, 3:-3, 3:-3], preview[3, 3:-3, 3:-3])
    _, height, width = drawn.shape
    green = drawn[1]
    assert green[height // 4, width // 4] == 0xF6
    assert green[height // 4, width * 3 // 4] == 0x64
    assert green[height * 3 // 4, width // 4] in (0x5F, 0x89)


def test_areas_smaller_than_a_cell_are_too_small(monkeypatch: pytest.MonkeyPatch) -> None:
    def build(_: object, dataset: Dataset, area: Polygon, cell_m: float) -> Mosaic:
        utm = Grid(CRS.from_epsg(26913), (10, 0, 300_000, 0, -10, 4_600_000), 1, 1)
        mosaic = start_mosaic(utm, area)
        mosaic.fill("a", (slice(None), slice(None)), np.ones(mosaic.inside.shape, np.float32))
        return mosaic

    monkeypatch.setattr(pond_search, "build_mosaic", build)
    pool, dataset = cast(ConnectionPool, None), get_dataset(DatasetId.SEAMLESS_3DEP)
    with pytest.raises(AreaTooSmallError):
        read_terrain(pool, dataset, box(-105.25, 39.95, -105.24998, 39.95002))
    assert read_terrain(pool, dataset, box(-105.25, 39.95, -105.249, 39.951)) is not None
