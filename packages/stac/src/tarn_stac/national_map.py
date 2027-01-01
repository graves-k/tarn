"""Read roads, trails, and water from the USGS's National Map, which covers the United States."""

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import repeat
from typing import Any

import requests
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry
from tarn_terrain.roads import TrackKind

from tarn_stac.elevation import SourceUnavailableError

ROADS_URL = "https://carto.nationalmap.gov/arcgis/rest/services/transportation/MapServer"
WATER_URL = "https://hydro.nationalmap.gov/arcgis/rest/services/nhd/MapServer"
TIMEOUT_S = (10, 60)
ATTEMPTS = 3
PARALLEL_READS = 6


@dataclass(frozen=True, slots=True)
class Layer:
    url: str
    where: str = "1=1"


TRACKS = {
    # Highways that aren't freeways, connecting roads, and local roads.
    TrackKind.ROAD: [Layer(f"{ROADS_URL}/{layer}") for layer in (30, 31, 32)],
    # Roads for four-wheel drive, and closed roads.
    TrackKind.TRACK: [Layer(f"{ROADS_URL}/{layer}") for layer in (35, 36)],
    # The other types are canoe routes, and snow routes that leave no mark on the ground.
    TrackKind.TRAIL: [Layer(f"{ROADS_URL}/37", "trailtype = 'Terra Trail'")],
}
BARRIERS = [Layer(f"{ROADS_URL}/{layer}") for layer in (29, 33, 38)]
"""Freeways, their ramps, and railways. New road can't cross them."""
STREAMS = [Layer(f"{WATER_URL}/6", "ftype IN (460, 336)")]
"""Streams and canals. Leaves out pipelines, and lines that only join streams through lakes."""
OPEN_WATER = [
    # Wide rivers and canals, bays, and the sea.
    Layer(f"{WATER_URL}/9", "ftype IN (460, 336, 312, 445)"),
    # Lakes, reservoirs, estuaries, and glaciers.
    Layer(f"{WATER_URL}/12", "ftype IN (390, 436, 493, 378)"),
]
WETLANDS = [Layer(f"{WATER_URL}/12", "ftype = 466")]


@dataclass(frozen=True, slots=True)
class MapFeatures:
    """Shapes in WGS 84 degrees."""

    tracks: list[tuple[TrackKind, BaseGeometry]]
    barriers: list[BaseGeometry]
    streams: list[BaseGeometry]
    open_water: list[BaseGeometry]
    wetlands: list[BaseGeometry]


OTHER_FEATURES = ("barriers", "streams", "open_water", "wetlands")
"""All but the tracks, which also have a kind."""


def read_map(bounds: tuple[float, float, float, float]) -> MapFeatures:
    """Read what touches some bounds: west, south, east, and north in degrees.

    Raise SourceUnavailableError if any of it can't be read, since a plan that doesn't know about
    a lake is worse than none.
    """
    groups = [*TRACKS.values(), BARRIERS, STREAMS, OPEN_WATER, WETLANDS]
    layers = [(index, layer) for index, group in enumerate(groups) for layer in group]
    with ThreadPoolExecutor(PARALLEL_READS) as threads:
        results = threads.map(fetch_layer, [layer for _, layer in layers], repeat(bounds))
        found: list[list[BaseGeometry]] = [[] for _ in groups]
        for (index, _), shapes in zip(layers, results, strict=True):
            found[index] += shapes
    kinds = list(TRACKS)
    barriers, streams, open_water, wetlands = found[len(kinds) :]
    return MapFeatures(
        tracks=[(kind, line) for kind, lines in zip(kinds, found, strict=False) for line in lines],
        barriers=barriers,
        streams=streams,
        open_water=open_water,
        wetlands=wetlands,
    )


def fetch_layer(layer: Layer, bounds: Sequence[float]) -> list[BaseGeometry]:
    shapes: list[BaseGeometry] = []
    while True:
        page = fetch_page(
            layer.url,
            {
                "geometry": ",".join(map(str, bounds)),
                "geometryType": "esriGeometryEnvelope",
                "inSR": "4326",
                "outSR": "4326",
                "where": layer.where,
                "outFields": "",
                "resultOffset": str(len(shapes)),
                "f": "geojson",
            },
        )
        features = page["features"]
        shapes += [shape(feature["geometry"] or EMPTY) for feature in features]
        # Where this is depends on the service's version.
        more = page.get("exceededTransferLimit") or page.get("properties", {}).get(
            "exceededTransferLimit"
        )
        if not more or not features:
            return [found for found in shapes if not found.is_empty]


EMPTY = {"type": "GeometryCollection", "geometries": list[Any]()}


def fetch_page(url: str, params: dict[str, str]) -> dict[str, Any]:
    problem = ""
    for _ in range(ATTEMPTS):
        try:
            response = requests.get(f"{url}/query", params=params, timeout=TIMEOUT_S)
            response.raise_for_status()
            page = response.json()
            if "features" in page:
                return page
            problem = str(page)[:200]  # The service reports errors with status 200.
        except requests.RequestException as error:
            problem = str(error)
    raise SourceUnavailableError(f"{url}: {problem}")
