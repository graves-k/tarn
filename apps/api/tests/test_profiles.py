import numpy as np
import pytest
from fastapi.testclient import TestClient
from tarn_api import profiles
from tarn_api.main import app
from tarn_stac.elevation import Elevations, FloatArray, SourceUnavailableError
from tarn_terrain.datasets import Dataset

client = TestClient(app)
REQUEST = {"wkt": "LINESTRING(-105.3 39.9, -105.2 39.9)", "dataset": "nasadem"}


def test_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    def read(dataset: Dataset, longitudes: FloatArray, latitudes: FloatArray) -> Elevations:
        values = np.linspace(1000, 1100, len(longitudes))
        values[1] = np.nan
        return Elevations(values, ["tile"])

    monkeypatch.setattr(profiles, "read_elevations", read)
    response = client.post("/api/profiles", json=REQUEST | {"spacing_m": 1000})
    assert response.status_code == 200
    profile = response.json()
    assert len(profile["points"]) == 10
    assert profile["points"][1]["elevation_m"] is None
    assert profile["statistics"]["ascent_m"] == pytest.approx(100)
    assert profile["statistics"]["coverage_percent"] == 90
    assert profile["sources"] == ["tile"]


def test_no_data(monkeypatch: pytest.MonkeyPatch) -> None:
    def read(dataset: Dataset, longitudes: FloatArray, latitudes: FloatArray) -> Elevations:
        return Elevations(np.full(len(longitudes), np.nan), [])

    monkeypatch.setattr(profiles, "read_elevations", read)
    assert client.post("/api/profiles", json=REQUEST).status_code == 404


def test_source_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    def read(dataset: Dataset, longitudes: FloatArray, latitudes: FloatArray) -> Elevations:
        raise SourceUnavailableError

    monkeypatch.setattr(profiles, "read_elevations", read)
    assert client.post("/api/profiles", json=REQUEST).status_code == 502


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"wkt": "POINT(-105 40)"}, 422),
        ({"wkt": "LINESTRING(179 0, -179 0)"}, 422),
        ({"dataset": "unknown"}, 422),
        ({"spacing_m": 0}, 422),
        ({"spacing_m": 0.1}, 400),
    ],
)
def test_bad_requests(change: dict[str, object], status: int) -> None:
    assert client.post("/api/profiles", json=REQUEST | change).status_code == status
