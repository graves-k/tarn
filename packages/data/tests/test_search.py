from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from pystac import Item
from shapely.geometry import Point
from tarn_data.elevation.areas import parse_wkt
from tarn_data.elevation.datasets import DatasetId
from tarn_data.elevation.search import search_items
from tarn_data.stac import api


@pytest.mark.parametrize(
    "value",
    [
        "POINT(-105.25 39.95)",
        "LINESTRING(-105.3 39.9, -105.2 40)",
        "POLYGON((-105.3 39.9, -105.2 39.9, -105.2 40, -105.3 39.9))",
    ],
)
def test_parse_wkt(value: str) -> None:
    assert parse_wkt(value).geom_type.upper() == value.split("(")[0]


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("-105.3,39.9,-105.2,40", "not valid WKT"),
        ("POLYGON EMPTY", "empty"),
        ("POLYGON((0 0, 1 1, 1 0, 0 1, 0 0))", "Self-intersection"),
        ("POINT(nan 1)", "invalid geometry"),
        ("POINT(39.95 -105.25)", "longitude before latitude"),
    ],
)
def test_parse_wkt_rejects_bad_input(value: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_wkt(value)


def test_unusable_surveys_do_not_count_toward_the_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeCatalog:
        @staticmethod
        def open(*_: object, **__: object) -> FakeCatalog:
            return FakeCatalog()

        def search(self, **_: object) -> FakeCatalog:
            return self

        def items(self) -> Iterator[Item]:
            for survey in ("TX_Galveston_2006", "a", "b", "c"):
                yield Item(
                    f"{survey}-dtm_native-1", None, None, datetime(2020, 1, 1, tzinfo=UTC), {}
                )

    monkeypatch.setattr(api, "Client", FakeCatalog)
    items = search_items(DatasetId.LIDAR_DTM, Point(-95, 29), 2)
    assert [item.id for item in items] == ["a-dtm_native-1", "b-dtm_native-1"]
