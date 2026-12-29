"""Run the worker: ``python -m tarn_worker``."""

import asyncio
import contextlib
import logging
import sys

from tarn_worker.app import app


async def main() -> None:
    async with app.open_async():
        await app.run_worker_async()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    # psycopg's async mode does not support the default Windows event loop.
    loop_factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(main(), loop_factory=loop_factory)
