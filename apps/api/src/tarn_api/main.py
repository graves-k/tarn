from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.routing import APIRoute
from psycopg import Error as DatabaseError
from psycopg_pool import ConnectionPool, PoolTimeout
from pydantic import BaseModel
from tarn_data.elevation.datasets import DATASETS, DatasetId, VerticalDatum
from tarn_db.settings import DatabaseSettings
from tarn_worker.app import app as jobs

from tarn_api.database import Pool
from tarn_api.exports import router as exports_router
from tarn_api.ponds import router as ponds_router
from tarn_api.profiles import router as profiles_router
from tarn_api.roads import router as roads_router


class Health(BaseModel):
    status: Literal["ok"]
    postgis_raster_version: str


class DatasetSummary(BaseModel):
    id: DatasetId
    title: str
    resolution_m: float
    vertical_datum: VerticalDatum
    supports_pond_siting: bool
    supports_road_planning: bool
    coverage: str


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    # A sync pool keeps blocking raster work in FastAPI's thread pool, and avoids
    # psycopg's async mode, which does not support the default Windows event loop.
    pool = ConnectionPool(DatabaseSettings().conninfo, open=False, timeout=5)
    pool.open()
    app.state.pool = pool
    jobs.open(pool)
    try:
        yield
    finally:
        pool.close()


def operation_id(route: APIRoute) -> str:
    """Use function names, so generated client types are readable."""
    return route.name


app = FastAPI(title="Tarn API", lifespan=lifespan, generate_unique_id_function=operation_id)
app.include_router(profiles_router)
app.include_router(exports_router)
app.include_router(ponds_router)
app.include_router(roads_router)


@app.get("/api/health", responses={503: {"description": "Database unavailable"}})
def get_health(pool: Pool) -> Health:
    """Check that the API can reach a migrated database."""
    try:
        with pool.connection() as connection:
            row = connection.execute("SELECT postgis_raster_lib_version()").fetchone()
    except (DatabaseError, PoolTimeout) as error:
        raise HTTPException(503, "Database unavailable or not migrated") from error
    assert row is not None
    return Health(status="ok", postgis_raster_version=str(row[0]))


@app.get("/api/datasets")
def list_datasets() -> list[DatasetSummary]:
    """List the elevation datasets, most detailed first."""
    return [
        DatasetSummary(
            id=dataset.id,
            title=dataset.title,
            resolution_m=dataset.resolution_m,
            vertical_datum=dataset.vertical_datum,
            supports_pond_siting=dataset.supports_pond_siting,
            supports_road_planning=dataset.supports_road_planning,
            coverage=dataset.coverage,
        )
        for dataset in DATASETS
    ]
