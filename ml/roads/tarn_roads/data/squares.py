"""Read the squares that ``collect`` saved."""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

import numpy as np
from numpy.typing import NDArray
from rasterio.crs import CRS
from shapely.geometry import box
from tarn_data.elevation.areas import project
from tarn_data.elevation.sampling import Grid

from tarn_roads.labels.align import Traced

DATA = Path(__file__).parents[4] / "data" / "roads"


@dataclass(frozen=True, slots=True)
class Square:
    name: str
    elevations_m: NDArray[np.float32]
    lines: list[NDArray[np.float64]]
    """Mapped roads and trails, in rows and columns."""
    kinds: NDArray[np.int64]
    """``ROAD`` or ``TRAIL``, for each line."""


TRACED = Path(__file__).parents[2] / "traced_more.json"


def read_traced(split: str) -> list[Traced]:
    """Return the parts of a split's squares where every track was traced by eye."""
    return [part for part in json.loads(TRACED.read_text()) if part["split"] == split]


def paths(split: str) -> list[Path]:
    return sorted((DATA / split).glob("*.npz"))


def read(path: Path) -> Square:
    with np.load(path) as saved:
        ends = np.cumsum(saved["counts"])[:-1]
        lines = np.split(saved["points"], ends)
        return Square(path.stem, saved["elevations_m"], lines, saved["kinds"])


def write_lines(
    file: BinaryIO, lines: list[NDArray[np.float64]], kinds: Sequence[int | str] = ()
) -> None:
    """Save every line's points in one array, and how many belong to each line."""
    points = np.concatenate(lines) if lines else np.empty((0, 2))
    counts = np.array([len(line) for line in lines], np.int64)
    np.savez_compressed(file, points=points, counts=counts, kinds=np.array(kinds))


def read_kinds(path: Path) -> list:
    with np.load(path) as saved:
        return saved["kinds"].tolist()


def read_grid(path: Path) -> tuple[Grid, tuple[float, float, float, float]]:
    """Return a square's grid, and its bounds in degrees."""
    with np.load(path) as saved:
        crs = CRS.from_epsg(int(saved["epsg"]))
        a, b, west, d, e, north = (float(value) for value in saved["transform"][:6])
        height, width = saved["elevations_m"].shape
    grid = Grid(crs, (a, b, west, d, e, north), width, height)
    around = project(box(west, north - height, west + width, north), crs, CRS.from_epsg(4326))
    return grid, around.bounds


def read_lines(path: Path) -> list[NDArray[np.float64]]:
    with np.load(path) as saved:
        if not len(saved["counts"]):
            return []
        return np.split(saved["points"], np.cumsum(saved["counts"])[:-1])
