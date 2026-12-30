from fastapi.testclient import TestClient
from tarn_api.main import app


def test_list_datasets() -> None:
    # Without a `with` block the lifespan doesn't run, so no database is needed.
    response = TestClient(app).get("/api/datasets")
    assert response.status_code == 200
    assert [dataset["id"] for dataset in response.json()] == [
        "3dep-1m",
        "3dep-lidar-dtm-native",
        "3dep-seamless",
        "nasadem",
    ]
