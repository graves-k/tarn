import asyncio
import contextlib
import logging
from uuid import UUID

import psycopg
from procrastinate import App, PsycopgConnector, RetryStrategy
from procrastinate.exceptions import AlreadyEnqueued, ConnectorException
from procrastinate.jobs import Status
from tarn_db.settings import DatabaseSettings
from tarn_stac.load import load_item
from tarn_stac.pond_search import run_search
from tarn_terrain.datasets import DatasetId

app = App(connector=PsycopgConnector(conninfo=DatabaseSettings().conninfo))

MAX_ATTEMPTS = 3
RECOVERY_INTERVAL_S = 30
"""Must be longer than the 10 seconds between a worker's heartbeats."""

logger = logging.getLogger(__name__)


@app.task(name="load_raster", retry=RetryStrategy(max_attempts=MAX_ATTEMPTS, wait=60))
def load_raster(dataset_id: str, item_id: str) -> None:
    """Copy a source raster from the STAC catalog into the database."""
    with psycopg.connect(DatabaseSettings().conninfo) as connection:
        load_item(connection, DatasetId(dataset_id), item_id)


def enqueue_load(dataset_id: DatasetId, item_id: str) -> None:
    """Ask the worker to load a raster, unless that is already waiting to run."""
    # The shared lock runs loads one at a time, so they never fill every slot of the worker.
    job = load_raster.configure(
        lock="load_raster", queueing_lock=f"load_raster/{dataset_id.value}/{item_id}"
    )
    with contextlib.suppress(AlreadyEnqueued):
        job.defer(dataset_id=dataset_id.value, item_id=item_id)


@app.task(name="search_ponds")
def search_ponds(search_id: str) -> None:
    """Find places for a pond in terrain that the API has already read."""
    with psycopg.connect(DatabaseSettings().conninfo) as connection:
        run_search(connection, UUID(search_id))


def enqueue_search(search_id: UUID) -> None:
    """Ask the worker to run a pond search, ahead of any rasters waiting to load."""
    search_ponds.configure(priority=10).defer(search_id=str(search_id))


async def recover_jobs(suspects: set[int]) -> set[int]:
    """Restart jobs whose worker died. Until then they keep their lock, which blocks other loads.

    Takes the suspects from the last check and returns the new ones. One check isn't enough: when a
    computer wakes from sleep, a live worker looks dead until its next heartbeat.
    """
    stalled = {job.id: job for job in await app.job_manager.get_stalled_jobs() if job.id}
    for job_id in stalled.keys() & suspects:
        job = stalled[job_id]
        if job.attempts + 1 < MAX_ATTEMPTS:
            await app.job_manager.retry_job(job)
        else:
            # It may be what kills the worker.
            await app.job_manager.finish_job(job, Status.FAILED, delete_job=False)
    return stalled.keys() - suspects


async def keep_recovering_jobs() -> None:
    """Runs beside the jobs, not as a periodic one: those all catch up at once after a sleep."""
    suspects: set[int] = set()
    while True:
        try:
            suspects = await recover_jobs(suspects)
        except ConnectorException:
            logger.exception("Couldn't check for jobs of dead workers")
        await asyncio.sleep(RECOVERY_INTERVAL_S)
