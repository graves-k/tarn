"""Find terrain rasters in STAC catalogs."""

from datetime import UTC, datetime
from itertools import islice

import planetary_computer  # pyright: ignore[reportMissingTypeStubs]
import shapely
from pystac import Item
from pystac_client import Client
from shapely.geometry import mapping
from shapely.geometry.base import BaseGeometry
from tarn_terrain.datasets import Catalog, DatasetId, get_dataset

from tarn_stac.stac_index import find_in_index, search_index
from tarn_stac.surveys import is_usable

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
    """Return up to ``limit`` items that intersect ``area``, sorted newest first.

    Asset URLs are signed and expire, so don't store them.
    """
    dataset = get_dataset(dataset_id)
    if dataset.catalog == Catalog.USGS_1M:
        return search_index(area, limit)
    client = Client.open(CATALOG_URL, modifier=planetary_computer.sign_inplace)
    gsd = dataset.catalog_gsd
    search = client.search(
        collections=[dataset_id.value],
        intersects=mapping(area),
        query=None if gsd is None else {"gsd": {"eq": gsd}},
    )
    # Pages load as they are needed. Unusable items don't count toward the limit.
    usable = islice((item for item in search.items() if is_usable(item.id)), limit)
    # Ties go by id, as in `store.find_rasters`, so both give the same elevations.
    items = sorted(usable, key=lambda item: item.id)
    return sorted(items, key=acquired, reverse=True)


def get_item(dataset_id: DatasetId, item_id: str) -> Item:
    """Return one item by id, with freshly signed asset URLs."""
    if get_dataset(dataset_id).catalog == Catalog.USGS_1M:
        item = find_in_index(item_id)
    else:
        client = Client.open(CATALOG_URL, modifier=planetary_computer.sign_inplace)
        search = client.search(collections=[dataset_id.value], ids=[item_id])
        item = next(search.items(), None)
    if item is None:
        raise LookupError(f"{dataset_id.value} has no item {item_id}")
    return item


def acquired(item: Item) -> datetime:
    """When the item's data was collected, or the end of that period."""
    date = item.common_metadata.end_datetime or item.datetime
    return date or datetime.min.replace(tzinfo=UTC)
