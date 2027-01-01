from collections.abc import Generator
from contextlib import contextmanager
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from shapely.geometry import Polygon
from tarn_api import roads
from tarn_api.database import get_pool
from tarn_api.main import app
from tarn_data.elevation.mosaic import AreaTooLargeError, AreaTooSmallError

client = TestClient(app)
app.dependency_overrides[get_pool] = lambda: None
AREA: dict[str, object] = {
    "wkt": "POLYGON((-96.6 38.9, -96.58 38.9, -96.58 38.915, -96.6 38.9))",
    "dataset": "3dep-1m",
}
PLAN: dict[str, object] = {
    "area_id": "00000000-0000-0000-0000-000000000000",
    "wkt": "LINESTRING(-96.59 38.901, -96.581 38.91)",
}


class FakePool:
    @contextmanager
    def connection(self) -> Generator[None]:
        yield None


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> Generator[list[UUID]]:
    """Plans that were handed to the worker."""
    plans: list[UUID] = []

    def save(*_: object) -> UUID:
        return UUID(int=7)

    monkeypatch.setattr(roads, "save_plan", save)
    monkeypatch.setattr(roads, "enqueue_plan", plans.append)
    app.dependency_overrides[get_pool] = FakePool
    yield plans
    app.dependency_overrides[get_pool] = lambda: None


def test_no_data(monkeypatch: pytest.MonkeyPatch) -> None:
    def read(*_: object) -> None:
        return None

    monkeypatch.setattr(roads, "read_area_terrain", read)
    response = client.post("/api/road-areas", json=AREA)
    assert response.status_code == 404
    assert "or USGS 3DEP seamless (10 m)" in response.json()["detail"]


@pytest.mark.parametrize(
    ("error", "word"), [(AreaTooLargeError(1e9), "smaller"), (AreaTooSmallError(), "larger")]
)
def test_bad_areas(monkeypatch: pytest.MonkeyPatch, error: Exception, word: str) -> None:
    def read(*_: object) -> None:
        raise error

    monkeypatch.setattr(roads, "read_area_terrain", read)
    response = client.post("/api/road-areas", json=AREA)
    assert response.status_code == 400
    assert word in response.json()["detail"]


def test_waypoints_must_be_in_the_area(
    monkeypatch: pytest.MonkeyPatch, started: list[UUID]
) -> None:
    outline: Polygon | None = Polygon(
        [(-96.6, 38.9), (-96.58, 38.9), (-96.58, 38.915), (-96.6, 38.915)]
    )

    def use(*_: object) -> Polygon | None:
        return outline

    monkeypatch.setattr(roads, "use_area", use)
    outside = PLAN | {"wkt": "LINESTRING(-96.59 38.901, -96.57 38.91)"}
    response = client.post("/api/road-plans", json=outside)
    assert response.status_code == 400
    assert "Waypoint 2 is outside" in response.json()["detail"]
    assert not started

    response = client.post("/api/road-plans", json=PLAN)
    assert response.json() == {"id": str(UUID(int=7))}
    assert started == [UUID(int=7)]

    outline = None
    assert client.post("/api/road-plans", json=PLAN).status_code == 404


@pytest.mark.parametrize("change", [{"dataset": "nasadem"}, {"wkt": "LINESTRING(0 0, 1 1)"}])
def test_bad_area_requests(change: dict[str, object]) -> None:
    assert client.post("/api/road-areas", json=AREA | change).status_code == 422


@pytest.mark.parametrize(
    "change",
    [
        {"area_id": "nope"},
        {"wkt": "POINT(0 0)"},
        {"wkt": f"LINESTRING({', '.join(f'{i / 1000} 39' for i in range(21))})"},
        {"max_grade_percent": 0},
        {"max_side_slope_percent": 90},
        {"tracks": ["POLYGON((0 0, 1 0, 1 1, 0 0))"]},
    ],
)
def test_bad_plan_requests(change: dict[str, object]) -> None:
    assert client.post("/api/road-plans", json=PLAN | change).status_code == 422


def test_a_search_for_tracks_starts_once(monkeypatch: pytest.MonkeyPatch) -> None:
    searches: list[UUID] = []
    answers = iter([True, False])

    def start(*_: object) -> bool:
        return next(answers)

    def get(*_: object) -> roads.FoundTracks:
        return roads.FoundTracks(
            status="searching",
            tracks=[],
            found_m=0,
            moved_lines=0,
            furthest_move_m=0,
            lidar_percent=0,
        )

    monkeypatch.setattr(roads, "start_search", start)
    monkeypatch.setattr(roads, "enqueue_find_tracks", searches.append)
    monkeypatch.setattr(roads, "get_found_tracks", get)
    monkeypatch.setitem(app.dependency_overrides, get_pool, FakePool)
    for _ in range(2):
        response = client.post(f"/api/road-areas/{UUID(int=3)}/found-tracks")
        assert response.json()["status"] == "searching"
    assert searches == [UUID(int=3)]
