from __future__ import annotations

import pytest
from procrastinate.testing import InMemoryConnector
from tarn_terrain.datasets import DatasetId
from tarn_worker import app as worker


def test_loads_each_waiting_raster_once(monkeypatch: pytest.MonkeyPatch) -> None:
    loaded: list[tuple[DatasetId, str]] = []

    def connect(conninfo: str) -> InMemoryConnection:
        return InMemoryConnection()

    def load(connection: object, dataset_id: DatasetId, item_id: str) -> None:
        loaded.append((dataset_id, item_id))

    monkeypatch.setattr("psycopg.connect", connect)
    monkeypatch.setattr(worker, "load_item", load)
    connector = InMemoryConnector()
    with worker.app.replace_connector(connector) as test_app:
        for item_id in ("a", "a", "b"):
            worker.enqueue_load(DatasetId.NASADEM, item_id)
        test_app.run_worker(wait=False, install_signal_handlers=False)
    assert loaded == [(DatasetId.NASADEM, "a"), (DatasetId.NASADEM, "b")]
    assert [job["status"] for job in connector.jobs.values()] == ["succeeded", "succeeded"]


class InMemoryConnection:
    def __enter__(self) -> InMemoryConnection:
        return self

    def __exit__(self, *_: object) -> None: ...
