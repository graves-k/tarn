"""Search any STAC API."""

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import planetary_computer  # pyright: ignore[reportMissingTypeStubs]
from pystac import Item
from pystac_client import Client
from shapely.geometry import mapping
from shapely.geometry.base import BaseGeometry


@dataclass(frozen=True, slots=True)
class StacApi:
    url: str
    sign: Callable[[Any], Any] | None = None
    """Adds access tokens to the asset URLs in a response. They expire, so don't store them."""

    def search(
        self, collection: str, area: BaseGeometry, query: Mapping[str, Any] | None = None
    ) -> Iterator[Item]:
        """Yield the items that intersect ``area``. Pages load as they are needed."""
        client = Client.open(self.url, modifier=self.sign)
        query = None if query is None else dict(query)
        search = client.search(collections=[collection], intersects=mapping(area), query=query)
        return search.items()

    def get(self, collection: str, item_id: str) -> Item | None:
        client = Client.open(self.url, modifier=self.sign)
        return next(client.search(collections=[collection], ids=[item_id]).items(), None)


PLANETARY_COMPUTER = StacApi(
    "https://planetarycomputer.microsoft.com/api/stac/v1", planetary_computer.sign_inplace
)


def acquired(item: Item) -> datetime:
    """When the item's data was collected, or the end of that period."""
    date = item.common_metadata.end_datetime or item.datetime
    return date or datetime.min.replace(tzinfo=UTC)


def newest_first(items: Iterable[Item]) -> list[Item]:
    """Sort items by date. Ties go by id, so that the order is always the same."""
    return sorted(sorted(items, key=lambda item: item.id), key=acquired, reverse=True)
