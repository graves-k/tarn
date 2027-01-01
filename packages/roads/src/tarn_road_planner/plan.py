"""Read the terrain and maps of an area, plan roads in it, and keep both."""

# Rasterio has no type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false
# pyright: reportUnknownParameterType=false

import logging
import math
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from enum import StrEnum
from typing import Any
from uuid import UUID

import numpy as np
import rasterio.features
import rasterio.warp
import shapely
from numpy.typing import NDArray
from psycopg import Connection
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool
from rasterio import Affine
from rasterio.crs import CRS
from shapely.geometry import LineString, Polygon, mapping, shape
from shapely.geometry.base import BaseGeometry
from tarn_data.elevation.areas import (
    Point,
    Terrain,
    pack,
    project,
    read_cells,
    to_degrees,
    unpack,
    utm_zone,
)
from tarn_data.elevation.datasets import Dataset
from tarn_data.elevation.mosaic import AreaTooLargeError, AreaTooSmallError, resample
from tarn_data.elevation.sampling import Grid
from tarn_data.maps.kinds import TrackKind
from tarn_data.maps.map_store import (
    MapSource,
    MapTile,
    StoredMap,
    find_map,
    read_online,
    tiles_over,
)
from tarn_data.maps.national_map import OTHER_FEATURES, MapFeatures
from tarn_data.maps.overture import Bounds
from tarn_data.remote import SourceUnavailableError

from tarn_road_planner.routing import (
    MIN_CELL_M,
    NEEDS_WORK,
    BlockedWaypointError,
    Build,
    NoRouteError,
    Relief,
    RoadCriteria,
    RoadPlan,
    SamePlaceError,
    SectionKind,
    SteepStretch,
    Surroundings,
    Track,
    choose_cell_m,
    plan_road,
)

MAX_CELLS = 4_000_000
"""For the terrain that is kept. Plans use larger cells in all but small areas."""
MAX_BOUNDS_M2 = 100e6
"""For the rectangle around an area. Looking for tracks in this much takes about 2.5 GB."""
MIN_CELLS_ACROSS = 10
TIGHTEST_RADIUS_M = 3.0
"""Turns this tight take the most work to search, so an area that is small enough for them is small
enough for any plan."""
SAME_TRACK_M = 12.0
"""Lines from two maps that are closer than this are the same track. Keep it below `JOIN_M`, so that
what is left of a line still meets the other map's."""
MIN_REMAINDER_M = 25.0
"""Shorter leftovers are dropped, since they are the same track too."""
MAX_POINTS = 2000
MIN_SPACING_M = 2.0
WGS84 = CRS.from_epsg(4326)

logger = logging.getLogger(__name__)

type Position = tuple[float, float]
"""Longitude and latitude."""
type TypedLines = list[tuple[TrackKind, BaseGeometry]]
"""Lines in WGS 84 degrees."""


# The API returns these as they are, so changes here change its schema.


@dataclass(frozen=True, slots=True)
class RoadPoint:
    distance_m: float
    longitude: float
    latitude: float
    elevation_m: float | None
    """Of the finished road. None where the terrain has no data."""


@dataclass(frozen=True, slots=True)
class RoadSection:
    """A stretch of the road that is built in one way."""

    kind: SectionKind
    """A ``track`` is unpaved or closed, but wide enough to drive. A ``trail`` must be widened. A
    ``found`` is a trail, as far as anyone knows, that a model saw in lidar and no map shows. A
    ``repeat`` goes back over new road that is already counted."""
    build: Build | None
    """How to shape new road. None for the other kinds."""
    start_m: float
    length_m: float
    mean_grade: float
    """Rise over run. Positive if it climbs."""
    max_grade: float
    """The steepest part, up or down."""
    side_slope: float
    """How steep the hillside is across the road, on average."""
    cut_m3: float
    """Earth dug out."""
    fill_m3: float
    """Earth put down."""
    deepest_cut_m: float
    highest_fill_m: float
    drain_spacing_m: float | None
    """How far apart to lead water off the road. None where there is nothing to build."""


@dataclass(frozen=True, slots=True)
class RoadCrossing:
    """Water that new or widened road goes over."""

    distance_m: float
    longitude: float
    latitude: float
    is_mapped: bool
    """False if no map shows a stream here, but the terrain has a channel."""
    catchment_m2: float
    """The land that drains to it."""
    catchment_is_partial: bool
    """Whether more land may drain in from beyond the terrain that was read."""


@dataclass(frozen=True, slots=True)
class RoadRoute:
    length_m: float
    new_m: float
    widened_m: float
    """Along trails."""
    existing_m: float
    """Along roads and tracks."""
    cut_m3: float
    fill_m3: float
    max_new_grade: float
    """The steepest part of the new or widened road."""
    points: list[RoadPoint]
    """Evenly spaced."""
    sections: list[RoadSection]
    steep_stretches: list[SteepStretch]
    """Where the road needs water bars."""
    crossings: list[RoadCrossing]
    switchbacks: list[RoadPoint]
    cell_m: float
    """The size of the terrain cells searched. Large areas use larger ones."""


class RoadProblemKind(StrEnum):
    NO_ROUTE = "no_route"
    BLOCKED_WAYPOINT = "blocked_waypoint"
    """It is in water, too steep, or without terrain data."""
    SAME_PLACE = "same_place"
    """The waypoints are too close together."""
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class RoadProblem:
    """Why there is no road."""

    kind: RoadProblemKind
    waypoint: int | None = None
    """Counted from 1. For ``no_route``, the leg that starts there."""
    relief: Relief | None = None
    """For ``no_route``."""


@dataclass(frozen=True, slots=True)
class ExistingTrack:
    """A road or trail that is already there."""

    kind: TrackKind
    points: list[Point]


@dataclass(frozen=True, slots=True)
class RoadArea:
    """What a plan needs to know about the land."""

    outline: Polygon
    """In WGS 84 degrees."""
    terrain: Terrain
    features: MapFeatures


def read_area_terrain(pool: ConnectionPool, dataset: Dataset, area: Polygon) -> Terrain | None:
    """Read the land in an area. Return None if the dataset has nothing there."""
    crs = utm_zone(area)
    outline = project(area, WGS84, crs)
    if not np.isfinite(outline.bounds).all():
        raise AreaTooLargeError(math.inf)
    west, south, east, north = outline.bounds
    width, height = east - west, north - south
    cell = max(dataset.resolution_m, MIN_CELL_M, math.sqrt(width * height / MAX_CELLS))
    if (
        width * height > MAX_BOUNDS_M2
        or choose_cell_m(outline.area, cell, TIGHTEST_RADIUS_M) is None
    ):
        raise AreaTooLargeError(width * height / dataset.resolution_m**2)
    if min(width, height) < MIN_CELLS_ACROSS * cell:
        raise AreaTooSmallError
    return read_cells(pool, dataset, crs, outline, outline, cell)


@dataclass(frozen=True, slots=True)
class AreaMaps:
    features: MapFeatures
    """Tracks of both maps are joined, and clipped to the area."""
    mapped: dict[MapSource, TypedLines]
    """Each map's own tracks. Overture's are missing if it couldn't be read."""
    missing_tiles: list[MapTile]
    """Parts of the maps that should be stored, or are old."""


def read_features(pool: ConnectionPool, area: Polygon) -> AreaMaps:
    """Read what maps show in an area, from the database if they are there.

    Raise SourceUnavailableError if the USGS's map can't be read. A plan that doesn't know about a
    lake is worse than none, but it can do without Overture's extra roads and trails.
    """
    bounds = area.bounds
    # Give the connection back before the slow requests.
    with pool.connection() as connection:
        stored = {source: find_map(connection, source, bounds) for source in MapSource}
    missing = [
        tile
        for source, found in stored.items()
        if found is None or found.is_old
        for tile in tiles_over(source, bounds)
    ]

    def read(source: MapSource) -> MapFeatures:
        return read_newest(source, bounds, stored[source])

    with ThreadPoolExecutor(1) as thread:
        reading = thread.submit(read, MapSource.OVERTURE)
        features = read(MapSource.USGS)
        try:
            overture = reading.result().tracks
        except SourceUnavailableError:
            logger.warning("No Overture Maps for a road area", exc_info=True)
            overture = None
    tracks = merge_tracks(utm_zone(area), overture or [], features.tracks)
    # Roads stay in the area, even along existing ones.
    clipped = [(kind, line) for kind, whole in tracks for line in clip_line(whole, area)]
    mapped = {MapSource.USGS: features.tracks}
    if overture is not None:
        mapped[MapSource.OVERTURE] = overture
    return AreaMaps(replace(features, tracks=clipped), mapped, missing)


def read_newest(source: MapSource, bounds: Bounds, stored: StoredMap | None) -> MapFeatures:
    """Read a map online unless the stored one is recent. An old one is better than none."""
    if stored and not stored.is_old:
        return stored.features
    try:
        return read_online(source, bounds)
    except SourceUnavailableError:
        if stored is None:
            raise
        logger.warning("Using an old copy of the %s map", source, exc_info=True)
        return stored.features


def clip_line(line: BaseGeometry, area: Polygon) -> list[LineString]:
    parts = shapely.get_parts(line.intersection(area))
    # A line that is wholly outside leaves an empty one, and one that touches leaves a point.
    return [part for part in parts if isinstance(part, LineString) and not part.is_empty]


def list_tracks(tracks: TypedLines) -> list[ExistingTrack]:
    return [
        ExistingTrack(kind, [Point(round(x, 6), round(y, 6)) for x, y, *_ in line.coords])
        for kind, line in tracks
    ]


def resize(area: RoadArea, criteria: RoadCriteria) -> Terrain:
    """Return the area's terrain in cells that are right for planning a road."""
    terrain = area.terrain
    outline = project(area.outline, WGS84, terrain.grid.crs)
    # The same size as `read_area_terrain` checks, so an area that loaded always fits.
    cell = choose_cell_m(outline.area, terrain.cell_m, criteria.min_turn_radius_m)
    if cell is None:
        raise ValueError("the area is too large")
    if cell <= terrain.cell_m:
        return terrain
    source = terrain.grid
    _, _, west, _, _, north = source.transform
    width = math.ceil(source.width * terrain.cell_m / cell)
    height = math.ceil(source.height * terrain.cell_m / cell)
    grid = Grid(source.crs, (cell, 0.0, west, 0.0, -cell, north), width, height)
    inside = rasterio.features.geometry_mask(
        [mapping(outline)], (height, width), Affine(*grid.transform), invert=True
    )
    elevations = resample(terrain.elevations_m, source, grid)
    return Terrain(grid, elevations, inside, terrain.item_ids, terrain.remote_item_ids)


def to_grid_crs(
    positions: Iterable[Sequence[float]], crs: CRS
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    points = np.array([position[:2] for position in positions], dtype=np.float64)
    xs, ys, *_ = rasterio.warp.transform(WGS84, crs, points[:, 0], points[:, 1])
    return np.asarray(xs), np.asarray(ys)


def to_cells(grid: Grid, positions: Iterable[Sequence[float]]) -> NDArray[np.float64]:
    """Turn degrees into rows and columns, counted from the center of the first cell."""
    xs, ys = to_grid_crs(positions, grid.crs)
    a, _, west, _, e, north = grid.transform
    return np.stack(((ys - north) / e - 0.5, (xs - west) / a - 0.5), axis=1)


def from_cells(grid: Grid, points: NDArray[np.float64]) -> list[Point]:
    a, _, west, _, e, north = grid.transform
    xs, ys = west + (points[:, 1] + 0.5) * a, north + (points[:, 0] + 0.5) * e
    return to_degrees(grid.crs, np.stack((xs, ys), axis=1))


def place_features(
    grid: Grid, features: MapFeatures, drawn: Sequence[Sequence[Position]]
) -> Surroundings:
    """Put what the maps show, and the tracks that the user drew, on the terrain."""
    tracks = [
        Track(kind, to_cells(grid, part.coords))
        for kind, lines in features.tracks
        for part in shapely.get_parts(lines)
        if isinstance(part, LineString)
    ]
    tracks += [Track(TrackKind.TRACK, to_cells(grid, line)) for line in drawn]
    return Surroundings(
        tracks=tracks,
        blocked=cover(grid, [*features.barriers, *features.open_water]),
        streams=cover(grid, features.streams),
        wetland=cover(grid, features.wetlands),
    )


def merge_tracks(
    crs: CRS,
    preferred: Sequence[tuple[TrackKind, BaseGeometry]],
    others: Sequence[tuple[TrackKind, BaseGeometry]],
) -> list[tuple[TrackKind, BaseGeometry]]:
    """Add the parts of other lines that the preferred ones don't show. All are in degrees."""
    if not preferred or not others:
        return [*preferred, *others]

    def convert(lines: Sequence[BaseGeometry], source: CRS, target: CRS) -> list[BaseGeometry]:
        shapes = rasterio.warp.transform_geom(source, target, [mapping(line) for line in lines])
        return [shape(converted) for converted in shapes]

    known = shapely.union_all(convert([line for _, line in preferred], WGS84, crs))
    known = known.buffer(SAME_TRACK_M)
    kinds: list[TrackKind] = []
    left: list[BaseGeometry] = []
    lines = convert([line for _, line in others], WGS84, crs)
    for (kind, _), line in zip(others, lines, strict=True):
        if not line.intersects(known):
            kinds.append(kind)
            left.append(line)
            continue
        for part in shapely.get_parts(line.difference(known)):
            if part.length >= MIN_REMAINDER_M:
                kinds.append(kind)
                left.append(part)
    if not left:
        return list(preferred)
    return [*preferred, *zip(kinds, convert(left, crs, WGS84), strict=True)]


def cover(grid: Grid, shapes: Sequence[BaseGeometry]) -> NDArray[np.bool_]:
    """Return the cells that shapes touch."""
    if not shapes:
        return np.zeros((grid.height, grid.width), dtype=np.bool_)
    projected = rasterio.warp.transform_geom(WGS84, grid.crs, [mapping(found) for found in shapes])
    burned = rasterio.features.rasterize(
        projected,
        out_shape=(grid.height, grid.width),
        transform=Affine(*grid.transform),
        all_touched=True,
        dtype=np.uint8,
    )
    return np.asarray(burned, dtype=np.bool_)


def find_route(
    area: RoadArea,
    waypoints: Sequence[Position],
    drawn: Sequence[Sequence[Position]],
    criteria: RoadCriteria,
) -> RoadRoute | RoadProblem:
    terrain = resize(area, criteria)
    grid = terrain.grid
    drawn = [
        [(x, y) for x, y, *_ in part.coords]
        for line in drawn
        for part in clip_line(LineString(line), area.outline)
    ]
    try:
        plan = plan_road(
            terrain.elevations_m.astype(np.float64),
            terrain.inside,
            terrain.cell_m,
            to_cells(grid, waypoints),
            place_features(grid, area.features, drawn),
            criteria,
        )
    except BlockedWaypointError as error:
        return RoadProblem(RoadProblemKind.BLOCKED_WAYPOINT, error.index + 1)
    except SamePlaceError:
        return RoadProblem(RoadProblemKind.SAME_PLACE)
    except NoRouteError as error:
        return RoadProblem(RoadProblemKind.NO_ROUTE, error.leg + 1, error.relief)
    return locate_route(grid, plan)


def locate_route(grid: Grid, plan: RoadPlan) -> RoadRoute:
    length = float(plan.distances_m[-1])
    count = min(MAX_POINTS, max(2, math.ceil(length / MIN_SPACING_M) + 1))

    def length_of(*kinds: SectionKind) -> float:
        return sum(section.length_m for section in plan.sections if section.kind in kinds)

    crossings = list_points(grid, plan, [crossing.distance_m for crossing in plan.crossings])
    return RoadRoute(
        length_m=length,
        new_m=length_of(SectionKind.NEW),
        widened_m=length_of(SectionKind.TRAIL, SectionKind.FOUND),
        existing_m=length_of(SectionKind.ROAD, SectionKind.TRACK),
        cut_m3=sum(section.cut_m3 for section in plan.sections),
        fill_m3=sum(section.fill_m3 for section in plan.sections),
        max_new_grade=max(
            (section.max_grade for section in plan.sections if section.kind in NEEDS_WORK),
            default=0.0,
        ),
        points=list_points(grid, plan, np.linspace(0, length, count).tolist()),
        sections=[
            RoadSection(**asdict(section), drain_spacing_m=section.drain_spacing_m)
            for section in plan.sections
        ],
        steep_stretches=plan.steep_stretches,
        crossings=[
            RoadCrossing(
                distance_m=point.distance_m,
                longitude=point.longitude,
                latitude=point.latitude,
                is_mapped=crossing.is_mapped,
                catchment_m2=crossing.catchment_m2,
                catchment_is_partial=crossing.catchment_is_partial,
            )
            for crossing, point in zip(plan.crossings, crossings, strict=True)
        ],
        switchbacks=list_points(grid, plan, plan.switchbacks_m),
        cell_m=grid.transform[0],
    )


def list_points(grid: Grid, plan: RoadPlan, distances: Sequence[float]) -> list[RoadPoint]:
    """Return the places at some distances along the road."""
    if not distances:
        return []
    rows, columns, elevations = (
        np.interp(distances, plan.distances_m, values)
        for values in (plan.points[:, 0], plan.points[:, 1], plan.elevations_m)
    )
    return [
        RoadPoint(
            distance_m=round(float(distance), 2),
            longitude=place.longitude,
            latitude=place.latitude,
            elevation_m=round(float(elevation), 2) if math.isfinite(elevation) else None,
        )
        for distance, place, elevation in zip(
            distances,
            from_cells(grid, np.stack((rows, columns), axis=1)),
            elevations,
            strict=True,
        )
    ]


# Storage


def pack_tracks(tracks: TypedLines) -> list[list[str]]:
    return [[kind.value, line.wkb_hex] for kind, line in tracks]


def unpack_tracks(packed: list[list[str]]) -> TypedLines:
    return [(TrackKind(kind), shapely.from_wkb(line)) for kind, line in packed]


def pack_features(features: MapFeatures) -> dict[str, list[Any]]:
    packed: dict[str, list[Any]] = {"tracks": pack_tracks(features.tracks)}
    for name in OTHER_FEATURES:
        packed[name] = [found.wkb_hex for found in getattr(features, name)]
    return packed


def unpack_features(packed: dict[str, list[Any]]) -> MapFeatures:
    return MapFeatures(
        tracks=unpack_tracks(packed["tracks"]),
        **{name: [shapely.from_wkb(found) for found in packed[name]] for name in OTHER_FEATURES},
    )


def save_area(
    connection: Connection, area: RoadArea, mapped: dict[MapSource, TypedLines], preview: bytes
) -> UUID:
    """Keep what plans need, and delete areas that weren't used for a day, with their plans."""
    connection.execute("DELETE FROM road_areas WHERE used_at < now() - interval '1 day'")
    row = connection.execute(
        "INSERT INTO road_areas (wkt, terrain, preview, features, mapped_tracks)"
        " VALUES (%s, %b, %b, %s, %s) RETURNING id",
        (
            area.outline.wkt,
            pack(area.terrain),
            preview,
            Jsonb(pack_features(area.features)),
            Jsonb({source.value: pack_tracks(tracks) for source, tracks in mapped.items()}),
        ),
    ).fetchone()
    assert row is not None
    return row[0]


def use_area(connection: Connection, area_id: UUID) -> Polygon | None:
    """Return an area's outline, and keep it for another day. Return None if it has expired."""
    row = connection.execute(
        "UPDATE road_areas SET used_at = now() WHERE id = %s RETURNING wkt", (area_id,)
    ).fetchone()
    if row is None:
        return None
    outline = shapely.from_wkt(row[0])
    assert isinstance(outline, Polygon)
    return outline


def save_plan(
    connection: Connection,
    area_id: UUID,
    waypoints: LineString,
    drawn: Sequence[LineString],
    criteria: RoadCriteria,
    use_found_tracks: bool,
) -> UUID:
    row = connection.execute(
        "INSERT INTO road_plans (area_id, criteria, waypoints, tracks, use_found_tracks)"
        " VALUES (%s, %s, %s, %s, %s) RETURNING id",
        (
            area_id,
            Jsonb(asdict(criteria)),
            Jsonb([position[:2] for position in waypoints.coords]),
            Jsonb([[position[:2] for position in line.coords] for line in drawn]),
            use_found_tracks,
        ),
    ).fetchone()
    assert row is not None
    return row[0]


def run_plan(connection: Connection, plan_id: UUID) -> None:
    """Plan a road in a saved area, and save it or why there is none."""
    row = (
        connection.cursor(binary=True)
        .execute(
            "SELECT plan.criteria, plan.waypoints, plan.tracks, area.wkt, area.terrain,"
            " area.features, CASE WHEN plan.use_found_tracks THEN area.found END"
            " FROM road_plans plan JOIN road_areas area ON area.id = plan.area_id"
            " WHERE plan.id = %s AND plan.status = 'planning'",
            (plan_id,),
        )
        .fetchone()
    )
    if row is None:
        return  # Expired, or already over.
    criteria, waypoints, drawn, wkt, terrain, features, found = row
    try:
        outline = shapely.from_wkt(wkt)
        assert isinstance(outline, Polygon)
        shown = unpack_features(features)
        # None as well if the search failed, or there is no lidar.
        if found:
            shown = replace(shown, tracks=unpack_tracks(found["tracks"]))
        area = RoadArea(outline, unpack(terrain), shown)
        result = find_route(area, waypoints, drawn, RoadCriteria(**criteria))
    except Exception:
        logger.exception("Road plan %s failed", plan_id)
        result = RoadProblem(RoadProblemKind.FAILED)
    is_done = isinstance(result, RoadRoute)
    connection.execute(
        "UPDATE road_plans SET status = %s, route = %s, problem = %s WHERE id = %s",
        (
            "done" if is_done else "failed",
            Jsonb(asdict(result)) if is_done else None,
            None if is_done else Jsonb(asdict(result)),
            plan_id,
        ),
    )
