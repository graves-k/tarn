"""Find roads and trails in an area's lidar, keep them, and use them to correct and fill in maps."""

# Rasterio has no type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false
# pyright: reportUnknownParameterType=false, reportGeneralTypeIssues=false

import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass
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
from scipy import ndimage
from shapely.geometry import LineString, Polygon, box, mapping, shape
from shapely.geometry.base import BaseGeometry
from tarn_data.elevation.areas import project, read_cells, utm_zone
from tarn_data.elevation.datasets import DatasetId, get_dataset
from tarn_data.maps.kinds import TrackKind
from tarn_data.maps.map_store import MapSource

from tarn_road_planner.plan import (
    WGS84,
    TypedLines,
    clip_line,
    merge_tracks,
    pack_tracks,
    unpack_features,
    unpack_tracks,
)
from tarn_road_planner.tracks import (
    MARGIN_M,
    STEP_M,
    THRESHOLD,
    align,
    drop_short_networks,
    drop_tangles,
    find_likeness,
    join_lines,
    model_name,
    to_center_lines,
    trace_lines,
)

BLOCK_M = 2000
"""Lidar is read in blocks of this size, to limit memory."""
REACH_M = {MapSource.USGS: 40, MapSource.OVERTURE: 15}
"""How far a mapped line may be from the real track."""
EDGE_M = 50
"""How far past the area to look, for tracks that are mapped on the other side of its edge."""
FADE_M = 40.0
"""How gradually a line goes from where it was moved back to where it was mapped."""
SAME_PLACE_M = 0.5
TRACK_HALF_WIDTH_M = 5.0
"""About what the model marks. In narrower strips, more lines that were right jump to a track
nearby. In wider ones, lines stop further from the middle."""
BARRIER_M = 25.0
"""Finds this close to a railway or freeway are taken to be it. They are wider than roads."""
SIMPLIFY_M = 1.0
MOVED_M = 3.0
"""Lines that moved less than this don't count as moved."""
WHOLE = 0.999
"""The share of an area with lidar that counts as all of it. A gap in the rest could hide a smaller
area, so keep it close to 1. Rounding at the edges keeps whole areas just below 1."""
MAX_PARTIAL_AGE_DAYS = 30
"""Areas that lack some lidar are searched again after this, since more may have come out."""

logger = logging.getLogger(__name__)

type Shifts = NDArray[np.float64]
"""East and north, in meters, for points along a line."""


@dataclass(frozen=True, slots=True)
class Scan:
    outline: Polygon
    """In WGS 84 degrees, like the lines."""
    lines: list[LineString]
    item_ids: list[str]
    coverage: float
    """The share of the area that has lidar, from 0 to 1."""


@dataclass(frozen=True, slots=True)
class Combined:
    tracks: TypedLines
    """The maps' tracks where the lidar shows them, and those that only the lidar shows."""
    found_m: float
    """The length of those that only the lidar shows."""
    moved_lines: int
    furthest_move_m: float


def scan_area(pool: ConnectionPool, area: Polygon) -> Scan | None:
    """Look for tracks in an area's lidar. Return None if there is none."""
    crs = utm_zone(area)
    dataset = get_dataset(DatasetId.LIDAR_1M)
    inside = project(area, WGS84, crs)
    reach = inside.buffer(EDGE_M)
    assert isinstance(reach, Polygon)
    west, south, east, north = (math.floor(side) for side in reach.bounds)
    found = np.zeros((north - south + 1, east - west + 1), dtype=np.bool_)
    north += 1
    item_ids: dict[str, None] = {}
    covered_m2 = 0
    for top in range(0, found.shape[0], BLOCK_M):
        for left in range(0, found.shape[1], BLOCK_M):
            block = found[top : top + BLOCK_M, left : left + BLOCK_M]
            height, width = block.shape
            inner = box(west + left, north - top - height, west + left + width, north - top)
            if not inner.intersects(reach):
                continue
            around = box(*inner.buffer(MARGIN_M).bounds)
            terrain = read_cells(pool, dataset, crs, around, around, 1.0)
            if terrain is None:
                continue
            item_ids |= dict.fromkeys(terrain.item_ids)
            middle = (slice(MARGIN_M, MARGIN_M + height), slice(MARGIN_M, MARGIN_M + width))
            block[:] = find_likeness(terrain.elevations_m)[middle] >= THRESHOLD
            in_area = rasterio.features.geometry_mask(
                [mapping(inside)],
                (height, width),
                Affine(1, 0, west + left, 0, -1, north - top),
                invert=True,
            )
            covered_m2 += int((in_area & ~np.isnan(terrain.elevations_m[middle])).sum())
    if not item_ids:
        return None
    traced = drop_tangles(trace_lines(to_center_lines(found)))
    lines = [
        part
        for points in drop_short_networks(join_lines(traced))
        for part in clip_line(
            LineString(np.stack((west + points[:, 1], north - points[:, 0]), axis=1)).simplify(
                SIMPLIFY_M
            ),
            reach,
        )
    ]
    coverage = min(1.0, covered_m2 / inside.area)
    return Scan(area, convert(lines, crs, WGS84), list(item_ids), coverage)


def convert(lines: Sequence[BaseGeometry], source: CRS, target: CRS) -> list[LineString]:
    """Change the coordinate system. Lines in several parts become several lines."""
    if not lines:
        return []
    shapes = rasterio.warp.transform_geom(source, target, [mapping(line) for line in lines])
    return [
        part
        for converted in shapes
        for part in shapely.get_parts(shape(converted))
        if isinstance(part, LineString)
    ]


def combine(
    area: Polygon,
    mapped: dict[MapSource, TypedLines],
    barriers: Sequence[BaseGeometry],
    finds: Sequence[LineString],
) -> Combined:
    """Move mapped tracks onto the finds, and add the finds that no map shows."""
    crs = utm_zone(area)
    bounds = project(area, WGS84, crs).buffer(EDGE_M).bounds
    found = convert(finds, WGS84, crs)
    # Railways and freeways look like roads, and would come back as missing ones.
    lines, _ = move_lines(convert(barriers, WGS84, crs), found, bounds, REACH_M[MapSource.USGS])
    if lines:
        known = shapely.union_all(lines).buffer(BARRIER_M)
        found = [
            part
            for line in found
            for part in shapely.get_parts(line.difference(known))
            if not part.is_empty
        ]

    moved_lines, furthest = 0, 0.0
    corrected: dict[MapSource, TypedLines] = {}
    for source, tracks in mapped.items():
        kinds: list[TrackKind] = []
        parts: list[LineString] = []
        for kind, line in tracks:
            converted = convert([line], WGS84, crs)
            kinds += [kind] * len(converted)
            parts += converted
        lines, moves = move_lines(parts, found, bounds, REACH_M[source])
        # One by one, or the kinds could get out of step.
        corrected[source] = [
            (kind, part)
            for kind, line in zip(kinds, lines, strict=True)
            for part in convert([line], crs, WGS84)
        ]
        moved_lines += sum(move >= MOVED_M for move in moves)
        furthest = max([furthest, *moves])
    tracks = merge_tracks(
        crs, corrected.get(MapSource.OVERTURE, []), corrected.get(MapSource.USGS, [])
    )
    finds_left = [(TrackKind.FOUND, line) for line in convert(found, crs, WGS84)]
    tracks = merge_tracks(crs, tracks, finds_left)
    clipped: TypedLines = [
        (kind, line) for kind, whole in tracks for line in clip_line(whole, area)
    ]
    unmapped = convert([line for kind, line in clipped if kind is TrackKind.FOUND], WGS84, crs)
    return Combined(clipped, sum(line.length for line in unmapped), moved_lines, furthest)


def move_lines(
    lines: Sequence[LineString],
    finds: Sequence[LineString],
    bounds: tuple[float, float, float, float],
    reach_m: int,
) -> tuple[list[LineString], list[float]]:
    """Slide lines onto the finds beside them, and return how far each moved at most.

    Everything is in meters. Lines that met still meet, and parts without a find stay put.
    """
    if not lines or not finds:
        return list(lines), [0.0] * len(lines)
    west, south, east, north = (math.floor(side) for side in bounds)
    size = north - south + 1, east - west + 1
    north += 1
    strips = rasterio.features.rasterize(
        [mapping(line.buffer(TRACK_HALF_WIDTH_M)) for line in finds],
        out_shape=size,
        transform=Affine(1, 0, west, 0, -1, north),
        dtype=np.uint8,
    )

    shifts: list[Shifts] = []
    sure: list[NDArray[np.bool_]] = []
    for line in lines:
        points = np.array(line.coords)[:, :2]
        aligned = align(
            np.stack((north - points[:, 1], points[:, 0] - west), axis=1), strips, reach_m
        )
        if aligned is None or not aligned.is_sure.any():
            shifts.append(np.zeros((max(2, math.ceil(line.length / STEP_M) + 1), 2)))
            sure.append(np.zeros(len(shifts[-1]), dtype=np.bool_))
            continue
        # Beside a clear part, fade back to where the line was mapped.
        steps, (nearest,) = ndimage.distance_transform_edt(~aligned.is_sure, return_indices=True)
        weight = np.maximum(0, 1 - steps * STEP_M / FADE_M)
        down, right = (aligned.shifts[nearest] * weight[:, None]).T
        shifts.append(np.stack((right, -down), axis=1))
        sure.append(aligned.is_sure)

    targets = [
        [find_end_shift(index, end, lines, shifts, sure, tree) for end in (0, -1)]
        for tree in [shapely.STRtree(lines)]
        for index in range(len(lines))
    ]
    results: list[LineString] = []
    moves: list[float] = []
    for line, shift, (first, last) in zip(lines, shifts, targets, strict=True):
        along = np.linspace(0, line.length, len(shift))
        fade = max(min(FADE_M, line.length), 1e-6)
        near_first = np.maximum(0, 1 - along / fade)[:, None]
        near_last = np.maximum(0, 1 - (line.length - along) / fade)[:, None]
        total = shift + near_first * (first - shift[0]) + near_last * (last - shift[-1])
        furthest = float(np.linalg.norm(total, axis=1).max())
        moves.append(furthest)
        if furthest < SAME_PLACE_M:
            results.append(line)
            continue
        places = shapely.get_coordinates(shapely.line_interpolate_point(line, along))
        results.append(LineString(places + total))
    return results, moves


def find_end_shift(
    index: int,
    end: int,
    lines: Sequence[LineString],
    shifts: Sequence[Shifts],
    sure: Sequence[NDArray[np.bool_]],
    tree: shapely.STRtree,
) -> NDArray[np.float64]:
    """Return how far to move the end of a line, which is the same for all lines that meet there."""
    place = shapely.Point(lines[index].coords[end])
    meeting: list[NDArray[np.float64]] = []
    for other in sorted(tree.query(place, predicate="dwithin", distance=SAME_PLACE_M).tolist()):
        line = lines[other]
        ends = [
            at for at in (0, -1) if shapely.Point(line.coords[at]).distance(place) <= SAME_PLACE_M
        ]
        if not ends:
            # It goes on past this place, so the ends follow it.
            along = np.linspace(0, line.length, len(shifts[other]))
            distance = line.project(place)
            return np.array([np.interp(distance, along, axis) for axis in shifts[other].T])
        meeting += [shifts[other][at] for at in ends if sure[other][at]]
    return np.mean(meeting, axis=0) if meeting else np.zeros(2)


# Storage


def find_scan(connection: Connection, area: Polygon) -> Scan | None:
    """Return the tracks of a scan by the current model that covers an area, or None.

    One that lacked some lidar only counts for the same area, and for a while.
    """
    row = connection.execute(
        "SELECT id, item_ids, coverage FROM track_scans"
        " WHERE model = %s AND ST_Covers(outline, ST_GeomFromWKB(%b, 4326))"
        " AND (coverage >= %s OR (ST_Equals(outline, ST_GeomFromWKB(%b, 4326))"
        " AND created_at > now() - make_interval(days => %s)))"
        " ORDER BY id DESC LIMIT 1",
        (model_name(), area.wkb, WHOLE, area.wkb, MAX_PARTIAL_AGE_DAYS),
    ).fetchone()
    if row is None:
        return None
    scan_id, item_ids, coverage = row
    # A little more than the area, for tracks beside its edge.
    west, south, east, north = area.bounds
    margin = EDGE_M / 50_000
    rows = connection.execute(
        "SELECT ST_AsBinary(line) FROM found_tracks"
        " WHERE scan_id = %s AND line && ST_MakeEnvelope(%s, %s, %s, %s, 4326)",
        (scan_id, west - margin, south - margin, east + margin, north + margin),
    )
    lines = [line for (wkb,) in rows if isinstance(line := shapely.from_wkb(wkb), LineString)]
    return Scan(area, lines, item_ids, coverage)


def save_scan(connection: Connection, scan: Scan) -> None:
    with connection.transaction(), connection.cursor() as cursor:
        row = cursor.execute(
            "INSERT INTO track_scans (model, outline, item_ids, coverage)"
            " VALUES (%s, ST_GeomFromWKB(%b, 4326), %s, %s) RETURNING id",
            (model_name(), scan.outline.wkb, scan.item_ids, scan.coverage),
        ).fetchone()
        assert row is not None
        cursor.executemany(
            "INSERT INTO found_tracks (scan_id, line) VALUES (%s, ST_GeomFromWKB(%b, 4326))",
            [(row[0], line.wkb) for line in scan.lines],
        )


def start_search(connection: Connection, area_id: UUID, limit_s: float) -> bool:
    """Mark an area as being searched. Return False if it was already, or doesn't exist.

    A search that failed, or that has run for longer than ``limit_s``, starts again.
    """
    row = connection.execute(
        "UPDATE road_areas SET found_status = 'searching', searched_at = now(), used_at = now()"
        " WHERE id = %s AND (found_status IS NULL OR found_status = 'failed'"
        " OR (found_status = 'searching' AND searched_at < now() - make_interval(secs => %s)))"
        " RETURNING id",
        (area_id, limit_s),
    ).fetchone()
    return row is not None


def run_search(pool: ConnectionPool, area_id: UUID) -> None:
    """Find tracks in a saved area, unless an earlier scan covers it, and save how they fit."""
    with pool.connection() as connection:
        row = connection.execute(
            "SELECT wkt, features, mapped_tracks FROM road_areas"
            " WHERE id = %s AND found_status = 'searching'",
            (area_id,),
        ).fetchone()
    if row is None:
        return  # Expired, or already over.
    wkt, features, mapped = row
    found: dict[str, Any] | None = None
    try:
        area = shapely.from_wkt(wkt)
        assert isinstance(area, Polygon)
        scan = find_or_scan(pool, area)
        if scan is None:
            status = "no_lidar"
        else:
            tracks = {MapSource(source): unpack_tracks(lines) for source, lines in mapped.items()}
            combined = combine(area, tracks, unpack_features(features).barriers, scan.lines)
            found = {
                "tracks": pack_tracks(combined.tracks),
                "found_m": combined.found_m,
                "moved_lines": combined.moved_lines,
                "furthest_move_m": combined.furthest_move_m,
                "coverage": scan.coverage,
            }
            status = "done"
    except Exception:
        logger.exception("Looking for tracks in area %s failed", area_id)
        status = "failed"
    with pool.connection() as connection:
        connection.execute(
            "UPDATE road_areas SET found_status = %s, found = %s WHERE id = %s",
            (status, Jsonb(found) if found else None, area_id),
        )


def find_or_scan(pool: ConnectionPool, area: Polygon) -> Scan | None:
    with pool.connection() as connection:
        scan = find_scan(connection, area)
    if scan is None and (scan := scan_area(pool, area)):
        with pool.connection() as connection:
            save_scan(connection, scan)
    return scan
