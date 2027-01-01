"""Download squares with accurately surveyed hiking trails: ``python -m tarn_roads.data.parks``.

The National Park Service says how accurate each of its trails is. Those within 5 m can be trusted
even where no model sees a trail yet. Most are in deserts or Alaska, so this only uses parks with
dense forest. Adds training squares, and saves the surveyed trails of every training square.
"""

import sys
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import rasterio.warp
import shapely
from rasterio.crs import CRS
from shapely.geometry import LineString, box, mapping, shape
from shapely.strtree import STRtree
from tarn_data.elevation.areas import project, utm_zone
from tarn_data.elevation.sampling import Grid

from tarn_roads.data import squares
from tarn_roads.data.collect import (
    ROADS,
    SIZE,
    TRAILS,
    WGS84,
    clip_lines,
    fetch_lines,
    get_json,
    save_square,
)
from tarn_roads.data.sites import REGIONS

TRAIL_LINES = (
    "https://mapservices.nps.gov/arcgis/rest/services/NationalDatasets/NPS_Public_Trails"
    "/FeatureServer/0/query"
)
PARKS = {"GRSM": 36, "NERI": 6}
"""The most squares to add from Great Smoky Mountains and from New River Gorge."""
ACCURATE = {">=1m and <5m", ">=50cm and <1m", ">=5cm and <50cm"}
LEAST_M = 2_500
"""How much surveyed trail a square needs."""
APART_M = 60_000
"""How far training squares stay from the validation and test regions."""


def path_for(square: str) -> Path:
    return squares.DATA / "parks" / f"{square}.npz"


def fetch_surveyed(park: str) -> list[LineString]:
    """Return a park's accurate trails, in degrees."""
    lines: list[LineString] = []
    offset = 0
    while True:
        params = {
            "where": f"UNITCODE = '{park}'",
            "outSR": "4326",
            # The server refuses a search with "<" in it, so the accuracy is checked here.
            "outFields": "XYACCURACY,TRLSTATUS,TRLTYPE",
            "orderByFields": "OBJECTID",
            "resultOffset": str(offset),
            "f": "geojson",
        }
        page = get_json(TRAIL_LINES, params)
        for feature in page["features"]:
            about = feature["properties"]
            if (
                feature["geometry"]
                and about["XYACCURACY"] in ACCURATE
                and about["TRLSTATUS"] == "Existing"
                and about["TRLTYPE"] == "Standard Terra Trail"
            ):
                geometry = shape(feature["geometry"])
                lines += getattr(geometry, "geoms", [geometry])
        more = page.get("exceededTransferLimit") or page.get("properties", {}).get(
            "exceededTransferLimit"
        )
        if not more or not page["features"]:
            return lines
        offset += len(page["features"])


def to_grid(lines: list[LineString], crs: CRS) -> list[LineString]:
    return [shape(rasterio.warp.transform_geom(WGS84, crs, mapping(line))) for line in lines]


def pick(lines: list[LineString], most: int) -> list[Grid]:
    """Choose the squares with the most surveyed trail, away from every other square's ground."""
    around = box(*shapely.total_bounds(lines))
    crs = utm_zone(around)
    trails = to_grid(lines, crs)
    tree = STRtree(trails)
    west, south, east, north = project(around, WGS84, crs).bounds
    taken = []
    for path in squares.paths("train"):
        _, bounds = squares.read_grid(path)
        if box(*bounds).intersects(around):
            taken.append(project(box(*bounds), WGS84, crs))
    held_back = [
        project(box(x - 0.06, y - 0.06, x + 0.06, y + 0.06), WGS84, crs)
        for split, x, y in REGIONS.values()
        if split != "train" and abs(x - around.centroid.x) < 5 and abs(y - around.centroid.y) < 5
    ]
    ranked = []
    for x in range(int(west), int(east), SIZE // 2):
        for y in range(int(south), int(north) + SIZE, SIZE // 2):
            square = box(x, y - SIZE, x + SIZE, y)
            length_m = sum(trails[i].intersection(square).length for i in tree.query(square))
            if length_m >= LEAST_M and all(square.distance(far) >= APART_M for far in held_back):
                ranked.append((length_m, x, y))
    chosen: list[Grid] = []
    for _, x, y in sorted(ranked, reverse=True):
        square = box(x, y - SIZE, x + SIZE, y)
        if len(chosen) < most and not any(square.intersection(t).area > 100 for t in taken):
            taken.append(square)
            chosen.append(Grid(crs, (1.0, 0.0, float(x), 0.0, -1.0, float(y)), SIZE, SIZE))
    return chosen


def collect(path: Path, grid: Grid) -> str:
    _, _, west, _, _, north = grid.transform
    bounds = project(box(west, north - SIZE, west + SIZE, north), grid.crs, WGS84).bounds
    roads, trails = (to_grid(fetch_lines(layers, bounds), grid.crs) for layers in (ROADS, TRAILS))
    return f"{path.stem}: {'saved' if save_square(path, grid, roads, trails) else 'no lidar'}"


def save_surveyed(path: Path, tree: STRtree) -> float:
    """Save the surveyed trails in a square, if it has any. Return their length."""
    grid, bounds = squares.read_grid(path)
    near = [tree.geometries[i] for i in tree.query(box(*bounds))]
    lines = clip_lines(grid, to_grid(near, grid.crs))
    if not lines:
        return 0
    out = path_for(path.stem)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("wb") as file:
        squares.write_lines(file, lines)
    return float(sum(np.linalg.norm(np.diff(line, axis=0), axis=1).sum() for line in lines))


def main() -> None:
    surveyed = {park: fetch_surveyed(park) for park in PARKS}
    jobs = []
    for park, most in PARKS.items():
        folder = squares.DATA / "train"
        # Squares that are there already would change the choice, so choose only once.
        if not list(folder.glob(f"park-{park.lower()}-*.npz")):
            for number, grid in enumerate(pick(surveyed[park], most)):
                jobs.append((folder / f"park-{park.lower()}-{number}.npz", grid))
    failed = 0
    # Reading rasters leaves memory behind, so every square gets a new process.
    with get_context("spawn").Pool(2, maxtasksperchild=1) as pool:
        for job in [pool.apply_async(collect, job) for job in jobs]:
            try:
                print(job.get(), flush=True)
            except Exception as error:
                failed += 1
                print(f"failed: {error!r}", flush=True)
    tree = STRtree([line for lines in surveyed.values() for line in lines])
    for path in squares.paths("train"):
        if length_m := save_surveyed(path, tree):
            print(f"{path.stem}: {length_m / 1000:.1f} km surveyed", flush=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
