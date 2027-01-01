"""Download Overture Maps roads and trails for the squares: ``python -m tarn_roads.data.overture``.

In the forest they come almost entirely from OpenStreetMap, under the Open Database License. They
are often closer to the real track than USGS lines are, and each source has tracks the other lacks.
Squares that already have lines are skipped, and so are the test squares, since only labels need
them.
"""

import json
from pathlib import Path

import duckdb
import numpy as np
import rasterio.warp
from numpy.typing import NDArray
from shapely.geometry import shape

from tarn_roads.data import squares
from tarn_roads.data.collect import WGS84, clip_lines

RELEASE = "2026-12-16.0"
SEGMENTS = (
    f"s3://overturemaps-us-west-2/release/{RELEASE}/theme=transportation/type=segment/*.parquet"
)
QUERY = """
    SELECT ST_AsGeoJSON(geometry), class FROM read_parquet(?)
    WHERE subtype = 'road' AND class != 'unknown'
      AND coalesce(subclass, '') NOT IN ('sidewalk', 'crosswalk')
      AND bbox.xmin < ? AND bbox.xmax > ? AND bbox.ymin < ? AND bbox.ymax > ?
"""


def path_for(square: str) -> Path:
    return squares.DATA / "overture" / f"{square}.npz"


def connect() -> duckdb.DuckDBPyConnection:
    database = duckdb.connect()
    database.execute("INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial")
    database.execute("SET s3_region = 'us-west-2'; SET memory_limit = '2GB'")
    return database


def collect(database: duckdb.DuckDBPyConnection, path: Path) -> str:
    out = path_for(path.stem)
    if out.exists():
        return f"{path.stem}: already there"
    grid, (x_min, y_min, x_max, y_max) = squares.read_grid(path)
    rows = database.execute(QUERY, [SEGMENTS, x_max, x_min, y_max, y_min]).fetchall()
    lines: list[NDArray[np.float64]] = []
    classes: list[str] = []
    for line, kind in rows:
        projected = rasterio.warp.transform_geom(WGS84, grid.crs, json.loads(line))
        clipped = clip_lines(grid, [shape(projected)])
        lines += clipped
        classes += [kind] * len(clipped)
    out.parent.mkdir(parents=True, exist_ok=True)
    partial = out.with_suffix(".partial")
    with partial.open("wb") as file:
        squares.write_lines(file, lines, classes)
    partial.rename(out)
    return f"{path.stem}: {len(lines)} lines"


def read(square: str) -> list[NDArray[np.float64]]:
    """Return the roads and trails in a square, in rows and columns."""
    return squares.read_lines(path_for(square))


def read_with_classes(square: str) -> tuple[list[NDArray[np.float64]], list[str]]:
    """Return them with the class of each, such as ``track`` or ``path``."""
    return read(square), squares.read_kinds(path_for(square))


def main() -> None:
    database = connect()
    for split in ("train", "validate"):
        for path in squares.paths(split):
            print(collect(database, path), flush=True)


if __name__ == "__main__":
    main()
