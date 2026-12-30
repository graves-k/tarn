"""What every endpoint that reads terrain data has in common."""

from collections.abc import Generator
from contextlib import contextmanager
from typing import Any

from fastapi import HTTPException
from procrastinate.exceptions import ConnectorException
from psycopg import Error as DatabaseError
from psycopg_pool import PoolTimeout
from pydantic import BaseModel
from tarn_stac.elevation import SourceUnavailableError, TooManyRastersError
from tarn_terrain.datasets import DatasetId, get_dataset
from tarn_worker.app import enqueue_load

MAX_LOADS = 20
"""Most rasters to load into the database after one request. Some are over 400 MB."""


class Problem(BaseModel):
    detail: str


PROBLEMS: dict[int | str, dict[str, Any]] = {
    400: {"model": Problem, "description": "The request needs too much data"},
    404: {"model": Problem, "description": "The dataset has no data there"},
    502: {"model": Problem, "description": "The terrain data source is unavailable"},
    503: {"model": Problem, "description": "Database unavailable"},
}


@contextmanager
def explain_problems() -> Generator[None]:
    """Turn errors from reading terrain data into HTTP responses."""
    try:
        yield
    except TooManyRastersError as error:
        raise HTTPException(
            400, "This crosses too many source files. Make it smaller or use coarser data"
        ) from error
    except SourceUnavailableError as error:
        raise HTTPException(502, "The terrain data source is unavailable. Try again") from error
    except (DatabaseError, PoolTimeout, ConnectorException) as error:
        raise HTTPException(503, "Database unavailable or not migrated") from error


def load_in_background(dataset_id: DatasetId, item_ids: list[str]) -> None:
    """Ask the worker to copy rasters into the database, so the next request is faster."""
    if not get_dataset(dataset_id).keeps_rasters:
        return
    for item_id in item_ids[:MAX_LOADS]:
        enqueue_load(dataset_id, item_id)
