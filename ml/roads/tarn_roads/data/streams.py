"""Download mapped streams for the squares: ``python -m tarn_roads.data.streams``.

Stream banks look like tracks to the model, so ``prepare`` uses these as examples of what isn't
one. They come from the USGS National Hydrography Dataset (NHD). Squares that already have streams
are skipped, and so are the test squares, since only training needs streams.
"""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import rasterio.warp
from numpy.typing import NDArray
from rasterio.crs import CRS
from shapely.geometry import box, mapping, shape
from tarn_data.elevation.areas import project
from tarn_data.elevation.sampling import Grid

from tarn_roads.data import squares
from tarn_roads.data.collect import SIZE, WGS84, clip_lines, fetch_layer

FLOWLINES = "https://hydro.nationalmap.gov/arcgis/rest/services/nhd/MapServer/6"
STREAMS = "ftype = 460"
"""Leaves out canals and pipelines, which often have a road beside them, and the lines that only
join streams through lakes and wide rivers."""


def path_for(square: str) -> Path:
    return squares.DATA / "streams" / f"{square}.npz"


def collect(path: Path) -> str:
    out = path_for(path.stem)
    if out.exists():
        return f"{path.stem}: already there"
    with np.load(path) as saved:
        crs = CRS.from_epsg(int(saved["epsg"]))
        a, b, west, d, e, north = (float(value) for value in saved["transform"][:6])
    grid = Grid(crs, (a, b, west, d, e, north), SIZE, SIZE)
    around = project(box(west, north - SIZE, west + SIZE, north), crs, WGS84)
    found = [
        shape(rasterio.warp.transform_geom(WGS84, crs, mapping(line)))
        for line in fetch_layer(FLOWLINES, STREAMS, around.bounds)
    ]
    lines = clip_lines(grid, found)
    out.parent.mkdir(parents=True, exist_ok=True)
    partial = out.with_suffix(".partial")
    with partial.open("wb") as file:
        squares.write_lines(file, lines)
    partial.rename(out)
    length_m = sum(np.linalg.norm(np.diff(line, axis=0), axis=1).sum() for line in lines)
    return f"{path.stem}: {len(lines)} streams, {length_m / 1000:.1f} km"


def read(square: str) -> list[NDArray[np.float64]]:
    """Return the streams in a square, in rows and columns."""
    return squares.read_lines(path_for(square))


def main() -> None:
    found = [path for split in ("train", "validate") for path in squares.paths(split)]
    with ThreadPoolExecutor(4) as threads:
        for line in threads.map(collect, found):
            print(line, flush=True)


if __name__ == "__main__":
    main()
