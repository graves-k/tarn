# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false
import io
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import requests
import shapely
from shapely.geometry import LineString
from tarn_data.maps import overture
from tarn_data.maps.kinds import TrackKind
from tarn_data.maps.overture import read_overture, read_release, read_segments
from tarn_data.remote import SourceUnavailableError


def make_row(west: float, kind: str, **changes: object) -> dict[str, object]:
    line = LineString([(west, 40), (west + 0.01, 40.01)])
    xmin, ymin, xmax, ymax = line.bounds
    return {
        "bbox": {"xmin": xmin, "ymin": ymin, "xmax": xmax, "ymax": ymax},
        "geometry": shapely.to_wkb(line),
        "subtype": "road",
        "class": kind,
        "subclass": None,
        "road_flags": None,
    } | changes


def test_reads_usable_lines_in_the_area() -> None:
    rows = [
        make_row(-90, "tertiary"),
        make_row(-90, "track", road_flags=[{"values": ["is_bridge"], "between": None}]),
        make_row(-90, "path"),
        make_row(-90, "motorway"),
        make_row(-90, "steps"),
        make_row(-90, "footway", subclass="sidewalk"),
        make_row(-90, "track", road_flags=[{"values": ["is_tunnel"], "between": None}]),
        make_row(-90, "standard_gauge", subtype="rail"),
        make_row(-80, "tertiary"),
    ]
    file = io.BytesIO()
    pq.write_table(pa.Table.from_pylist(rows), file, row_group_size=4)
    found = read_segments(pq.ParquetFile(file), (-90.1, 39.9, -89.9, 40.1))
    assert [kind for kind, _ in found] == [TrackKind.ROAD, TrackKind.TRACK, TrackKind.TRAIL]
    assert found[0][1].bounds == pytest.approx((-90, 40, -89.99, 40.01))


def test_finds_the_files_of_the_latest_release(monkeypatch: pytest.MonkeyPatch) -> None:
    boxes = [[-180, -90, 180, 90], [-100, 30, -80, 50]]

    def get(_: object, url: str) -> dict[str, Any]:
        if url.endswith("/catalog.json"):
            return {"latest": "2026-12-16.0"}
        assert "/2026-12-16.0/" in url
        links = [{"rel": "root", "href": "root"}, {"rel": "item", "href": "item"}]
        return {"extent": {"spatial": {"bbox": boxes}}, "links": links}

    monkeypatch.setattr(overture, "get_json", get)
    release = read_release(requests.Session())
    assert release.item_urls == ["item"]
    assert release.bounds == [(-100, 30, -80, 50)]
    boxes.pop()
    monkeypatch.setattr(overture, "CACHE", overture.ReleaseCache())
    with pytest.raises(SourceUnavailableError):
        read_overture((-90, 40, -89, 41))
