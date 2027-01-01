# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false
import io
from datetime import UTC, datetime

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import requests
from shapely.geometry import LineString, box
from tarn_data.stac import index as stac_index
from tarn_data.stac.index import Index, IndexCache, parse_index


def make_index(rows: list[tuple[str, float, int]]) -> Index:
    """Each row is an id, a western edge, and a year. Boxes are one degree wide."""
    table = pa.table(
        {
            "id": [name for name, _, _ in rows],
            "bbox": [
                {"xmin": west, "ymin": 40.0, "xmax": west + 1, "ymax": 41.0} for _, west, _ in rows
            ],
            "end_datetime": pa.array(
                [datetime(year, 1, 1, tzinfo=UTC) for _, _, year in rows],
                pa.timestamp("ms", tz="UTC"),
            ),
            "assets": [
                {"elevation": {"href": f"https://example.com/{name}.tif", "size": 1}}
                for name, _, _ in rows
            ],
            "unused": [0] * len(rows),
        }
    )
    file = io.BytesIO()
    pq.write_table(table, file)
    return parse_index(io.BytesIO(file.getvalue()), "elevation")


def test_finds_the_newest_first() -> None:
    index = make_index([("b", -100, 2015), ("a", -100, 2015), ("new", -100.5, 2020), ("far", 0, 1)])
    area = box(-99.9, 40.1, -99.8, 40.2)
    items = index.search(area, 10)
    assert [item.id for item in items] == ["new", "a", "b"]
    assert [item.id for item in index.search(area, 1)] == ["new"]
    assert items[0].datetime == datetime(2020, 1, 1, tzinfo=UTC)
    assert items[0].assets["elevation"].href == "https://example.com/new.tif"


def test_finds_an_item_by_id() -> None:
    index = make_index([("a", -100, 2015), ("b", -90, 2020)])
    item = index.get("b")
    assert item is not None
    assert item.assets["elevation"].href == "https://example.com/b.tif"
    assert index.get("c") is None


def test_a_diagonal_path_skips_boxes_it_only_passes_by() -> None:
    index = make_index([("near", -100, 2015)])
    assert index.search(LineString([(-101, 40.5), (-99.5, 42)]), 10) == []


def test_an_index_in_another_format_is_unreadable(monkeypatch: pytest.MonkeyPatch) -> None:
    file = io.BytesIO()
    pq.write_table(pa.table({"id": ["a"]}), file)

    def open_file(*_: object) -> io.BytesIO:
        return io.BytesIO(file.getvalue())

    monkeypatch.setattr(stac_index, "RemoteFile", open_file)
    with pytest.raises(requests.RequestException):
        stac_index.read_index("", "elevation")


def test_an_old_index_is_better_than_none(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: str) -> Index:
        raise requests.ConnectionError

    index, cache = make_index([("a", -100, 2015)]), IndexCache("", "elevation")
    monkeypatch.setattr(stac_index, "read_index", fail)
    with pytest.raises(requests.ConnectionError):
        cache.get()
    cache.index = index
    assert cache.get() is index
