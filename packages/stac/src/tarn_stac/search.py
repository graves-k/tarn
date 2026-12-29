"""Find terrain rasters in the Planetary Computer STAC catalog."""

import planetary_computer  # pyright: ignore[reportMissingTypeStubs]
from pystac import Item
from pystac_client import Client
from tarn_terrain.datasets import DatasetId

CATALOG_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"

type BBox = tuple[float, float, float, float]
"""West, south, east, north in WGS 84 degrees."""


def parse_bbox(value: str) -> BBox:
    """Parse ``west,south,east,north``."""
    parts = value.split(",")
    if len(parts) != 4:
        raise ValueError("expected four numbers: west,south,east,north")
    west, south, east, north = (float(part) for part in parts)
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("expected west < east and south < north, in degrees")
    return west, south, east, north


def search_items(dataset_id: DatasetId, bbox: BBox, limit: int) -> list[Item]:
    """Return up to ``limit`` items. Asset URLs are signed and expire, so don't store them."""
    client = Client.open(CATALOG_URL, modifier=planetary_computer.sign_inplace)
    search = client.search(collections=[dataset_id.value], bbox=bbox, max_items=limit)
    return list(search.items())
