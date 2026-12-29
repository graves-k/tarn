"""Read elevations straight from the source rasters."""

# Rasterio has no type information, so this module keeps it behind typed functions.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

import numpy as np
import rasterio
import rasterio.warp
import requests
from numpy.typing import NDArray
from pystac_client.exceptions import APIError
from rasterio.errors import RasterioError
from rasterio.windows import Window
from shapely.geometry import LineString
from tarn_terrain.datasets import Dataset

from tarn_stac.search import search_items

type FloatArray = NDArray[np.float64]

MAX_RASTERS = 100
MAX_SEARCH_VERTICES = 200
READ_BLOCK = 512
"""Pixels are read in blocks of this size, so a diagonal path doesn't load a whole raster."""

GDAL_OPTIONS: dict[str, Any] = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "GDAL_HTTP_CONNECTTIMEOUT": "10",
    "GDAL_HTTP_TIMEOUT": "30",
    "GDAL_HTTP_MAX_RETRY": "2",
}


class SourceUnavailableError(Exception):
    """The catalog or a source raster could not be read."""


class TooManyRastersError(ValueError):
    """The path crosses more rasters than one request may read."""


@dataclass(frozen=True, slots=True)
class Elevations:
    values_m: FloatArray
    """NaN where the dataset has no data."""
    item_ids: list[str]
    """The STAC items that supplied at least one value."""


def read_elevations(dataset: Dataset, longitudes: FloatArray, latitudes: FloatArray) -> Elevations:
    """Read elevations at points along a path. Newer rasters win where they overlap."""
    step = max(1, len(longitudes) // MAX_SEARCH_VERTICES)
    vertices = list(zip(longitudes[::step].tolist(), latitudes[::step].tolist(), strict=True))
    vertices.append((float(longitudes[-1]), float(latitudes[-1])))
    try:
        items = search_items(dataset.id, LineString(vertices), MAX_RASTERS + 1)
    except (APIError, requests.RequestException) as error:
        raise SourceUnavailableError("the terrain catalog is unavailable") from error
    if len(items) > MAX_RASTERS:
        raise TooManyRastersError("the path is too long for this data source")

    def read(href: str) -> FloatArray:
        return sample_raster(href, longitudes, latitudes)

    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            rasters = list(pool.map(read, [item.assets[dataset.asset_key].href for item in items]))
    except RasterioError as error:
        raise SourceUnavailableError("a source raster could not be read") from error

    values = np.full(len(longitudes), np.nan)
    item_ids: list[str] = []
    for item, raster in zip(items, rasters, strict=True):
        fill = np.isnan(values) & ~np.isnan(raster)
        if fill.any():
            values[fill] = raster[fill]
            item_ids.append(item.id)
    return Elevations(values, item_ids)


def sample_raster(href: str, longitudes: FloatArray, latitudes: FloatArray) -> FloatArray:
    """Interpolate a raster at points. Points outside it, or without data, are NaN."""
    values = np.full(len(longitudes), np.nan)
    with rasterio.Env(**GDAL_OPTIONS), rasterio.open(href) as source:
        xs, ys, *_ = rasterio.warp.transform("EPSG:4326", source.crs, longitudes, latitudes)
        inverse = ~source.transform
        x, y = np.asarray(xs), np.asarray(ys)
        # Measured from the center of the first pixel.
        columns = inverse.a * x + inverse.b * y + inverse.c - 0.5
        rows = inverse.d * x + inverse.e * y + inverse.f - 0.5
        width, height = int(source.width), int(source.height)
        inside = np.flatnonzero(
            (columns >= -0.5) & (columns <= width - 0.5) & (rows >= -0.5) & (rows <= height - 0.5)
        )
        columns = np.clip(columns[inside], 0, width - 1)
        rows = np.clip(rows[inside], 0, height - 1)
        left = np.minimum(columns.astype(np.int64), max(0, width - 2))
        top = np.minimum(rows.astype(np.int64), max(0, height - 2))

        blocks = (top // READ_BLOCK) * width + left // READ_BLOCK
        for block in np.unique(blocks):
            here = blocks == block
            block_left, block_top = int(left[here].min()), int(top[here].min())
            window = Window(
                block_left,  # pyright: ignore[reportCallIssue]
                block_top,
                min(int(left[here].max()) + 2, width) - block_left,
                min(int(top[here].max()) + 2, height) - block_top,
            )
            pixels = source.read(1, window=window, masked=True).astype(np.float64).filled(np.nan)
            values[inside[here]] = interpolate(
                pixels, rows[here] - block_top, columns[here] - block_left
            )
    return values


def interpolate(pixels: FloatArray, rows: FloatArray, columns: FloatArray) -> FloatArray:
    """Interpolate linearly between pixel centers, or use the nearest pixel beside missing data."""
    height, width = pixels.shape
    top, left = rows.astype(np.int64), columns.astype(np.int64)
    bottom, right = np.minimum(top + 1, height - 1), np.minimum(left + 1, width - 1)
    down, across = rows - top, columns - left
    upper = pixels[top, left] * (1 - across) + pixels[top, right] * across
    lower = pixels[bottom, left] * (1 - across) + pixels[bottom, right] * across
    values = upper * (1 - down) + lower * down
    nearest = pixels[np.rint(rows).astype(np.int64), np.rint(columns).astype(np.int64)]
    return np.where(np.isnan(values), nearest, values)
