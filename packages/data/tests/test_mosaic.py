# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.crs import CRS
from rasterio.io import MemoryFile
from rasterio.transform import from_origin
from shapely.geometry import Polygon, box
from tarn_data.elevation.datasets import DatasetId, get_dataset
from tarn_data.elevation.export import to_geotiff, to_preview
from tarn_data.elevation.mosaic import (
    AreaTooLargeError,
    AreaTooSmallError,
    Mosaic,
    choose_overview,
    coarsen,
    read_file,
    read_first_grid,
    start_mosaic,
)
from tarn_data.elevation.sampling import Grid

SIZE = 100
PIXEL = 0.001
GRID = Grid(CRS.from_epsg(4326), (PIXEL, 0, 10, 0, -PIXEL, 50), SIZE, SIZE)
WHOLE = (slice(None), slice(None))


def write_tile(folder: Path, first_column: int) -> str:
    """Write a raster where each pixel's value is its column, counted from 10°E."""
    path = str(folder / f"{first_column}.tif")
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=SIZE,
        height=SIZE,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=from_origin(10 + first_column * PIXEL, 50, PIXEL, PIXEL),
        nodata=-1,
    ) as target:
        columns = np.arange(first_column, first_column + SIZE, dtype=np.float32)
        target.write(np.tile(columns, (SIZE, 1)), 1)
    return path


def fill(mosaic: Mosaic, path: str) -> bool:
    result = read_file(path, mosaic.grid)
    return result is not None and mosaic.fill(path, *result)


def test_joins_tiles_without_changing_their_values(tmp_path: Path) -> None:
    mosaic = start_mosaic(GRID, box(10.0502, 49.9502, 10.1498, 49.9798))
    assert (mosaic.grid.width, mosaic.grid.height) == (100, 30)
    assert fill(mosaic, write_tile(tmp_path, 0))
    assert mosaic.is_missing(WHOLE).any()
    assert fill(mosaic, write_tile(tmp_path, 100))
    expected = np.tile(np.arange(50, 150), (30, 1))
    np.testing.assert_allclose(mosaic.values_m, expected, atol=1e-3)
    # Nothing is left for this one, and the next is elsewhere.
    assert not fill(mosaic, write_tile(tmp_path, 50))
    assert not fill(mosaic, write_tile(tmp_path, 1000))


def test_reprojects_rasters_on_another_grid(tmp_path: Path) -> None:
    utm = Grid(CRS.from_epsg(32632), (50, 0, 572_000, 0, -50, 5_538_000), 200, 200)
    mosaic = start_mosaic(utm, box(10.02, 49.92, 10.08, 49.98))
    assert fill(mosaic, write_tile(tmp_path, 0))
    assert np.nanmin(mosaic.values_m) == pytest.approx(19.5, abs=0.7)
    assert np.nanmax(mosaic.values_m) == pytest.approx(79.5, abs=0.7)
    assert not mosaic.is_missing(WHOLE).any()


def test_clips_to_the_area_and_writes_files(tmp_path: Path) -> None:
    triangle = Polygon([(10.01, 49.91), (10.09, 49.91), (10.01, 49.99)])
    mosaic = start_mosaic(GRID, triangle)
    assert fill(mosaic, write_tile(tmp_path, 0))
    assert np.isnan(mosaic.values_m[0, -1])
    assert not np.isnan(mosaic.values_m[-1, 0])
    assert mosaic.inside.mean() == pytest.approx(0.5, abs=0.02)

    tiff = to_geotiff(mosaic, get_dataset(DatasetId.NASADEM))
    with MemoryFile(tiff) as file, file.open() as source:
        pixels = source.read(1, masked=True)
        assert source.crs == GRID.crs
        assert tuple(source.transform)[:6] == mosaic.grid.transform
    np.testing.assert_array_equal(pixels.mask, ~mosaic.inside)

    png, bounds = to_preview(mosaic)
    assert bounds == pytest.approx((10.01, 49.91, 10.09, 49.99))
    with MemoryFile(png) as file, file.open() as source:
        alpha = source.read(4)
    assert alpha[0, -1] == 0
    assert alpha[-1, 0] == 255


def test_rejects_areas_of_the_wrong_size() -> None:
    with pytest.raises(AreaTooLargeError):
        start_mosaic(GRID, box(0, 0, 60, 60))
    with pytest.raises(AreaTooSmallError):
        start_mosaic(GRID, box(10.0101, 49.9101, 10.0102, 49.9102))


def test_reads_smaller_copies_when_they_are_detailed_enough(tmp_path: Path) -> None:
    assert [choose_overview(1, cell) for cell in (0, 1.9, 2, 3.9, 8, 100)] == [0, 0, 1, 1, 3, 3]
    path = write_tile(tmp_path, 0)
    with rasterio.open(path, "r+") as target:
        target.build_overviews([2, 4])
    grid = read_first_grid([path], 1)
    assert grid is not None
    assert (grid.width, grid.height) == (SIZE // 2, SIZE // 2)
    assert grid.transform[0] == pytest.approx(PIXEL * 2)
    assert coarsen(GRID, 1) == grid

    # A stored raster has no smaller copies, so its pixels are averaged instead.
    mosaic = start_mosaic(coarsen(GRID, 1), box(10.0101, 49.9101, 10.0899, 49.9899))
    assert fill(mosaic, path)
    np.testing.assert_allclose(mosaic.values_m[0, :3], [10.5, 12.5, 14.5], atol=1e-3)
