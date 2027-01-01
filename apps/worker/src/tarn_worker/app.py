import asyncio
import contextlib
import logging
from uuid import UUID

import psycopg
from procrastinate import App, PsycopgConnector, RetryStrategy
from procrastinate.exceptions import AlreadyEnqueued, ConnectorException
from procrastinate.jobs import Status
from psycopg_pool import ConnectionPool
from tarn_data.elevation.datasets import DatasetId
from tarn_data.elevation.load import load_item
from tarn_data.maps.map_store import MapSource, MapTile, load_tile
from tarn_db.settings import DatabaseSettings
from tarn_ponds.search import run_search
from tarn_road_planner import found_tracks
from tarn_road_planner.plan import run_plan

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


@app.task(name="load_map_tile", retry=RetryStrategy(max_attempts=MAX_ATTEMPTS, wait=60))
def load_map_tile(source: str, x: int, y: int) -> None:
    """Copy part of an online map of roads or water into the database."""
    with psycopg.connect(DatabaseSettings().conninfo) as connection:
        load_tile(connection, MapTile(MapSource(source), x, y))


def enqueue_map_load(tile: MapTile) -> None:
    """Ask the worker to load part of a map, unless that is already waiting to run."""
    # Shares the lock of the rasters, so that loads never fill every slot, but is much quicker.
    job = load_map_tile.configure(
        lock="load_raster",
        queueing_lock=f"load_map_tile/{tile.source.value}/{tile.x}/{tile.y}",
        priority=5,
    )
    with contextlib.suppress(AlreadyEnqueued):
        job.defer(source=tile.source.value, x=tile.x, y=tile.y)


@app.task(name="search_ponds")
def search_ponds(search_id: str) -> None:
    """Find places for a pond in terrain that the API has already read."""
    with psycopg.connect(DatabaseSettings().conninfo) as connection:
        run_search(connection, UUID(search_id))


def enqueue_search(search_id: UUID) -> None:
    """Ask the worker to run a pond search, ahead of any rasters waiting to load."""
    search_ponds.configure(priority=10).defer(search_id=str(search_id))


@app.task(name="plan_road")
def plan_road(plan_id: str) -> None:
    """Plan a road over terrain that the API has already read."""
    with psycopg.connect(DatabaseSettings().conninfo) as connection:
        run_plan(connection, UUID(plan_id))


def enqueue_plan(plan_id: UUID) -> None:
    """Ask the worker to plan a road, ahead of any rasters waiting to load."""
    # The shared lock runs one plan at a time, since each can take a gigabyte of memory.
    plan_road.configure(lock="plan_road", priority=10).defer(plan_id=str(plan_id))


@app.task(name="find_tracks")
def find_tracks(area_id: str) -> None:
    """Look for roads and trails in the lidar of an area that the API has already loaded."""
    with ConnectionPool[psycopg.Connection](
        DatabaseSettings().conninfo, min_size=1, max_size=2
    ) as pool:
        found_tracks.run_search(pool, UUID(area_id))


def enqueue_find_tracks(area_id: UUID) -> None:
    """Ask the worker to look for roads and trails."""
    # Shares the lock and priority of plans, so a plan that is asked for later waits for the tracks.
    find_tracks.configure(lock="plan_road", priority=10).defer(area_id=str(area_id))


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
