"""Interpolate elevations at points, wherever the pixels are stored."""

# Rasterio has no type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import rasterio.warp
from numpy.typing import NDArray
from rasterio import Affine
from rasterio.crs import CRS

from tarn_stac.raster_wkb import Transform

type FloatArray = NDArray[np.float64]

type ReadPixels = Callable[[int, int, int, int], FloatArray]
"""Read the pixels at (top, left, height, width), with NaN where there is no data."""

READ_BLOCK = 512
"""Pixels are read in blocks of this size, so a diagonal path doesn't load a whole raster."""


@dataclass(frozen=True, slots=True)
class Grid:
    """Where a raster's pixels are."""

    crs: CRS
    transform: Transform
    width: int
    height: int


def sample_grid(
    grid: Grid, read: ReadPixels, longitudes: FloatArray, latitudes: FloatArray
) -> FloatArray:
    """Interpolate a raster at points. Points outside it, or without data, are NaN."""
    values = np.full(len(longitudes), np.nan)
    xs, ys, *_ = rasterio.warp.transform("EPSG:4326", grid.crs, longitudes, latitudes)
    inverse = ~Affine(*grid.transform)
    x, y = np.asarray(xs), np.asarray(ys)
    # Measured from the center of the first pixel.
    columns = inverse.a * x + inverse.b * y + inverse.c - 0.5
    rows = inverse.d * x + inverse.e * y + inverse.f - 0.5
    width, height = grid.width, grid.height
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
        pixels = read(
            block_top,
            block_left,
            min(int(top[here].max()) + 2, height) - block_top,
            min(int(left[here].max()) + 2, width) - block_left,
        )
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
