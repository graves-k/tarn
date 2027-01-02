"""Turn a mosaic into files: a GeoTIFF to download, and a PNG to preview on a map."""

# Rasterio has no type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false

import math

import numpy as np
import rasterio.warp
from numpy.typing import NDArray
from rasterio import Affine
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.io import MemoryFile
from tarn_terrain.render import render, render_ratings

from tarn_data.elevation.datasets import Dataset
from tarn_data.elevation.mosaic import Bounds, Mosaic, grid_bounds, resample
from tarn_data.elevation.sampling import Grid

NODATA = -9999
MAX_PREVIEW_PIXELS = 2048
"""Along the longer side. Shows 1 m data in full up to about 2 km."""
METERS_PER_DEGREE = 111_320


def to_geotiff(mosaic: Mosaic, dataset: Dataset) -> bytes:
    grid = mosaic.grid
    with MemoryFile() as file:
        with file.open(
            driver="GTiff",
            width=grid.width,
            height=grid.height,
            count=1,
            dtype="float32",
            crs=grid.crs,
            transform=Affine(*grid.transform),
            nodata=NODATA,
            tiled=True,
            compress="deflate",
            predictor=3,
            num_threads="all_cpus",
        ) as target:
            target.write(np.nan_to_num(mosaic.values_m, nan=NODATA), 1)
            target.set_band_description(1, f"Elevation ({dataset.vertical_datum})")
            target.set_band_unit(1, "metre")
            target.update_tags(
                TARN_DATASET=dataset.title,
                TARN_VERTICAL_DATUM=dataset.vertical_datum.value,
                TARN_SOURCES=",".join(mosaic.item_ids),
            )
        return file.read()


def to_preview(mosaic: Mosaic) -> tuple[bytes, Bounds]:
    """Draw the terrain as a PNG whose pixels are evenly spaced in degrees, and its bounds."""
    grid, cell_m = preview_grid(mosaic.grid)
    image = render(resample(mosaic.values_m, mosaic.grid, grid), cell_m)
    return to_png(image), grid_bounds(grid)


def to_ratings_preview(ratings: Mosaic) -> bytes:
    """Draw ratings as a PNG with the same pixels as ``to_preview``."""
    grid, _ = preview_grid(ratings.grid)
    # Soils have sharp borders on the map, and "unrated" can't be averaged.
    return to_png(
        render_ratings(resample(ratings.values_m, ratings.grid, grid, Resampling.nearest))
    )


def preview_grid(source: Grid) -> tuple[Grid, float]:
    """Return a grid that is evenly spaced in degrees, and the size of its pixels in meters."""
    crs = CRS.from_epsg(4326)
    west, south, east, north = rasterio.warp.transform_bounds(source.crs, crs, *grid_bounds(source))
    width_m = (east - west) * METERS_PER_DEGREE * math.cos(math.radians((south + north) / 2))
    height_m = (north - south) * METERS_PER_DEGREE
    longest = min(MAX_PREVIEW_PIXELS, max(source.width, source.height))
    cell_m = max(width_m, height_m) / longest
    width, height = max(1, round(width_m / cell_m)), max(1, round(height_m / cell_m))
    transform = ((east - west) / width, 0.0, west, 0.0, (south - north) / height, north)
    return Grid(crs, transform, width, height), cell_m


def to_png(image: NDArray[np.uint8]) -> bytes:
    height, width, _ = image.shape
    with MemoryFile() as file:
        with file.open(driver="PNG", width=width, height=height, count=4, dtype="uint8") as target:
            target.write(np.moveaxis(image, 2, 0))
        return file.read()
