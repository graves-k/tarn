"""Read roads and trails from Overture Maps, which get most of theirs from OpenStreetMap.

Each monthly release is a set of GeoParquet files, sorted by place. A STAC catalog has the bounds of
each file, and the file has the bounds of each of its parts, so a small area takes a few megabytes.
"""

# PyArrow has no type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false

import time
from dataclasses import dataclass
from threading import Lock
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import requests
import shapely
from shapely.geometry import LineString
from shapely.geometry.base import BaseGeometry
from tarn_terrain.roads import TrackKind

from tarn_stac.elevation import SourceUnavailableError
from tarn_stac.stac_index import RemoteFile

CATALOG_URL = "https://stac.overturemaps.org"
MAX_AGE_S = 24 * 60 * 60
TIMEOUT_S = (10, 60)
COLUMNS = ["bbox", "geometry", "subtype", "class", "subclass", "road_flags"]

KINDS = {
    **dict.fromkeys(
        (
            *("trunk", "primary", "secondary", "tertiary", "unclassified"),
            *("residential", "living_street", "service"),
        ),
        TrackKind.ROAD,
    ),
    "track": TrackKind.TRACK,
    **dict.fromkeys(("path", "footway", "bridleway", "cycleway"), TrackKind.TRAIL),
}
"""Leaves out motorways, which can't be joined, stairs, town squares, and unknown classes."""
IGNORED_SUBCLASSES = frozenset({"sidewalk", "crosswalk"})

type Bounds = tuple[float, float, float, float]
"""West, south, east, and north, in degrees."""


@dataclass(frozen=True, slots=True)
class Release:
    bounds: list[Bounds]
    item_urls: list[str]
    """The STAC item of each file."""


class ReleaseCache:
    """Reads the list of files when it is first needed, and again once it is a day old."""

    def __init__(self) -> None:
        self.lock = Lock()
        self.release: Release | None = None
        self.expires = 0.0

    def get(self, session: requests.Session) -> Release:
        with self.lock:
            # Overture deletes old releases after two months, so an old list is of no use.
            if self.release is None or time.monotonic() >= self.expires:
                self.release = read_release(session)
                self.expires = time.monotonic() + MAX_AGE_S
            return self.release


CACHE = ReleaseCache()


def read_overture(bounds: Bounds) -> list[tuple[TrackKind, BaseGeometry]]:
    """Read the roads and trails that touch some bounds, in WGS 84 degrees.

    Raise SourceUnavailableError if they can't be read.
    """
    try:
        with requests.Session() as session:
            release = CACHE.get(session)
            found: list[tuple[TrackKind, BaseGeometry]] = []
            for box, item_url in zip(release.bounds, release.item_urls, strict=True):
                if overlaps(box, bounds):
                    url = get_json(session, item_url)["assets"]["aws"]["href"]
                    found += read_segments(pq.ParquetFile(RemoteFile(session, url)), bounds)
            return found
    except (requests.RequestException, pa.ArrowException, KeyError, ValueError) as error:
        raise SourceUnavailableError(f"Overture Maps: {error}") from error


def read_release(session: requests.Session) -> Release:
    latest = get_json(session, f"{CATALOG_URL}/catalog.json")["latest"]
    url = f"{CATALOG_URL}/{latest}/transportation/segment/collection.json"
    collection = get_json(session, url)
    # The first is for the whole collection, and the rest are for each file in order.
    _, *boxes = collection["extent"]["spatial"]["bbox"]
    items = [link["href"] for link in collection["links"] if link["rel"] == "item"]
    if len(boxes) != len(items):
        raise ValueError("the catalog doesn't have the bounds of each file")
    return Release([(west, south, east, north) for west, south, east, north in boxes], items)


def get_json(session: requests.Session, url: str) -> dict[str, Any]:
    with session.get(url, timeout=TIMEOUT_S) as response:
        response.raise_for_status()
        return response.json()


def overlaps(a: Bounds, b: Bounds) -> bool:
    return a[0] <= b[2] and a[2] >= b[0] and a[1] <= b[3] and a[3] >= b[1]


def read_segments(file: pq.ParquetFile, bounds: Bounds) -> list[tuple[TrackKind, BaseGeometry]]:
    metadata = file.metadata
    columns = [metadata.schema.column(index).path for index in range(metadata.num_columns)]
    sides = [columns.index(f"bbox.{side}") for side in ("xmin", "ymin", "xmax", "ymax")]

    def may_overlap(group: int) -> bool:
        west, south, east, north = (
            metadata.row_group(group).column(side).statistics for side in sides
        )
        if not all(side and side.has_min_max for side in (west, south, east, north)):
            return True
        return overlaps((west.min, south.min, east.max, north.max), bounds)

    groups = [group for group in range(metadata.num_row_groups) if may_overlap(group)]
    found: list[tuple[TrackKind, BaseGeometry]] = []
    # One at a time, since each is about 25,000 lines.
    for group in groups:
        table = file.read_row_group(group, columns=COLUMNS)
        box = table["bbox"].combine_chunks()
        west, south, east, north = (
            box.field(side).to_numpy() for side in ("xmin", "ymin", "xmax", "ymax")
        )
        near = (west <= bounds[2]) & (east >= bounds[0])
        near &= (south <= bounds[3]) & (north >= bounds[1])
        for row in table.filter(pa.array(near)).drop_columns(["bbox"]).to_pylist():
            kind = KINDS.get(row["class"]) if row["subtype"] == "road" else None
            if kind is None or row["subclass"] in IGNORED_SUBCLASSES or is_tunnel(row):
                continue
            line = shapely.from_wkb(row["geometry"])
            if isinstance(line, LineString):
                found.append((kind, line))
    return found


def is_tunnel(row: dict[str, Any]) -> bool:
    """Whether a part of it is a tunnel, which new road above can't join."""
    return any("is_tunnel" in (flag["values"] or []) for flag in row["road_flags"] or [])
