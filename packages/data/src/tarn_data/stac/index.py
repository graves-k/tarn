"""Search a GeoParquet file of STAC items, for catalogs without an API.

The file must be small enough for its index to stay in memory. Only the columns it needs are read.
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

from tarn_data.remote import RemoteFile

MAX_AGE_S = 24 * 60 * 60
RETRY_S = 5 * 60
"""How long to use an old index before trying again to replace it."""

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Index:
    ids: Any
    """A PyArrow array, which takes far less memory than Python strings."""
    urls: Any
    acquired: NDArray[np.datetime64]
    asset_key: str
    """The name of the asset that ``urls`` are for."""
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
        # Ties go by id, so that the order is always the same.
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
        item.add_asset(self.asset_key, Asset(self.urls[row].as_py()))
        return item


class IndexCache:
    """Reads the index when it is first needed, and again once it is a day old."""

    def __init__(self, url: str, asset_key: str) -> None:
        self.url = url
        self.asset_key = asset_key
        self.lock = Lock()
        self.index: Index | None = None
        self.expires = 0.0

    def get(self) -> Index:
        with self.lock:
            if self.index is None or time.monotonic() >= self.expires:
                try:
                    self.index = read_index(self.url, self.asset_key)
                    self.expires = time.monotonic() + MAX_AGE_S
                except requests.RequestException:
                    if self.index is None:
                        raise
                    logger.warning("Still using an old copy of %s", self.url, exc_info=True)
                    self.expires = time.monotonic() + RETRY_S
            return self.index


def read_index(url: str, asset_key: str) -> Index:
    with requests.Session() as session:
        try:
            return parse_index(RemoteFile(session, url), asset_key)
        except (pa.ArrowException, KeyError) as error:
            raise requests.RequestException(f"unreadable index: {error}") from error


def parse_index(file: io.IOBase, asset_key: str) -> Index:
    columns = ["id", "bbox", "end_datetime", f"assets.{asset_key}.href"]
    table = pq.ParquetFile(file, pre_buffer=True).read(columns=columns).combine_chunks()
    boxes = table["bbox"].combine_chunks()
    assets = table["assets"].combine_chunks()
    return Index(
        ids=table["id"].combine_chunks(),
        urls=assets.field(asset_key).field("href"),
        # NumPy has no time zones. These are all UTC.
        acquired=table["end_datetime"].cast(pa.timestamp("ms")).to_numpy(),
        asset_key=asset_key,
        bounds=np.stack(
            [boxes.field(name).to_numpy() for name in ("xmin", "ymin", "xmax", "ymax")], axis=1
        ),
    )
