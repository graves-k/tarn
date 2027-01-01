# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false
from pathlib import Path
from typing import cast

import numpy as np
import pytest
import rasterio
from numpy.typing import DTypeLike
from psycopg import Connection
from rasterio.transform import from_origin
from shapely.geometry import Point
from tarn_data.elevation.datasets import DatasetId
from tarn_data.elevation.raster_wkb import decode, encode
from tarn_data.elevation.store import TILE_SIZE, assemble, find_rasters, horizontal_srid, split

TRANSFORM = (2.0, 0.0, 500_000.0, 0.0, -2.0, 4_400_000.0)


@pytest.mark.parametrize("dtype", ["uint8", "int16", "float32", "float64"])
def test_encoded_pixels_survive_a_round_trip(dtype: DTypeLike) -> None:
    pixels = np.arange(12, dtype=dtype).reshape(3, 4)
    expected = pixels.astype(np.float64)
    np.testing.assert_array_equal(decode(encode(pixels, TRANSFORM, 26913, None)), expected)
    expected[1, 2] = np.nan
    np.testing.assert_array_equal(decode(encode(pixels, TRANSFORM, 26913, 6)), expected)


def test_split_tiles_reassemble(tmp_path: Path) -> None:
    height, width = TILE_SIZE * 2 + 30, TILE_SIZE + 70
    pixels = np.arange(height * width, dtype=np.float32).reshape(height, width)
    pixels[5, 5] = -9999
    pixels[TILE_SIZE : TILE_SIZE * 2, :TILE_SIZE] = -9999
    path = tmp_path / "raster.tif"
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=width,
        height=height,
        count=1,
        dtype="float32",
        crs="EPSG:26913",
        transform=from_origin(500_000, 4_400_000, 2, 2),
        nodata=-9999,
    ) as target:
        target.write(pixels, 1)
    with rasterio.open(path) as source:
        tiles = [(row, column, decode(data)) for row, column, data in split(source, 26913)]

    assert [(row, column) for row, column, _ in tiles] == [(0, 0), (0, 1), (1, 1), (2, 0), (2, 1)]
    expected = np.where(pixels == -9999, np.nan, pixels.astype(np.float64))
    np.testing.assert_array_equal(assemble(tiles, 0, 0, height, width), expected)
    np.testing.assert_array_equal(assemble(tiles, 200, 100, 330, 200), expected[200:530, 100:300])


def test_horizontal_srid_ignores_heights() -> None:
    assert horizontal_srid(rasterio.CRS.from_string("EPSG:26913+5703").to_wkt()) == 26913
    assert horizontal_srid(rasterio.CRS.from_epsg(4269).to_wkt()) == 4269


def test_stored_rasters_of_unusable_surveys_are_left_out() -> None:
    class FakeConnection:
        def execute(self, *_: object) -> list[tuple[object, ...]]:
            surveys = ("TX_Galveston_2006", "a", "b", "c")
            return [
                (index, f"{survey}-dtm_native-1", 26913, TRANSFORM, 1, 1)
                for index, survey in enumerate(surveys)
            ]

    connection = cast(Connection, FakeConnection())
    found = find_rasters(connection, DatasetId.LIDAR_DTM, Point(-95, 29), 2)
    assert [raster.item_id for raster in found] == ["a-dtm_native-1", "b-dtm_native-1"]
