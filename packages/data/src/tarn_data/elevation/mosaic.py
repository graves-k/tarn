"""Join the rasters that cover an area into one, clipped to that area."""

# Rasterio has no type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false
# pyright: reportUnknownParameterType=false

import math
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from itertools import batched

import numpy as np
import rasterio
import rasterio.features
import rasterio.warp
import requests
import shapely
from numpy.typing import NDArray
from psycopg_pool import ConnectionPool
from pystac import Item
from pystac_client.exceptions import APIError
from rasterio import Affine
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.errors import RasterioError
from rasterio.io import DatasetReader
from rasterio.windows import Window
from shapely.geometry import Polygon, mapping, shape

from tarn_data.elevation.datasets import Catalog, Dataset
from tarn_data.elevation.paths import MAX_RASTERS, check_count, is_gone
from tarn_data.elevation.sampling import Grid
from tarn_data.elevation.search import search_items
from tarn_data.elevation.store import find_rasters, horizontal_srid, read_stored
from tarn_data.elevation.surveys import meters_per_unit
from tarn_data.remote import GDAL_OPTIONS, SourceUnavailableError

type Pixels = NDArray[np.float32]
type Bounds = tuple[float, float, float, float]
"""West, south, east, north."""
type Slices = tuple[slice, slice]
"""Rows and columns."""
type ReadPixels = Callable[[int, int, int, int], Pixels]

MAX_PIXELS = 25_000_000
"""About 100 MB of elevations."""
PARALLEL_READS = 8
MAX_OVERVIEW = 3
"""Every 1 m file holds copies at 2, 4, and 8 m."""
MARGIN = 2
"""Extra source pixels to read on each side, for interpolation."""


class AreaTooLargeError(ValueError):
    def __init__(self, pixels: float) -> None:
        super().__init__(f"the area needs {pixels:.0f} pixels")
        self.pixels = pixels


class AreaTooSmallError(ValueError):
    """No pixel has its center in the area."""


@dataclass(slots=True)
class Mosaic:
    grid: Grid
    inside: NDArray[np.bool_]
    """The pixels whose centers are in the area."""
    values_m: Pixels
    """NaN outside the area, and where the dataset has no data."""
    item_ids: list[str] = field(default_factory=list[str])
    """The STAC items that supplied at least one pixel."""
    remote_item_ids: list[str] = field(default_factory=list[str])
    """The subset of ``item_ids`` that isn't in the database yet."""

    @property
    def crs_name(self) -> str:
        return str(self.grid.crs)

    def is_missing(self, part: Slices) -> NDArray[np.bool_]:
        return self.inside[part] & np.isnan(self.values_m[part])

    def fill(self, item_id: str, part: Slices, values: Pixels) -> bool:
        """Use a raster's pixels where there are none yet. Return whether any were used."""
        usable = self.is_missing(part) & ~np.isnan(values)
        if not usable.any():
            return False
        self.values_m[part][usable] = values[usable]
        self.item_ids.append(item_id)
        return True


def build_mosaic(
    pool: ConnectionPool, dataset: Dataset, area: Polygon, cell_m: float = 0
) -> Mosaic | None:
    """Join a dataset's rasters over an area. Return None if there are none.

    Stored rasters come first, then the catalog's. Within each, newer rasters win. The first
    raster sets the coordinate system and pixel grid. Others are only resampled if theirs differ.

    ``cell_m`` is the largest pixel size that is detailed enough. The 1 m files are read at about
    that size, or large areas would have too many pixels. Each file has smaller copies inside.
    """
    is_1m = dataset.catalog is Catalog.USGS_1M
    overview = choose_overview(dataset.resolution_m, cell_m) if is_1m else 0
    mosaic: Mosaic | None = None
    with pool.connection() as connection:
        stored = find_rasters(connection, dataset.id, area, MAX_RASTERS + 1)
        check_count(len(stored))
        for raster in stored:
            mosaic = mosaic or start_mosaic(coarsen(raster.grid, overview), area)
            unit = meters_per_unit(raster.item_id)

            def read(
                top: int,
                left: int,
                height: int,
                width: int,
                raster_id: int = raster.id,
                scale: float = unit,
            ) -> Pixels:
                pixels = read_stored(connection, raster_id, top, left, height, width)
                return (pixels * scale).astype(np.float32)

            part = find_part(mosaic.grid, raster.grid.crs, grid_bounds(raster.grid))
            if part and mosaic.is_missing(part).any():
                mosaic.fill(raster.item_id, part, warp(raster.grid, read, mosaic.grid, part))

    if mosaic and not mosaic.is_missing((slice(None), slice(None))).any():
        return mosaic

    stored_ids = {raster.item_id for raster in stored}
    try:
        found = search_items(dataset.id, area, MAX_RASTERS + 1)
        check_count(len(found))
        items = [item for item in found if item.id not in stored_ids]
        if mosaic is None:
            if not items:
                return None
            grid = read_first_grid([asset_url(item, dataset) for item in items], overview)
            if grid is None:
                return None
            mosaic = start_mosaic(grid, area)
        fill_from_catalog(mosaic, dataset, items, overview)
    except (APIError, requests.RequestException, RasterioError) as error:
        raise SourceUnavailableError("the terrain catalog is unavailable") from error
    return mosaic


def choose_overview(resolution_m: float, cell_m: float) -> int:
    """Return how many times to halve a file's resolution, without going past ``cell_m``."""
    if cell_m < resolution_m * 2:
        return 0
    return min(MAX_OVERVIEW, math.floor(math.log2(cell_m / resolution_m)))


def coarsen(grid: Grid, overview: int) -> Grid:
    """Return the grid of a raster's smaller copy, which the database doesn't keep."""
    scale = 2**overview
    a, b, c, d, e, f = grid.transform
    return Grid(
        grid.crs,
        (a * scale, b * scale, c, d * scale, e * scale, f),
        math.ceil(grid.width / scale),
        math.ceil(grid.height / scale),
    )


def read_first_grid(hrefs: list[str], overview: int) -> Grid | None:
    for href in hrefs:
        try:
            with rasterio.Env(**GDAL_OPTIONS), open_raster(href, overview) as source:
                return file_grid(source)
        except RasterioError as error:
            if not is_gone(error):
                raise
    return None


def open_raster(href: str, overview: int) -> DatasetReader:
    """Open a file, or one of the smaller copies inside it."""
    return rasterio.open(href, overview_level=overview - 1) if overview else rasterio.open(href)


def fill_from_catalog(
    mosaic: Mosaic, dataset: Dataset, items: list[Item], overview: int = 0
) -> None:
    def read(item: Item) -> tuple[Slices, Pixels] | None:
        try:
            result = read_file(asset_url(item, dataset), mosaic.grid, overview)
        except RasterioError as error:
            if not is_gone(error):
                raise
            return None
        if result is None:
            return None
        part, pixels = result
        return part, pixels * np.float32(meters_per_unit(item.id))

    def is_needed(item: Item) -> bool:
        if item.geometry is None:
            return True
        part = find_part(mosaic.grid, CRS.from_epsg(4326), shape(item.geometry).bounds)
        return part is not None and bool(mosaic.is_missing(part).any())

    with ThreadPoolExecutor(max_workers=PARALLEL_READS) as threads:
        # In batches, so that older rasters under complete ones aren't read at all.
        for batch in batched(items, PARALLEL_READS, strict=False):
            needed = [item for item in batch if is_needed(item)]
            for item, result in zip(needed, threads.map(read, needed), strict=True):
                if result and mosaic.fill(item.id, *result):
                    mosaic.remote_item_ids.append(item.id)


def asset_url(item: Item, dataset: Dataset) -> str:
    return item.assets[dataset.asset_key].href


def file_grid(source: DatasetReader) -> Grid:
    # Drop the vertical part of the coordinate system, as the database does.
    crs = CRS.from_epsg(horizontal_srid(source.crs.to_wkt()))
    a, b, c, d, e, f, *_ = source.transform
    return Grid(crs, (a, b, c, d, e, f), int(source.width), int(source.height))


def read_file(href: str, target: Grid, overview: int = 0) -> tuple[Slices, Pixels] | None:
    """Read the part of a raster file that overlaps a grid, in that grid's pixels."""
    with rasterio.Env(**GDAL_OPTIONS), open_raster(href, overview) as source:

        def read(top: int, left: int, height: int, width: int) -> Pixels:
            window = Window(left, top, width, height)  # pyright: ignore[reportCallIssue]
            pixels = source.read(1, window=window, masked=True)
            return pixels.astype(np.float32).filled(np.nan)

        grid = file_grid(source)
        part = find_part(target, grid.crs, grid_bounds(grid))
        return (part, warp(grid, read, target, part)) if part else None


def start_mosaic(grid: Grid, area: Polygon) -> Mosaic:
    """Cover an area with empty pixels that line up with a raster's."""
    west, south, east, north = area.bounds
    # Straight edges can become curves in the raster's coordinate system.
    detailed = shapely.segmentize(area, max(east - west, north - south) / 100)
    outline = shape(rasterio.warp.transform_geom("EPSG:4326", grid.crs, mapping(detailed)))
    if not np.isfinite(outline.bounds).all():
        raise AreaTooLargeError(math.inf)
    left, top, right, bottom = pixel_bounds(grid, outline.bounds)
    left, top, right, bottom = (
        math.floor(left),
        math.floor(top),
        math.ceil(right),
        math.ceil(bottom),
    )
    width, height = right - left, bottom - top
    if width * height > MAX_PIXELS:
        raise AreaTooLargeError(width * height)
    transform = Affine(*grid.transform) @ Affine.translation(left, top)
    if width * height == 0:
        raise AreaTooSmallError
    inside = rasterio.features.geometry_mask(
        [mapping(outline)], (height, width), transform, invert=True
    )
    if not inside.any():
        raise AreaTooSmallError
    a, b, c, d, e, f, *_ = transform
    return Mosaic(
        grid=Grid(grid.crs, (a, b, c, d, e, f), width, height),
        inside=inside,
        values_m=np.full((height, width), np.nan, dtype=np.float32),
    )


def grid_bounds(grid: Grid) -> Bounds:
    west, north = Affine(*grid.transform) @ (0, 0)
    east, south = Affine(*grid.transform) @ (grid.width, grid.height)
    return west, south, east, north


def pixel_bounds(grid: Grid, bounds: Bounds) -> tuple[float, float, float, float]:
    """Return left, top, right, and bottom in pixels, for a raster with north at the top."""
    west, south, east, north = bounds
    left, top = ~Affine(*grid.transform) @ (west, north)
    right, bottom = ~Affine(*grid.transform) @ (east, south)
    return left, top, right, bottom


def find_part(grid: Grid, crs: CRS, bounds: Bounds) -> Slices | None:
    """Return the part of a grid that may lie within some bounds, or None if there isn't one."""
    left, top, right, bottom = pixel_bounds(
        grid, rasterio.warp.transform_bounds(crs, grid.crs, *bounds)
    )
    rows = slice(max(0, math.floor(top) - MARGIN), min(grid.height, math.ceil(bottom) + MARGIN))
    columns = slice(max(0, math.floor(left) - MARGIN), min(grid.width, math.ceil(right) + MARGIN))
    return (rows, columns) if rows.start < rows.stop and columns.start < columns.stop else None


def crop(grid: Grid, part: Slices) -> Grid:
    rows, columns = part
    transform = Affine(*grid.transform) @ Affine.translation(columns.start, rows.start)
    a, b, c, d, e, f, *_ = transform
    return Grid(grid.crs, (a, b, c, d, e, f), columns.stop - columns.start, rows.stop - rows.start)


def warp(source: Grid, read: ReadPixels, target: Grid, part: Slices) -> Pixels:
    """Read a raster into part of the target grid. Pixels it doesn't cover are NaN."""
    cropped = crop(target, part)
    source_part = find_part(source, target.crs, grid_bounds(cropped))
    values = np.full((cropped.height, cropped.width), np.nan, dtype=np.float32)
    if source_part is None:
        return values
    rows, columns = source_part
    pixels = read(rows.start, columns.start, rows.stop - rows.start, columns.stop - columns.start)
    return resample(pixels, crop(source, source_part), cropped)


def resample(
    pixels: Pixels, source: Grid, target: Grid, method: Resampling = Resampling.bilinear
) -> Pixels:
    """Interpolate, linearly by default. Pixels that line up exactly keep their values."""
    values = np.full((target.height, target.width), np.nan, dtype=np.float32)
    rasterio.warp.reproject(
        pixels,
        values,
        src_transform=Affine(*source.transform),
        src_crs=source.crs,
        src_nodata=np.nan,
        dst_transform=Affine(*target.transform),
        dst_crs=target.crs,
        dst_nodata=np.nan,
        resampling=method,
    )
    return values
