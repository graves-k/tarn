"""Find places to build a pond, by damming a valley, digging a basin, or raising a levee.

This is a first screening. It knows the shape of the ground, and its soil where that is mapped, but
not who owns the water.
"""

# SciPy has no type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false

import math
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

import numpy as np
from scipy import ndimage
from tarn_terrain.drainage import Drainage, FloatArray, IntArray, Mask, drain

from tarn_ponds.soil import SoilMap, SoilReport

MAX_DAM_HEIGHT_M = 4.0
CREST_WIDTH_M = 3.0
BANK_SLOPE = 3.0
"""Meters across for each meter up, on dams and on the sides of dug basins."""
FREEBOARD_M = 0.3
"""Least height of a dam's crest above the water. Dams over 1.2 m get a quarter of their height."""
MAX_FREEBOARD_M = 0.6
MAX_LEVEE_HEIGHT_M = 1.5
"""Holding deeper water takes less earth with a dam across a valley."""
ROUNDING_M = 1e-6
"""Added to height limits. Dams and levees are often built exactly at the limit, and rounding errors
in their elevations would otherwise put some of them just over it."""
MAX_BASIN_GRADE = 0.08
"""Steepest ground to dig a basin in."""
MIN_POND_CELLS = 12
"""A smaller pond's shape can't be measured."""
MIN_FILLS_PER_YEAR = 0.5
IDEAL_FILLS_PER_YEAR = (2.0, 30.0)
"""Less may not keep a pond full. More needs a bigger spillway, and risks washing out a dam."""
MIN_WATER_PER_EARTH = 0.3
EVAPORATIVE_DEMAND_MM = 1000.0
"""Water a year that the air could take up. Typical of the middle of the United States."""
SOIL_WEIGHT = 0.3
"""Share of the score that depends on the soil. It never rules out a site, since a liner or better
soil from nearby can make up for it."""
UNKNOWN_SOIL = 0.5
"""Counts for soil that isn't rated, in an area where other soil is."""
DRAIN_DISTANCE_M = 100.0
MAX_WATER_SHARE = 0.1
"""Ground this level over this share of a site is water already, flattened in the source data."""
MAX_DAM_SITES = 800
MAX_BASIN_SITES = 800


class PondKind(StrEnum):
    DAM = "dam"
    """One straight dam across a valley."""
    LEVEE = "levee"
    """A bank around the low sides of gentle ground."""
    DUG = "dug"
    """Mostly dug out."""
    HOLLOW = "hollow"
    """A natural hollow, deepened if needed."""


@dataclass(frozen=True, slots=True)
class PondCriteria:
    """What makes a pond suitable. Its purpose is up to the caller."""

    min_area_m2: float
    max_area_m2: float
    min_depth_m: float
    max_depth_m: float
    min_share_in_depth_range: float
    """Share of the pond's surface, from 0 to 1, with water between those depths."""
    max_dam_height_m: float
    """Zero for no dams or levees."""
    max_dam_length_m: float
    max_dig_depth_m: float
    """Zero for no digging."""
    must_drain: bool
    """Whether the pond must be able to empty through a pipe, without a pump."""
    rainfall_mm: float
    """In an average year."""


@dataclass(slots=True)
class Pond:
    kind: PondKind
    cells: IntArray
    """Flat indexes of the cells under water."""
    dams: list[FloatArray]
    """Center lines of dams, as rows and columns counted from the center of the first cell."""
    water_level_m: float
    area_m2: float
    volume_m3: float
    max_depth_m: float
    mean_depth_m: float
    share_in_depth_range: float
    dam_height_m: float
    dam_length_m: float
    fill_m3: float
    """Earth in the dam."""
    cut_m3: float
    """Earth dug out."""
    drains: bool
    held_already: float = 0.0
    """Share of the volume, from 0 to 1, that natural hollows would hold without a dam or digging.
    A high share can mean a pond is there already, or a road whose culvert the data doesn't show."""
    catchment_m2: float = 0.0
    catchment_is_partial: bool = False
    """Whether more land may drain here, from beyond the terrain that was searched."""
    fills_per_year: float = 0.0
    soil: SoilReport | None = None
    """None if there is no soil map."""
    score: float = 0.0
    """From 0 to 100."""

    @property
    def earth_m3(self) -> float:
        """Earth to move. What is dug out goes into the dam."""
        return max(self.fill_m3, self.cut_m3)


@dataclass(frozen=True, slots=True)
class Site:
    """Terrain to search. Cells are square, and the first row is the northernmost."""

    ground_m: FloatArray
    """NaN where there is no data."""
    allowed: Mask
    """Where ponds and dams may go. The rest only supplies water."""
    cell_m: float
    drainage: Drainage
    is_water: Mask
    soil: SoilMap | None = None

    @property
    def cell_m2(self) -> float:
        return self.cell_m**2


def smallest_area_m2(cell_m: float) -> float:
    return MIN_POND_CELLS * cell_m**2


def runoff_mm(rainfall_mm: float) -> float:
    """Estimate how much of a year's rain runs off, from Budyko's curve.

    It is about 7% where 400 mm falls, and 30% where 1,000 mm does.
    """
    if rainfall_mm <= 0:
        return 0.0
    dryness = EVAPORATIVE_DEMAND_MM / rainfall_mm
    evaporated = math.sqrt(dryness * math.tanh(1 / dryness) * (1 - math.exp(-dryness)))
    return rainfall_mm * (1 - evaporated)


def find_ponds(
    elevations_m: FloatArray,
    allowed: Mask,
    cell_m: float,
    criteria: PondCriteria,
    soil: SoilMap | None = None,
    limit: int = 10,
) -> list[Pond]:
    """Return the best ponds that don't overlap, best first."""
    ground = elevations_m.astype(np.float64)
    site = Site(
        ground, allowed & ~np.isnan(ground), cell_m, drain(ground), find_water(ground), soil
    )
    candidates: list[Pond] = []
    for pond in (
        *find_dams(site, criteria),
        *find_basins(site, criteria),
        *find_hollows(site, criteria),
    ):
        if rate(site, criteria, pond):
            candidates.append(pond)
    candidates.sort(key=lambda pond: pond.score, reverse=True)

    taken = np.zeros(ground.size, dtype=np.bool_)
    chosen: list[Pond] = []
    for pond in candidates:
        if len(chosen) == limit:
            break
        if not taken[pond.cells].any():
            taken[pond.cells] = True
            chosen.append(pond)
    if soil is not None:
        for pond in chosen:
            pond.soil = soil.report(pond.cells, dam_cells(site, pond))
    return chosen


def find_water(ground: FloatArray) -> Mask:
    """Find lakes and rivers, which source data makes perfectly level."""
    level = np.ones(ground.shape, dtype=np.bool_)
    for axis in (0, 1):
        for shift in (-1, 1):
            level &= np.abs(ground - np.roll(ground, shift, axis)) < 1e-3
    return level


def rate(site: Site, criteria: PondCriteria, pond: Pond) -> bool:
    """Work out a pond's water supply and score. Return whether it is worth suggesting."""
    if not is_suitable(site, criteria, pond):
        return False
    catchments: IntArray = np.take(site.drainage.cells, pond.cells)
    outlet = int(pond.cells[np.argmax(catchments)])
    pond.catchment_m2 = float(catchments.max()) * site.cell_m2
    pond.catchment_is_partial = bool(site.drainage.reaches_edge.flat[outlet])
    held = np.take(site.drainage.filled_m - site.ground_m, pond.cells)
    pond.held_already = min(1.0, float(held.sum()) * site.cell_m2 / pond.volume_m3)
    supply = pond.catchment_m2 * runoff_mm(criteria.rainfall_mm) / 1000
    pond.fills_per_year = supply / pond.volume_m3
    if pond.fills_per_year < MIN_FILLS_PER_YEAR:
        return False
    water_per_earth = pond.volume_m3 / max(pond.earth_m3, 1.0)
    if water_per_earth < MIN_WATER_PER_EARTH:
        return False
    few, many = IDEAL_FILLS_PER_YEAR
    pond.score = 100 * (
        0.5 * water_per_earth / (water_per_earth + 1)
        + 0.25 * min(1.0, pond.fills_per_year / few, many / pond.fills_per_year)
        + 0.25 * pond.share_in_depth_range
    )
    if site.soil is not None:
        soil = rate_soil(site, site.soil, pond)
        pond.score = (1 - SOIL_WEIGHT) * pond.score + SOIL_WEIGHT * 100 * soil
    return True


def rate_soil(site: Site, soil: SoilMap, pond: Pond) -> float:
    """Return how well the soil suits a pond, from 0 to 1."""
    holding = soil.rate_holding(pond.cells)
    holding = UNKNOWN_SOIL if holding is None else holding
    if not pond.dams:
        return holding
    dam = soil.rate_dam(dam_cells(site, pond))
    # Leaks are harder to fix than a dam, whose soil can come from elsewhere.
    return (2 * holding + (UNKNOWN_SOIL if dam is None else dam)) / 3


def dam_cells(site: Site, pond: Pond) -> IntArray:
    """Return the cells under the center lines of a pond's dams."""
    height, width = site.ground_m.shape
    found: list[IntArray] = [np.empty(0, dtype=np.int64)]
    for dam in pond.dams:
        steps = max(1, math.ceil(float(np.abs(np.diff(dam, axis=0)).max())))
        along = np.linspace(0, len(dam) - 1, (len(dam) - 1) * steps + 1)
        corners = np.arange(len(dam))
        rows = np.rint(np.interp(along, corners, dam[:, 0])).astype(np.int64)
        columns = np.rint(np.interp(along, corners, dam[:, 1])).astype(np.int64)
        found.append(np.clip(rows, 0, height - 1) * width + np.clip(columns, 0, width - 1))
    return np.concatenate(found)


def is_suitable(site: Site, criteria: PondCriteria, pond: Pond) -> bool:
    return bool(
        criteria.min_area_m2 <= pond.area_m2 <= criteria.max_area_m2
        and pond.cells.size >= MIN_POND_CELLS
        and pond.share_in_depth_range >= criteria.min_share_in_depth_range
        and pond.dam_height_m <= criteria.max_dam_height_m + ROUNDING_M
        and pond.dam_length_m <= criteria.max_dam_length_m
        and (pond.drains or not criteria.must_drain)
        and site.allowed.ravel()[pond.cells].all()
        and site.is_water.ravel()[pond.cells].mean() <= MAX_WATER_SHARE
    )


def measure(
    site: Site,
    criteria: PondCriteria,
    kind: PondKind,
    cells: IntArray,
    floor_m: FloatArray,
    water_level_m: float,
    dams: list[FloatArray],
    heights_m: FloatArray,
    step_m: float,
    cut_m3: float = 0.0,
) -> Pond:
    """Describe a pond. ``heights_m`` are the dam's, measured every ``step_m`` along it."""
    depths = water_level_m - floor_m
    in_range = (depths >= criteria.min_depth_m) & (depths <= criteria.max_depth_m)
    fill = float((CREST_WIDTH_M * heights_m + BANK_SLOPE * heights_m**2).sum()) * step_m
    return Pond(
        kind=kind,
        cells=cells,
        dams=dams,
        water_level_m=water_level_m,
        area_m2=cells.size * site.cell_m2,
        volume_m3=float(depths.sum()) * site.cell_m2,
        max_depth_m=float(depths.max()),
        mean_depth_m=float(depths.mean()),
        share_in_depth_range=float(in_range.mean()),
        dam_height_m=float(heights_m.max(initial=0.0)),
        dam_length_m=float(np.count_nonzero(heights_m)) * step_m,
        fill_m3=fill,
        cut_m3=cut_m3,
        drains=can_drain(site, cells, float(floor_m.min())),
    )


def can_drain(site: Site, cells: IntArray, floor_m: float) -> bool:
    """Whether the ground falls to the pond's floor within reach of a pipe."""
    downstream, ground = site.drainage.downstream.ravel(), site.ground_m.ravel()
    cell = int(cells[np.argmax(site.drainage.cells.ravel()[cells])])
    start = cell
    width = site.ground_m.shape[1]
    inside = {int(index) for index in cells}
    while cell >= 0:
        if cell in inside:
            start = cell
        elif ground[cell] <= floor_m + 0.05:
            return True
        rows, columns = cell // width - start // width, cell % width - start % width
        if math.hypot(rows, columns) * site.cell_m > DRAIN_DISTANCE_M:
            return False
        cell = int(downstream[cell])
    return False


# Dams


def find_dams(site: Site, criteria: PondCriteria) -> Iterator[Pond]:
    """Try dams of several heights and angles along every channel."""
    highest = min(criteria.max_dam_height_m, MAX_DAM_HEIGHT_M)
    if highest <= FREEBOARD_M:
        return
    heights = [
        height for height in (0.6, 0.8, 1, 1.25, 1.5, 2, 2.5, 3, 3.5) if height < highest
    ] + [highest]
    # The smallest useful pond needs at least this much land upstream.
    smallest = criteria.min_area_m2 * criteria.min_depth_m * criteria.min_share_in_depth_range
    needed_m2 = MIN_FILLS_PER_YEAR * smallest / max(runoff_mm(criteria.rainfall_mm) / 1000, 1e-6)
    catchments = site.drainage.cells * site.cell_m2
    channels = np.flatnonzero(site.allowed & (catchments >= max(needed_m2, criteria.min_area_m2)))
    # Larger streams first, so that thinning keeps the middle of each channel.
    channels = channels[np.argsort(-catchments.ravel()[channels], kind="stable")]
    upstream = main_upstream(site.drainage)
    for cell in thin(site, channels, 3 * site.cell_m, MAX_DAM_SITES):
        flow = flow_direction(site, upstream, cell)
        if flow is None:
            continue
        for turn in (0.0, -math.pi / 7, math.pi / 7):
            angle = flow + math.pi / 2 + turn
            for height in heights:
                pond = build_dam(site, criteria, cell, angle, height)
                if pond is None:
                    continue
                if pond.area_m2 > criteria.max_area_m2:
                    break
                yield pond


def thin(site: Site, cells: IntArray, spacing_m: float, limit: int) -> list[int]:
    """Keep cells about ``spacing_m`` apart, or further if there are more than ``limit``."""
    width = site.ground_m.shape[1]
    while True:
        block = max(1, round(spacing_m / site.cell_m))
        rows, columns = np.divmod(cells, width)
        _, first = np.unique(rows // block * width + columns // block, return_index=True)
        if first.size <= limit:
            return [int(cell) for cell in cells[np.sort(first)]]
        spacing_m *= 1.25


def main_upstream(drainage: Drainage) -> IntArray:
    """Return the neighbor that brings each cell the most water, or -1."""
    downstream, cells = drainage.downstream.ravel(), drainage.cells.ravel()
    order = np.argsort(cells, kind="stable")
    order = order[downstream[order] >= 0]
    upstream = np.full(cells.size, -1, dtype=np.int64)
    # Later assignments win, and those have the largest catchments.
    upstream[downstream[order]] = order
    return upstream


def flow_direction(site: Site, upstream: IntArray, cell: int) -> float | None:
    """Return the direction a channel runs around a cell, as an angle from rows to columns."""
    reach = max(3, round(15 / site.cell_m))
    ends: list[int] = []
    for neighbors in (upstream, site.drainage.downstream.ravel()):
        end = cell
        for _ in range(reach):
            following = int(neighbors[end])
            if following < 0:
                break
            end = following
        ends.append(end)
    width = site.ground_m.shape[1]
    rows, columns = ends[1] // width - ends[0] // width, ends[1] % width - ends[0] % width
    return math.atan2(columns, rows) if rows or columns else None


def build_dam(
    site: Site, criteria: PondCriteria, cell: int, angle: float, height_m: float
) -> Pond | None:
    """Put a dam across a channel, and see what fills up behind it."""
    ground, width = site.ground_m, site.ground_m.shape[1]
    row, column = divmod(cell, width)
    crest = float(ground[row, column]) + height_m
    water_level = crest - min(MAX_FREEBOARD_M, max(FREEBOARD_M, height_m / 4))
    step = 0.5
    direction = np.array([math.cos(angle), math.sin(angle)])
    longest = int(criteria.max_dam_length_m / site.cell_m / step) + 1

    ends: list[int] = []
    for side in (-1, 1):
        offsets = side * step * np.arange(longest + 1)
        rows, columns = row + offsets * direction[0], column + offsets * direction[1]
        elevations = sample(ground, rows, columns)
        stops = np.flatnonzero(~(elevations < crest))
        if stops.size == 0 or np.isnan(elevations[stops[0]]):
            return None
        ends.append(side * int(stops[0]))
    if (ends[1] - ends[0]) * step * site.cell_m > criteria.max_dam_length_m:
        return None
    offsets = step * np.arange(ends[0], ends[1] + 1)
    line = np.array([row, column]) + offsets[:, None] * direction
    nearest = np.rint(line).astype(np.int64)
    if not site.allowed[nearest[:, 0], nearest[:, 1]].all():
        return None
    heights = np.clip(crest - sample(ground, line[:, 0], line[:, 1]), 0, None)
    if heights.max() > criteria.max_dam_height_m + ROUNDING_M:
        return None

    # Only look nearby. A pond that reaches further is long, thin, and too big.
    reach = math.ceil(3 * math.sqrt(criteria.max_area_m2) / site.cell_m) + 2
    top, left = max(0, row - reach), max(0, column - reach)
    window = (slice(top, row + reach + 1), slice(left, column + reach + 1))
    here, filled = ground[window], site.drainage.filled_m[window]
    is_low = filled < water_level

    # Water behind the dam is what drains through it. Widen the line, so nothing slips past.
    barrier = np.zeros(here.shape, dtype=np.bool_)
    for down, across in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
        rows = np.clip(nearest[:, 0] + down - top, 0, here.shape[0] - 1)
        columns = np.clip(nearest[:, 1] + across - left, 0, here.shape[1] - 1)
        barrier[rows, columns] = True
    ranks = site.drainage.rank[window]
    behind = drains_through(ranks, site.drainage.cells[window], barrier)
    pond = behind & is_low & ~barrier
    size = int(np.count_nonzero(pond))
    if size == 0:
        return None
    if pond[0].any() or pond[-1].any() or pond[:, 0].any() or pond[:, -1].any():
        return None
    if spills(pond, barrier, here, water_level):
        return None

    # The dam's upstream bank takes up some of the pond.
    rows, columns = np.nonzero(pond)
    away = np.stack((rows + top - row, columns + left - column), axis=1)
    distance = np.abs(away @ np.array([-direction[1], direction[0]])) * site.cell_m
    bank = crest - np.clip(distance - CREST_WIDTH_M / 2, 0, None) / BANK_SLOPE
    along = away @ direction
    beside = (along >= offsets[0]) & (along <= offsets[-1])
    floor = np.where(beside, np.maximum(here[pond], bank), here[pond])
    wet = floor < water_level
    if not wet.any():
        return None
    cells = (rows + top) * width + columns + left
    return measure(
        site,
        criteria,
        PondKind.DAM,
        cells[wet],
        floor[wet],
        water_level,
        [line[[0, -1]]],
        heights,
        step * site.cell_m,
    )


def drains_through(ranks: IntArray, cells: IntArray, barrier: Mask) -> Mask:
    """Find the cells that drain through any cell of a barrier."""
    starts, counts = ranks[barrier], cells[barrier]
    order = np.argsort(starts)
    starts = starts[order]
    # A catchment either contains another or is apart from it, so the furthest end so far decides.
    ends = np.maximum.accumulate(starts + counts[order])
    position = np.searchsorted(starts, ranks, side="right") - 1
    return (position >= 0) & (ranks < ends[np.clip(position, 0, None)])


def spills(pond: Mask, barrier: Mask, ground: FloatArray, water_level_m: float) -> bool:
    """Whether water would escape somewhere other than the dam."""
    around = np.zeros(pond.shape, dtype=np.bool_)
    around[1:] |= pond[:-1]
    around[:-1] |= pond[1:]
    around[:, 1:] |= pond[:, :-1]
    around[:, :-1] |= pond[:, 1:]
    around &= ~pond & ~barrier
    escapes = np.count_nonzero(around & ~(ground >= water_level_m - 0.05))
    return bool(escapes > max(2, 0.03 * np.count_nonzero(pond)))


def sample(ground: FloatArray, rows: FloatArray, columns: FloatArray) -> FloatArray:
    """Interpolate between cell centers. Points off the terrain are NaN."""
    values = ndimage.map_coordinates(ground, (rows, columns), order=1, cval=np.nan)
    return np.asarray(values, dtype=np.float64)


# Basins


@dataclass(frozen=True, slots=True)
class Footprint:
    """The outline of a basin, and the cells inside it."""

    cells: IntArray
    inset_m: FloatArray
    """How far each cell is from the outline."""
    outline: FloatArray = field(default_factory=lambda: np.empty((0, 2)))
    """Rows and columns, evenly spaced. Empty if the basin never needs a levee."""
    step_m: float = 0.0


def find_basins(site: Site, criteria: PondCriteria) -> Iterator[Pond]:
    """Try square basins, turned to face downhill, wherever the ground is gentle."""
    if criteria.max_dig_depth_m <= 0 and criteria.max_dam_height_m <= FREEBOARD_M:
        return
    down: FloatArray = np.gradient(site.ground_m, site.cell_m, axis=0)
    across: FloatArray = np.gradient(site.ground_m, site.cell_m, axis=1)
    gentle = np.flatnonzero(site.allowed & (np.hypot(down, across) <= MAX_BASIN_GRADE))
    # The wettest ground first, so that thinning keeps it.
    gentle = gentle[np.argsort(-site.drainage.cells.ravel()[gentle], kind="stable")]
    smallest = max(criteria.min_area_m2, smallest_area_m2(site.cell_m)) * 1.1
    largest = max(smallest, criteria.max_area_m2 * 0.9)
    areas: list[float] = sorted({float(area) for area in np.geomspace(smallest, largest, 4)})
    width = site.ground_m.shape[1]
    for area in areas:
        side = math.sqrt(area)
        for cell in thin(site, gentle, side / 3, MAX_BASIN_SITES):
            row, column = divmod(cell, width)
            reach = max(1, round(side / site.cell_m / 2))
            window = (
                slice(max(0, row - reach), row + reach + 1),
                slice(max(0, column - reach), column + reach + 1),
            )
            if not site.allowed[window].any():
                continue
            slope_down = float(np.nan_to_num(down[window]).mean())
            slope_across = float(np.nan_to_num(across[window]).mean())
            if math.hypot(slope_down, slope_across) > MAX_BASIN_GRADE:
                continue
            footprint = square(site, row, column, side, math.atan2(slope_across, slope_down))
            if footprint is not None:
                yield from build_basins(site, criteria, footprint)


def square(site: Site, row: int, column: int, side_m: float, angle: float) -> Footprint | None:
    height, width = site.ground_m.shape
    half = side_m / site.cell_m / 2
    reach = math.ceil(half * math.sqrt(2)) + 1
    if not (reach <= row < height - reach and reach <= column < width - reach):
        return None
    offsets = np.arange(-reach, reach + 1)
    rows, columns = np.meshgrid(offsets, offsets, indexing="ij")
    downhill, sideways = math.cos(angle), math.sin(angle)
    along = np.abs(rows * downhill + columns * sideways)
    beside = np.abs(columns * downhill - rows * sideways)
    inset = half - np.maximum(along, beside)
    inside = inset > 0
    cells: IntArray = (rows[inside] + row) * width + columns[inside] + column
    if not np.all(np.take(site.allowed, cells)):
        return None

    count = max(4, math.ceil(2 * half))
    edge = np.linspace(-half, half, count, endpoint=False)
    level = np.full(count, half)
    corners = np.concatenate(
        [
            np.stack((edge, -level), axis=1),
            np.stack((level, edge), axis=1),
            np.stack((-edge, level), axis=1),
            np.stack((-level, -edge), axis=1),
        ]
    )
    turn = np.array([[downhill, sideways], [-sideways, downhill]])
    outline = corners @ turn + np.array([row, column])
    return Footprint(cells, inset[inside] * site.cell_m, outline, side_m / count)


def build_basins(site: Site, criteria: PondCriteria, footprint: Footprint) -> Iterator[Pond]:
    """Try several water levels, from dug below the ground to held above it by a levee."""
    edge = sample(site.ground_m, footprint.outline[:, 0], footprint.outline[:, 1])
    if np.isnan(edge).any():
        return
    lowest = float(edge.min())
    # The highest level that the tallest allowed levee can hold.
    rise = max(0.0, min(criteria.max_dam_height_m, MAX_LEVEE_HEIGHT_M) - FREEBOARD_M)
    highest = min(lowest + rise, float(edge.max()) + criteria.max_depth_m)
    levels = {lowest - FREEBOARD_M, *np.linspace(lowest, highest, 6).tolist()}
    for level in levels:
        heights = np.clip(level + FREEBOARD_M - edge, 0, None)
        heights[heights < 0.05] = 0
        if heights.max() > MAX_LEVEE_HEIGHT_M + ROUNDING_M:
            continue
        if np.count_nonzero(heights) * footprint.step_m > criteria.max_dam_length_m:
            continue
        for depth in target_depths(criteria):
            pond = dig(site, criteria, footprint, level, depth, heights)
            if pond is not None:
                yield pond


def target_depths(criteria: PondCriteria) -> Iterable[float]:
    low, high = criteria.min_depth_m, criteria.max_depth_m
    return (low + 0.1 * (high - low), (low + high) / 2)


def dig(
    site: Site,
    criteria: PondCriteria,
    footprint: Footprint,
    water_level_m: float,
    depth_m: float,
    heights_m: FloatArray,
    kind: PondKind | None = None,
) -> Pond | None:
    """Dig a footprint down to a depth, with sloping sides. Ground that is lower stays."""
    ground = site.ground_m.ravel()[footprint.cells]
    wanted = water_level_m - np.minimum(depth_m, footprint.inset_m / BANK_SLOPE)
    bank = np.full(ground.shape, -np.inf)
    if heights_m.any():
        # The inside of the levee takes up some of the pond.
        inside_crest = np.clip(footprint.inset_m - CREST_WIDTH_M / 2, 0, None)
        bank = water_level_m + FREEBOARD_M - inside_crest / BANK_SLOPE
        wanted = np.maximum(wanted, bank)
    dug = ground if criteria.max_dig_depth_m <= 0 else np.minimum(ground, wanted)
    removed = ground - dug
    floor = np.maximum(dug, bank)
    if removed.max() > criteria.max_dig_depth_m:
        return None
    wet = floor < water_level_m
    if not wet.any():
        return None
    cut = float(removed.sum()) * site.cell_m2
    pond = measure(
        site,
        criteria,
        PondKind.DUG,
        footprint.cells[wet],
        floor[wet],
        water_level_m,
        levee_lines(footprint.outline, heights_m),
        heights_m,
        footprint.step_m,
        cut,
    )
    pond.kind = kind or (PondKind.LEVEE if pond.fill_m3 > cut else PondKind.DUG)
    return pond


def levee_lines(outline: FloatArray, heights_m: FloatArray) -> list[FloatArray]:
    """Return the stretches of a closed outline that need a levee."""
    raised = heights_m > 0
    if not raised.any():
        return []
    if raised.all():
        return [np.concatenate((outline, outline[:1]))]
    # Start on a stretch without one, so that none is split in two.
    start = int(np.argmin(raised))
    raised, outline = np.roll(raised, -start), np.roll(outline, -start, axis=0)
    changes = np.flatnonzero(np.diff(np.concatenate(([False], raised, [False])).astype(np.int8)))
    pairs: Sequence[tuple[int, int]] = list(
        zip(changes[::2].tolist(), changes[1::2].tolist(), strict=True)
    )
    return [outline[first:last] for first, last in pairs if last - first >= 2]


# Hollows


def find_hollows(site: Site, criteria: PondCriteria) -> Iterator[Pond]:
    """Fill natural hollows to the level where they spill, and deepen them if needed."""
    filled = site.drainage.filled_m
    hollow = np.flatnonzero(filled - site.ground_m > 0.05)
    # The cells of one hollow share exactly one level, but so can hollows that are far apart.
    pieces = np.zeros(filled.shape, dtype=np.int32)
    ndimage.label(filled > site.ground_m, np.ones((3, 3)), output=pieces)
    keys = np.stack((filled.ravel()[hollow], pieces.ravel()[hollow]))
    unique, groups, counts = np.unique(keys, axis=1, return_inverse=True, return_counts=True)
    order = np.argsort(groups, kind="stable")
    ends = np.cumsum(counts)
    for level, count, end in zip(unique[0].tolist(), counts.tolist(), ends.tolist(), strict=True):
        area = count * site.cell_m2
        if count < MIN_POND_CELLS or not criteria.min_area_m2 <= area <= criteria.max_area_m2:
            continue
        cells = np.sort(hollow[order[end - count : end]])
        # Water fills the whole hollow, so it can't stop at the edge of the area.
        if not site.allowed.ravel()[cells].all():
            continue
        footprint = Footprint(cells, inset(site, cells))
        for depth in target_depths(criteria):
            pond = dig(site, criteria, footprint, level, depth, np.zeros(0), PondKind.HOLLOW)
            if pond is not None:
                yield pond


def inset(site: Site, cells: IntArray) -> FloatArray:
    """Estimate how far each cell is from the outside, by peeling off one layer at a time."""
    rows, columns = np.divmod(cells, site.ground_m.shape[1])
    rows, columns = rows - rows.min() + 1, columns - columns.min() + 1
    left = np.zeros((int(rows.max()) + 2, int(columns.max()) + 2), dtype=np.bool_)
    left[rows, columns] = True
    layers = np.zeros(left.shape)
    while left.any():
        layers += left
        inner = left.copy()
        inner[1:-1, 1:-1] &= left[:-2, 1:-1] & left[2:, 1:-1] & left[1:-1, :-2] & left[1:-1, 2:]
        left = inner
    return (layers[rows, columns] - 0.5) * site.cell_m
