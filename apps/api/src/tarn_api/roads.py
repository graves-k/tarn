from datetime import datetime, timedelta
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from pydantic import AfterValidator, BaseModel, Field, model_validator
from shapely.geometry import LineString, Point
from tarn_data.elevation.areas import draw_area, parse_wkt
from tarn_data.elevation.datasets import DatasetId, VerticalDatum, get_dataset
from tarn_data.maps.map_store import MapSource
from tarn_data.remote import SourceUnavailableError
from tarn_road_planner.found_tracks import start_search
from tarn_road_planner.plan import (
    ExistingTrack,
    RoadArea,
    RoadProblem,
    RoadProblemKind,
    RoadRoute,
    list_tracks,
    read_area_terrain,
    read_features,
    save_area,
    save_plan,
    unpack_tracks,
    use_area,
)
from tarn_road_planner.routing import MAX_SIDE_SLOPE, RoadCriteria
from tarn_worker.app import enqueue_find_tracks, enqueue_map_load, enqueue_plan

from tarn_api.database import Pool
from tarn_api.exports import check_area, parse_area, read_file
from tarn_api.terrain_data import (
    PROBLEMS,
    Preview,
    Problem,
    explain_problems,
    load_in_background,
    require_terrain,
    summarize_elevations,
)

router = APIRouter()

MAX_WAYPOINTS = 20
TIME_LIMIT = timedelta(minutes=30)
"""The worker has stopped if a plan takes longer. Plans run one at a time, so some have to wait."""


def parse_line(wkt: str) -> LineString:
    geometry = parse_wkt(wkt)
    if not isinstance(geometry, LineString):
        raise ValueError("expected a LINESTRING")
    return geometry


def check_waypoints(wkt: str) -> str:
    if len(parse_line(wkt).coords) > MAX_WAYPOINTS:
        raise ValueError(f"A road can have at most {MAX_WAYPOINTS} waypoints")
    return wkt


def check_line(wkt: str) -> str:
    parse_line(wkt)
    return wkt


class RoadAreaRequest(BaseModel):
    wkt: Annotated[str, Field(max_length=200_000), AfterValidator(check_area)]
    """A POLYGON in WGS 84 degrees, longitude first. Roads stay inside it."""
    dataset: DatasetId

    @model_validator(mode="after")
    def check_dataset(self) -> Self:
        if not get_dataset(self.dataset).supports_road_planning:
            raise ValueError("This terrain data is too coarse to plan roads")
        return self


class RoadAreaDetails(BaseModel):
    """Land to plan roads on. It is kept until a day after its last plan."""

    id: UUID
    vertical_datum: VerticalDatum
    min_elevation_m: float
    max_elevation_m: float
    coverage_percent: float
    """Share of the area that has an elevation."""
    sources: list[str]
    """The STAC items the elevations came from, newest first."""
    preview: Preview
    tracks: list[ExistingTrack]
    """The roads and trails that are already there."""
    used_overture: bool
    """False if Overture Maps couldn't be read, so that only the USGS's roads and trails count."""


class FoundTracks(BaseModel):
    """Roads and trails in an area, after a model looked for them in 1 m lidar."""

    status: Literal["searching", "done", "no_lidar", "failed"]
    tracks: list[ExistingTrack]
    """In place of the area's own, once the status is ``done``. Mapped ones are moved to where the
    lidar shows them, and ``found`` ones are on no map."""
    found_m: float
    """The length of all that no map shows."""
    moved_lines: int
    """How many mapped roads and trails were moved."""
    furthest_move_m: float
    lidar_percent: float
    """Share of the area that has 1 m lidar to look in."""


class RoadPlanRequest(BaseModel):
    area_id: UUID
    wkt: Annotated[str, Field(max_length=10_000), AfterValidator(check_waypoints)]
    """The waypoints to visit in order, as a LINESTRING in WGS 84 degrees, longitude first."""
    width_m: Annotated[float, Field(ge=1, le=12)] = 4
    max_grade_percent: Annotated[float, Field(ge=3, le=35)] = 12
    max_side_slope_percent: Annotated[float, Field(ge=10, le=MAX_SIDE_SLOPE * 100)] = 60
    """The steepest hillside to build across."""
    min_turn_radius_m: Annotated[float, Field(ge=3, le=50)] = 12
    max_detour: Annotated[float, Field(ge=1, le=50)] = 10
    """How many meters of existing road to follow rather than build one."""
    tracks: Annotated[
        list[Annotated[str, Field(max_length=50_000), AfterValidator(check_line)]],
        Field(max_length=50),
    ] = []
    """Tracks that maps don't show, each a LINESTRING. They must be wide enough to drive."""
    use_found_tracks: bool = True
    """Use what the model found in lidar, if it was asked to look in this area. A search that is
    still running finishes first."""


class RoadPlanStart(BaseModel):
    """A plan that has started. Ask for its results until they are ready."""

    id: UUID


class RoadPlanResults(BaseModel):
    status: Literal["planning", "done", "failed"]
    route: RoadRoute | None
    """Once the status is ``done``."""
    problem: RoadProblem | None
    """Once the status is ``failed``."""


EXPIRED: dict[int | str, dict[str, Any]] = {
    404: {"model": Problem, "description": "The area or plan doesn't exist or has expired"}
}
AREA_EXPIRED = "This area has expired. Load it again"


@router.post("/api/road-areas", responses=PROBLEMS)
def create_road_area(request: RoadAreaRequest, pool: Pool) -> RoadAreaDetails:
    """Read the terrain, roads, trails, and water of an area, to plan roads in it."""
    dataset = get_dataset(request.dataset)
    outline = parse_area(request.wkt)
    with explain_problems():
        terrain = require_terrain(
            read_area_terrain,
            pool,
            dataset,
            outline,
            "plan roads",
            lambda other: other.supports_road_planning,
        )
        try:
            maps = read_features(pool, outline)
        except SourceUnavailableError as error:
            raise HTTPException(
                502, "The USGS map of roads and water isn't answering. Try again in a few minutes"
            ) from error

        preview, bounds = draw_area(pool, dataset, outline, terrain)
        area = RoadArea(outline, terrain, maps.features)
        with pool.connection() as connection:
            area_id = save_area(connection, area, maps.mapped, preview)
        load_in_background(dataset.id, terrain.remote_item_ids)
        for tile in maps.missing_tiles:
            enqueue_map_load(tile)

    return RoadAreaDetails(
        id=area_id,
        vertical_datum=dataset.vertical_datum,
        **summarize_elevations(terrain),
        sources=terrain.item_ids,
        preview=Preview.at(f"/api/road-areas/{area_id}/preview.png", bounds),
        tracks=list_tracks(maps.features.tracks),
        used_overture=MapSource.OVERTURE in maps.mapped,
    )


@router.get(
    "/api/road-areas/{area_id}/preview.png",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}, **EXPIRED},
)
def get_road_area_preview(area_id: UUID, pool: Pool) -> Response:
    """Get a picture of an area's terrain, to lay over a map."""
    query = "SELECT preview FROM road_areas WHERE id = %s"
    return Response(read_file(pool, query, area_id, AREA_EXPIRED), media_type="image/png")


@router.post("/api/road-areas/{area_id}/found-tracks", responses=EXPIRED)
def find_road_tracks(area_id: UUID, pool: Pool) -> FoundTracks:
    """Start looking for roads and trails in an area's lidar, unless that has been done."""
    with explain_problems():
        with pool.connection() as connection:
            is_new = start_search(connection, area_id, TIME_LIMIT.total_seconds())
        # After it is committed, or the worker might not find it.
        if is_new:
            enqueue_find_tracks(area_id)
    return get_found_tracks(area_id, pool)


@router.get("/api/road-areas/{area_id}/found-tracks", responses=EXPIRED)
def get_found_tracks(area_id: UUID, pool: Pool) -> FoundTracks:
    """Get the roads and trails of an area, once their status is ``done``."""
    with explain_problems(), pool.connection() as connection:
        row = connection.execute(
            "SELECT found_status, found, now() - searched_at FROM road_areas"
            " WHERE id = %s AND found_status IS NOT NULL",
            (area_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(404, AREA_EXPIRED)
    status, found, age = row
    if status == "searching" and age > TIME_LIMIT:
        status = "failed"
    if not found:
        return FoundTracks(
            status=status,
            tracks=[],
            found_m=0,
            moved_lines=0,
            furthest_move_m=0,
            lidar_percent=0,
        )
    return FoundTracks(
        status=status,
        tracks=list_tracks(unpack_tracks(found["tracks"])),
        found_m=found["found_m"],
        moved_lines=found["moved_lines"],
        furthest_move_m=found["furthest_move_m"],
        lidar_percent=found["coverage"] * 100,
    )


@router.post(
    "/api/road-plans",
    responses={400: {"model": Problem, "description": "A waypoint is outside the area"}, **EXPIRED},
)
def create_road_plan(request: RoadPlanRequest, pool: Pool) -> RoadPlanStart:
    """Start planning a road through some waypoints in an area."""
    waypoints = parse_line(request.wkt)
    criteria = RoadCriteria(
        width_m=request.width_m,
        max_grade=request.max_grade_percent / 100,
        max_side_slope=request.max_side_slope_percent / 100,
        min_turn_radius_m=request.min_turn_radius_m,
        max_detour=request.max_detour,
    )
    with explain_problems():
        with pool.connection() as connection:
            outline = use_area(connection, request.area_id)
            if outline is None:
                raise HTTPException(404, AREA_EXPIRED)
            for number, position in enumerate(waypoints.coords, start=1):
                if not outline.covers(Point(position)):
                    raise HTTPException(
                        400, f"Waypoint {number} is outside the area. Move it, or change the area"
                    )
            tracks = [parse_line(track) for track in request.tracks]
            plan_id = save_plan(
                connection, request.area_id, waypoints, tracks, criteria, request.use_found_tracks
            )
        # After the plan is committed, or the worker might not find it.
        enqueue_plan(plan_id)
    return RoadPlanStart(id=plan_id)


@router.get("/api/road-plans/{plan_id}", responses=EXPIRED)
def get_road_plan(plan_id: UUID, pool: Pool) -> RoadPlanResults:
    """Get the road, once its status is ``done``."""
    with explain_problems(), pool.connection() as connection:
        row = connection.execute(
            "SELECT status, route, problem, created_at, now() FROM road_plans WHERE id = %s",
            (plan_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(404, "This plan has expired. Run it again")
    status, route, problem, created_at, now = row
    assert isinstance(created_at, datetime)
    if status == "planning" and now - created_at > TIME_LIMIT:
        return RoadPlanResults(
            status="failed", route=None, problem=RoadProblem(RoadProblemKind.FAILED)
        )
    return RoadPlanResults(status=status, route=route, problem=problem)
