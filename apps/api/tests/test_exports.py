import pytest
from fastapi.testclient import TestClient
from tarn_api import exports
from tarn_api.database import get_pool
from tarn_api.main import app
from tarn_data.elevation.mosaic import AreaTooLargeError

client = TestClient(app)
app.dependency_overrides[get_pool] = lambda: None
REQUEST = {
    "wkt": "POLYGON((-105.3 39.9, -105.2 39.9, -105.2 40, -105.3 39.9))",
    "dataset": "nasadem",
}


def test_no_data(monkeypatch: pytest.MonkeyPatch) -> None:
    def build(*_: object) -> None:
        return None

    monkeypatch.setattr(exports, "build_mosaic", build)
    assert client.post("/api/exports", json=REQUEST).status_code == 404


def test_too_large(monkeypatch: pytest.MonkeyPatch) -> None:
    def build(*_: object) -> None:
        raise AreaTooLargeError(80e6)

    monkeypatch.setattr(exports, "build_mosaic", build)
    response = client.post("/api/exports", json=REQUEST)
    assert response.status_code == 400
    assert "80 million pixels" in response.json()["detail"]


@pytest.mark.parametrize(
    "wkt", ["LINESTRING(0 0, 1 1)", "POLYGON((0 0, 1 1, 1 0, 0 1, 0 0))", "nonsense"]
)
def test_bad_areas(wkt: str) -> None:
    assert client.post("/api/exports", json=REQUEST | {"wkt": wkt}).status_code == 422
