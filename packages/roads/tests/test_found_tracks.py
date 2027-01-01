# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false
from typing import cast

import numpy as np
import pytest
from numpy.typing import NDArray
from psycopg_pool import ConnectionPool
from rasterio.crs import CRS
from shapely.geometry import LineString, Point, Polygon
from tarn_data.elevation.areas import Terrain, project
from tarn_data.elevation.sampling import Grid
from tarn_data.maps.kinds import TrackKind
from tarn_data.maps.map_store import MapSource
from tarn_road_planner import found_tracks
from tarn_road_planner.found_tracks import combine, convert, move_lines, scan_area
from tarn_road_planner.plan import WGS84, TypedLines

UTM = CRS.from_epsg(32615)
WEST, SOUTH = 500_000.0, 4_400_000.0
BOUNDS = (WEST - 50, SOUTH - 50, WEST + 1050, SOUTH + 1050)
NO_POOL = cast(ConnectionPool, None)


def line(*meters: tuple[float, float]) -> LineString:
    return LineString([(WEST + east, SOUTH + north) for east, north in meters])


def degrees(*meters: tuple[float, float]) -> LineString:
    return convert([line(*meters)], UTM, WGS84)[0]


AREA = Polygon(degrees((0, 0), (1000, 0), (1000, 1000), (0, 1000)).coords)


def test_lines_move_onto_finds_and_still_meet() -> None:
    main = line((0, 500), (500, 500), (1000, 500))
    branch = line((500, 500), (500, 900))  # Starts in the middle of the main road.
    onward = line((1000, 500), (1000, 100))  # Starts at its end.
    found = [line((0, 525), (1000, 525)), line((515, 525), (515, 900))]
    (moved, moved_branch, moved_onward), distances = move_lines(
        [main, branch, onward], found, BOUNDS, 40
    )
    assert moved.distance(Point(WEST + 300, SOUTH + 525)) < 6
    assert moved_branch.distance(Point(WEST + 515, SOUTH + 800)) < 6
    assert Point(moved_branch.coords[0]).distance(moved) < 2
    assert moved_onward.coords[0] == pytest.approx(moved.coords[-1], abs=0.01)
    # Nothing was found beside the rest of it.
    assert moved_onward.coords[-1] == pytest.approx((WEST + 1000, SOUTH + 100))
    assert distances[0] == pytest.approx(22, abs=3)


def test_finds_fill_gaps_but_not_twice() -> None:
    road = degrees((0, 500), (1000, 500))
    finds = [
        degrees((0, 530), (1000, 530)),  # The same road, where it really is.
        degrees((300, 530), (300, 900)),  # On no map.
        degrees((0, 110), (1000, 110)),  # A railway.
    ]
    railway = degrees((0, 100), (1000, 100))
    mapped: dict[MapSource, TypedLines] = {
        MapSource.USGS: [(TrackKind.ROAD, road)],
        MapSource.OVERTURE: [],
    }
    result = combine(AREA, mapped, [railway], finds)
    assert [kind for kind, _ in result.tracks] == [TrackKind.ROAD, TrackKind.FOUND]
    moved, trail = convert([track for _, track in result.tracks], WGS84, UTM)
    assert moved.distance(Point(WEST + 700, SOUTH + 530)) < 6
    # Close enough for the planner to join them.
    assert trail.distance(moved) < 15
    assert trail.length == pytest.approx(360, abs=10)
    assert result.found_m == pytest.approx(360, abs=10)
    assert (result.moved_lines, result.furthest_move_m) == (1, pytest.approx(27, abs=3))


def test_blocks_join_without_gaps(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fake model sees a diagonal track, and the area takes several blocks."""

    def read(*args: object) -> Terrain:
        west, south, east, north = cast(Polygon, args[3]).bounds
        height, width = round(north - south), round(east - west)
        rows, columns = np.mgrid[:height, :width]
        offset = (west + columns - WEST) - (north - rows - SOUTH)
        grid = Grid(UTM, (1.0, 0.0, west, 0.0, -1.0, north), width, height)
        inside = np.ones((height, width), dtype=np.bool_)
        return Terrain(grid, offset.astype(np.float32), inside, ["a"], [])

    def find(elevations: NDArray[np.float32]) -> NDArray[np.float32]:
        return (np.abs(elevations) <= 3).astype(np.float32)

    monkeypatch.setattr(found_tracks, "BLOCK_M", 600)
    monkeypatch.setattr(found_tracks, "read_cells", read)
    monkeypatch.setattr(found_tracks, "find_likeness", find)
    scan = scan_area(NO_POOL, AREA)
    assert scan is not None
    assert scan.item_ids == ["a"]
    assert scan.coverage == pytest.approx(1, abs=0.005)
    [track] = convert(scan.lines, WGS84, UTM)
    assert track.hausdorff_distance(line((-50, -50), (1050, 1050))) < 30
    assert track.distance(Point(WEST + 600, SOUTH + 600)) < 2
    assert project(AREA, WGS84, UTM).buffer(51).covers(track)


def test_coverage_is_the_share_with_lidar(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the western 300 m of the area have lidar."""

    def read(*args: object) -> Terrain | None:
        west, south, east, north = cast(Polygon, args[3]).bounds
        if west > WEST + 300:
            return None
        shape = round(north - south), round(east - west)
        elevations = np.zeros(shape, dtype=np.float32)
        elevations[:, max(0, round(WEST + 300 - west)) :] = np.nan
        grid = Grid(UTM, (1.0, 0.0, west, 0.0, -1.0, north), shape[1], shape[0])
        return Terrain(grid, elevations, np.ones(shape, dtype=np.bool_), ["a"], [])

    def find(elevations: NDArray[np.float32]) -> NDArray[np.float32]:
        return np.zeros_like(elevations)

    monkeypatch.setattr(found_tracks, "BLOCK_M", 600)
    monkeypatch.setattr(found_tracks, "read_cells", read)
    monkeypatch.setattr(found_tracks, "find_likeness", find)
    scan = scan_area(NO_POOL, AREA)
    assert scan is not None
    assert scan.coverage == pytest.approx(0.3, abs=0.005)


def test_no_lidar(monkeypatch: pytest.MonkeyPatch) -> None:
    def read(*_: object) -> None:
        return None

    monkeypatch.setattr(found_tracks, "read_cells", read)
    assert scan_area(NO_POOL, AREA) is None
