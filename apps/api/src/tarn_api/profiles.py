import math
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, HTTPException
from procrastinate.exceptions import ConnectorException
from psycopg import Error as DatabaseError
from psycopg_pool import PoolTimeout
from pydantic import AfterValidator, BaseModel, Field
from tarn_stac.elevation import SourceUnavailableError, TooManyRastersError, read_elevations
from tarn_stac.search import parse_wkt
from tarn_terrain.datasets import DatasetId, VerticalDatum, get_dataset
from tarn_terrain.profile import Path, summarize
from tarn_worker.app import enqueue_load

from tarn_api.database import Pool

DEFAULT_SAMPLES = 1_000
MAX_SAMPLES = 5_000
MAX_LOADS = 20
"""Most rasters to load into the database after one profile. Some are over 400 MB."""

router = APIRouter()


def parse_path(wkt: str) -> Path:
    geometry = parse_wkt(wkt)
    if geometry.geom_type != "LineString":
        raise ValueError("expected a LINESTRING")
    return Path([(position[0], position[1]) for position in geometry.coords])


def check_path(wkt: str) -> str:
    parse_path(wkt)
    return wkt


class ProfileRequest(BaseModel):
    wkt: Annotated[str, Field(max_length=200_000), AfterValidator(check_path)]
    """A LINESTRING in WGS 84 degrees, longitude first."""
    dataset: DatasetId
    spacing_m: Annotated[float, Field(gt=0, allow_inf_nan=False)] | None = None
    """Distance between samples. By default, the dataset's resolution or 1,000 samples."""
    min_climb_m: Annotated[float, Field(ge=0, allow_inf_nan=False)] = 3
    """Rises and dips smaller than this don't count towards ascent and descent."""


class ProfilePoint(BaseModel):
    distance_m: float
    longitude: float
    latitude: float
    elevation_m: float | None


class ProfileStatistics(BaseModel):
    length_m: float
    min_elevation_m: float
    min_elevation_distance_m: float
    max_elevation_m: float
    max_elevation_distance_m: float
    mean_elevation_m: float
    net_change_m: float
    ascent_m: float
    descent_m: float
    steepest_climb_percent: float
    steepest_descent_percent: float
    coverage_percent: float


class Profile(BaseModel):
    dataset: DatasetId
    vertical_datum: VerticalDatum
    spacing_m: float
    statistics: ProfileStatistics
    points: list[ProfilePoint]
    sources: list[str]
    """The STAC items the elevations came from."""


class Problem(BaseModel):
    detail: str


@router.post(
    "/api/profiles",
    responses={
        400: {"model": Problem, "description": "The path needs too much data"},
        404: {"model": Problem, "description": "The dataset has no data along the path"},
        502: {"model": Problem, "description": "The terrain data source is unavailable"},
        503: {"model": Problem, "description": "Database unavailable"},
    },
)
def create_profile(request: ProfileRequest, pool: Pool) -> Profile:
    """Measure the terrain along a path.

    Rasters that weren't in the database yet are loaded into it in the background.
    """
    dataset = get_dataset(request.dataset)
    path = parse_path(request.wkt)
    spacing_m = request.spacing_m or max(dataset.resolution_m, path.length_m / DEFAULT_SAMPLES)
    if path.length_m / spacing_m > MAX_SAMPLES - 1:
        smallest = math.ceil(path.length_m / (MAX_SAMPLES - 1) * 10) / 10
        raise HTTPException(400, f"Use a sample spacing of at least {smallest:g} m for this path")

    samples = path.sample(spacing_m)
    try:
        elevations = read_elevations(pool, dataset, samples.longitudes, samples.latitudes)
        for item_id in elevations.remote_item_ids[:MAX_LOADS]:
            enqueue_load(dataset.id, item_id)
    except TooManyRastersError as error:
        raise HTTPException(
            400, "This path crosses too many source files. Shorten it or use coarser data"
        ) from error
    except SourceUnavailableError as error:
        raise HTTPException(502, "The terrain data source is unavailable. Try again") from error
    except (DatabaseError, PoolTimeout, ConnectorException) as error:
        raise HTTPException(503, "Database unavailable or not migrated") from error
    if not elevations.item_ids:
        raise HTTPException(404, f"{dataset.title} has no data along this path")

    statistics = summarize(samples.distances_m, elevations.values_m, request.min_climb_m)
    return Profile(
        dataset=dataset.id,
        vertical_datum=dataset.vertical_datum,
        spacing_m=samples.spacing_m,
        statistics=ProfileStatistics(**asdict(statistics)),
        points=[
            ProfilePoint(
                distance_m=round(distance, 2),
                longitude=round(longitude, 7),
                latitude=round(latitude, 7),
                elevation_m=None if math.isnan(elevation) else round(elevation, 2),
            )
            for distance, longitude, latitude, elevation in zip(
                samples.distances_m.tolist(),
                samples.longitudes.tolist(),
                samples.latitudes.tolist(),
                elevations.values_m.tolist(),
                strict=True,
            )
        ],
        sources=elevations.item_ids,
    )
