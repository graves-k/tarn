import contextlib

import psycopg
from procrastinate import App, PsycopgConnector, RetryStrategy
from procrastinate.exceptions import AlreadyEnqueued
from tarn_db.settings import DatabaseSettings
from tarn_stac.load import load_item
from tarn_terrain.datasets import DatasetId

app = App(connector=PsycopgConnector(conninfo=DatabaseSettings().conninfo))


@app.task(name="load_raster", retry=RetryStrategy(max_attempts=3, wait=60))
def load_raster(dataset_id: str, item_id: str) -> None:
    """Copy a source raster from the STAC catalog into the database."""
    with psycopg.connect(DatabaseSettings().conninfo) as connection:
        load_item(connection, DatasetId(dataset_id), item_id)


def enqueue_load(dataset_id: DatasetId, item_id: str) -> None:
    """Ask the worker to load a raster, unless that is already waiting to run."""
    job = load_raster.configure(queueing_lock=f"load_raster/{dataset_id.value}/{item_id}")
    with contextlib.suppress(AlreadyEnqueued):
        job.defer(dataset_id=dataset_id.value, item_id=item_id)
