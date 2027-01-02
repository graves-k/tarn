"""Read elevations from PostGIS, and from the source rasters for whatever it doesn't have."""

# Rasterio has no type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np
import rasterio
import requests
import shapely
from psycopg_pool import ConnectionPool
from pystac import Item
from pystac_client.exceptions import APIError
from rasterio.errors import RasterioError
from rasterio.windows import Window
from shapely.geometry import LineString, MultiPoint, shape
from shapely.geometry.base import BaseGeometry

from tarn_data.elevation.datasets import Dataset
from tarn_data.elevation.sampling import FloatArray, Grid, sample_grid
from tarn_data.elevation.search import search_items
from tarn_data.elevation.store import find_rasters, sample_stored
from tarn_data.elevation.surveys import meters_per_unit
from tarn_data.remote import GDAL_OPTIONS, SourceUnavailableError

MAX_RASTERS = 100
MAX_SEARCH_VERTICES = 200
FOOTPRINT_MARGIN = 0.001
"""Degrees. Catalog footprints can be slightly smaller than their rasters."""
ROUNDING_DEGREES = 1e-6


class TooManyRastersError(ValueError):
    """The path crosses more rasters than one request may read."""


@dataclass(slots=True)
class Elevations:
    values_m: FloatArray
    """NaN where the dataset has no data."""
    item_ids: list[str] = field(default_factory=list[str])
    """The STAC items that supplied at least one value."""
    remote_item_ids: list[str] = field(default_factory=list[str])
    """The subset of ``item_ids`` that isn't in the database yet."""

    def fill(self, item_id: str, values: FloatArray) -> bool:
        """Use a raster's values where there are none yet. Return whether any were used."""
        missing = np.isnan(self.values_m) & ~np.isnan(values)
        if not missing.any():
            return False
        self.values_m[missing] = values[missing]
        self.item_ids.append(item_id)
        return True


def read_elevations(
    pool: ConnectionPool, dataset: Dataset, longitudes: FloatArray, latitudes: FloatArray
) -> Elevations:
    """Read elevations at points along a path.

    Stored rasters come first, then the catalog's. Within each, newer rasters win.
    """
    path = search_path(longitudes, latitudes)
    elevations = Elevations(np.full(len(longitudes), np.nan))

    # Give the connection back before the slow requests to the catalog.
    with pool.connection() as connection:
        stored = find_rasters(connection, dataset.id, path, MAX_RASTERS + 1)
        check_count(len(stored))
        for raster in stored:
            values = sample_stored(connection, raster, longitudes, latitudes)
            elevations.fill(raster.item_id, values * meters_per_unit(raster.item_id))

    missing = np.isnan(elevations.values_m)
    if not missing.any():
        return elevations

    try:
        found = search_items(dataset.id, path, MAX_RASTERS + 1)
    except (APIError, requests.RequestException) as error:
        raise SourceUnavailableError("the terrain catalog is unavailable") from error
    check_count(len(found))
    stored_ids = {raster.item_id for raster in stored}
    points = MultiPoint(np.column_stack((longitudes[missing], latitudes[missing])))
    items = [item for item in found if item.id not in stored_ids and is_near(item, points)]

    def read(item: Item) -> FloatArray:
        try:
            values = sample_raster(item.assets[dataset.asset_key].href, longitudes, latitudes)
        except RasterioError as error:
            if not is_gone(error):
                raise
            return np.full(len(longitudes), np.nan)
        return values * meters_per_unit(item.id)

    try:
        with ThreadPoolExecutor(max_workers=8) as threads:
            rasters = list(threads.map(read, items))
    except RasterioError as error:
        raise SourceUnavailableError("a source raster could not be read") from error

    for item, values in zip(items, rasters, strict=True):
        if elevations.fill(item.id, values):
            elevations.remote_item_ids.append(item.id)
    return elevations


def is_gone(error: RasterioError) -> bool:
    """Whether a file no longer exists. Catalogs can lag behind the files they list."""
    return "HTTP response code: 404" in str(error)


def search_path(longitudes: FloatArray, latitudes: FloatArray) -> BaseGeometry:
    """Cover the points with a shape that is simple enough to send to the catalog."""
    step = max(1, len(longitudes) // MAX_SEARCH_VERTICES)
    vertices = list(zip(longitudes[::step].tolist(), latitudes[::step].tolist(), strict=True))
    vertices.append((float(longitudes[-1]), float(latitudes[-1])))
    line = LineString(vertices)
    if step == 1:
        return line
    # The line cuts corners, so widen it to reach the points it skips.
    furthest = float(shapely.distance(line, shapely.points(longitudes, latitudes)).max())
    return line.buffer(furthest + ROUNDING_DEGREES, quad_segs=1)


def check_count(rasters: int) -> None:
    if rasters > MAX_RASTERS:
        raise TooManyRastersError("the path is too long for this data source")


def is_near(item: Item, points: MultiPoint) -> bool:
    if item.geometry is None:
        return True
    return bool(shapely.dwithin(shape(item.geometry), points, FOOTPRINT_MARGIN))


def sample_raster(href: str, longitudes: FloatArray, latitudes: FloatArray) -> FloatArray:
    """Interpolate a raster file at points. Points outside it, or without data, are NaN."""
    with rasterio.Env(**GDAL_OPTIONS), rasterio.open(href) as source:

        def read(top: int, left: int, height: int, width: int) -> FloatArray:
            window = Window(left, top, width, height)  # pyright: ignore[reportCallIssue]
            pixels = source.read(1, window=window, masked=True)
            return pixels.astype(np.float64).filled(np.nan)

        a, b, c, d, e, f, *_ = source.transform
        grid = Grid(source.crs, (a, b, c, d, e, f), int(source.width), int(source.height))
        return sample_grid(grid, read, longitudes, latitudes)
