"""Search the USGS's 1 m elevation files, through an index of a STAC catalog.

No STAC API covers these files. The University of Washington publishes a static catalog of them
(https://github.com/uw-cryo/stac-3dep-1m), and once a month its items as one GeoParquet file. That
is small enough to keep in memory, and to search without a server.
"""

# PyArrow has no type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false

import io
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Lock
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import requests
import shapely
from numpy.typing import NDArray
from pystac import Asset, Item
from shapely.geometry import box, mapping
from shapely.geometry.base import BaseGeometry

INDEX_URL = "https://github.com/uw-cryo/stac-3dep-1m/releases/latest/download/catalog.parquet"
ASSET_KEY = "elevation"
COLUMNS = ["id", "bbox", "end_datetime", f"assets.{ASSET_KEY}.href"]
"""About 3 MB of the 24 MB file."""
MAX_AGE_S = 24 * 60 * 60
RETRY_S = 5 * 60
"""How long to use an old index before trying again to replace it."""
TIMEOUT_S = (10, 60)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Index:
    ids: Any
    """A PyArrow array, which takes far less memory than Python strings."""
    urls: Any
    acquired: NDArray[np.datetime64]
    bounds: NDArray[np.float64]
    """West, south, east, and north, in degrees."""

    def search(self, area: BaseGeometry, limit: int) -> list[Item]:
        """Return up to ``limit`` items whose bounds intersect ``area``, newest first."""
        west, south, east, north = area.bounds
        boxes = self.bounds
        near = np.flatnonzero(
            (boxes[:, 0] <= east)
            & (boxes[:, 2] >= west)
            & (boxes[:, 1] <= north)
            & (boxes[:, 3] >= south)
        )
        found = near[shapely.intersects(shapely.box(*boxes[near].T), area)]
        # Ties go by id, as in `store.find_rasters`.
        rows: list[int] = sorted(found.tolist(), key=self.id_of)
        rows.sort(key=self.acquired.__getitem__, reverse=True)
        return [self.item(row) for row in rows[:limit]]

    def get(self, item_id: str) -> Item | None:
        row = pc.index(self.ids, item_id).as_py()
        return None if row < 0 else self.item(row)

    def id_of(self, row: int) -> str:
        return str(self.ids[row])

    def item(self, row: int) -> Item:
        west, south, east, north = self.bounds[row].tolist()
        acquired: datetime = self.acquired[row].astype("datetime64[s]").item()
        item = Item(
            self.id_of(row),
            mapping(box(west, south, east, north)),
            [west, south, east, north],
            acquired.replace(tzinfo=UTC),
            {},
        )
        item.add_asset(ASSET_KEY, Asset(self.urls[row].as_py()))
        return item


class IndexCache:
    """Reads the index when it is first needed, and again once it is a day old."""

    def __init__(self) -> None:
        self.lock = Lock()
        self.index: Index | None = None
        self.expires = 0.0

    def get(self) -> Index:
        with self.lock:
            if self.index is None or time.monotonic() >= self.expires:
                try:
                    self.index = read_index(INDEX_URL)
                    self.expires = time.monotonic() + MAX_AGE_S
                except requests.RequestException:
                    if self.index is None:
                        raise
                    logger.warning("Still using an old index of 1 m elevations", exc_info=True)
                    self.expires = time.monotonic() + RETRY_S
            return self.index


CACHE = IndexCache()


def search_index(area: BaseGeometry, limit: int) -> list[Item]:
    return CACHE.get().search(area, limit)


def find_in_index(item_id: str) -> Item | None:
    return CACHE.get().get(item_id)


def read_index(url: str) -> Index:
    with requests.Session() as session:
        try:
            return parse_index(RemoteFile(session, url))
        except (pa.ArrowException, KeyError) as error:
            raise requests.RequestException(f"unreadable index: {error}") from error


def parse_index(file: io.IOBase) -> Index:
    table = pq.ParquetFile(file, pre_buffer=True).read(columns=COLUMNS).combine_chunks()
    boxes = table["bbox"].combine_chunks()
    assets = table["assets"].combine_chunks()
    return Index(
        ids=table["id"].combine_chunks(),
        urls=assets.field(ASSET_KEY).field("href"),
        # NumPy has no time zones. These are all UTC.
        acquired=table["end_datetime"].cast(pa.timestamp("ms")).to_numpy(),
        bounds=np.stack(
            [boxes.field(name).to_numpy() for name in ("xmin", "ymin", "xmax", "ymax")], axis=1
        ),
    )


class RemoteFile(io.RawIOBase):
    """Reads parts of a file over HTTP, since most of the index isn't needed."""

    def __init__(self, session: requests.Session, url: str) -> None:
        super().__init__()
        self.session = session
        self.position = 0
        # Follow redirects once, and read every part from the same version of the file.
        with session.head(url, allow_redirects=True, timeout=TIMEOUT_S) as response:
            response.raise_for_status()
            self.url = response.url
            self.size = int(response.headers["Content-Length"])

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.position

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        start = {io.SEEK_SET: 0, io.SEEK_CUR: self.position, io.SEEK_END: self.size}[whence]
        self.position = start + offset
        return self.position

    def read(self, size: int | None = -1) -> bytes:
        left = max(0, self.size - self.position)
        size = left if size is None or size < 0 else min(size, left)
        if size == 0:
            return b""
        last = self.position + size - 1
        headers = {"Range": f"bytes={self.position}-{last}"}
        with self.session.get(self.url, headers=headers, timeout=TIMEOUT_S) as response:
            response.raise_for_status()
            content = response.content
        if response.status_code != requests.codes.partial_content or len(content) != size:
            raise requests.RequestException("the index can't be read in parts")
        self.position += size
        return content
