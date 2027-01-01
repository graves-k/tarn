"""Build 0.5 m terrain for the traced parts from raw lidar points.

Run it with ``uv run --with "laspy[lazrs]" --with pyproj python -m tarn_roads.experiments.points``.
Writes one ``.npz`` per part to ``data/roads/half``, and skips parts it already has. The points come
from the public copy of USGS lidar on Amazon, which can be read a block at a time. It lacks some
surveys.
"""

import argparse
import io
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from itertools import product

import laspy
import numpy as np
import requests
from numpy.typing import NDArray
from pyproj import CRS, Transformer
from scipy.interpolate import LinearNDInterpolator
from scipy.spatial import cKDTree
from shapely.geometry import Point, shape

from tarn_roads.data import squares
from tarn_roads.utils.terrain import halve

OUT = squares.DATA / "half"
SURVEYS = "https://raw.githubusercontent.com/hobuinc/usgs-lidar/master/boundaries/resources.geojson"
READERS = 3
MARGIN_M = 128
"""Ground around each part, enough for the widest blur."""
CELL_M = 0.5
TILE, TILE_MARGIN_M = 328, 20
GROUND = 2
FEET = (1.0, 0.3048, 1200 / 3937)
"""Heights may be in meters or either kind of foot. Files don't always say which."""
FURTHEST_M = 0.5
"""How much a survey may typically differ from the saved terrain before it is the wrong ground."""

type Floats = NDArray[np.float32]
type Points = NDArray[np.float64]
type Bounds = tuple[float, float, float, float]


def find_surveys(bounds: Bounds, epsg: int) -> list[tuple[str, str]]:
    """Return the name and address of each survey over some ground, newest first."""
    west, south, east, north = Transformer.from_crs(epsg, 4326, always_xy=True).transform_bounds(
        *bounds
    )
    middle = Point((west + east) / 2, (south + north) / 2)
    found = [
        (feature["properties"]["name"], feature["properties"]["url"])
        for feature in get(SURVEYS).json()["features"]
        if shape(feature["geometry"]).buffer(0).contains(middle)
    ]
    return sorted(found, key=lambda survey: year_of(survey[0]), reverse=True)


def year_of(survey: str) -> int:
    ordered = re.search(r"_[A-D](\d\d)(?:_|$)", survey)
    named = re.search(r"20[012]\d", survey)
    return 2000 + int(ordered[1]) if ordered else int(named[0]) if named else 0


@cache
def get(url: str) -> requests.Response:
    """Fetch something small that is needed more than once."""
    return fetch(url)


def fetch(url: str) -> requests.Response:
    problem = None
    for attempt in range(5):
        try:
            response = requests.get(url, timeout=60)
            response.raise_for_status()
            return response
        except requests.RequestException as error:
            problem = error
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"{url}: {problem!r}")


def list_blocks(root: str, cube: list[float], area: Bounds) -> list[str]:
    """Return the names of the blocks of points over an area, from coarse to fine."""
    blocks, waiting = [], ["0-0-0-0"]
    counts = get(f"{root}/ept-hierarchy/0-0-0-0.json").json()
    while waiting:
        key = waiting.pop()
        if counts.get(key) == -1:  # The counts below here are in a file of their own.
            counts = {**counts, **get(f"{root}/ept-hierarchy/{key}.json").json()}
        if not counts.get(key):
            continue
        depth, x, y, z = map(int, key.split("-"))
        side = (cube[3] - cube[0]) / 2**depth
        west, south = cube[0] + x * side, cube[1] + y * side
        if west > area[2] or west + side < area[0] or south > area[3] or south + side < area[1]:
            continue
        blocks.append(key)
        waiting += [
            f"{depth + 1}-{2 * x + right}-{2 * y + up}-{2 * z + high}"
            for right, up, high in product((0, 1), repeat=3)
        ]
    return blocks


def read_ground(url: str, bounds: Bounds, epsg: int) -> Points:
    """Return a survey's ground points in some bounds, with heights in its own units."""
    root = url.rsplit("/", 1)[0]
    about = get(url).json()
    if about["dataType"] != "laszip":
        raise RuntimeError(f"Can't read {about['dataType']}")
    crs = CRS.from_epsg(int(about["srs"]["horizontal"]))
    to_grid = Transformer.from_crs(crs, CRS.from_epsg(epsg), always_xy=True)
    west, south, east, north = to_grid.transform_bounds(*bounds, direction="INVERSE")

    def read(key: str) -> Points:
        points = laspy.read(io.BytesIO(fetch(f"{root}/ept-data/{key}.laz").content))
        x, y = np.asarray(points.x), np.asarray(points.y)
        keep = (x >= west) & (x <= east) & (y >= south) & (y <= north)
        keep &= np.asarray(points.classification) == GROUND
        x, y = to_grid.transform(x[keep], y[keep])
        return np.stack((x, y, np.asarray(points.z)[keep]), axis=1)

    with ThreadPoolExecutor(READERS) as threads:
        return np.concatenate(
            list(threads.map(read, list_blocks(root, about["bounds"], (west, south, east, north))))
        )


def to_terrain(ground: Points, bounds: Bounds) -> tuple[Floats, Floats]:
    """Return elevations joined up from the points, and how far the nearest point is."""
    west, south, east, north = bounds
    columns, rows = round((east - west) / CELL_M), round((north - south) / CELL_M)
    x = (np.arange(columns) + 0.5) * CELL_M
    y = north - south - (np.arange(rows) + 0.5) * CELL_M
    points = np.round(ground[:, :2] - (west, south), 2)
    # Points in the same place would make triangles without an area.
    points, first = np.unique(points, axis=0, return_index=True)
    levels, base = ground[first, 2], ground[:, 2].mean()
    heights, distance = (np.full((rows, columns), np.nan, np.float32) for _ in range(2))
    # Joining up all the points of a dense survey at once takes several GB.
    for row in range(0, rows, TILE):
        for column in range(0, columns, TILE):
            tile = (slice(row, row + TILE), slice(column, column + TILE))
            across, down = np.meshgrid(x[tile[1]], y[tile[0]])
            low = np.array([across.min(), down.min()]) - TILE_MARGIN_M
            high = np.array([across.max(), down.max()]) + TILE_MARGIN_M
            here = ((points >= low) & (points <= high)).all(axis=1)
            if here.sum() < 4:
                continue
            surface = LinearNDInterpolator(points[here], levels[here] - base)
            heights[tile] = surface(across, down) + base
            places = np.stack((across.ravel(), down.ravel()), axis=1)
            distance[tile] = cKDTree(points[here]).query(places)[0].reshape(across.shape)
    return heights, distance


def build(part: dict) -> tuple[dict | None, list[str]]:
    """Return a part's terrain from the newest survey that covers it, and notes on each try."""
    source = squares.DATA / part["split"] / f"{part['square']}.npz"
    with np.load(source) as saved:
        epsg = int(saved["epsg"])
        west, north = float(saved["transform"][2]), float(saved["transform"][5])
        whole = saved["elevations_m"]
    size = part["size"] + 2 * MARGIN_M
    top, left = part["row"] - MARGIN_M, part["column"] - MARGIN_M
    bounds = (west + left, north - top - size, west + left + size, north - top)
    # The margin can reach past the square, where there is nothing to compare with.
    known = np.full((size, size), np.nan, np.float32)
    rows = slice(max(0, top), min(whole.shape[0], top + size))
    columns = slice(max(0, left), min(whole.shape[1], left + size))
    known[rows.start - top : rows.stop - top, columns.start - left : columns.stop - left] = whole[
        rows, columns
    ]
    wide = (bounds[0] - 10, bounds[1] - 10, bounds[2] + 10, bounds[3] + 10)
    notes = []
    for survey, url in find_surveys(bounds, epsg):
        try:
            ground = read_ground(url, wide, epsg)
        except Exception as error:
            notes.append(f"{survey}: {error!r}"[:200])
            continue
        if len(ground) < 0.2 * size**2:
            notes.append(f"{survey}: only {len(ground)} ground points")
            continue
        heights, distance = to_terrain(ground, bounds)
        gaps = float((np.isnan(heights) | ~(distance <= 10)).mean())
        errors = [np.nanmedian(np.abs(halve(heights * unit) - known)) for unit in FEET]
        unit, error = FEET[int(np.argmin(errors))], float(min(errors))
        near = float((distance <= CELL_M).mean())
        notes.append(
            f"{survey}: {len(ground) / size**2:.1f} ground points per m2, {near:.0%} of cells"
            f" within 0.5 m of one, gaps {gaps:.1%}, typical difference {error:.2f} m"
        )
        if gaps > 0.03 or error > FURTHEST_M:
            continue
        terrain = {
            "elevations_m": heights * np.float32(unit),
            "distance_m": distance,
            "margin_m": MARGIN_M,
            "survey": survey,
        }
        return terrain, notes
    return None, notes or ["no survey here"]


def name_of(part: dict) -> str:
    return f"{part['square']}-{part['row']}-{part['column']}"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", help="Build just the parts of this square")
    options = parser.parse_args()
    parts = sorted(json.loads(squares.TRACED.read_text()), key=lambda part: part["square"])
    if options.only:
        parts = [part for part in parts if part["square"] == options.only]
    OUT.mkdir(parents=True, exist_ok=True)
    for part in parts:
        path = OUT / f"{name_of(part)}.npz"
        if not path.exists():
            try:
                terrain, notes = build(part)
            except Exception as error:
                terrain, notes = None, [repr(error)[:200]]
            if terrain:
                partial = path.with_suffix(".partial")
                with partial.open("wb") as file:
                    np.savez_compressed(file, **terrain)
                partial.rename(path)
            print(
                f"{path.stem}: {'saved' if terrain else 'FAILED'}. {'; '.join(notes)}", flush=True
            )


if __name__ == "__main__":
    main()
