from __future__ import annotations

import asyncio
from uuid import UUID, uuid4

import pytest
from procrastinate.testing import InMemoryConnector
from tarn_data.elevation.datasets import DatasetId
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


def test_searches_run_before_waiting_rasters(monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[object] = []

    def connect(conninfo: str) -> InMemoryConnection:
        return InMemoryConnection()

    def load(connection: object, dataset_id: DatasetId, item_id: str) -> None:
        ran.append(item_id)

    def search(connection: object, search_id: UUID) -> None:
        ran.append(search_id)

    monkeypatch.setattr("psycopg.connect", connect)
    monkeypatch.setattr(worker, "load_item", load)
    monkeypatch.setattr(worker, "run_search", search)
    search_id = uuid4()
    with worker.app.replace_connector(InMemoryConnector()) as test_app:
        worker.enqueue_load(DatasetId.NASADEM, "a")
        worker.enqueue_search(search_id)
        test_app.run_worker(wait=False, install_signal_handlers=False)
    assert ran == [search_id, "a"]


def test_restarts_jobs_of_a_dead_worker_a_few_times() -> None:
    connector = InMemoryConnector()
    with worker.app.replace_connector(connector):
        worker.enqueue_load(DatasetId.NASADEM, "a")
        [job] = connector.jobs.values()
        statuses: list[str] = []
        for _ in range(worker.MAX_ATTEMPTS):
            job["status"] = "doing"
            # A worker that looks dead only once may be on a computer that just woke up.
            suspects = asyncio.run(worker.recover_jobs(set()))
            assert job["status"] == "doing"
            asyncio.run(worker.recover_jobs(suspects))
            statuses.append(job["status"])
    assert statuses == ["todo", "todo", "failed"]


class InMemoryConnection:
    def __enter__(self) -> InMemoryConnection:
        return self

    def __exit__(self, *_: object) -> None: ...
