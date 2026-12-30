import pytest
from fastapi.testclient import TestClient
from tarn_api import ponds
from tarn_api.database import get_pool
from tarn_api.main import app
from tarn_stac.mosaic import AreaTooLargeError

client = TestClient(app)
app.dependency_overrides[get_pool] = lambda: None
REQUEST = {
    "wkt": "POLYGON((-105.3 39.9, -105.2 39.9, -105.2 40, -105.3 39.9))",
    "dataset": "3dep-seamless",
}


def test_no_data(monkeypatch: pytest.MonkeyPatch) -> None:
    def read(*_: object) -> None:
        return None

    monkeypatch.setattr(ponds, "read_terrain", read)
    response = client.post(
        "/api/pond-searches", json=REQUEST | {"dataset": "3dep-lidar-dtm-native"}
    )
    assert response.status_code == 404
    assert "or USGS 3DEP seamless (10 m)" in response.json()["detail"]


def test_too_large(monkeypatch: pytest.MonkeyPatch) -> None:
    def read(*_: object) -> None:
        raise AreaTooLargeError(80e6)

    monkeypatch.setattr(ponds, "read_terrain", read)
    response = client.post("/api/pond-searches", json=REQUEST)
    assert response.status_code == 400
    assert "smaller" in response.json()["detail"]


@pytest.mark.parametrize(
    "change",
    [
        {"dataset": "nasadem"},
        {"min_area_m2": 500, "max_area_m2": 400},
        {"min_depth_m": 2, "max_depth_m": 1},
        {"max_dam_height_m": 4.5},
        {"rainfall_mm": 0},
        {"wkt": "LINESTRING(0 0, 1 1)"},
    ],
)
def test_bad_requests(change: dict[str, object]) -> None:
    assert client.post("/api/pond-searches", json=REQUEST | change).status_code == 422
