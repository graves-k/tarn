from typing import Annotated

from fastapi import Depends, Request
from psycopg_pool import ConnectionPool


def get_pool(request: Request) -> ConnectionPool:
    pool: ConnectionPool = request.app.state.pool
    return pool


Pool = Annotated[ConnectionPool, Depends(get_pool)]
