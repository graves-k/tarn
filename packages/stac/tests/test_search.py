import pytest
from tarn_stac.search import parse_wkt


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
