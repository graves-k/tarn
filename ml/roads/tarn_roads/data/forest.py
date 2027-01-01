"""Clip the Forest Service's roads to the squares: ``python -m tarn_roads.data.forest``.

Its records say which roads are open and which are closed. Closed ones are mostly logging roads,
which no other source tells apart. Needs ``RoadCore_FS.zip`` in ``data/roads/forest_service``, from
https://data.fs.usda.gov/geodata/edw/edw_resources/shp/S_USA.RoadCore_FS.zip (430 MB).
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

SOURCE = squares.DATA / "forest_service" / "RoadCore_FS.zip"
CLOSED, HIGH_CLEARANCE = 1, 2
"""Maintenance levels. Roads from 3 to 5 are kept up for passenger cars."""
QUERY = """
    SELECT level, ST_AsGeoJSON(geom) FROM roads
    WHERE ST_Intersects(geom, ST_MakeEnvelope(?, ?, ?, ?))
"""


def path_for(square: str) -> Path:
    return squares.DATA / "forest" / f"{square}.npz"


def collect(database: duckdb.DuckDBPyConnection, path: Path) -> str:
    grid, bounds = squares.read_grid(path)
    lines: list[NDArray[np.float64]] = []
    kinds: list[int] = []
    for level, line in database.execute(QUERY, list(bounds)).fetchall():
        projected = rasterio.warp.transform_geom(WGS84, grid.crs, json.loads(line))
        clipped = clip_lines(grid, [shape(projected)])
        lines += clipped
        kinds += [level] * len(clipped)
    out = path_for(path.stem)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("wb") as file:
        squares.write_lines(file, lines, kinds)
    return f"{path.stem}: {kinds.count(CLOSED)} closed roads of {len(lines)}"


def read(square: str) -> tuple[list[NDArray[np.float64]], list[int]]:
    """Return the roads in a square, in rows and columns, and their maintenance levels."""
    return squares.read_lines(path_for(square)), squares.read_kinds(path_for(square))


def main() -> None:
    database = duckdb.connect()
    database.execute("INSTALL spatial; LOAD spatial; SET memory_limit = '2GB'")
    database.execute(
        "CREATE TABLE roads AS"
        " SELECT try_cast(left(OPER_MAINT, 1) AS INTEGER) AS level, geom FROM st_read(?)"
        " WHERE level BETWEEN 1 AND 5",
        [f"/vsizip/{SOURCE}/S_USA.RoadCore_FS.shp"],
    )
    for split in ("train", "validate"):
        for path in squares.paths(split):
            print(collect(database, path), flush=True)


if __name__ == "__main__":
    main()
