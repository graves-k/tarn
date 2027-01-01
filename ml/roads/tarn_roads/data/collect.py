"""Download terrain and mapped roads and trails: ``python -m tarn_roads.data.collect``.

Writes one ``.npz`` per 2 km square to ``data/roads``, and skips squares it already has.
"""

import json
import sys
import time
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import rasterio.warp
import requests
from rasterio.crs import CRS
from shapely.geometry import LineString, MultiLineString, box, mapping, shape
from shapely.strtree import STRtree
from tarn_data.elevation.areas import project, utm_zone
from tarn_data.elevation.datasets import DatasetId, get_dataset
from tarn_data.elevation.mosaic import fill_from_catalog, read_first_grid, resample, start_mosaic
from tarn_data.elevation.sampling import Grid
from tarn_data.elevation.search import search_items

from tarn_roads.data.sites import REGIONS

DATA = Path(__file__).parents[4] / "data" / "roads"
SERVICE = "https://carto.nationalmap.gov/arcgis/rest/services/transportation/MapServer"
ROADS = (29, 30, 31, 32, 33, 35, 36)
"""Highways, connecting roads, local roads, ramps, 4WD roads, and closed roads."""
TRAILS = (37,)
LAND_TRAILS = "trailtype = 'Terra Trail'"
"""The others are canoe routes along rivers, and snow routes that leave no mark on the ground."""
SIZE = 2048
"""Cells of 1 m along each side of a square."""
PER_REGION = {"train": 6, "validate": 3, "test": 3}
ROAD, TRAIL = 1, 2
WGS84 = CRS.from_epsg(4326)


def fetch_lines(layers: tuple[int, ...], bounds: tuple[float, ...]) -> list[LineString]:
    lines: list[LineString] = []
    for layer in layers:
        where = LAND_TRAILS if layer in TRAILS else "1=1"
        lines += fetch_layer(f"{SERVICE}/{layer}", where, bounds)
    return lines


def fetch_layer(url: str, where: str, bounds: tuple[float, ...]) -> list[LineString]:
    """Read the lines of one map layer that touch some bounds, in degrees."""
    lines: list[LineString] = []
    offset = 0
    while True:
        params = {
            "geometry": ",".join(map(str, bounds)),
            "geometryType": "esriGeometryEnvelope",
            "inSR": "4326",
            "outSR": "4326",
            "where": where,
            "outFields": "objectid",
            "resultOffset": str(offset),
            "f": "geojson",
        }
        page = get_json(f"{url}/query", params)
        for feature in page["features"]:
            if feature["geometry"]:
                geometry = shape(feature["geometry"])
                parts = geometry.geoms if isinstance(geometry, MultiLineString) else [geometry]
                lines += [part for part in parts if isinstance(part, LineString)]
        more = page.get("exceededTransferLimit") or page.get("properties", {}).get(
            "exceededTransferLimit"
        )
        if not more or not page["features"]:
            return lines
        offset += len(page["features"])


def get_json(url: str, params: dict[str, str]) -> dict:
    for attempt in range(4):
        try:
            response = requests.get(url, params=params, timeout=90)
            response.raise_for_status()
            page = response.json()
            if "features" in page:
                return page
            problem = str(page)[:200]  # The service reports errors with status 200.
        except requests.RequestException as error:
            problem = str(error)
        time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"{url}: {problem}")


def pick_squares(region: str) -> list[tuple[Grid, list[LineString], list[LineString]]]:
    """Choose the squares with the most trail, leaving out towns and unmapped land."""
    split, longitude, latitude = REGIONS[region]
    around = box(longitude - 0.06, latitude - 0.06, longitude + 0.06, latitude + 0.06)
    crs = utm_zone(around)

    def fetch(layers: tuple[int, ...]) -> list[LineString]:
        return [
            shape(rasterio.warp.transform_geom(WGS84, crs, mapping(line)))
            for line in fetch_lines(layers, around.bounds)
        ]

    roads, trails = fetch(ROADS), fetch(TRAILS)
    west, south, east, north = project(around, WGS84, crs).bounds
    road_tree, trail_tree = STRtree(roads), STRtree(trails)
    ranked = []
    for x in range(int(west), int(east) - SIZE, SIZE):
        for y in range(int(south) + SIZE, int(north), SIZE):
            square = box(x, y - SIZE, x + SIZE, y)
            road_m = sum(roads[i].intersection(square).length for i in road_tree.query(square))
            trail_m = sum(trails[i].intersection(square).length for i in trail_tree.query(square))
            if road_m < 20_000 and road_m + trail_m > 2_000:
                # Roads count too, but trails are rarer.
                score = min(trail_m, 8_000) * 2 + min(road_m, 8_000)
                grid = Grid(crs, (1.0, 0.0, float(x), 0.0, -1.0, float(y)), SIZE, SIZE)
                ranked.append((score, x, y, grid))
    ranked.sort(key=lambda entry: entry[:3], reverse=True)
    return [(grid, roads, trails) for *_, grid in ranked[: PER_REGION[split]]]


def read_square(grid: Grid) -> np.ndarray | None:
    dataset = get_dataset(DatasetId.LIDAR_1M)
    _, _, west, _, _, north = grid.transform
    # A little more than the square, since the files may use another coordinate system.
    area = project(box(west - 8, north - SIZE - 8, west + SIZE + 8, north + 8), grid.crs, WGS84)
    items = search_items(dataset.id, area, 20)
    first = read_first_grid([item.assets[dataset.asset_key].href for item in items], 0)
    if first is None:
        return None
    mosaic = start_mosaic(first, area)
    fill_from_catalog(mosaic, dataset, items)
    return resample(mosaic.values_m, mosaic.grid, grid)


def clip_lines(grid: Grid, lines: list[LineString]) -> list[np.ndarray]:
    """Return the parts of lines in a square, as rows and columns from its top left corner."""
    _, _, west, _, _, north = grid.transform
    square = box(west, north - SIZE, west + SIZE, north)
    clipped = []
    for line in lines:
        inside = line.intersection(square)
        for part in getattr(inside, "geoms", [inside]):
            if isinstance(part, LineString) and part.length >= 20:
                x, y = np.array(part.coords)[:, :2].T
                clipped.append(np.stack((north - y, x - west), axis=1))
    return clipped


def save_square(path: Path, grid: Grid, roads: list[LineString], trails: list[LineString]) -> bool:
    """Download a square's terrain and save it with its lines. Return whether there is lidar."""
    elevations = read_square(grid)
    if elevations is None or np.isnan(elevations).mean() > 0.02:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial")
    with partial.open("wb") as file:
        lines = clip_lines(grid, roads), clip_lines(grid, trails)
        parts = lines[0] + lines[1]
        np.savez_compressed(
            file,
            elevations_m=elevations,
            # Every line's points in one array, and how many belong to each line.
            points=np.concatenate(parts) if parts else np.empty((0, 2)),
            counts=[len(part) for part in parts],
            kinds=[ROAD] * len(lines[0]) + [TRAIL] * len(lines[1]),
            epsg=grid.crs.to_epsg(),
            transform=grid.transform,
        )
    partial.rename(path)
    return True


def collect(region: str) -> str:
    split = REGIONS[region][0]
    kept = []
    for number, (grid, roads, trails) in enumerate(pick_squares(region)):
        path = DATA / split / f"{region}-{number}.npz"
        if path.exists() or save_square(path, grid, roads, trails):
            kept.append(path.name)
        else:
            kept.append("no lidar")
    return json.dumps({region: kept})


def main() -> None:
    failed = 0
    # Reading rasters leaves memory behind, so every region gets a new process.
    with get_context("spawn").Pool(2, maxtasksperchild=1) as pool:
        jobs = {region: pool.apply_async(collect, (region,)) for region in REGIONS}
        for region, job in jobs.items():
            try:
                print(job.get(), flush=True)
            except Exception as error:
                failed += 1
                print(f"{region} failed: {error!r}", flush=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
