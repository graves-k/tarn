"""Score a model against hand-traced tracks: ``python -m tarn_roads.evaluate model.pt``.

Add ``--validate`` to use traced parts of the validation squares, for comparing choices.

``traced.json`` holds every track that Claude could see in random parts of the test regions. They
were traced from shaded terrain before any model had run there, and doubtful ones are listed as
unsure. USGS lines can't be the answer key, because they are often in the wrong place and leave out
many tracks.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage
from skimage.morphology import skeletonize

from tarn_roads.data import squares
from tarn_roads.labels.align import draw, near
from tarn_roads.model import predict
from tarn_roads.train import load
from tarn_roads.utils.terrain import to_channels, track_likeness

TRACED = Path(__file__).parents[1] / "traced.json"
TOLERANCE_M = 10
SHORTEST_M = 40
"""Shorter pieces are more often rocks and ditches than tracks."""
MARGIN = 256
"""Terrain to read around each part, so its edges have context."""

type Mask = NDArray[np.bool_]


def to_center_lines(likely: NDArray[np.float32], threshold: float) -> Mask:
    """Thin the likely cells to lines one cell wide, without the short pieces."""
    thin = skeletonize(likely >= threshold)
    pieces, count = ndimage.label(thin, np.ones((3, 3)))
    sizes = ndimage.sum_labels(thin, pieces, np.arange(count + 1))
    return thin & (sizes >= SHORTEST_M)[pieces]


def score(found: Mask, traced: Mask, unsure: Mask) -> tuple[int, int, int, int]:
    """Return traced cells that were found, all traced, found cells that are real, all found."""
    # Finds that may or may not be tracks count neither way.
    found = found & (near(traced, TOLERANCE_M) | ~near(unsure, TOLERANCE_M))
    return (
        int((traced & near(found, TOLERANCE_M)).sum()),
        int(traced.sum()),
        int((found & near(traced, TOLERANCE_M)).sum()),
        int(found.sum()),
    )


def draw_all(lines: list[list[list[float]]], size: int) -> Mask:
    mask = np.zeros((size, size), dtype=np.bool_)
    for line in lines:
        draw(mask, np.array(line, dtype=np.float64), np.ones(len(line) - 1, dtype=np.bool_))
    return mask


def describe(counts: NDArray[np.int64]) -> str:
    hit, traced, right, found = counts.tolist()
    recall, precision = hit / max(traced, 1), right / max(found, 1)
    f1 = 2 * precision * recall / max(precision + recall, 1e-9)
    return f"finds {recall:4.0%} of tracks, {precision:4.0%} of finds are real, F1 {f1:.2f}"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("model")
    parser.add_argument("--validate", action="store_true")
    options = parser.parse_args()
    model = load(options.model)
    split = "validate" if options.validate else "test"
    parts = squares.read_traced(split) if options.validate else json.loads(TRACED.read_text())
    methods = {
        "simple filter": ("filter", (0.3, 0.4, 0.5)),
        "U-Net": ("model", (0.3, 0.5, 0.7)),
    }
    totals: dict[tuple[str, float], list[tuple[int, int, int, int]]] = {}
    for part in parts:
        square = squares.read(squares.DATA / split / f"{part['square']}.npz")
        top, left, size = part["row"], part["column"], part["size"]
        rows = slice(max(0, top - MARGIN), top + size + MARGIN)
        columns = slice(max(0, left - MARGIN), left + size + MARGIN)
        ground = square.elevations_m[rows, columns]
        inner = (
            slice(top - rows.start, top - rows.start + size),
            slice(left - columns.start, left - columns.start + size),
        )
        likely = {
            "filter": track_likeness(ground),
            "model": predict(model, to_channels(ground)),
        }
        traced, unsure = draw_all(part["lines"], size), draw_all(part["unsure"], size)
        for name, (source, thresholds) in methods.items():
            for threshold in thresholds:
                found = to_center_lines(likely[source], threshold)[inner]
                totals.setdefault((name, threshold), []).append(score(found, traced, unsure))
        print(f"{part['square']}: {describe(np.array(totals['U-Net', 0.5][-1]))}")
    print()
    for (name, threshold), counts in totals.items():
        print(f"{name:13} at {threshold}: {describe(np.array(counts).sum(axis=0))}")


if __name__ == "__main__":
    main()
