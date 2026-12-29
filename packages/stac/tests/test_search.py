import pytest
from tarn_stac.search import parse_bbox


def test_parse_bbox() -> None:
    assert parse_bbox("-105.3,39.9,-105.2,40") == (-105.3, 39.9, -105.2, 40.0)


@pytest.mark.parametrize("value", ["1,2,3", "a,b,c,d", "2,0,1,1", "0,1,1,0", "nan,0,1,1"])
def test_parse_bbox_rejects_bad_input(value: str) -> None:
    with pytest.raises(ValueError):
        parse_bbox(value)
