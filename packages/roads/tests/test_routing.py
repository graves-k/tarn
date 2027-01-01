import math

import numpy as np
import pytest
from numpy.typing import NDArray
from tarn_data.maps.kinds import TrackKind
from tarn_road_planner.routing import (
    HEADINGS,
    BlockedWaypointError,
    Build,
    Limit,
    NoRouteError,
    Relief,
    RoadCriteria,
    RoadPlan,
    SectionKind,
    Surroundings,
    Track,
    choose_cell_m,
    cross_section,
    find_steep_stretches,
    level,
    plan_road,
)

CELL_M = 5.0
CRITERIA = RoadCriteria(
    width_m=4, max_grade=0.12, max_side_slope=0.5, min_turn_radius_m=12, max_detour=10
)

type FloatArray = NDArray[np.float64]


def flat(height: int = 80, width: int = 80) -> FloatArray:
    return np.full((height, width), 100.0)


def mask(shape: tuple[int, ...], *parts: tuple[slice, slice]) -> NDArray[np.bool_]:
    result = np.zeros(shape, dtype=np.bool_)
    for part in parts:
        result[part] = True
    return result


def plan(
    elevations: FloatArray,
    waypoints: list[tuple[float, float]],
    *,
    tracks: list[Track] | None = None,
    blocked: NDArray[np.bool_] | None = None,
    streams: NDArray[np.bool_] | None = None,
    criteria: RoadCriteria = CRITERIA,
) -> RoadPlan:
    empty = mask(elevations.shape)
    return plan_road(
        elevations,
        ~empty,
        CELL_M,
        np.array(waypoints, dtype=np.float64),
        Surroundings(
            tracks or [],
            empty if blocked is None else blocked,
            empty if streams is None else streams,
            empty,
        ),
        criteria,
    )


def length_of(road: RoadPlan, *kinds: SectionKind) -> float:
    return sum(section.length_m for section in road.sections if section.kind in kinds)


def tightest_radius_m(road: RoadPlan) -> float:
    """From the turn over each stretch about 10 m long."""
    down, right = np.gradient(road.points[:, 0]), np.gradient(road.points[:, 1])
    turns = np.unwrap(np.arctan2(down, right))
    reach = 2
    turned = np.abs(turns[2 * reach :] - turns[: -2 * reach])
    lengths = road.distances_m[2 * reach :] - road.distances_m[: -2 * reach]
    return float(np.min(lengths / np.maximum(turned, 1e-9)))


def test_level_ground_gets_a_straight_road() -> None:
    road = plan(flat(), [(40, 10), (40, 70)])
    assert road.distances_m[-1] == pytest.approx(300, rel=0.01)
    assert [section.build for section in road.sections] == [Build.LEVEL]
    assert not road.crossings
    assert not road.switchbacks_m


def test_a_steep_hill_gets_a_longer_road_with_switchbacks() -> None:
    rows, _ = np.mgrid[0:100, 0:60]
    elevations = 100 + rows * CELL_M * 0.3
    road = plan(elevations, [(10, 30), (90, 30)])
    # It climbs 120 m, which takes a kilometer at 12%.
    assert road.distances_m[-1] > 950
    assert road.switchbacks_m
    assert road.steep_stretches
    assert np.abs(road.grades).max() <= 0.121
    assert tightest_radius_m(road) > 10
    assert Build.CUT_AND_FILL in {section.build for section in road.sections}
    assert sum(section.cut_m3 for section in road.sections) > 0


def test_steep_stretches_get_water_bars_from_the_top() -> None:
    distances = np.arange(0, 601, 1.0)
    grades = np.full(601, 0.05)
    grades[100:200] = 0.12
    grades[220:250] = 0.18  # Too close to the last one to be apart.
    grades[250:300] = -0.25  # Over the top, so its upper end is the start.
    grades[400:410] = 0.2  # Only a bump.
    grades[500:] = 0.3  # Paved.
    unpaved = distances < 500
    climb, descent = find_steep_stretches(distances, grades, unpaved)
    assert (climb.start_m, climb.length_m, climb.top_m) == (100, 149, 249)
    assert (climb.spacing_m, climb.firm_spacing_m) == (15, 35)
    assert (descent.start_m, descent.top_m, descent.spacing_m) == (250, 250, 12)
    # Right at a limit, rounding errors make no difference.
    for error in (-1e-12, 0, 1e-12):
        assert not find_steep_stretches(distances, np.full(601, 0.1 + error), unpaved)
        [stretch] = find_steep_stretches(distances, np.full(601, 0.15 + error), unpaved)
        assert stretch.firm_spacing_m == 45


def test_existing_roads_are_worth_a_detour() -> None:
    line = np.array([(40.0, 10.0), (10.0, 10.0), (10.0, 70.0), (40.0, 70.0)])
    tracks = [Track(TrackKind.ROAD, line)]
    road = plan(flat(), [(40, 10), (40, 70)], tracks=tracks)
    assert length_of(road, SectionKind.ROAD) == pytest.approx(600, rel=0.02)
    assert length_of(road, SectionKind.NEW) == 0

    reluctant = RoadCriteria(4, 0.12, 0.5, 12, max_detour=1)
    road = plan(flat(), [(40, 10), (40, 70)], tracks=tracks, criteria=reluctant)
    assert road.distances_m[-1] < 350


def test_separate_tracks_are_joined_by_new_road() -> None:
    tracks = [
        Track(TrackKind.TRACK, np.array([(40.0, 5.0), (40.0, 30.0)])),
        Track(TrackKind.ROAD, np.array([(40.0, 50.0), (40.0, 75.0)])),
    ]
    road = plan(flat(), [(40, 5), (40, 75)], tracks=tracks)
    kinds = [section.kind for section in road.sections]
    assert kinds == [SectionKind.TRACK, SectionKind.NEW, SectionKind.ROAD]
    assert length_of(road, SectionKind.NEW) == pytest.approx(100, abs=15)


def test_a_track_that_bends_and_meets_others_stays_one_section() -> None:
    bend = Track(TrackKind.TRACK, np.array([(40.0, 5.0), (31.3, 30.7), (44.2, 52.1), (40.0, 75.0)]))
    crossing = Track(TrackKind.ROAD, np.array([(10.0, 40.0), (70.0, 41.0)]))
    road = plan(flat(), [(40, 5), (40, 75)], tracks=[bend, crossing])
    assert [section.kind for section in road.sections] == [SectionKind.TRACK]


@pytest.mark.parametrize("kind", [TrackKind.TRAIL, TrackKind.FOUND])
def test_trails_are_widened_unless_too_steep(kind: TrackKind) -> None:
    line = np.array([(40.0, 10.0), (40.0, 70.0)])
    road = plan(flat(), [(40, 10), (40, 70)], tracks=[Track(kind, line)])
    assert length_of(road, SectionKind(kind.value)) == pytest.approx(300, rel=0.02)

    _, columns = np.mgrid[0:80, 0:80]
    steep = 100 + columns * CELL_M * 0.25
    road = plan(steep, [(40, 10), (40, 70)], tracks=[Track(kind, line)])
    assert length_of(road, SectionKind(kind.value)) == 0


def test_lakes_are_avoided() -> None:
    lake = mask((80, 80), (slice(20, 80), slice(35, 45)))
    road = plan(flat(), [(40, 10), (40, 70)], blocked=lake)
    rows, columns = np.rint(road.points).astype(int).T
    assert not lake[rows, columns].any()
    assert road.distances_m[-1] > 330


def test_streams_are_crossed_once() -> None:
    streams = mask((80, 80), (slice(None), slice(40, 41)))
    road = plan(flat(), [(20, 38), (60, 42)], streams=streams)
    assert [crossing.is_mapped for crossing in road.crossings] == [True]


def test_the_road_goes_on_instead_of_doubling_back() -> None:
    waypoints = [(40.0, 10.0), (40.0, 40.0), (60.0, 15.0)]
    road = plan(flat(), waypoints)
    # Going back over the first leg would save a little, which isn't worth it.
    assert length_of(road, SectionKind.REPEAT) < 10


def test_going_on_does_not_turn_around_on_a_track() -> None:
    # A track ends 150 m before the road, which also leads there the long way around.
    track = Track(TrackKind.TRACK, np.array([(10.0, 10.0), (40.0, 10.0)]))
    around = np.array([(10.0, 10.0), (10.0, 40.0), (70.0, 40.0), (70.0, 10.0)])
    waypoints = [(10.0, 12.0), (40.0, 10.0), (70.0, 12.0)]
    road = plan(flat(), waypoints, tracks=[track, Track(TrackKind.ROAD, around)])
    assert road.distances_m[-1] == pytest.approx(310, abs=20)


def test_a_spur_is_built_only_once() -> None:
    main = Track(TrackKind.ROAD, np.array([(70.0, 0.0), (70.0, 79.0)]))
    road = plan(flat(), [(70, 5), (30, 40), (70, 75)], tracks=[main])
    new = length_of(road, SectionKind.NEW)
    assert new == pytest.approx(200, abs=30)
    assert length_of(road, SectionKind.REPEAT) == pytest.approx(new, abs=20)


@pytest.mark.parametrize("height_m", [8, 14, 20])
def test_the_way_back_over_hills_needs_no_new_road(height_m: float) -> None:
    rows, columns = np.mgrid[0:90, 0:90]
    hills = 100 + height_m * np.sin(rows / 9) * np.cos(columns / 11)
    road = plan(hills, [(15, 15), (75, 70), (15, 15)])
    new = length_of(road, SectionKind.NEW)
    assert length_of(road, SectionKind.REPEAT) == pytest.approx(new, rel=0.05)


def test_a_cliff_with_no_way_around_says_which_limit_to_change() -> None:
    _, columns = np.mgrid[0:60, 0:80]
    # A long slope at 16%, in a corridor too narrow to zigzag.
    elevations = 100 + columns * CELL_M * 0.16
    walls = mask((60, 80), (slice(0, 29), slice(None)), (slice(32, 60), slice(None)))
    with pytest.raises(NoRouteError) as raised:
        plan(elevations, [(30, 5), (30, 40), (30, 75)], blocked=walls)
    assert raised.value.leg == 0
    assert raised.value.relief == Relief([Limit.GRADE], is_together=False, is_barrier=True)


def test_a_river_with_no_bridge_is_a_barrier() -> None:
    river = mask((80, 80), (slice(None), slice(38, 42)))
    with pytest.raises(NoRouteError) as raised:
        plan(flat(), [(40, 10), (40, 70)], blocked=river)
    assert raised.value.relief == Relief([], is_together=False, is_barrier=True)

    bridge = Track(TrackKind.ROAD, np.array([(60.0, 30.0), (60.0, 50.0)]))
    road = plan(flat(), [(40, 10), (40, 70)], blocked=river, tracks=[bridge])
    assert length_of(road, SectionKind.ROAD) > 20


def test_waypoints_in_water_are_blocked() -> None:
    lake = mask((80, 80), (slice(20, 60), slice(20, 60)))
    with pytest.raises(BlockedWaypointError) as raised:
        plan(flat(), [(40, 5), (40, 40)], blocked=lake)
    assert raised.value.index == 1


def test_missing_terrain_is_avoided() -> None:
    elevations = flat()
    elevations[20:, 35:45] = np.nan
    road = plan(elevations, [(40, 10), (40, 70)])
    assert not np.isnan(road.elevations_m).any()


def test_a_gully_is_filled_to_keep_the_grade() -> None:
    elevations = flat()
    elevations[:, 40] -= 2.5
    road = plan(elevations, [(40, 10), (40, 70)])
    assert np.abs(road.grades).max() <= 0.121
    assert sum(section.fill_m3 for section in road.sections) > 0


def test_cut_and_fill_balance_on_a_gentle_hillside() -> None:
    cut, fill = cross_section(np.array([0.0, 0.2]), np.zeros(2), 4)
    assert cut[0] == fill[0] == 0
    # A triangle 2 m wide and 0.4 m high on each side, and the banks beyond it.
    assert cut[1] == pytest.approx(0.4 + 0.4**2 / 2 / 0.8)
    assert fill[1] == pytest.approx(0.4 + 0.4**2 * 1.5 / 2 / 0.7)


def test_steep_hillsides_are_cut_the_whole_width() -> None:
    cut, fill = cross_section(np.array([0.6]), np.zeros(1), 4)
    assert fill[0] == 0
    # A bank 2.4 m high at the inner edge.
    assert cut[0] == pytest.approx(4 * 2.4 / 2 + 2.4**2 / 2 / 0.4)


def test_leveling_keeps_to_the_grade() -> None:
    distances = np.arange(0, 100, 2.0)
    bumpy = np.where((distances > 40) & (distances < 60), 3.0, 0.0)
    road = level(distances, bumpy, 0.1)
    assert np.abs(np.diff(road) / 2).max() <= 0.1 + 1e-9
    gentle = distances * 0.05
    np.testing.assert_allclose(level(distances, gentle, 0.1), gentle)


def test_leveling_meets_existing_road_at_its_height() -> None:
    distances = np.arange(0, 100, 2.0)
    bank = np.where(distances < 6, 3.0, 0.0)
    assert level(distances, bank, 0.1)[0] < 2
    road = level(distances, bank, 0.1, keeps_start=True, keeps_end=True)
    assert (road[0], road[-1]) == (3, 0)
    assert np.abs(np.diff(road) / 2).max() <= 0.1 + 1e-9
    # Too high for the limit, so steeper, but without a step.
    steep = np.linspace(0, 20, len(distances))
    road = level(distances, steep, 0.1, keeps_start=True, keeps_end=True)
    np.testing.assert_allclose(road, steep)


def test_headings_go_around_clockwise() -> None:
    angles = [math.degrees(math.atan2(row, column)) % 360 for row, column in HEADINGS]
    assert angles == sorted(angles)
    assert np.diff(angles).max() < 14.1
    half = len(HEADINGS) // 2
    for (row, column), opposite in zip(HEADINGS[:half], HEADINGS[half:], strict=True):
        assert opposite == (-row, -column)


def test_cells_grow_with_the_area_and_the_radius() -> None:
    small = choose_cell_m(500_000, 1, 12)
    large = choose_cell_m(10_000_000, 1, 12)
    assert small is not None and large is not None
    assert small == pytest.approx(12 / 4.4)
    assert small < large < 20
    assert choose_cell_m(500_000, 10, 12) == 10
    assert choose_cell_m(10_000_000_000, 1, 12) is None


def test_an_area_that_fits_tight_turns_fits_any() -> None:
    """Areas are checked with the tightest turns when they load, and planned with others later."""
    for area_m2 in (28e6, 29e6, 29.9e6):
        stored_m = math.sqrt(area_m2 / 4e6)
        assert choose_cell_m(area_m2, stored_m, 3) is not None
        for radius_m in range(3, 51):
            assert choose_cell_m(area_m2, stored_m, radius_m) is not None
