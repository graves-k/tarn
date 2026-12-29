"""Find terrain rasters in the Planetary Computer STAC catalog."""

import planetary_computer  # pyright: ignore[reportMissingTypeStubs]
import shapely
from pystac import Item
from pystac_client import Client
from shapely.geometry import mapping
from shapely.geometry.base import BaseGeometry
from tarn_terrain.datasets import DatasetId

CATALOG_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"


def parse_wkt(value: str) -> BaseGeometry:
    """Parse WKT of any geometry type, in WGS 84 degrees with longitude first."""
    try:
        geometry = shapely.from_wkt(value)
    except shapely.errors.ShapelyError as error:
        raise ValueError(f"not valid WKT: {error}") from error
    if geometry.is_empty:
        raise ValueError("the geometry is empty")
    if not geometry.is_valid:
        raise ValueError(f"invalid geometry: {shapely.is_valid_reason(geometry)}")
    west, south, east, north = geometry.bounds
    if not (-180 <= west <= east <= 180 and -90 <= south <= north <= 90):
        raise ValueError("expected degrees, with longitude before latitude")
    return geometry


def search_items(dataset_id: DatasetId, area: BaseGeometry, limit: int) -> list[Item]:
    """Return up to ``limit`` items that intersect ``area``.

    Asset URLs are signed and expire, so don't store them.
    """
    client = Client.open(CATALOG_URL, modifier=planetary_computer.sign_inplace)
    search = client.search(
        collections=[dataset_id.value], intersects=mapping(area), max_items=limit
    )
    return list(search.items())
