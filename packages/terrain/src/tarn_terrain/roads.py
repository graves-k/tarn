"""Plan a road through some waypoints: where it is cheapest to build, and how to build it.

The search moves over the terrain in short steps, and remembers its direction, so that it can keep
to a turning radius. Existing roads and trails are a network beside that grid. The search can join
or leave it anywhere, and following it costs little.
"""

# SciPy has no type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false

import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from itertools import pairwise

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage
from scipy.sparse import csr_array
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import KDTree

from tarn_terrain.drainage import drain
from tarn_terrain.grid import sample

type FloatArray = NDArray[np.float64]
type IntArray = NDArray[np.int64]
type Mask = NDArray[np.bool_]

# Costs are in meters of new road on dry, level ground.

EARTH_COST = 0.3
"""For each cubic meter of earth moved."""
STEEP_COST = 0.5
"""Added to each meter at the steepest grade allowed, and less on gentler ones."""
STREAM_COST = 60.0
"""For each step that touches a mapped stream."""
CHANNEL_COST = 10.0
"""For each step that touches a channel that only the terrain shows."""
NEAR_WATER_FACTOR = 1.5
WETLAND_FACTOR = 4.0
JUNCTION_COST = 10.0
TURN_COST = 1.0
"""For each radian, so that the road doesn't wander."""
SWITCHBACK_COST = 40.0
"""For each switchback, besides its length and the earth it moves."""
TURNAROUND_COST = 30.0
"""For a place to turn around at a waypoint."""
DOUBLE_BACK_SHARE = 0.5
"""A leg only turns around if that costs less than this share of going on. Its length counts twice:
existing road costs so little that a long way around could look like a bargain."""
TRACK_REPAIR_COST = 0.1
"""For each meter of an existing track, which may need clearing or grading."""

NEAR_WATER_M = 15.0
CHANNEL_CATCHMENT_M2 = 50_000.0
"""Land that drains through one spot and makes it a channel."""
TRAIL_WIDTH_M = 1.0
"""The width of a trail that is already there."""

CUT_RUN = 1.0
"""How far the bank above the road goes back for each meter up."""
FILL_RUN = 1.5
"""How far the bank below the road goes out for each meter down."""
FULL_BENCH_SLOPE = 0.55
"""On steeper hillsides loose fill slides off, so the whole road is cut into the ground."""
LEVEL_SLOPE = 0.1
MAX_SIDE_SLOPE = 0.85
"""The bank above a road hardly meets a steeper hillside."""
MAX_GULLY_FILL_M = 3.0
"""How deep a narrow gully the road may cross on fill."""
GULLY_REACH_M = 8.0
MAX_SWITCHBACK_CUT_M = 2.5
"""How far the curve of a switchback may be dug into the hillside, or raised above it."""
SMOOTHING_M = 6.0
"""Bumps smaller than this are leveled while building, so they don't count as grades."""

MAX_DRAIN_SPACING_M = 90.0
WATER_BAR_GRADE = 0.1
"""Steeper road needs water bars. docs/water-bars.md says where this and the spacings come from."""
WATER_BAR_SPACINGS_M = ((0.15, 20.0, 45.0), (0.2, 15.0, 35.0), (0.3, 12.0, 30.0), (1e9, 10.0, 15.0))
"""The steepest grade each row is for, and the spacing on soil that washes away easily or hardly."""
M_PER_FOOT = 0.3048

GRADE_WINDOW_M = 20.0
"""Grades are averaged over this length."""
MIN_SECTION_M = 40.0
SNAP_M = 25.0
"""How far from a waypoint the road may pass."""
JOIN_M = 15.0
"""Mapped roads and trails with a gap smaller than this are taken to meet."""

_QUADRANT = ((0, 1), (1, 4), (1, 2), (3, 4), (1, 1), (4, 3), (2, 1), (4, 1))
HEADINGS = tuple(
    heading
    for right in ((0, 1), (1, 0), (0, -1), (-1, 0))
    for down, along in _QUADRANT
    # Turn the first quadrant to face each side in turn.
    for heading in [(along * right[0] + down * right[1], along * right[1] - down * right[0])]
)
"""Rows and columns to add for a step in each direction, clockwise from east."""
TURNS = len(HEADINGS)
STANDING = TURNS
"""Stands for being in a cell without a direction, such as at a junction or a waypoint."""
FINE_HEADINGS = frozenset(range(1, TURNS, 2))
"""Long steps, for climbing at just the right angle. Only used on hillsides, to save time."""
FINE_FROM = 1.8
"""How many times steeper than the road's limit such a hillside is."""
RADIUS_CELLS = 4.4
"""The radius, in cells, of the tightest circle made without fine headings if each step turns."""
TURN_TOLERANCE = 0.8
"""A single turn may be this much tighter than the limit. The road is smoothed afterwards."""
MAX_TURN = math.radians(54)
"""In one step. This is two headings, without fine ones. A switchback is a step of its own."""

MAX_LINKS = 6_000_000
"""Limits a search to about 1 GB of memory. Hillsides need more links than this counts."""
MIN_CELL_M = 2.0
MAX_CELL_M = 20.0

UNREACHABLE = 1e11
PADDING = 1e12


class TrackKind(StrEnum):
    ROAD = "road"
    TRACK = "track"
    """Unpaved or closed, but wide enough to drive."""
    TRAIL = "trail"
    """Must be widened for a vehicle."""
    FOUND = "found"
    """Seen in lidar by a model, and on no map. Taken to be a trail, since it can't tell."""


class SectionKind(StrEnum):
    ROAD = "road"
    TRACK = "track"
    TRAIL = "trail"
    FOUND = "found"
    NEW = "new"
    REPEAT = "repeat"
    """Goes back over a part of the route that is already counted."""


NEEDS_WORK = (SectionKind.NEW, SectionKind.TRAIL, SectionKind.FOUND)


class Build(StrEnum):
    """How to shape new road."""

    LEVEL = "level"
    CUT_AND_FILL = "cut_and_fill"
    """Cut into the hillside, and use that earth for the outer half."""
    FULL_BENCH = "full_bench"
    """Cut the whole width into the hillside, and take the earth away."""


class Limit(StrEnum):
    GRADE = "grade"
    SIDE_SLOPE = "side_slope"
    TURN_RADIUS = "turn_radius"


@dataclass(frozen=True, slots=True)
class RoadCriteria:
    width_m: float
    max_grade: float
    """Rise over run."""
    max_side_slope: float
    """Rise over run of the hillside, across the road."""
    min_turn_radius_m: float
    max_detour: float
    """How many meters of existing road to follow rather than build one."""


@dataclass(frozen=True, slots=True)
class Track:
    kind: TrackKind
    points: FloatArray
    """Rows and columns, counted from the center of the first cell."""


@dataclass(frozen=True, slots=True)
class Surroundings:
    """What maps show on the terrain. Masks have its shape."""

    tracks: list[Track]
    blocked: Mask
    """Where new road can't go, such as lakes and railways."""
    streams: Mask
    wetland: Mask


@dataclass(frozen=True, slots=True)
class Section:
    """A stretch that is built in one way."""

    kind: SectionKind
    build: Build | None
    """Only for new road."""
    start_m: float
    length_m: float
    mean_grade: float
    """Positive if it climbs."""
    max_grade: float
    """The steepest part, up or down."""
    side_slope: float
    cut_m3: float
    fill_m3: float
    deepest_cut_m: float
    """At the middle of the road."""
    highest_fill_m: float

    @property
    def drain_spacing_m(self) -> float | None:
        """How far apart to lead water off the road, by a rule of thumb for forest roads.

        None for road that is already there.
        """
        if self.kind not in NEEDS_WORK:
            return None
        percent = max(self.max_grade * 100, 1.0)
        return min(MAX_DRAIN_SPACING_M, (400 / percent + 100) * M_PER_FOOT)


@dataclass(frozen=True, slots=True)
class Crossing:
    """Water that new or widened road goes over."""

    distance_m: float
    is_mapped: bool
    """False if only the terrain shows a channel."""
    catchment_m2: float
    catchment_is_partial: bool
    """Whether more land may drain in from beyond the terrain."""


@dataclass(frozen=True, slots=True)
class SteepStretch:
    """Unpaved road that is steep enough to wash out without water bars."""

    start_m: float
    length_m: float
    max_grade: float
    top_m: float
    """Where its upper end is along the road. The first water bar goes just above it."""
    spacing_m: float
    """Between water bars, on soil that washes away easily, such as silt and fine sand."""
    firm_spacing_m: float
    """The same on rocky or gravelly soil."""


@dataclass(frozen=True, slots=True)
class RoadPlan:
    points: FloatArray
    """Rows and columns along the road."""
    distances_m: FloatArray
    elevations_m: FloatArray
    """The finished road. NaN where the terrain has no data."""
    grades: FloatArray
    sections: list[Section]
    steep_stretches: list[SteepStretch]
    crossings: list[Crossing]
    switchbacks_m: list[float]
    """Distances to the sharpest part of each."""


class BlockedWaypointError(ValueError):
    """A waypoint is in water, on a cliff, or where there is no terrain data."""

    def __init__(self, index: int) -> None:
        super().__init__(f"waypoint {index} can't be reached by any road")
        self.index = index


@dataclass(frozen=True, slots=True)
class Relief:
    """What would make a road possible."""

    limits: list[Limit]
    """Looser values of these."""
    is_together: bool
    """Whether it takes all of the limits at once. Any one of them is enough otherwise."""
    is_barrier: bool
    """Whether a way across the water, railway, or freeway between the waypoints is enough."""


class SamePlaceError(ValueError):
    """The waypoints are so close together that there is no road to plan."""


class NoRouteError(ValueError):
    def __init__(self, leg: int, relief: Relief | None = None) -> None:
        super().__init__(f"no road fits between waypoints {leg} and {leg + 1}")
        self.leg = leg
        """The index of the waypoint it starts from."""
        self.relief = relief


def allowed_turns(cell_m: float, radius_m: float) -> Mask:
    """Return which headings a road can go from (rows) and to (columns) in one step."""
    steps = np.array(HEADINGS, dtype=np.float64)
    lengths = np.linalg.norm(steps, axis=1) * cell_m
    angles = np.arctan2(steps[:, 0], steps[:, 1])
    turns = np.abs((angles[None, :] - angles[:, None] + math.pi) % (2 * math.pi) - math.pi)
    room = (lengths[None, :] + lengths[:, None]) / 2
    limit = np.minimum(room / (radius_m * TURN_TOLERANCE), MAX_TURN + 1e-6)
    return turns <= limit


def choose_cell_m(area_m2: float, resolution_m: float, radius_m: float) -> float | None:
    """Return the smallest cells that an area can be searched with, or None if it is too large."""
    cell_m = max(resolution_m, MIN_CELL_M, radius_m / RADIUS_CELLS)
    coarse = [heading for heading in range(TURNS) if heading not in FINE_HEADINGS]
    largest = max(MAX_CELL_M, radius_m / RADIUS_CELLS)
    while cell_m <= largest:
        links = allowed_turns(cell_m, radius_m)[np.ix_(coarse, coarse)].sum()
        if area_m2 / cell_m**2 * links <= MAX_LINKS:
            return cell_m
        # Don't skip the largest, or whether an area fits would depend on where the steps start.
        cell_m = largest if cell_m < largest < cell_m * 1.05 else cell_m * 1.05
    return None


def plan_road(
    elevations_m: FloatArray,
    inside: Mask,
    cell_m: float,
    waypoints: FloatArray,
    surroundings: Surroundings,
    criteria: RoadCriteria,
) -> RoadPlan:
    """Find the cheapest road that visits waypoints, given in rows and columns, in order."""
    ground = Ground.read(elevations_m, inside, cell_m, surroundings)
    network = Network(ground, surroundings.tracks, criteria)
    try:
        hops = Search(ground, network, criteria, waypoints).visit()
    except NoRouteError as error:
        leg = waypoints[error.leg : error.leg + 2]
        raise NoRouteError(error.leg, find_relief(ground, surroundings, leg, criteria)) from error
    return measure(ground, hops, criteria)


def find_relief(
    ground: "Ground", surroundings: Surroundings, leg: FloatArray, criteria: RoadCriteria
) -> Relief:
    """Try each limit at a looser value, and then all of them. Also try without any barriers."""
    grade, side_slope = criteria.max_grade * 1.5, min(criteria.max_side_slope * 1.5, MAX_SIDE_SLOPE)
    radius = criteria.min_turn_radius_m / 2
    looser = {
        Limit.GRADE: replace(criteria, max_grade=grade),
        Limit.SIDE_SLOPE: replace(criteria, max_side_slope=side_slope),
        Limit.TURN_RADIUS: replace(criteria, min_turn_radius_m=radius),
    }

    def is_enough(relaxed: RoadCriteria, ground: Ground = ground) -> bool:
        network = Network(ground, surroundings.tracks, relaxed)
        try:
            Search(ground, network, relaxed, leg).visit()
        except NoRouteError:
            return False
        return True

    open_ground = replace(ground, usable=ground.usable | ground.is_barrier)
    is_barrier = is_enough(criteria, open_ground)
    found = [limit for limit, relaxed in looser.items() if is_enough(relaxed)]
    if found or is_barrier:
        return Relief(found, False, is_barrier)
    everything = replace(
        criteria, max_grade=grade, max_side_slope=side_slope, min_turn_radius_m=radius
    )
    if is_enough(everything):
        return Relief(list(looser), True, False)
    return Relief([], False, is_enough(everything, open_ground))


# Terrain


@dataclass(frozen=True, slots=True)
class Ground:
    """The terrain, and what matters about it to a road."""

    cell_m: float
    elevations_m: FloatArray
    surface_m: FloatArray
    """Without bumps and narrow gullies, which a road is leveled over."""
    south: FloatArray
    """How much the surface rises toward the south, over run."""
    east: FloatArray
    usable: Mask
    """Where new road can go."""
    is_barrier: Mask
    """Where it could go, if not for water, railways, and freeways."""
    streams: Mask
    channels: Mask
    """Found in the terrain. Leaves out mapped streams."""
    factor: FloatArray
    """What wet ground multiplies the cost by."""
    catchment_m2: FloatArray
    catchment_is_partial: Mask

    @staticmethod
    def read(
        elevations_m: FloatArray, inside: Mask, cell_m: float, surroundings: Surroundings
    ) -> "Ground":
        surface = blur(elevations_m, SMOOTHING_M / cell_m)
        reach = round(GULLY_REACH_M / cell_m)
        if reach:
            closed = -spread(-spread(surface, reach), reach)
            surface = np.fmin(np.fmax(closed, surface), surface + MAX_GULLY_FILL_M)
        south, east = np.gradient(surface, cell_m)
        is_ground = inside & ~np.isnan(south) & ~np.isnan(east)

        drainage = drain(elevations_m)
        catchment = drainage.cells * cell_m**2
        near_stream = grow(surroundings.streams, math.ceil(2 * NEAR_WATER_M / cell_m))
        channels = (catchment >= CHANNEL_CATCHMENT_M2) & ~near_stream & ~np.isnan(elevations_m)

        factor = np.ones(elevations_m.shape)
        near = grow(surroundings.streams | surroundings.blocked, round(NEAR_WATER_M / cell_m))
        factor[near] = NEAR_WATER_FACTOR
        factor[surroundings.wetland] = WETLAND_FACTOR
        return Ground(
            cell_m=cell_m,
            elevations_m=elevations_m,
            surface_m=surface,
            south=np.asarray(south),
            east=np.asarray(east),
            usable=is_ground & ~surroundings.blocked,
            is_barrier=is_ground & surroundings.blocked,
            streams=surroundings.streams,
            channels=channels,
            factor=factor,
            catchment_m2=catchment,
            catchment_is_partial=drainage.reaches_edge,
        )


def blur(values: FloatArray, sigma: float) -> FloatArray:
    """Average each cell with its surroundings. Missing cells stay missing, and don't count."""
    reach = math.ceil(2 * sigma)
    if sigma < 0.3:
        return values.copy()
    present = ~np.isnan(values)
    total, weight = (
        ndimage.gaussian_filter(known, sigma, mode="constant", radius=reach)
        for known in (np.where(present, values, 0.0), present.astype(np.float64))
    )
    return np.where(present, total / np.where(weight > 0, weight, 1), np.nan)


def spread(values: FloatArray, reach: int) -> FloatArray:
    """Give each cell the largest value within a square around it."""
    missing = np.isnan(values)
    known = np.where(missing, -np.inf, values)
    result = ndimage.maximum_filter(known, 2 * reach + 1, mode="constant", cval=-np.inf)
    return np.where(missing, np.nan, result)


def grow(mask: Mask, reach: int) -> Mask:
    return ndimage.maximum_filter(mask, 2 * reach + 1, mode="constant")


def cross_section(
    side_slope: FloatArray, raised_m: FloatArray, width_m: float
) -> tuple[FloatArray, FloatArray]:
    """Return the areas of cut and fill, in square meters, where a road crosses a hillside.

    ``raised_m`` is how far the middle of the road is above the ground, or below it if negative.
    """
    # Fill won't stay on a steep hillside, so the outer edge is at the ground there.
    benched = side_slope > FULL_BENCH_SLOPE
    raised = np.where(benched, np.minimum(raised_m, -side_slope * width_m / 2), raised_m)
    slope = np.where(benched, FULL_BENCH_SLOPE, side_slope)
    fill = _one_side(slope, raised, width_m, FILL_RUN)
    # The bank of a cut meets even a steep hillside, except where that is as steep as the bank.
    cut = _one_side(np.minimum(side_slope, 0.9), -raised, width_m, CUT_RUN)
    return cut, np.where(benched, 0.0, fill)


def _one_side(slope: FloatArray, height: FloatArray, width_m: float, run: float) -> FloatArray:
    """The area under a road that is raised over a slope. A cut is the same, upside down."""
    outer = np.maximum(height + slope * width_m / 2, 0)
    inner = np.maximum(height - slope * width_m / 2, 0)
    flat = slope < 1e-6
    under = np.where(
        flat,
        np.maximum(height, 0) * width_m,
        (outer**2 - inner**2) / (2 * np.where(flat, 1, slope)),
    )
    banks = outer**2 * run / (1 - slope * run) + inner**2 * run / (1 + slope * run)
    return under + banks / 2


def nearest_cells(points: FloatArray) -> tuple[IntArray, IntArray]:
    cells = np.rint(points).astype(np.int64)
    return cells[:, 0], cells[:, 1]


# Existing roads and trails


class Network:
    """Points along existing roads and trails, and the links between them."""

    def __init__(self, ground: Ground, tracks: Sequence[Track], criteria: RoadCriteria) -> None:
        points: list[FloatArray] = [np.empty((0, 2))]
        starts: list[IntArray] = [np.empty(0, dtype=np.int64)]
        kinds: list[TrackKind] = []
        costs: list[FloatArray] = [np.empty(0)]
        ends: list[tuple[int, int, int]] = []
        """A point at the end of a line, and the line's first and last points."""
        count = 0
        for track in tracks:
            if len(track.points) < 2:
                continue
            for part in _split(resample_line(track.points, 1.0), ground.elevations_m.shape):
                price, usable = self._price(ground, part, track.kind, criteria)
                steps = np.flatnonzero(usable)
                points.append(part)
                starts.append(count + steps)
                kinds += [track.kind] * len(steps)
                costs.append(price[steps])
                last = count + len(part) - 1
                ends += [(count, count, last), (last, count, last)]
                count += len(part)
        self.points = np.concatenate(points)
        first = np.concatenate(starts)
        links = np.stack((first, first + 1), axis=1)
        joints, joint_costs = self._join(ground.cell_m, ends, criteria)
        self.links = np.concatenate((links, joints))
        self.costs = np.concatenate((*costs, joint_costs))
        self.kinds = [*kinds, *(None for _ in joints)]
        """What each link is part of. None for the short ones that join two lines."""

    @staticmethod
    def _price(
        ground: Ground, points: FloatArray, kind: TrackKind, criteria: RoadCriteria
    ) -> tuple[FloatArray, Mask]:
        """Return the cost of each step along a line, and which of them can be used."""
        lengths = np.linalg.norm(np.diff(points, axis=0), axis=1) * ground.cell_m
        price = lengths / criteria.max_detour
        if kind is TrackKind.TRACK:
            price = price + lengths * TRACK_REPAIR_COST
        if kind not in (TrackKind.TRAIL, TrackKind.FOUND):
            return price, np.ones(len(lengths), dtype=np.bool_)
        side = across_slope(ground, points)
        cut, fill = cross_section(side, np.zeros(len(side)), criteria.width_m)
        work = 1 + EARTH_COST * np.maximum(cut, fill)
        distances = np.concatenate(([0.0], np.cumsum(lengths)))
        grades = np.abs(
            grade_along(distances, sample(ground.surface_m, points), 2 * GRADE_WINDOW_M)
        )
        fits = (grades <= criteria.max_grade) & (side <= criteria.max_side_slope)
        price = price + widening_share(criteria) * lengths * (work[1:] + work[:-1]) / 2
        # Comparisons with NaN are false, so a trail isn't used where there is no terrain.
        return np.nan_to_num(price, nan=PADDING), fits[1:] & fits[:-1]

    def _join(
        self, cell_m: float, ends: list[tuple[int, int, int]], criteria: RoadCriteria
    ) -> tuple[IntArray, FloatArray]:
        """Link lines that cross, or that end close to another one."""
        pairs: list[tuple[int, int]] = []
        if len(self.points):
            rows, columns = nearest_cells(self.points)
            order = np.lexsort((columns, rows))
            same = (np.diff(rows[order]) == 0) & (np.diff(columns[order]) == 0)
            # Which line each point is on. Neighbors on one line are linked already.
            line = np.searchsorted([first for _, first, _ in ends[::2]], order, side="right")
            for index in np.flatnonzero(same & (np.diff(line) != 0)):
                pairs.append((int(order[index]), int(order[index + 1])))
            places = self.points[[end for end, _, _ in ends]]
            nearby = KDTree(self.points).query_ball_point(places, JOIN_M / cell_m)
            for (end, first, last), close in zip(ends, nearby, strict=True):
                others = np.array([point for point in close if not first <= point <= last])
                if others.size:
                    gaps = np.linalg.norm(self.points[others] - self.points[end], axis=1)
                    pairs.append((end, int(others[np.argmin(gaps)])))
        if not pairs:
            return np.empty((0, 2), dtype=np.int64), np.empty(0)
        links = np.array(pairs, dtype=np.int64)
        gaps = np.linalg.norm(self.points[links[:, 0]] - self.points[links[:, 1]], axis=1) * cell_m
        # Never free, because SciPy may take a zero for a missing link.
        return links, np.maximum(gaps / criteria.max_detour, 0.01)


def widening_share(criteria: RoadCriteria) -> float:
    """How much of the work of a new road it takes to widen a trail."""
    return max(0.0, 1 - TRAIL_WIDTH_M / criteria.width_m)


def _split(points: FloatArray, shape: tuple[int, ...]) -> Iterator[FloatArray]:
    """Return the parts of a line that are on the grid."""
    limits = np.array(shape) - 1
    on_grid = ((points >= 0) & (points <= limits)).all(axis=1)
    edges = np.flatnonzero(np.diff(np.concatenate(([False], on_grid, [False]))))
    for start, stop in zip(edges[::2], edges[1::2], strict=True):
        if stop - start >= 2:
            yield points[start:stop]


def resample_line(points: FloatArray, spacing: float) -> FloatArray:
    """Return evenly spaced points along a line, with its ends unchanged."""
    lengths = np.linalg.norm(np.diff(points, axis=0), axis=1)
    distances = np.concatenate(([0.0], np.cumsum(lengths)))
    count = max(1, math.ceil(distances[-1] / spacing))
    targets = np.linspace(0, distances[-1], count + 1)
    return np.stack([np.interp(targets, distances, points[:, axis]) for axis in (0, 1)], axis=1)


def across_slope(ground: Ground, points: FloatArray) -> FloatArray:
    """How steep the ground is across a line, at each of its points."""
    direction = np.gradient(points, axis=0)
    direction /= np.maximum(np.linalg.norm(direction, axis=1, keepdims=True), 1e-9)
    south, east = sample(ground.south, points), sample(ground.east, points)
    return np.abs(south * direction[:, 1] - east * direction[:, 0])


def grade_along(distances_m: FloatArray, heights_m: FloatArray, window_m: float) -> FloatArray:
    """The grade at each point, averaged over a window that is shorter at the ends."""
    if distances_m[-1] <= 0:
        return np.zeros(len(distances_m))
    before = np.maximum(distances_m - window_m / 2, 0)
    after = np.minimum(distances_m + window_m / 2, distances_m[-1])
    rise = np.interp(after, distances_m, heights_m) - np.interp(before, distances_m, heights_m)
    return rise / (after - before)


# Search


@dataclass(frozen=True, slots=True)
class Hop:
    """One step of the route, as rows and columns. Only a switchback has more than two points."""

    kind: SectionKind
    points: tuple[tuple[float, float], ...]


@dataclass(frozen=True, slots=True)
class Curve:
    """The half circle of a switchback, from any cell that a road leaves with one heading."""

    heading: int
    down: int
    right: int
    points: FloatArray
    """Rows and columns to add for each point along it."""

    @staticmethod
    def all(cell_m: float, radius_m: float) -> "Iterator[Curve]":
        for heading, step in enumerate(HEADINGS):
            forward = np.array(step) / math.hypot(*step)
            for side in (-1, 1):
                across = side * np.array((forward[1], -forward[0])) * 2 * radius_m / cell_m
                end = np.sign(across) * np.ceil(np.abs(across) - 0.25)
                turned = np.linspace(0, math.pi, max(5, math.ceil(math.pi * radius_m / cell_m) + 1))
                points = (
                    end / 2 * (1 - np.cos(turned))[:, None]
                    + forward * (np.linalg.norm(end) / 2 * np.sin(turned))[:, None]
                )
                yield Curve(heading, int(end[0]), int(end[1]), points)


type Stop = tuple[IntArray, FloatArray]
"""The nodes that count as being at a waypoint, and what each costs."""


@dataclass(frozen=True, slots=True)
class Leg:
    """The cheapest way between two waypoints."""

    previous: NDArray[np.int32]
    """The node before each, from SciPy."""
    arrivals: FloatArray
    """The cost of ending at each node of the stop."""
    end: int
    cost: float
    goes_on: bool = True
    """Whether it leaves in the direction that the leg before it arrives in."""


class Search:
    """The graph of every step a road could take.

    Its nodes are each usable cell once for every heading that a road can arrive with, and once for
    standing there. Then come the points of the network, and finally a source, which stands for the
    waypoint that a leg starts from. Most of these nodes can't be reached, such as those that face
    up a steep hill, so SciPy only gets the others, numbered without gaps.
    """

    def __init__(
        self, ground: Ground, network: Network, criteria: RoadCriteria, waypoints: FloatArray
    ) -> None:
        self.ground, self.network = ground, network
        self.max_detour, self.max_grade = criteria.max_detour, criteria.max_grade
        self.width = ground.usable.shape[1]
        self.cells = np.flatnonzero(ground.usable)
        self.number = np.full(ground.usable.size, -1, dtype=np.int32)
        self.number[self.cells] = np.arange(self.cells.size)
        self.first_point = self.cells.size * (TURNS + 1)
        self.source = self.first_point + len(network.points)
        self.stops = [self._stop(index, waypoint) for index, waypoint in enumerate(waypoints)]
        self._build(criteria)

    def _price_steps(self, criteria: RoadCriteria) -> tuple[FloatArray, NDArray[np.int32]]:
        """Return the cost of a step in each direction from each cell, and the cell it leads to."""
        ground, cell_m = self.ground, self.ground.cell_m
        height, width = ground.usable.shape
        rows, columns = np.divmod(self.cells, width)
        surface, usable = ground.surface_m.ravel(), ground.usable.ravel()
        south, east = ground.south.ravel(), ground.east.ravel()
        raised = surface - ground.elevations_m.ravel()
        factor = ground.factor.ravel()
        water = np.where(ground.channels, CHANNEL_COST, 0.0)
        water = np.where(ground.streams, STREAM_COST, water).ravel()
        is_steep = np.hypot(south, east) >= FINE_FROM * criteria.max_grade

        costs = np.full((TURNS, self.cells.size), np.inf)
        targets = np.full((TURNS, self.cells.size), -1, dtype=np.int32)
        for heading, (down, right) in enumerate(HEADINGS):
            to_row, to_column = rows + down, columns + right
            fits = (to_row >= 0) & (to_row < height) & (to_column >= 0) & (to_column < width)
            here = np.flatnonzero(fits)
            start = self.cells[here]
            end = start + down * width + right
            passed = [start + row * width + column for row, column in _between(down, right)]
            fits = usable[end]
            if heading in FINE_HEADINGS:
                # At either end, so that every step can also be taken back.
                fits = fits & (is_steep[start] | is_steep[end])
            for cell in passed:
                fits = fits & usable[cell]
            length = math.hypot(down, right) * cell_m
            grade = np.abs(surface[end] - surface[start]) / length
            # The slope across the direction of travel.
            unit_down, unit_right = down * cell_m / length, right * cell_m / length
            side = np.abs(
                (south[start] + south[end]) / 2 * unit_right
                - (east[start] + east[end]) / 2 * unit_down
            )
            fits &= (grade <= criteria.max_grade) & (side <= criteria.max_side_slope)
            here, start, end = here[fits], start[fits], end[fits]
            grade, side = grade[fits], side[fits]
            cut, fill = cross_section(side, (raised[start] + raised[end]) / 2, criteria.width_m)
            work = 1 + EARTH_COST * np.maximum(cut, fill)
            work += STEEP_COST * (grade / criteria.max_grade) ** 2
            touched = water[end]
            for cell in passed:
                touched = np.maximum(touched, water[cell[fits]])
            costs[heading, here] = length * work * (factor[start] + factor[end]) / 2 + touched
            targets[heading, here] = self.number[end]
        return costs, targets

    def _price_curve(
        self, curve: Curve, criteria: RoadCriteria
    ) -> tuple[IntArray, FloatArray, NDArray[np.int32]]:
        """Return the cells where a switchback fits, its cost at each, and the cell it leads to.

        Halfway around, a switchback faces straight up the hill. That is steeper than a road may
        be, so its curve is dug into the hill at the top and raised at the bottom. The road also
        runs on before it turns and after, until the whole of it is long enough for the climb.
        """
        ground, cell_m = self.ground, self.ground.cell_m
        height, width = ground.usable.shape
        rows, columns = np.divmod(self.cells, width)
        slope = np.hypot(ground.south, ground.east).ravel()[self.cells]
        # Gentler ground has room for an ordinary turn.
        fits = slope > criteria.max_grade
        down, right = np.array(HEADINGS[curve.heading]) / math.hypot(*HEADINGS[curve.heading])
        ahead_grade = np.abs(ground.south * down + ground.east * right).ravel()
        fits &= ahead_grade[self.cells] <= criteria.max_grade
        reach = np.rint(curve.points).astype(np.int64)
        (low_row, low_column), (high_row, high_column) = reach.min(axis=0), reach.max(axis=0)
        fits &= (rows + low_row >= 0) & (rows + high_row < height)
        fits &= (columns + low_column >= 0) & (columns + high_column < width)
        here = np.flatnonzero(fits)
        usable, water = ground.usable.ravel(), (ground.streams | ground.channels).ravel()
        for row, column in reach:
            cell = self.cells[here] + row * width + column
            here = here[usable[cell] & ~water[cell]]
        start = self.cells[here]
        end = start + curve.down * width + curve.right
        around = math.pi / 2 * math.hypot(curve.down, curve.right) * cell_m
        surface = ground.surface_m.ravel()
        climb = np.abs(surface[end] - surface[start])
        excess = np.maximum(climb - criteria.max_grade * around, 0)
        # Half of the extra length is before the curve, and half after.
        run_on = excess / criteria.max_grade / 2
        fits = (excess <= 2 * MAX_SWITCHBACK_CUT_M) & (ahead_grade[end] <= criteria.max_grade)
        fits &= np.hypot(ground.south, ground.east).ravel()[end] > criteria.max_grade
        # The curve bulges forward from the middle of its ends, so check that much further out.
        for ahead in range(1, math.ceil(MAX_SWITCHBACK_CUT_M / criteria.max_grade / cell_m) + 1):
            for row, column in curve.points:
                to_row = np.rint(rows[here] + row + ahead * down).astype(np.int64)
                to_column = np.rint(columns[here] + column + ahead * right).astype(np.int64)
                on_grid = (to_row >= 0) & (to_row < height) & (to_column >= 0) & (to_column < width)
                cell = np.where(on_grid, to_row * width + to_column, 0)
                fits &= (on_grid & usable[cell] & ~water[cell]) | (run_on <= (ahead - 1) * cell_m)
        here, end, excess, run_on = here[fits], end[fits], excess[fits], run_on[fits]
        length = around + 2 * run_on
        # On average it is dug or raised by half of the most.
        area, _ = cross_section(np.zeros(len(excess)), -excess / 4, criteria.width_m)
        cost = length * (1 + STEEP_COST + EARTH_COST * area) * ground.factor.ravel()[end]
        return here, cost + SWITCHBACK_COST, self.number[end]

    def _build(self, criteria: RoadCriteria) -> None:
        costs, targets = self._price_steps(criteria)
        curves = [
            (curve, *self._price_curve(curve, criteria))
            for curve in Curve.all(self.ground.cell_m, criteria.min_turn_radius_m)
        ]
        network, count = self.network, self.cells.size
        point_cells = np.empty(0, dtype=np.int64)
        joins = np.full(count, -1, dtype=np.int32)
        """The point of the network in each cell."""
        if len(network.points):
            rows, columns = nearest_cells(network.points)
            point_cells = self.number[rows * self.width + columns].astype(np.int64)
            near = np.flatnonzero(point_cells >= 0)
            joins[point_cells[near]] = self.first_point + near

        turns = allowed_turns(self.ground.cell_m, criteria.min_turn_radius_m)
        angles = np.arctan2(*np.array(HEADINGS, dtype=np.float64).T)
        weights: list[FloatArray] = []
        nodes: list[NDArray[np.int32]] = []
        counts: list[IntArray] = []
        reached: list[Mask] = []
        for heading in range(TURNS + 1):
            if heading == STANDING:
                leaving, turned = np.arange(TURNS), np.zeros(TURNS)
                can_be_here = joins >= 0
                stops = np.concatenate([nodes for nodes, _ in self.stops])
                can_be_here[stops[stops < self.first_point] % count] = True
            else:
                leaving = np.flatnonzero(turns[heading])
                turned = np.abs(np.angle(np.exp(1j * (angles[leaving] - angles[heading]))))
                can_be_here = np.zeros(count, dtype=np.bool_)
                arrivals = targets[heading]
                can_be_here[arrivals[arrivals >= 0]] = True
                for curve, _, _, arrivals in curves:
                    if (curve.heading + TURNS // 2) % TURNS == heading:
                        can_be_here[arrivals] = True
            mine = [parts for parts in curves if parts[0].heading == heading]
            price = np.full((count, len(leaving) + len(mine) + 1), np.inf)
            ends = np.empty(price.shape, dtype=np.int32)
            for column, (_, here, cost, arrivals) in enumerate(mine, start=len(leaving)):
                price[here, column] = cost
                ends[here, column] = arrivals + (heading + TURNS // 2) % TURNS * count
            price[:, : len(leaving)] = (costs[leaving] + turned[:, None] * TURN_COST).T
            price[joins >= 0, -1] = JUNCTION_COST
            price[~can_be_here] = np.inf
            exists = np.isfinite(price)
            weights.append(price[exists])
            ends[:, : len(leaving)] = (
                targets[leaving] + leaving[:, None].astype(np.int32) * count
            ).T
            ends[:, -1] = joins
            nodes.append(ends[exists])
            counts.append(exists.sum(axis=1)[can_be_here])
            reached.append(can_be_here)
        del costs, targets, curves

        # The network: along each link both ways, and off it in any direction.
        first, second = network.links[:, 0], network.links[:, 1]
        leave = np.flatnonzero(point_cells >= 0)
        starts = np.concatenate((first, second, leave))
        ends = np.concatenate(
            (
                self.first_point + second,
                self.first_point + first,
                point_cells[leave] + STANDING * count,
            )
        )
        prices = np.concatenate((network.costs, network.costs, np.full(leave.size, JUNCTION_COST)))
        order = np.argsort(starts, kind="stable")

        self.spare = TURNS + 1 + len(network.points)
        """Links from the source, most of them unused."""
        self.weights = np.concatenate((*weights, prices[order], np.full(self.spare, PADDING)))
        reached.append(np.ones(len(network.points) + 1, dtype=np.bool_))
        self.raw = np.flatnonzero(np.concatenate(reached))
        """The full number of each node that SciPy gets."""
        self.compact = np.full(self.source + 1, -1, dtype=np.int32)
        self.compact[self.raw] = np.arange(self.raw.size)
        nodes = [self.compact[part] for part in (*nodes, ends[order])]
        self.nodes = np.concatenate((*nodes, np.zeros(self.spare, dtype=np.int32)))
        counts += [np.bincount(starts, minlength=len(network.points)), np.array([self.spare])]
        self.offsets = np.concatenate(([0], np.cumsum(np.concatenate(counts)))).astype(np.int32)
        self.kinds: dict[tuple[int, int], TrackKind | None] = {}
        for (a, b), kind in zip(network.links.tolist(), network.kinds, strict=True):
            self.kinds[a, b] = self.kinds[b, a] = kind

    def visit(self) -> list[Hop]:
        """Return the cheapest route, leg by leg."""
        nodes, extra = self._reachable(self.stops[0])
        legs: list[Leg] = []
        for number, stop in enumerate(self.stops[1:]):
            untouched = self.weights
            if legs:
                self.weights = untouched.copy()
                self._charge_return(self._trace(legs[-1].previous, legs[-1].end))
            # Go on in a direction that the last leg can arrive in.
            leg = self._find_leg(nodes, extra, stop)
            if legs:
                # Or turn around, and maybe go back over the last leg.
                last, self.weights = legs[-1], untouched.copy()
                self._reuse(self._trace(last.previous, last.end))
                back = self._find_leg(nodes, np.minimum(extra, TURNAROUND_COST), stop)
                turning = math.inf
                if math.isfinite(back.cost):
                    length = self._length(self._trace(back.previous, back.end))
                    turning = back.cost + length / self.max_detour
                if turning < DOUBLE_BACK_SHARE * leg.cost:
                    leg = replace(back, goes_on=False)
                elif math.isfinite(leg.cost):
                    # Later legs can still go over the last one.
                    self.weights = untouched
                    start = self._trace(leg.previous, leg.end)[0]
                    self._reuse(self._trace(last.previous, int(self.compact[start])))
            if not math.isfinite(leg.cost):
                raise NoRouteError(number)
            legs.append(leg)
            nodes, extra = self._reachable(stop)
            extra = leg.arrivals - leg.cost + 0.01

        # From the last one, since where a leg starts is where the one before it has to end.
        routes: list[list[int]] = []
        end = legs[-1].end
        for leg, before in zip(reversed(legs), [*reversed(legs[:-1]), None], strict=True):
            routes.append(self._trace(leg.previous, end))
            if before:
                end = int(self.compact[routes[-1][0]]) if leg.goes_on else before.end
        return self._describe(routes[::-1])

    def _find_leg(self, starts: NDArray[np.int32], extra: FloatArray, stop: Stop) -> Leg:
        """Find the cheapest way from some nodes, which cost extra to start from, to a stop."""
        tail = slice(self.weights.size - self.spare, None)
        self.weights[tail], self.nodes[tail] = PADDING, 0
        self.weights[tail][: starts.size] = np.minimum(extra, PADDING)
        self.nodes[tail][: starts.size] = starts
        size = self.raw.size
        graph = csr_array((self.weights, self.nodes, self.offsets), shape=(size, size))
        distances, previous = dijkstra(
            graph, indices=size - 1, return_predecessors=True, limit=UNREACHABLE
        )
        nodes, away = self._reachable(stop)
        arrivals = distances[nodes] + away
        best = int(np.argmin(arrivals)) if nodes.size else None
        return Leg(
            previous,
            arrivals,
            0 if best is None else int(nodes[best]),
            math.inf if best is None else float(arrivals[best]),
        )

    def _reachable(self, stop: Stop) -> tuple[NDArray[np.int32], FloatArray]:
        """Turn the nodes of a stop into the numbers that SciPy gets."""
        nodes, extra = self.compact[stop[0]], stop[1]
        return nodes[nodes >= 0], extra[nodes >= 0]

    def _stop(self, index: int, waypoint: FloatArray) -> Stop:
        """The nodes that count as being at a waypoint, and what each costs."""
        cell_m, points = self.ground.cell_m, self.network.points
        rows, columns = np.divmod(self.cells, self.width)
        gaps = np.hypot(rows - waypoint[0], columns - waypoint[1]) * cell_m
        reach = max(SNAP_M, 1.5 * cell_m)
        nodes: list[IntArray] = []
        extra: list[FloatArray] = []
        if gaps.size and gaps.min() <= reach:
            closest = int(np.argmin(gaps))
            nodes.append(closest + np.arange(TURNS + 1) * self.cells.size)
            extra.append(np.full(TURNS + 1, max(0.01, float(gaps[closest]))))
        away = np.linalg.norm(points - waypoint, axis=1) * cell_m
        near = np.flatnonzero(away <= reach)
        nodes.append(self.first_point + near)
        extra.append(np.maximum(away[near], 0.01))
        found = np.concatenate(nodes)
        if not found.size:
            raise BlockedWaypointError(index)
        return found, np.concatenate(extra)

    def _trace(self, previous: NDArray[np.int32], node: int) -> list[int]:
        route = [int(self.raw[node])]
        while (node := int(previous[node])) != self.raw.size - 1:
            route.append(int(self.raw[node]))
        return route[::-1]

    def _length(self, route: list[int]) -> float:
        steps = (math.dist(self._place(start), self._place(end)) for start, end in pairwise(route))
        return sum(steps) * self.ground.cell_m

    def _charge_return(self, route: list[int]) -> None:
        """Price going back over the tracks of a route like new road.

        Tracks have no direction, so going on could otherwise turn around on one. They aren't
        closed, since that would only get a new road built beside them.
        """
        for start, end in pairwise(route):
            if start >= self.first_point and end >= self.first_point:
                links = self._links(end, start)
                self.weights[links] = np.maximum(self.weights[links], self._length([start, end]))

    def _reuse(self, route: list[int]) -> None:
        """Make it cheap to go back over a road that an earlier leg builds."""
        count = self.cells.size
        for start, end in pairwise(route):
            price = max(self._length([start, end]) / self.max_detour, 0.01)
            if start >= self.first_point and end >= self.first_point:
                self._reprice(start, end, price)
                self._reprice(end, start, price)
            elif start < self.first_point and end < self.first_point:
                if self._is_curve(start, end):
                    turned = end // count
                    self._reprice(start, end, price)
                    self._reprice(
                        end % count + start // count * count, start % count + turned * count, price
                    )
                    continue
                back = (end // count + TURNS // 2) % TURNS
                for heading in range(TURNS + 1):
                    self._reprice(start % count + heading * count, end, price)
                    self._reprice(
                        end % count + heading * count, start % count + back * count, price
                    )

    def _is_curve(self, start: int, end: int) -> bool:
        """Only a switchback leaves a road facing the other way."""
        leaving, arriving = start // self.cells.size, end // self.cells.size
        return leaving < TURNS and arriving == (leaving + TURNS // 2) % TURNS

    def _path(self, start: int, end: int) -> tuple[tuple[float, float], ...]:
        """Return the points of a step."""
        a, b = self._place(start), self._place(end)
        if max(start, end) >= self.first_point or not self._is_curve(start, end):
            return a, b
        heading = start // self.cells.size
        forward = np.array(HEADINGS[heading]) / math.hypot(*HEADINGS[heading])
        across = np.array(b) - np.array(a)
        # As in `_price_curve`.
        cell_m, surface = self.ground.cell_m, self.ground.surface_m
        around = math.pi / 2 * float(np.linalg.norm(across)) * cell_m
        climb = abs(surface[int(b[0]), int(b[1])] - surface[int(a[0]), int(a[1])])
        run_on = max(climb / self.max_grade - around, 0) / 2 / cell_m
        turned = np.linspace(0, math.pi, 17)[:, None]
        curve = np.array(a) + forward * run_on + across / 2 * (1 - np.cos(turned))
        curve += forward * np.linalg.norm(across) / 2 * np.sin(turned)
        return a, *((float(row), float(column)) for row, column in curve), b

    def _links(self, start: int, end: int) -> IntArray:
        """Where the links from one node to another are in the graph."""
        first, target = self.compact[start], self.compact[end]
        if first < 0 or target < 0:
            return np.empty(0, dtype=np.int64)
        links = self.nodes[self.offsets[first] : self.offsets[first + 1]]
        return self.offsets[first] + np.flatnonzero(links == target)

    def _reprice(self, start: int, end: int, price: float) -> None:
        links = self._links(start, end)
        self.weights[links] = np.minimum(self.weights[links], price)

    def _place(self, node: int) -> tuple[float, float]:
        if node >= self.first_point:
            row, column = self.network.points[node - self.first_point]
            return float(row), float(column)
        row, column = divmod(int(self.cells[node % self.cells.size]), self.width)
        return float(row), float(column)

    def _describe(self, routes: list[list[int]]) -> list[Hop]:
        hops: list[Hop] = []
        seen: set[tuple[tuple[float, float], tuple[float, float]]] = set()
        before = SectionKind.ROAD
        for route in routes:
            for start, end in pairwise(route):
                a, b = self._place(start), self._place(end)
                if a == b:
                    continue
                kind = SectionKind.NEW
                if start >= self.first_point and end >= self.first_point:
                    pair = start - self.first_point, end - self.first_point
                    track = self.kinds[pair]
                    # A joint is only a few meters, so count it with what comes before it.
                    kind = SectionKind(track.value) if track else before
                needs_work = kind in NEEDS_WORK
                if needs_work and ((a, b) in seen or (b, a) in seen):
                    kind = SectionKind.REPEAT
                seen.add((a, b))
                before = kind
                hops.append(Hop(kind, self._path(start, end)))
        return hops


def _between(down: int, right: int) -> list[tuple[int, int]]:
    """The cells that a step passes over, or between."""
    if abs(down) == abs(right):
        return [(down, 0), (0, right)]
    major, minor = max(abs(down), abs(right)), min(abs(down), abs(right))
    cells: list[tuple[int, int]] = []
    for along in range(1, major):
        aside = minor * along / major
        for near in sorted({math.floor(aside), math.ceil(aside)}):
            row, column = (along, near) if abs(down) > abs(right) else (near, along)
            cells.append((int(np.sign(down)) * row, int(np.sign(right)) * column))
    return cells


# Results


def measure(ground: Ground, hops: list[Hop], criteria: RoadCriteria) -> RoadPlan:
    """Shape the road along a route, and work out what it takes to build."""
    if not hops:
        raise SamePlaceError("the waypoints are all in one place")
    runs = [_shape(run, ground.cell_m) for run in _group(hops)]
    points = np.concatenate([run for _, run in runs])
    kinds = np.concatenate([np.full(len(run), kind.value) for kind, run in runs])
    # The end of a run and the start of the next are the same place.
    steps = np.linalg.norm(np.diff(points, axis=0), axis=1) * ground.cell_m
    distances = np.concatenate(([0.0], np.cumsum(steps)))
    natural = sample(ground.elevations_m, points)
    elevations, grades = natural.copy(), np.zeros(len(points))
    cut, fill, raised = (np.zeros(len(points)) for _ in range(3))
    side = across_slope(ground, points)

    sections: list[Section] = []
    start = 0
    for number, (kind, run) in enumerate(runs):
        here = slice(start, start + len(run))
        start += len(run)
        along = distances[here] - distances[here.start]
        smooth = smooth_along(along, natural[here], GRADE_WINDOW_M / 4)
        side[here] = smooth_along(along, np.nan_to_num(side[here]), GRADE_WINDOW_M / 2)
        if kind is SectionKind.NEW:
            # Existing road stays at the height of the ground, so meet it there.
            elevations[here] = level(
                along, smooth, criteria.max_grade, number > 0, number < len(runs) - 1
            )
        else:
            elevations[here] = smooth
        grades[here] = grade_along(along, elevations[here], GRADE_WINDOW_M)
        if kind in NEEDS_WORK:
            raised[here] = np.nan_to_num(elevations[here] - natural[here])
            share = 1.0 if kind is SectionKind.NEW else widening_share(criteria)
            areas = cross_section(side[here], raised[here], criteria.width_m)
            spans = np.gradient(along) if len(run) > 1 else np.zeros(1)
            cut[here], fill[here] = (share * area * spans for area in areas)
        builds = (
            _choose_builds(along, side[here])
            if kind is SectionKind.NEW
            else [(None, 0, len(run) - 1)]
        )
        for build, first, last in builds:
            part = slice(here.start + first, here.start + last + 1)
            length = float(distances[part.stop - 1] - distances[part.start])
            rise = float(elevations[part.stop - 1] - elevations[part.start])
            sections.append(
                Section(
                    kind=kind,
                    build=build,
                    start_m=float(distances[part.start]),
                    length_m=length,
                    mean_grade=_known(rise / max(length, 1e-6)),
                    max_grade=_known(np.nanmax(np.abs(np.append(grades[part], 0)))),
                    side_slope=float(np.mean(side[part])),
                    cut_m3=float(cut[part].sum()),
                    fill_m3=float(fill[part].sum()),
                    deepest_cut_m=float(np.max(-raised[part], initial=0)),
                    highest_fill_m=float(np.max(raised[part], initial=0)),
                )
            )
    needs_work = np.isin(kinds, [kind.value for kind in NEEDS_WORK])
    return RoadPlan(
        points=points,
        distances_m=distances,
        elevations_m=elevations,
        grades=grades,
        sections=sections,
        steep_stretches=find_steep_stretches(
            distances,
            grades,
            needs_work | (kinds == SectionKind.TRACK.value),
        ),
        crossings=find_crossings(ground, points, distances, needs_work),
        switchbacks_m=find_switchbacks(
            points, distances, kinds == SectionKind.NEW.value, criteria.min_turn_radius_m
        ),
    )


def _known(value: float | FloatArray) -> float:
    return float(value) if np.isfinite(value) else 0.0


def _group(hops: list[Hop]) -> Iterator[tuple[SectionKind, FloatArray]]:
    """Join steps of the same kind into lines."""
    kind, line = hops[0].kind, [hops[0].points[0]]
    for hop in hops:
        if hop.kind is not kind:
            yield kind, np.array(line)
            kind, line = hop.kind, [hop.points[0]]
        # Legs can start a few meters from where the last one ended.
        line += hop.points[hop.points[0] == line[-1] :]
    yield kind, np.array(line)


def _shape(run: tuple[SectionKind, FloatArray], cell_m: float) -> tuple[SectionKind, FloatArray]:
    """Space points evenly, and turn the steps of new road into curves."""
    kind, line = run
    points = resample_line(line, 0.5)
    if kind in (SectionKind.NEW, SectionKind.REPEAT) and len(points) > 2:
        along = np.arange(len(points)) * 0.5
        points = np.stack([smooth_along(along, points[:, axis], 0.8) for axis in (0, 1)], axis=1)
        points[0], points[-1] = line[0], line[-1]
    return kind, points


def smooth_along(distances: FloatArray, values: FloatArray, sigma: float) -> FloatArray:
    """Average values along a line, less near its ends, which stay as they are."""
    if len(values) < 3 or np.isnan(values).any():
        return values
    spacing = max(float(distances[-1]) / (len(values) - 1), 1e-9)
    reach = math.ceil(2 * sigma / spacing)
    # Continue the line past its ends, mirrored through them, so that slopes carry on.
    reach = min(reach, len(values) - 1)
    padded = np.pad(values, reach, mode="reflect", reflect_type="odd")
    smooth = ndimage.gaussian_filter1d(padded, sigma / spacing, radius=reach)
    return np.asarray(smooth, dtype=np.float64)[reach : len(padded) - reach]


def level(
    distances_m: FloatArray,
    heights_m: FloatArray,
    max_grade: float,
    keeps_start: bool = False,
    keeps_end: bool = False,
) -> FloatArray:
    """Return the road closest to the ground that is nowhere steeper than the limit.

    It is halfway between the lowest such road above the ground, and the highest one below. Ends
    that are kept stay on the ground. If both are too far apart in height for the limit, the road
    is as steep as it takes.
    """
    if np.isnan(heights_m).any():
        return heights_m
    tilt = max_grade * distances_m
    above = np.maximum(
        np.maximum.accumulate(heights_m + tilt) - tilt,
        np.maximum.accumulate((heights_m - tilt)[::-1])[::-1] + tilt,
    )
    below = np.minimum(
        np.minimum.accumulate(heights_m - tilt) + tilt,
        np.minimum.accumulate((heights_m + tilt)[::-1])[::-1] - tilt,
    )
    road = (above + below) / 2
    ends = [end for end, is_kept in ((0, keeps_start), (-1, keeps_end)) if is_kept]
    if len(ends) == 2 and distances_m[-1] > distances_m[0]:
        needed = abs(heights_m[-1] - heights_m[0]) / (distances_m[-1] - distances_m[0])
        max_grade = max(max_grade, float(needed))
    for end in ends:
        reach = max_grade * np.abs(distances_m - distances_m[end])
        road = np.clip(road, heights_m[end] - reach, heights_m[end] + reach)
    return road


def _choose_builds(along_m: FloatArray, side: FloatArray) -> list[tuple[Build, int, int]]:
    """Split new road by how to build it. Short stretches are built like the longer one beside."""
    options = (Build.LEVEL, Build.CUT_AND_FILL, Build.FULL_BENCH)
    wanted = np.digitize(side, (LEVEL_SLOPE, FULL_BENCH_SLOPE))
    edges = [0, *(np.flatnonzero(np.diff(wanted)) + 1).tolist(), len(side) - 1]
    parts = [[int(wanted[a]), a, b] for a, b in pairwise(edges) if b > a]
    if not parts:
        return [(options[int(wanted[0])], 0, len(side) - 1)]

    def length(part: list[int]) -> float:
        return float(along_m[part[2]] - along_m[part[1]])

    while len(parts) > 1:
        index = min(range(len(parts)), key=lambda i: length(parts[i]))
        if length(parts[index]) >= MIN_SECTION_M:
            break
        beside = [i for i in (index - 1, index + 1) if 0 <= i < len(parts)]
        host = max(beside, key=lambda i: length(parts[i]))
        short = parts[index]
        parts[host][1] = min(parts[host][1], short[1])
        parts[host][2] = max(parts[host][2], short[2])
        del parts[index]
        # Its neighbors may now match.
        for i in range(len(parts) - 1, 0, -1):
            if parts[i][0] == parts[i - 1][0]:
                parts[i - 1][2] = parts[i][2]
                del parts[i]
    return [(options[choice], first, last) for choice, first, last in parts]


def find_steep_stretches(
    distances_m: FloatArray, grades: FloatArray, is_unpaved: Mask
) -> list[SteepStretch]:
    """Find where the road needs water bars. Climbs and descents are apart: water leaves each at
    its own end."""
    stretches: list[SteepStretch] = []
    # Roads are often built right at a limit, and rounding errors shouldn't put them over it.
    grades = np.round(grades, 6)
    for climbs, slopes in ((True, grades), (False, -grades)):
        steep = np.flatnonzero((slopes > WATER_BAR_GRADE) & is_unpaved)
        if not steep.size:
            continue
        gaps = np.flatnonzero(np.diff(distances_m[steep]) > MIN_SECTION_M) + 1
        for group in np.split(steep, gaps):
            start, end = float(distances_m[group[0]]), float(distances_m[group[-1]])
            max_grade = float(slopes[group].max())
            spacing_m, firm_spacing_m = next(
                spacings for limit, *spacings in WATER_BAR_SPACINGS_M if max_grade <= limit
            )
            # Water hardly gathers on a bump shorter than the distance between two.
            if end - start < spacing_m:
                continue
            stretches.append(
                SteepStretch(
                    start_m=start,
                    length_m=end - start,
                    max_grade=max_grade,
                    top_m=end if climbs else start,
                    spacing_m=spacing_m,
                    firm_spacing_m=firm_spacing_m,
                )
            )
    return sorted(stretches, key=lambda stretch: stretch.start_m)


def find_crossings(
    ground: Ground, points: FloatArray, distances_m: FloatArray, needs_work: Mask
) -> list[Crossing]:
    rows, columns = nearest_cells(points)
    catchments = spread(ground.catchment_m2, 1)
    crossings: list[Crossing] = []
    for mask, is_mapped in ((ground.streams, True), (ground.channels, False)):
        wet = np.flatnonzero(mask[rows, columns] & needs_work)
        if not wet.size:
            continue
        gaps = np.flatnonzero(np.diff(distances_m[wet]) > 3 * ground.cell_m) + 1
        for group in np.split(wet, gaps):
            middle = int(group[len(group) // 2])
            cell = rows[middle], columns[middle]
            crossings.append(
                Crossing(
                    distance_m=float(distances_m[middle]),
                    is_mapped=is_mapped,
                    catchment_m2=_known(catchments[cell]),
                    catchment_is_partial=bool(ground.catchment_is_partial[cell]),
                )
            )
    return sorted(crossings, key=lambda crossing: crossing.distance_m)


def find_switchbacks(
    points: FloatArray, distances_m: FloatArray, is_new: Mask, radius_m: float
) -> list[float]:
    """Find where new road turns back on itself."""
    window = max(1.5 * math.pi * radius_m, 40.0)
    before = np.searchsorted(distances_m, distances_m - window / 2)
    after = np.minimum(np.searchsorted(distances_m, distances_m + window / 2), len(distances_m) - 1)
    steps = np.gradient(points, axis=0)
    headings = np.unwrap(np.arctan2(steps[:, 0], steps[:, 1]))
    turned = np.abs(headings[after] - headings[before])
    turned[~(is_new & is_new[before] & is_new[after])] = 0
    sharp = np.flatnonzero(turned >= math.radians(135))
    if not sharp.size:
        return []
    groups = np.split(sharp, np.flatnonzero(np.diff(sharp) > 1) + 1)
    return [float(distances_m[group[np.argmax(turned[group])]]) for group in groups]
