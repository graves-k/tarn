"""Keep source rasters in PostGIS, and read elevations back from them."""

# Rasterio has no type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime
from functools import partial

import numpy as np
import rasterio
import rasterio.warp
from psycopg import Connection
from pyproj import CRS as ProjCRS
from rasterio.crs import CRS
from rasterio.io import DatasetReader
from rasterio.windows import Window
from shapely.geometry import box
from shapely.geometry.base import BaseGeometry

from tarn_data.elevation.datasets import DatasetId
from tarn_data.elevation.raster_wkb import Transform, decode, encode
from tarn_data.elevation.sampling import FloatArray, Grid, sample_grid
from tarn_data.elevation.surveys import is_usable

TILE_SIZE = 256


@dataclass(frozen=True, slots=True)
class StoredRaster:
    id: int
    item_id: str
    grid: Grid


def find_rasters(
    connection: Connection, dataset_id: DatasetId, area: BaseGeometry, limit: int
) -> list[StoredRaster]:
    """Return up to ``limit`` stored rasters that may intersect ``area``, newest first."""
    rows = connection.execute(
        """
        SELECT id, item_id, srid, transform, width, height
        FROM rasters
        WHERE dataset = %s AND ST_Intersects(bounds, ST_GeomFromText(%s, 4326))
        ORDER BY acquired_at DESC, item_id COLLATE "C"
        """,
        (dataset_id.value, area.wkt),
    )
    # Limited here and not in SQL, so that unusable rasters don't count.
    rasters = [
        StoredRaster(id, item_id, Grid(CRS.from_epsg(srid), tuple(transform), width, height))
        for id, item_id, srid, transform, width, height in rows
        if is_usable(item_id)
    ]
    return rasters[:limit]


def is_stored(connection: Connection, dataset_id: DatasetId, item_id: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM rasters WHERE dataset = %s AND item_id = %s", (dataset_id.value, item_id)
    ).fetchone()
    return row is not None


def sample_stored(
    connection: Connection, raster: StoredRaster, longitudes: FloatArray, latitudes: FloatArray
) -> FloatArray:
    """Interpolate a stored raster at points. Points outside it, or without data, are NaN."""
    return sample_grid(
        raster.grid, partial(read_stored, connection, raster.id), longitudes, latitudes
    )


def read_stored(
    connection: Connection, raster_id: int, top: int, left: int, height: int, width: int
) -> FloatArray:
    """Read some of a stored raster's pixels, with NaN where there is no data."""
    with connection.cursor(binary=True) as cursor:
        tiles = cursor.execute(
            """
            SELECT tile_row, tile_column, ST_AsBinary(rast)
            FROM raster_tiles
            WHERE raster_id = %s
                AND tile_row BETWEEN %s AND %s AND tile_column BETWEEN %s AND %s
            """,
            (
                raster_id,
                top // TILE_SIZE,
                (top + height - 1) // TILE_SIZE,
                left // TILE_SIZE,
                (left + width - 1) // TILE_SIZE,
            ),
        )
        decoded = ((row, column, decode(data)) for row, column, data in tiles)
        return assemble(decoded, top, left, height, width)


def assemble(
    tiles: Iterable[tuple[int, int, FloatArray]], top: int, left: int, height: int, width: int
) -> FloatArray:
    """Join tiles into one window of pixels. Pixels of missing tiles are NaN."""
    window = np.full((height, width), np.nan)
    for tile_row, tile_column, pixels in tiles:
        # The tile's corner, measured from the window's corner.
        row, column = tile_row * TILE_SIZE - top, tile_column * TILE_SIZE - left
        part = pixels[max(0, -row) : height - row, max(0, -column) : width - column]
        row, column = max(0, row), max(0, column)
        window[row : row + part.shape[0], column : column + part.shape[1]] = part
    return window


def store_raster(
    connection: Connection, dataset_id: DatasetId, item_id: str, acquired_at: datetime, path: str
) -> None:
    """Copy a raster file into the database. Does nothing if it is already there."""
    with rasterio.open(path) as source, connection.transaction():
        srid = horizontal_srid(source.crs.to_wkt())
        bounds = rasterio.warp.transform_bounds(source.crs, "EPSG:4326", *source.bounds)
        row = connection.execute(
            """
            INSERT INTO rasters
                (dataset, item_id, acquired_at, bounds, srid, transform, width, height)
            VALUES (%s, %s, %s, ST_GeomFromText(%s, 4326), %s, %s, %s, %s)
            ON CONFLICT (dataset, item_id) DO NOTHING
            RETURNING id
            """,
            (
                dataset_id.value,
                item_id,
                acquired_at,
                box(*bounds).wkt,
                srid,
                list(source.transform)[:6],
                source.width,
                source.height,
            ),
        ).fetchone()
        if row is None:
            return
        with connection.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO raster_tiles (raster_id, tile_row, tile_column, rast)
                VALUES (%s, %s, %s, ST_RastFromWKB(%b))
                """,
                ((row[0], *tile) for tile in split(source, srid)),
            )


def split(source: DatasetReader, srid: int) -> Iterator[tuple[int, int, bytes]]:
    """Cut an open raster into tiles, skipping those without data."""
    for top in range(0, source.height, TILE_SIZE):
        for left in range(0, source.width, TILE_SIZE):
            window = Window(
                left,  # pyright: ignore[reportCallIssue]
                top,
                min(TILE_SIZE, source.width - left),
                min(TILE_SIZE, source.height - top),
            )
            if not source.read_masks(1, window=window).any():
                continue
            a, b, c, d, e, f, *_ = source.window_transform(window)
            transform: Transform = (a, b, c, d, e, f)
            tile = encode(source.read(1, window=window), transform, srid, source.nodata)
            yield top // TILE_SIZE, left // TILE_SIZE, tile


def horizontal_srid(wkt: str) -> int:
    """Return the EPSG code of a coordinate system, ignoring any vertical part."""
    crs = ProjCRS.from_wkt(wkt)
    if crs.is_compound:
        crs = crs.sub_crs_list[0]
    srid = crs.to_epsg()
    if srid is None:
        raise ValueError(f"no EPSG code for the coordinate system {crs.name}")
    return srid
