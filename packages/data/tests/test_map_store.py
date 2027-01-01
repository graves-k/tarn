# pyright: reportUnknownVariableType=false
from shapely.geometry import LineString, box
from tarn_data.maps.kinds import TrackKind
from tarn_data.maps.map_store import MapSource, MapTile, from_rows, middle_of, tiles_over, to_rows
from tarn_data.maps.national_map import MapFeatures


def test_tiles_cover_the_bounds() -> None:
    tiles = tiles_over(MapSource.USGS, (-105.31, 39.29, -105.19, 39.34))
    assert {(tile.x, tile.y) for tile in tiles} == {
        (x, y) for x in (-1054, -1053, -1052) for y in (392, 393)
    }
    tile = MapTile(MapSource.USGS, -1054, 392)
    assert tile.bounds == (-105.4, 39.2, -105.3, 39.3)
    assert tiles_over(tile.source, middle_of(tile)) == [tile]


def test_features_survive_being_rows() -> None:
    line, lake = LineString([(0, 0), (1, 1)]), box(0, 0, 1, 1)
    features = MapFeatures([(TrackKind.TRACK, line)], [line], [], [lake], [])
    assert from_rows(to_rows(features)) == features
