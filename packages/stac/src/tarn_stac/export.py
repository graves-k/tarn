"""Turn a mosaic into files: a GeoTIFF to download, and a PNG to preview on a map."""

# Rasterio has no type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false

import math

import numpy as np
import rasterio.warp
from rasterio import Affine
from rasterio.crs import CRS
from rasterio.io import MemoryFile
from tarn_terrain.datasets import Dataset
from tarn_terrain.render import render

from tarn_stac.mosaic import Bounds, Mosaic, grid_bounds, resample
from tarn_stac.sampling import Grid

NODATA = -9999
MAX_PREVIEW_PIXELS = 1024
"""Along the longer side."""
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
    crs = CRS.from_epsg(4326)
    west, south, east, north = rasterio.warp.transform_bounds(
        mosaic.grid.crs, crs, *grid_bounds(mosaic.grid)
    )
    width_m = (east - west) * METERS_PER_DEGREE * math.cos(math.radians((south + north) / 2))
    height_m = (north - south) * METERS_PER_DEGREE
    longest = min(MAX_PREVIEW_PIXELS, max(mosaic.grid.width, mosaic.grid.height))
    cell_m = max(width_m, height_m) / longest
    width, height = max(1, round(width_m / cell_m)), max(1, round(height_m / cell_m))
    transform = ((east - west) / width, 0.0, west, 0.0, (south - north) / height, north)
    elevations = resample(mosaic.values_m, mosaic.grid, Grid(crs, transform, width, height))
    image = render(elevations, cell_m)
    with MemoryFile() as file:
        with file.open(driver="PNG", width=width, height=height, count=4, dtype="uint8") as target:
            target.write(np.moveaxis(image, 2, 0))
        return file.read(), (west, south, east, north)
