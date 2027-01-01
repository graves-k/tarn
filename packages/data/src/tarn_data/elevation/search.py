"""Find the rasters of Tarn's elevation datasets."""

from itertools import islice

from pystac import Item
from shapely.geometry.base import BaseGeometry

from tarn_data.elevation.datasets import Catalog, DatasetId, get_dataset
from tarn_data.elevation.surveys import is_usable
from tarn_data.stac.api import PLANETARY_COMPUTER, newest_first
from tarn_data.stac.index import IndexCache

USGS_1M = IndexCache(
    "https://github.com/uw-cryo/stac-3dep-1m/releases/latest/download/catalog.parquet",
    get_dataset(DatasetId.LIDAR_1M).asset_key,
)
"""No STAC API covers the USGS's 1 m files. The University of Washington publishes a static catalog
of them (https://github.com/uw-cryo/stac-3dep-1m), and once a month its items as one file."""


def search_items(dataset_id: DatasetId, area: BaseGeometry, limit: int) -> list[Item]:
    """Return up to ``limit`` items that intersect ``area``, sorted newest first.

    Asset URLs are signed and expire, so don't store them.
    """
    dataset = get_dataset(dataset_id)
    if dataset.catalog == Catalog.USGS_1M:
        return USGS_1M.get().search(area, limit)
    gsd = dataset.catalog_gsd
    query = None if gsd is None else {"gsd": {"eq": gsd}}
    items = PLANETARY_COMPUTER.search(dataset_id.value, area, query)
    # Unusable items don't count toward the limit. The order is the same as in
    # `store.find_rasters`, so both give the same elevations.
    return newest_first(islice((item for item in items if is_usable(item.id)), limit))


def get_item(dataset_id: DatasetId, item_id: str) -> Item:
    """Return one item by id, with freshly signed asset URLs."""
    if get_dataset(dataset_id).catalog == Catalog.USGS_1M:
        item = USGS_1M.get().get(item_id)
    else:
        item = PLANETARY_COMPUTER.get(dataset_id.value, item_id)
    if item is None:
        raise LookupError(f"{dataset_id.value} has no item {item_id}")
    return item
