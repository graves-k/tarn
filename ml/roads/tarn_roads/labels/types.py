"""Label what kind of track each one is: main road, logging road, or trail."""

from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage

from tarn_roads.data import forest, overture
from tarn_roads.data.collect import TRAIL
from tarn_roads.data.squares import Square
from tarn_roads.labels.align import (
    CLOSE_REACH_M,
    REACH_M,
    TRACK,
    Floats,
    Mask,
    Points,
    Traced,
    align,
    draw,
    near,
)

UNKNOWN, MAIN_ROAD, LOGGING_ROAD, OTHER_TRAIL = 0, 1, 2, 3
NAMES = ("main road", "logging road", "trail")
MAIN_CLASSES = {
    "motorway",
    "trunk",
    "primary",
    "secondary",
    "tertiary",
    "residential",
    "unclassified",
}
TRAIL_CLASSES = {"path", "footway", "bridleway", "steps", "cycleway"}
SHARED_M = 12
"""Closer than this, two sources may mean the same track, so they must agree about its kind."""


def make_types(
    square: Square, likeness: Floats, threshold: float, labels: NDArray[np.uint8]
) -> NDArray[np.uint8]:
    """Return the kind of each cell of track, or ``UNKNOWN`` if no source says or they disagree."""
    forest_lines, levels = forest.read(square.name)
    mapped_lines, classes = overture.read_with_classes(square.name)
    trails = [line for line, kind in zip(square.lines, square.kinds, strict=True) if kind == TRAIL]
    sources: list[tuple[int, Sequence[Points], int]] = [
        (LOGGING_ROAD, pick(forest_lines, levels, {forest.CLOSED}), REACH_M),
        (UNKNOWN, pick(forest_lines, levels, {forest.HIGH_CLEARANCE}), REACH_M),
        (MAIN_ROAD, pick(forest_lines, levels, {3, 4, 5}), REACH_M),
        (MAIN_ROAD, pick(mapped_lines, classes, MAIN_CLASSES), CLOSE_REACH_M),
        (OTHER_TRAIL, pick(mapped_lines, classes, TRAIL_CLASSES), CLOSE_REACH_M),
        (OTHER_TRAIL, trails, REACH_M),
    ]
    places = {kind: np.zeros(labels.shape, dtype=np.bool_) for kind in range(4)}
    for kind, lines, reach_m in sources:
        for line in lines:
            aligned = align(line, likeness, threshold, reach_m)
            if aligned is not None:
                draw(places[kind], aligned.points, aligned.is_sure[1:] & aligned.is_sure[:-1])
    return combine(places, labels == TRACK)


def type_traced(types: NDArray[np.uint8], labels: NDArray[np.uint8], part: Traced) -> None:
    """Set the kinds of the lines that were traced by eye, where their pattern showed the kind."""
    size, top, left = part["size"], part["row"], part["column"]
    inside = (slice(top, top + size), slice(left, left + size))
    track = labels[inside] == TRACK
    for line, name in zip(part["lines"], part.get("kinds", []), strict=False):
        if name is None:
            continue
        mask = np.zeros((size, size), dtype=np.bool_)
        draw(mask, np.array(line, dtype=np.float64), np.ones(len(line) - 1, dtype=np.bool_))
        types[inside][near(mask, 4) & track] = NAMES.index(name) + 1


def combine(places: dict[int, Mask], track: Mask) -> NDArray[np.uint8]:
    types = np.zeros(track.shape, dtype=np.uint8)
    shared = {kind: near(mask, SHARED_M) for kind, mask in places.items()}
    for kind in (MAIN_ROAD, LOGGING_ROAD, OTHER_TRAIL):
        others = [mask for other, mask in shared.items() if other != kind]
        types[near(places[kind], 4) & track & ~np.logical_or.reduce(others)] = kind
    return types


def pick[T](lines: Sequence[Points], kinds: Sequence[T], wanted: set[T]) -> list[Points]:
    return [line for line, kind in zip(lines, kinds, strict=True) if kind in wanted]


def vote_by_track(shares: Floats, lines: Mask) -> Floats:
    """Give each piece of track, from one junction to the next, its average share of each kind.

    A single cell says little about the kind, and a track rarely changes kind between junctions.
    ``lines`` are center lines. Cells further than ``SHARED_M`` from any keep their own shares.
    """
    neighbors = ndimage.convolve(lines.astype(np.uint8), np.ones((3, 3), np.uint8), mode="constant")
    junctions = lines & (neighbors > 3)
    pieces, count = ndimage.label(lines & ~near(junctions, 1), np.ones((3, 3)))
    if not count:
        return shares
    distance, nearest = ndimage.distance_transform_edt(pieces == 0, return_indices=True)
    piece = np.where(distance <= SHARED_M, pieces[tuple(nearest)], 0)
    voted = shares.copy()
    for index, share in enumerate(shares):
        means = ndimage.mean(share, pieces, np.arange(count + 1))
        voted[index] = np.where(piece > 0, means[piece], share)
    return voted
