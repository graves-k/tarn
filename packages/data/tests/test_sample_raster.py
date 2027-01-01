# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from tarn_data.elevation.paths import sample_raster
from tarn_data.elevation.sampling import READ_BLOCK

SIZE = READ_BLOCK + 88
PIXEL = 0.001


@pytest.fixture
def raster(tmp_path: Path) -> str:
    """A raster with its corner at 10°E 50°N, where each pixel's value is its column number."""
    pixels = np.tile(np.arange(SIZE, dtype=np.float32), (SIZE, 1))
    pixels[100, 100] = -9999
    path = str(tmp_path / "ramp.tif")
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=SIZE,
        height=SIZE,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=from_origin(10, 50, PIXEL, PIXEL),
        nodata=-9999,
    ) as target:
        target.write(pixels, 1)
    return path


def sample(raster: str, points: list[tuple[float, float]]) -> list[float]:
    """Sample at (row, column) positions, where whole numbers are pixel centers."""
    rows, columns = np.array(points, dtype=np.float64).T
    values = sample_raster(raster, 10 + (columns + 0.5) * PIXEL, 50 - (rows + 0.5) * PIXEL)
    return values.tolist()


def test_interpolates_within_and_across_blocks(raster: str) -> None:
    columns = [0, 3.25, READ_BLOCK - 0.5, READ_BLOCK + 10.75, SIZE - 1]
    assert sample(raster, [(20.5, column) for column in columns]) == pytest.approx(
        columns, abs=1e-3
    )


def test_points_outside_the_raster_have_no_value(raster: str) -> None:
    assert np.isnan(sample(raster, [(-5, 5), (5, SIZE + 5)])).all()


def test_missing_pixels(raster: str) -> None:
    at_hole, beside_hole = sample(raster, [(100, 100), (100, 101.2)])
    assert np.isnan(at_hole)
    assert beside_hole == pytest.approx(101.2, abs=1e-3)
