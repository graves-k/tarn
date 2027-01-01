"""What every endpoint that reads terrain data has in common."""

from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Any, Self, TypedDict

import numpy as np
from fastapi import HTTPException
from procrastinate.exceptions import ConnectorException
from psycopg import Error as DatabaseError
from psycopg_pool import ConnectionPool, PoolTimeout
from pydantic import BaseModel
from shapely.geometry import Polygon
from tarn_data.elevation.areas import Terrain
from tarn_data.elevation.datasets import DATASETS, Dataset, DatasetId
from tarn_data.elevation.mosaic import AreaTooLargeError, AreaTooSmallError
from tarn_data.elevation.paths import TooManyRastersError
from tarn_data.remote import SourceUnavailableError
from tarn_terrain.render import COLORS
from tarn_worker.app import enqueue_load

MAX_LOADS = 20
"""Most rasters to load into the database after one request. Some are over 400 MB."""


class Problem(BaseModel):
    detail: str


class Preview(BaseModel):
    url: str
    west: float
    south: float
    east: float
    north: float
    colors: list[str]
    """The colors from the lowest to the highest elevation, evenly spaced."""

    @classmethod
    def at(cls, url: str, bounds: tuple[float, float, float, float]) -> Self:
        west, south, east, north = bounds
        return cls(url=url, west=west, south=south, east=east, north=north, colors=list(COLORS))


PROBLEMS: dict[int | str, dict[str, Any]] = {
    400: {"model": Problem, "description": "The request needs too much data"},
    404: {"model": Problem, "description": "The dataset has no data there"},
    502: {"model": Problem, "description": "The terrain data source is unavailable"},
    503: {"model": Problem, "description": "Database unavailable"},
}


@contextmanager
def explain_problems() -> Generator[None]:
    """Turn errors from reading terrain data into HTTP responses."""
    try:
        yield
    except TooManyRastersError as error:
        raise HTTPException(
            400, "This crosses too many source files. Make it smaller or use coarser data"
        ) from error
    except SourceUnavailableError as error:
        raise HTTPException(502, "The terrain data source is unavailable. Try again") from error
    except (DatabaseError, PoolTimeout, ConnectorException) as error:
        raise HTTPException(503, "Database unavailable or not migrated") from error


def load_in_background(dataset_id: DatasetId, item_ids: list[str]) -> None:
    """Ask the worker to copy rasters into the database, so the next request is faster."""
    for item_id in item_ids[:MAX_LOADS]:
        enqueue_load(dataset_id, item_id)


def require_terrain(
    read: Callable[[ConnectionPool, Dataset, Polygon], Terrain | None],
    pool: ConnectionPool,
    dataset: Dataset,
    area: Polygon,
    task: str,
    is_offered: Callable[[Dataset], bool],
) -> Terrain:
    """Read an area's terrain, or explain why it can't be used for a task, such as "search".

    ``is_offered`` tells which other datasets to suggest if this one has nothing there.
    """
    try:
        terrain = read(pool, dataset, area)
    except AreaTooLargeError as error:
        raise HTTPException(
            400, f"This area is too large to {task} in enough detail. Draw a smaller one"
        ) from error
    except AreaTooSmallError as error:
        raise HTTPException(400, "This area is too small. Draw a larger one") from error
    if terrain is None or not (terrain.inside & ~np.isnan(terrain.elevations_m)).any():
        others = " or ".join(
            f"{other.title} ({other.resolution_m:g} m)"
            for other in DATASETS
            if is_offered(other) and other.id != dataset.id
        )
        raise HTTPException(404, f"{dataset.title} has no data in this area. Try {others}")
    return terrain


class ElevationSummary(TypedDict):
    min_elevation_m: float
    max_elevation_m: float
    coverage_percent: float


def summarize_elevations(terrain: Terrain) -> ElevationSummary:
    """Describe the area that was asked for, without its surroundings."""
    elevations = terrain.elevations_m[terrain.inside]
    return {
        "min_elevation_m": float(np.nanmin(elevations)),
        "max_elevation_m": float(np.nanmax(elevations)),
        "coverage_percent": float((~np.isnan(elevations)).mean() * 100),
    }
