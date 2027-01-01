# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import replace
from typing import Any, cast

import numpy as np
import pytest
from psycopg_pool import ConnectionPool
from rasterio.crs import CRS
from shapely.geometry import LineString, Polygon, box
from tarn_data.elevation.areas import Terrain, to_degrees
from tarn_data.elevation.datasets import DatasetId, get_dataset
from tarn_data.elevation.mosaic import AreaTooLargeError, AreaTooSmallError
from tarn_data.elevation.sampling import Grid
from tarn_data.maps import national_map
from tarn_data.maps.kinds import TrackKind
from tarn_data.maps.map_store import MapSource, StoredMap
from tarn_data.maps.national_map import Layer, MapFeatures, fetch_layer
from tarn_data.remote import SourceUnavailableError
from tarn_road_planner import plan as road_plan
from tarn_road_planner.plan import (
    Position,
    RoadArea,
    RoadProblem,
    RoadProblemKind,
    RoadRoute,
    find_route,
    list_tracks,
    merge_tracks,
    pack_features,
    read_area_terrain,
    read_features,
    resize,
    unpack_features,
)
from tarn_road_planner.routing import RoadCriteria, SectionKind

CRITERIA = RoadCriteria(
    width_m=4, max_grade=0.12, max_side_slope=0.6, min_turn_radius_m=12, max_detour=10
)
WEST, NORTH, SIZE = 500_000.0, 4_400_000.0, 100
NOTHING = MapFeatures([], [], [], [], [])


def make_area(features: MapFeatures = NOTHING) -> RoadArea:
    grid = Grid(CRS.from_epsg(32615), (5.0, 0.0, WEST, 0.0, -5.0, NORTH), SIZE, SIZE)
    elevations = np.full((SIZE, SIZE), 100, dtype=np.float32)
    terrain = Terrain(grid, elevations, np.ones(elevations.shape, dtype=np.bool_), ["a"], [])
    outline = Polygon(degrees((0, 0), (500, 0), (500, 500), (0, 500)))
    return RoadArea(outline, terrain, features)


def degrees(*meters: tuple[float, float]) -> list[Position]:
    """Turn meters east and south of the field's corner into degrees."""
    points = np.array([(WEST + east, NORTH - south) for east, south in meters])
    return [(point.longitude, point.latitude) for point in to_degrees(CRS.from_epsg(32615), points)]


def test_the_route_follows_mapped_and_drawn_tracks() -> None:
    mapped = LineString(degrees((50, 100), (250, 100)))
    area = make_area(MapFeatures([(TrackKind.ROAD, mapped)], [], [], [], []))
    drawn = [degrees((250, 100), (450, 100))]
    ends = degrees((50, 100), (450, 100))
    route = find_route(area, ends, drawn, CRITERIA)
    assert isinstance(route, RoadRoute)
    assert [section.kind for section in route.sections] == [SectionKind.ROAD, SectionKind.TRACK]
    assert route.existing_m == pytest.approx(400, rel=0.02)
    assert route.new_m == route.cut_m3 == 0
    first, last = route.points[0], route.points[-1]
    assert (first.longitude, first.latitude) == pytest.approx(ends[0], abs=1e-4)
    assert (last.longitude, last.latitude) == pytest.approx(ends[1], abs=1e-4)
    assert first.elevation_m == 100


def test_overture_tracks_replace_those_of_the_usgs() -> None:
    crs = CRS.from_epsg(32615)
    better = (TrackKind.TRACK, LineString(degrees((100, 100), (300, 100))))
    # The same track 8 m away, which then goes on alone.
    same = (TrackKind.ROAD, LineString(degrees((100, 108), (300, 108), (450, 108))))
    apart = (TrackKind.TRAIL, LineString(degrees((100, 200), (300, 200))))
    merged = merge_tracks(crs, [better], [same, apart])
    assert [kind for kind, _ in merged] == [TrackKind.TRACK, TrackKind.ROAD, TrackKind.TRAIL]
    assert merged[0] == better
    (start, _), *_ = merged[1][1].coords
    assert degrees((300, 0))[0][0] < start < degrees((315, 0))[0][0]
    assert merge_tracks(crs, [], [same]) == [same]


class FakePool:
    @contextmanager
    def connection(self) -> Generator[None]:
        yield None


POOL = cast(ConnectionPool, FakePool())


def test_features_are_clipped_and_can_do_without_overture(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    outline = make_area().outline
    # It leaves the area on both sides.
    trail = LineString(degrees((-200, 100), (700, 100)))
    outside = LineString(degrees((-200, 100), (-100, 100)))
    down: set[MapSource] = set()

    def find(*_: object) -> None:
        return None

    def read(source: MapSource, _: object) -> MapFeatures:
        if source in down:
            raise SourceUnavailableError("down")
        if source is MapSource.USGS:
            return NOTHING
        return replace(NOTHING, tracks=[(TrackKind.TRAIL, trail), (TrackKind.ROAD, outside)])

    monkeypatch.setattr(road_plan, "find_map", find)
    monkeypatch.setattr(road_plan, "read_online", read)
    maps = read_features(POOL, outline)
    assert MapSource.OVERTURE in maps.mapped
    assert {tile.source for tile in maps.missing_tiles} == set(MapSource)
    [track] = list_tracks(maps.features.tracks)
    assert track.kind == TrackKind.TRAIL
    west, _, east, _ = outline.bounds
    assert track.points[0].longitude == pytest.approx(west, abs=1e-4)
    assert track.points[-1].longitude == pytest.approx(east, abs=1e-4)

    down.add(MapSource.OVERTURE)
    maps = read_features(POOL, outline)
    assert (maps.features, MapSource.OVERTURE in maps.mapped) == (NOTHING, False)
    down.add(MapSource.USGS)
    with pytest.raises(SourceUnavailableError):
        read_features(POOL, outline)


def test_stored_maps_come_first_unless_they_are_old(monkeypatch: pytest.MonkeyPatch) -> None:
    lake = box(-93, 39, -92.9, 39.1)
    stored = StoredMap(replace(NOTHING, open_water=[lake]), is_old=False)
    online: list[MapSource] = []

    def find(*_: object) -> StoredMap:
        return stored

    def read(source: MapSource, _: object) -> MapFeatures:
        online.append(source)
        raise SourceUnavailableError("down")

    monkeypatch.setattr(road_plan, "find_map", find)
    monkeypatch.setattr(road_plan, "read_online", read)
    outline = make_area().outline
    maps = read_features(POOL, outline)
    assert maps.features.open_water == [lake]
    assert not online and not maps.missing_tiles

    # An old one is still better than none.
    stored = replace(stored, is_old=True)
    maps = read_features(POOL, outline)
    assert maps.features.open_water == [lake]
    assert set(online) == {tile.source for tile in maps.missing_tiles} == set(MapSource)


def test_features_survive_storage() -> None:
    line, lake = LineString(degrees((0, 0), (9, 9))), box(-93, 39, -92.9, 39.1)
    features = MapFeatures([(TrackKind.TRACK, line)], [], [line], [lake], [])
    assert unpack_features(pack_features(features)) == features


def test_plans_use_larger_cells_in_large_areas() -> None:
    area = make_area()
    assert resize(area, CRITERIA) is area.terrain
    wide = replace(CRITERIA, min_turn_radius_m=50)
    larger = resize(area, wide)
    assert larger.cell_m == pytest.approx(50 / 4.4)
    assert larger.inside.sum() * larger.cell_m**2 == pytest.approx(250_000, rel=0.03)
    assert np.nanmax(larger.elevations_m) == 100


def test_mapped_water_lines_up_with_the_terrain() -> None:
    lake = box(*degrees((200, 400))[0], *degrees((300, 50))[0])
    stream = LineString(degrees((250, 0), (250, 60)))
    area = make_area(MapFeatures([], [], [stream], [lake], []))
    route = find_route(area, degrees((50, 100), (450, 100)), [], CRITERIA)
    assert isinstance(route, RoadRoute)
    _, south = degrees((250, 50))[0]
    middle = min(route.points, key=lambda point: abs(point.longitude - lake.centroid.x))
    assert middle.latitude > south
    assert len(route.crossings) == 1
    assert route.crossings[0].longitude == pytest.approx(lake.centroid.x, abs=1e-4)


def test_problems_are_explained() -> None:
    lake = box(*degrees((200, 500))[0], *degrees((300, 0))[0])
    area = make_area(MapFeatures([], [], [], [lake], []))
    problem = find_route(area, degrees((50, 100), (250, 250)), [], CRITERIA)
    assert problem == RoadProblem(RoadProblemKind.BLOCKED_WAYPOINT, waypoint=2)
    problem = find_route(area, degrees((50, 100), (450, 100)), [], CRITERIA)
    assert isinstance(problem, RoadProblem)
    assert problem.kind == RoadProblemKind.NO_ROUTE
    assert problem.relief is not None and problem.relief.is_barrier
    problem = find_route(area, degrees((51, 102), (53, 103)), [], CRITERIA)
    assert problem == RoadProblem(RoadProblemKind.SAME_PLACE)


def test_areas_too_small_or_too_large() -> None:
    pool, dataset = cast(ConnectionPool, None), get_dataset(DatasetId.LIDAR_1M)
    with pytest.raises(AreaTooSmallError):
        read_area_terrain(pool, dataset, box(-96, 39, -95.9999, 39.0001))
    with pytest.raises(AreaTooLargeError):
        read_area_terrain(pool, dataset, box(-96, 39, -95.8, 39.2))
    # Only 16 km², but the rectangle around it is over 600.
    strip = LineString([(-96, 39), (-95.7, 39.25)]).buffer(0.0025)
    with pytest.raises(AreaTooLargeError):
        read_area_terrain(pool, dataset, cast(Polygon, strip))


def test_long_layers_are_read_page_by_page(monkeypatch: pytest.MonkeyPatch) -> None:
    point = {"geometry": {"type": "Point", "coordinates": [1, 2]}}
    offsets: list[str] = []

    def fetch(_: str, params: dict[str, str]) -> dict[str, Any]:
        offsets.append(params["resultOffset"])
        if params["resultOffset"] == "0":
            return {"features": [point, {"geometry": None}], "exceededTransferLimit": True}
        return {"features": [point]}

    monkeypatch.setattr(national_map, "fetch_page", fetch)
    assert len(fetch_layer(Layer("url"), (0, 0, 1, 1))) == 2
    assert offsets == ["0", "2"]
