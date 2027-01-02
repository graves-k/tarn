"""Read the terrain in an area as square cells, and convert areas and points between maps."""

# Rasterio has no type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false
# pyright: reportUnknownParameterType=false

import io
import math
from dataclasses import dataclass

import numpy as np
import rasterio.features
import rasterio.warp
import shapely
from numpy.typing import NDArray
from psycopg_pool import ConnectionPool
from rasterio import Affine
from rasterio.crs import CRS
from shapely.geometry import Polygon, mapping, shape
from shapely.geometry.base import BaseGeometry

from tarn_data.elevation.datasets import Dataset
from tarn_data.elevation.export import MAX_PREVIEW_PIXELS, to_preview
from tarn_data.elevation.mosaic import (
    AreaTooLargeError,
    AreaTooSmallError,
    Mosaic,
    build_mosaic,
    resample,
)
from tarn_data.elevation.sampling import Grid

MARGIN_M = 500
"""Terrain to read around the area. The land that feeds a pond, for one, may lie outside it."""
MAX_CELLS = 1_500_000
"""Larger areas are searched with larger cells, to keep a search under about a minute."""
MAX_CELL_M = 10.0


@dataclass(slots=True)
class Terrain:
    """Square cells, measured in meters."""

    grid: Grid
    elevations_m: NDArray[np.float32]
    inside: NDArray[np.bool_]
    """The cells in the area that was asked for."""
    item_ids: list[str]
    remote_item_ids: list[str]

    @property
    def cell_m(self) -> float:
        return self.grid.transform[0]


@dataclass(frozen=True, slots=True)
class Point:
    longitude: float
    latitude: float


def parse_wkt(value: str) -> BaseGeometry:
    """Parse WKT of any geometry type, in WGS 84 degrees with longitude first."""
    try:
        geometry = shapely.from_wkt(value)
    except shapely.errors.ShapelyError as error:
        raise ValueError(f"not valid WKT: {error}") from error
    if geometry.is_empty:
        raise ValueError("the geometry is empty")
    if not geometry.is_valid:
        raise ValueError(f"invalid geometry: {shapely.is_valid_reason(geometry)}")
    west, south, east, north = geometry.bounds
    if not (-180 <= west <= east <= 180 and -90 <= south <= north <= 90):
        raise ValueError("expected degrees, with longitude before latitude")
    return geometry


def read_terrain(pool: ConnectionPool, dataset: Dataset, area: Polygon) -> Terrain | None:
    """Read an area and its surroundings. Return None if the dataset has nothing there."""
    crs = utm_zone(area)
    outline = project(area, CRS.from_epsg(4326), crs)
    around = outline.buffer(MARGIN_M)
    assert isinstance(around, Polygon)
    if not np.isfinite(around.bounds).all():
        raise AreaTooLargeError(math.inf)
    west, south, east, north = around.bounds
    cell = max(dataset.resolution_m, math.sqrt((east - west) * (north - south) / MAX_CELLS))
    if cell > MAX_CELL_M:
        raise AreaTooLargeError((east - west) * (north - south) / dataset.resolution_m**2)

    return read_cells(pool, dataset, crs, around, outline, cell)


def read_cells(
    pool: ConnectionPool, dataset: Dataset, crs: CRS, around: Polygon, outline: Polygon, cell: float
) -> Terrain | None:
    """Read square cells over ``around``, and mark those in ``outline``. Both are in ``crs``."""
    west, south, east, north = around.bounds
    mosaic = build_mosaic(pool, dataset, project(around, crs, CRS.from_epsg(4326)), cell)
    if mosaic is None or not mosaic.item_ids:
        return None
    width, height = math.ceil((east - west) / cell), math.ceil((north - south) / cell)
    grid = Grid(crs, (cell, 0.0, west, 0.0, -cell, north), width, height)
    inside = rasterio.features.geometry_mask(
        [mapping(outline)], (height, width), Affine(*grid.transform), invert=True
    )
    if not inside.any():
        raise AreaTooSmallError
    elevations = resample(mosaic.values_m, mosaic.grid, grid)
    return Terrain(grid, elevations, inside, mosaic.item_ids, mosaic.remote_item_ids)


def utm_zone(area: Polygon) -> CRS:
    """Return the UTM zone around an area's center, which measures it in meters."""
    center = area.centroid
    zone = min(60, int((center.x + 180) // 6) + 1)
    return CRS.from_epsg((32600 if center.y >= 0 else 32700) + zone)


def project(area: Polygon, source: CRS, target: CRS) -> Polygon:
    west, south, east, north = area.bounds
    # Straight edges can become curves in the other coordinate system.
    detailed = shapely.segmentize(area, max(east - west, north - south) / 100)
    projected = shape(rasterio.warp.transform_geom(source, target, mapping(detailed)))
    assert isinstance(projected, Polygon)
    return projected


def draw_area(
    pool: ConnectionPool, dataset: Dataset, area: Polygon, terrain: Terrain
) -> tuple[bytes, tuple[float, float, float, float]]:
    """Draw an area in as much detail as the dataset has.

    Its ``terrain`` often has larger cells, which keep searches fast but hide the detail.
    """
    crs = terrain.grid.crs
    outline = project(area, CRS.from_epsg(4326), crs)
    west, south, east, north = outline.bounds
    cell = max(dataset.resolution_m, max(east - west, north - south) / MAX_PREVIEW_PIXELS)
    # Reading again takes seconds, which a slightly sharper picture isn't worth.
    if cell * 1.25 < terrain.cell_m:
        terrain = read_cells(pool, dataset, crs, outline, outline, cell) or terrain
    return draw_terrain(terrain)


def draw_terrain(terrain: Terrain) -> tuple[bytes, tuple[float, float, float, float]]:
    """Draw only the area that was asked for, without its surroundings."""
    return to_preview(crop_to_area(terrain, terrain.elevations_m))


def crop_to_area(terrain: Terrain, values: NDArray[np.float32]) -> Mosaic:
    rows, columns = np.nonzero(terrain.inside)
    top, left = int(rows.min()), int(columns.min())
    part = (slice(top, int(rows.max()) + 1), slice(left, int(columns.max()) + 1))
    transform = Affine(*terrain.grid.transform) @ Affine.translation(left, top)
    a, b, c, d, e, f, *_ = transform
    inside = terrain.inside[part]
    height, width = inside.shape
    return Mosaic(
        grid=Grid(terrain.grid.crs, (a, b, c, d, e, f), width, height),
        inside=inside,
        values_m=np.where(inside, values[part], np.float32(np.nan)),
    )


def to_degrees(crs: CRS, points: NDArray[np.float64]) -> list[Point]:
    longitudes, latitudes, *_ = rasterio.warp.transform(
        crs, "EPSG:4326", points[:, 0].tolist(), points[:, 1].tolist()
    )
    return [
        Point(round(float(longitude), 7), round(float(latitude), 7))
        for longitude, latitude in zip(longitudes, latitudes, strict=True)
    ]


def pack(terrain: Terrain) -> bytes:
    file = io.BytesIO()
    np.savez_compressed(
        file,
        epsg=np.array(terrain.grid.crs.to_epsg()),
        transform=np.array(terrain.grid.transform),
        elevations_m=terrain.elevations_m,
        inside=terrain.inside,
    )
    return file.getvalue()


def unpack(content: bytes) -> Terrain:
    with np.load(io.BytesIO(content), allow_pickle=False) as arrays:
        elevations = arrays["elevations_m"]
        height, width = elevations.shape
        a, b, c, d, e, f = (float(value) for value in arrays["transform"])
        grid = Grid(CRS.from_epsg(int(arrays["epsg"])), (a, b, c, d, e, f), width, height)
        return Terrain(grid, elevations, arrays["inside"], [], [])
