from datetime import datetime, timedelta
from typing import Annotated, Any, Literal, Self
from uuid import UUID

import numpy as np
from fastapi import APIRouter, HTTPException, Response
from pydantic import AfterValidator, BaseModel, Field, model_validator
from tarn_stac.mosaic import AreaTooLargeError, AreaTooSmallError
from tarn_stac.pond_search import draw_terrain, read_terrain, save_search
from tarn_terrain.datasets import DATASETS, DatasetId, VerticalDatum, get_dataset
from tarn_terrain.ponds import MAX_DAM_HEIGHT_M, PondCriteria, PondKind, smallest_area_m2
from tarn_terrain.render import COLORS, RATING_COLORS, UNRATED_COLORS
from tarn_worker.app import enqueue_search

from tarn_api.database import Pool
from tarn_api.exports import Preview, check_area, parse_area
from tarn_api.terrain_data import PROBLEMS, Problem, explain_problems, load_in_background

router = APIRouter()

TIME_LIMIT = timedelta(minutes=15)
"""The worker has stopped if a search takes longer."""


class PondSearchRequest(BaseModel):
    """Describes a pond by its shape, whatever it is for."""

    wkt: Annotated[str, Field(max_length=200_000), AfterValidator(check_area)]
    """A POLYGON in WGS 84 degrees, longitude first. Ponds and dams stay inside it."""
    dataset: DatasetId
    min_area_m2: Annotated[float, Field(ge=20, le=200_000)] = 500
    max_area_m2: Annotated[float, Field(ge=20, le=200_000)] = 10_000
    min_depth_m: Annotated[float, Field(ge=0.05, le=10)] = 1
    max_depth_m: Annotated[float, Field(ge=0.05, le=10)] = 4
    depth_share_percent: Annotated[float, Field(ge=1, le=100)] = 25
    """How much of the pond must be between those depths."""
    max_dam_height_m: Annotated[float, Field(ge=0, le=MAX_DAM_HEIGHT_M)] = MAX_DAM_HEIGHT_M
    """Zero for no dams or levees."""
    max_dam_length_m: Annotated[float, Field(ge=0, le=1000)] = 100
    max_dig_depth_m: Annotated[float, Field(ge=0, le=MAX_DAM_HEIGHT_M)] = 1.5
    """Zero for no digging."""
    must_drain: bool = False
    """Whether the pond must be able to empty without a pump."""
    rainfall_mm: Annotated[float, Field(gt=0, le=12_000)] = 750
    """In an average year."""

    @model_validator(mode="after")
    def check_ranges(self) -> Self:
        if self.min_area_m2 >= self.max_area_m2:
            raise ValueError("The largest area must be more than the smallest")
        if self.min_depth_m >= self.max_depth_m:
            raise ValueError("The deepest water must be deeper than the shallowest")
        if not get_dataset(self.dataset).supports_pond_siting:
            raise ValueError("This terrain data is too coarse to find ponds")
        return self


class PondSearch(BaseModel):
    """A search that has started. Ask for its results until they are ready."""

    id: UUID
    vertical_datum: VerticalDatum
    cell_m: float
    """The size of the terrain cells searched. Large areas use larger ones."""
    smallest_area_m2: float
    """Smaller ponds can't be found with cells this large."""
    min_elevation_m: float
    max_elevation_m: float
    coverage_percent: float
    """Share of the area that has an elevation."""
    sources: list[str]
    """The STAC items the elevations came from, newest first."""
    preview: Preview


class Point(BaseModel):
    longitude: float
    latitude: float


class SoilRating(BaseModel):
    suitability: float
    """From 0 for poor to 1 for good."""
    limits: list[str]
    """What is wrong with the soil, in the USDA's words, worst first."""


class PondSoil(BaseModel):
    names: list[str]
    """The USDA's map units under the pond, largest share first."""
    holding: SoilRating | None
    """How well the ground would hold water. Null if it isn't rated."""
    dam: SoilRating | None
    """How good a dam the soil would make. Null if it isn't rated, or there is no dam."""


class PondSite(BaseModel):
    kind: PondKind
    score: float
    """From 0 to 100."""
    outline: list[Point]
    """The last point repeats the first."""
    dams: list[list[Point]]
    """Center lines of dams and levees."""
    water_level_m: float
    area_m2: float
    volume_m3: float
    max_depth_m: float
    mean_depth_m: float
    share_in_depth_range: float
    """From 0 to 1."""
    dam_height_m: float
    dam_length_m: float
    fill_m3: float
    """Earth in the dam."""
    cut_m3: float
    """Earth dug out."""
    drains: bool
    """Whether it can empty without a pump."""
    held_already: float
    """Share of the volume, from 0 to 1, that the ground would hold with no work. A high share can
    mean a pond is there already, or a road whose culvert the terrain data doesn't show."""
    catchment_m2: float
    """The land that drains into it."""
    catchment_is_partial: bool
    """Whether more land may drain in from beyond the terrain that was read."""
    fills_per_year: float
    """How many times over a year's runoff would fill it."""
    soil: PondSoil | None = None
    """Null if the search had no soil map."""


class SoilOverlay(BaseModel):
    """A picture of how well the soil holds water, with the same bounds as the search's preview."""

    url: str
    colors: list[str]
    """From poor to good, evenly spaced."""
    unrated_colors: list[str]
    """The stripes where the soil isn't rated."""


class PondSearchResults(BaseModel):
    status: Literal["searching", "done", "failed"]
    ponds: list[PondSite]
    """Best first."""
    soil_status: Literal["used", "missing", "unavailable"] | None
    """Whether the scores include the soil. It is ``missing`` where no soil is rated, such as
    outside the United States, and ``unavailable`` if the soil data couldn't be read."""
    soil_sources: list[str]
    """The STAC items the soil map came from."""
    soil_overlay: SoilOverlay | None


@router.post("/api/pond-searches", responses=PROBLEMS)
def create_pond_search(request: PondSearchRequest, pool: Pool) -> PondSearch:
    """Read the terrain of an area, and start searching it for places to build a pond."""
    dataset = get_dataset(request.dataset)
    with explain_problems():
        try:
            terrain = read_terrain(pool, dataset, parse_area(request.wkt))
        except AreaTooLargeError as error:
            raise HTTPException(
                400, "This area is too large to search in enough detail. Draw a smaller one"
            ) from error
        except AreaTooSmallError as error:
            raise HTTPException(400, "This area is too small. Draw a larger one") from error
        if terrain is None or not (terrain.inside & ~np.isnan(terrain.elevations_m)).any():
            others = " or ".join(
                f"{other.title} ({other.resolution_m:g} m)"
                for other in DATASETS
                if other.supports_pond_siting and other.id != dataset.id
            )
            raise HTTPException(404, f"{dataset.title} has no data in this area. Try {others}")
        smallest = smallest_area_m2(terrain.cell_m)
        if request.max_area_m2 < smallest:
            raise HTTPException(
                400,
                f"The terrain here is only detailed enough for ponds over {smallest:,.0f} m². "
                "Allow larger ponds, draw a smaller area, or use finer data",
            )

        preview, (west, south, east, north) = draw_terrain(terrain)
        criteria = PondCriteria(
            min_area_m2=request.min_area_m2,
            max_area_m2=request.max_area_m2,
            min_depth_m=request.min_depth_m,
            max_depth_m=request.max_depth_m,
            min_share_in_depth_range=request.depth_share_percent / 100,
            max_dam_height_m=request.max_dam_height_m,
            max_dam_length_m=request.max_dam_length_m,
            max_dig_depth_m=request.max_dig_depth_m,
            must_drain=request.must_drain,
            rainfall_mm=request.rainfall_mm,
        )
        with pool.connection() as connection:
            search_id = save_search(connection, terrain, criteria, preview)
        enqueue_search(search_id)
        load_in_background(dataset.id, terrain.remote_item_ids)

    elevations = terrain.elevations_m[terrain.inside]
    return PondSearch(
        id=search_id,
        vertical_datum=dataset.vertical_datum,
        cell_m=terrain.cell_m,
        smallest_area_m2=smallest,
        min_elevation_m=float(np.nanmin(elevations)),
        max_elevation_m=float(np.nanmax(elevations)),
        coverage_percent=float((~np.isnan(elevations)).mean() * 100),
        sources=terrain.item_ids,
        preview=Preview(
            url=f"/api/pond-searches/{search_id}/preview.png",
            west=west,
            south=south,
            east=east,
            north=north,
            colors=list(COLORS),
        ),
    )


EXPIRED: dict[int | str, dict[str, Any]] = {
    404: {"model": Problem, "description": "The search doesn't exist or has expired"}
}


@router.get("/api/pond-searches/{search_id}", responses=EXPIRED)
def get_pond_search(search_id: UUID, pool: Pool) -> PondSearchResults:
    """Get the ponds a search has found, once its status is ``done``."""
    with explain_problems(), pool.connection() as connection:
        row = connection.execute(
            "SELECT status, ponds, soil_status, soil_sources, soil_preview IS NOT NULL,"
            " created_at, now() FROM pond_searches WHERE id = %s",
            (search_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(404, "This search has expired. Run it again")
    status, ponds, soil_status, soil_sources, has_soil_overlay, created_at, now = row
    assert isinstance(created_at, datetime)
    if status == "searching" and now - created_at > TIME_LIMIT:
        status = "failed"
    return PondSearchResults(
        status=status,
        ponds=[PondSite.model_validate(pond) for pond in ponds],
        soil_status=soil_status,
        soil_sources=soil_sources,
        soil_overlay=SoilOverlay(
            url=f"/api/pond-searches/{search_id}/soil.png",
            colors=list(RATING_COLORS),
            unrated_colors=list(UNRATED_COLORS),
        )
        if has_soil_overlay
        else None,
    )


@router.get(
    "/api/pond-searches/{search_id}/preview.png",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}, **EXPIRED},
)
def get_pond_search_preview(search_id: UUID, pool: Pool) -> Response:
    """Get a picture of the terrain searched, to lay over a map."""
    with explain_problems(), pool.connection() as connection:
        row = (
            connection.cursor(binary=True)
            .execute("SELECT preview FROM pond_searches WHERE id = %s", (search_id,))
            .fetchone()
        )
    if row is None:
        raise HTTPException(404, "This search has expired. Run it again")
    return Response(bytes(row[0]), media_type="image/png")


@router.get(
    "/api/pond-searches/{search_id}/soil.png",
    response_class=Response,
    responses={
        200: {"content": {"image/png": {}}},
        404: {"model": Problem, "description": "The search has no soil map, or has expired"},
    },
)
def get_pond_search_soil(search_id: UUID, pool: Pool) -> Response:
    """Get a heatmap of how well the soil holds water, to lay over a map."""
    with explain_problems(), pool.connection() as connection:
        row = (
            connection.cursor(binary=True)
            .execute("SELECT soil_preview FROM pond_searches WHERE id = %s", (search_id,))
            .fetchone()
        )
    if row is None or row[0] is None:
        raise HTTPException(404, "This search has no soil map, or has expired")
    return Response(bytes(row[0]), media_type="image/png")
