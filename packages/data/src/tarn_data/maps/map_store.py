"""Keep maps of roads and water in PostGIS, in tiles, so that an area is only downloaded once."""

# Shapely's functions on arrays have no type information.
# pyright: reportUnknownMemberType=false, reportUnknownArgumentType=false

import math
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

import shapely
from psycopg import Connection
from shapely.geometry.base import BaseGeometry

from tarn_data.maps.kinds import TrackKind
from tarn_data.maps.national_map import OTHER_FEATURES, MapFeatures, read_map
from tarn_data.maps.overture import Bounds, read_overture

TILES_PER_DEGREE = 10
MAX_AGE_DAYS = 30
"""Overture has a new release each month."""


class MapSource(StrEnum):
    USGS = "usgs"
    OVERTURE = "overture"


@dataclass(frozen=True, slots=True)
class MapTile:
    source: MapSource
    x: int
    y: int

    @property
    def bounds(self) -> Bounds:
        west, south, east, north = self.x, self.y, self.x + 1, self.y + 1
        return (
            west / TILES_PER_DEGREE,
            south / TILES_PER_DEGREE,
            east / TILES_PER_DEGREE,
            north / TILES_PER_DEGREE,
        )


@dataclass(frozen=True, slots=True)
class StoredMap:
    features: MapFeatures
    is_old: bool


def tiles_over(source: MapSource, bounds: Bounds) -> list[MapTile]:
    west, south, east, north = (math.floor(side * TILES_PER_DEGREE) for side in bounds)
    return [MapTile(source, x, y) for x in range(west, east + 1) for y in range(south, north + 1)]


def read_online(source: MapSource, bounds: Bounds) -> MapFeatures:
    """Raise SourceUnavailableError if the map can't be read."""
    if source is MapSource.USGS:
        return read_map(bounds)
    return MapFeatures(read_overture(bounds), [], [], [], [])


def find_map(connection: Connection, source: MapSource, bounds: Bounds) -> StoredMap | None:
    """Return what touches some bounds, or None if any of their tiles isn't stored."""
    tiles = tiles_over(source, bounds)
    xs, ys = [tile.x for tile in tiles], [tile.y for tile in tiles]
    rows = connection.execute(
        """
        SELECT id, loaded_at < now() - make_interval(days => %s)
        FROM map_tiles
        WHERE source = %s AND tile_x BETWEEN %s AND %s AND tile_y BETWEEN %s AND %s
        """,
        (MAX_AGE_DAYS, source.value, min(xs), max(xs), min(ys), max(ys)),
    ).fetchall()
    if len(rows) < len(tiles):
        return None
    # Features in several tiles are the same in each, unless the map changed in between.
    found = connection.execute(
        """
        SELECT DISTINCT kind, ST_AsBinary(shape)
        FROM map_features
        WHERE tile_id = ANY(%s) AND shape && ST_MakeEnvelope(%s, %s, %s, %s, 4326)
        ORDER BY 1, 2
        """,
        ([tile_id for tile_id, _ in rows], *bounds),
    )
    features = from_rows((kind, shapely.from_wkb(shape)) for kind, shape in found)
    return StoredMap(features, any(is_old for _, is_old in rows))


def load_tile(connection: Connection, tile: MapTile) -> None:
    """Download a tile and store it, in place of an old one. Does nothing if it is recent."""
    with connection.transaction():
        stored = find_map(connection, tile.source, middle_of(tile))
    if stored and not stored.is_old:
        return
    rows = to_rows(read_online(tile.source, tile.bounds))
    key = (tile.source.value, tile.x, tile.y)
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            "DELETE FROM map_tiles WHERE source = %s AND tile_x = %s AND tile_y = %s", key
        )
        row = cursor.execute(
            "INSERT INTO map_tiles (source, tile_x, tile_y) VALUES (%s, %s, %s) RETURNING id", key
        ).fetchone()
        assert row is not None
        cursor.executemany(
            "INSERT INTO map_features (tile_id, kind, shape)"
            " VALUES (%s, %s, ST_GeomFromWKB(%b, 4326))",
            # Heights aren't used, and the column doesn't take them.
            [(row[0], kind, shapely.to_wkb(shapely.force_2d(shape))) for kind, shape in rows],
        )


def middle_of(tile: MapTile) -> Bounds:
    """Return bounds that touch no other tile."""
    west, south, east, north = tile.bounds
    x, y = (west + east) / 2, (south + north) / 2
    return x, y, x, y


def to_rows(features: MapFeatures) -> list[tuple[str, BaseGeometry]]:
    rows = [(kind.value, line) for kind, line in features.tracks]
    for name in OTHER_FEATURES:
        rows += [(name, found) for found in getattr(features, name)]
    return rows


def from_rows(rows: Iterable[tuple[str, BaseGeometry]]) -> MapFeatures:
    features = MapFeatures([], [], [], [], [])
    for kind, shape in rows:
        if kind in OTHER_FEATURES:
            getattr(features, kind).append(shape)
        else:
            features.tracks.append((TrackKind(kind), shape))
    return features
