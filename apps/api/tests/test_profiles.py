import numpy as np
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import ConnectionPool, PoolTimeout
from tarn_api import profiles, terrain_data
from tarn_api.database import get_pool
from tarn_api.main import app
from tarn_data.elevation.datasets import Dataset, DatasetId
from tarn_data.elevation.paths import Elevations
from tarn_data.elevation.sampling import FloatArray
from tarn_data.remote import SourceUnavailableError

client = TestClient(app)
app.dependency_overrides[get_pool] = lambda: None
REQUEST = {"wkt": "LINESTRING(-105.3 39.9, -105.2 39.9)", "dataset": "nasadem"}


def test_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    def read(
        pool: ConnectionPool, dataset: Dataset, longitudes: FloatArray, latitudes: FloatArray
    ) -> Elevations:
        values = np.linspace(1000, 1100, len(longitudes))
        values[1] = np.nan
        return Elevations(values, ["stored", "remote"], ["remote"])

    loads: list[tuple[DatasetId, str]] = []

    def enqueue(dataset_id: DatasetId, item_id: str) -> None:
        loads.append((dataset_id, item_id))

    monkeypatch.setattr(profiles, "read_elevations", read)
    monkeypatch.setattr(terrain_data, "enqueue_load", enqueue)
    response = client.post("/api/profiles", json=REQUEST | {"spacing_m": 1000})
    assert response.status_code == 200
    profile = response.json()
    assert len(profile["points"]) == 10
    assert profile["points"][1]["elevation_m"] is None
    assert profile["statistics"]["ascent_m"] == pytest.approx(100)
    assert profile["statistics"]["coverage_percent"] == 90
    assert profile["sources"] == ["stored", "remote"]
    assert loads == [(DatasetId.NASADEM, "remote")]


def test_no_data(monkeypatch: pytest.MonkeyPatch) -> None:
    def read(
        pool: ConnectionPool, dataset: Dataset, longitudes: FloatArray, latitudes: FloatArray
    ) -> Elevations:
        return Elevations(np.full(len(longitudes), np.nan), [])

    monkeypatch.setattr(profiles, "read_elevations", read)
    assert client.post("/api/profiles", json=REQUEST).status_code == 404


@pytest.mark.parametrize(("error", "status"), [(SourceUnavailableError, 502), (PoolTimeout, 503)])
def test_unavailable(monkeypatch: pytest.MonkeyPatch, error: type[Exception], status: int) -> None:
    def read(
        pool: ConnectionPool, dataset: Dataset, longitudes: FloatArray, latitudes: FloatArray
    ) -> Elevations:
        raise error

    monkeypatch.setattr(profiles, "read_elevations", read)
    assert client.post("/api/profiles", json=REQUEST).status_code == status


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
