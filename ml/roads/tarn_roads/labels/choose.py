"""Choose places where USGS and Overture lines lie on the real track, for ``prepare --good``.

Mapped lines are often tens of meters off, and many tracks aren't mapped, so most places would teach
a model something false. A tile is good if nearly all of its lines are already on a track in the
terrain, and nearly all of the tracks a model sees there are mapped.
"""

from typing import TypedDict

import numpy as np
from numpy.typing import NDArray

from tarn_roads.evaluate import to_center_lines
from tarn_roads.labels.align import Points, align, draw, near
from tarn_roads.utils.terrain import Floats

TILE = 512
STRIDE = 128
THRESHOLD = 0.5
CLOSE_M = 5
"""How far a mapped line may be from the track it stands for."""
SHORTEST_M = 250
"""How much good line a tile needs."""
ON_TRACK, MAPPED = 0.9, 0.8
"""The least share of mapped line that is on a track, and of visible track that is mapped."""
STREETS = {"residential", "service", "living_street", "motorway", "trunk", "primary"}
"""Classes of Overture roads that mean a town or a highway."""
MOST_STREET_M = 200

type Mask = NDArray[np.bool_]


class Tile(TypedDict):
    row: int
    column: int
    size: int
    good_m: int
    on_track: float
    mapped: float


def draw_whole(mask: Mask, line: Points) -> None:
    draw(mask, line, np.ones(len(line) - 1, np.bool_))


def compare(lines: list[Points], likeness: Floats) -> tuple[Mask, Mask]:
    """Return the tracks that mapped lines are close to, and the lines that aren't near those."""
    track, every = (np.zeros(likeness.shape, np.bool_) for _ in range(2))
    for line in lines:
        draw_whole(every, line)
        aligned = align(line, likeness, THRESHOLD)
        if aligned is not None:
            close = aligned.is_sure & (aligned.moved_m <= CLOSE_M)
            draw(track, aligned.points, close[1:] & close[:-1])
    return track, every & ~near(track, CLOSE_M * 2)


def choose(
    lines: list[Points], streets: list[Points], likely: Floats, likeness: Floats
) -> list[Tile]:
    """Return the good tiles of a square, best first and not overlapping."""
    track, off = compare(lines, likeness)
    street = np.zeros(likeness.shape, np.bool_)
    for line in streets:
        draw_whole(street, line)
    found = to_center_lines(likely, THRESHOLD)
    mapped = found & near(track, 10)
    ranked = []
    for row in range(0, track.shape[0] - TILE + 1, STRIDE):
        for column in range(0, track.shape[1] - TILE + 1, STRIDE):
            tile = (slice(row, row + TILE), slice(column, column + TILE))
            good_m, off_m = int(track[tile].sum()), int(off[tile].sum())
            if good_m < SHORTEST_M or street[tile].sum() > MOST_STREET_M:
                continue
            on_track = good_m / (good_m + off_m)
            share = int(mapped[tile].sum()) / max(int(found[tile].sum()), 1)
            if on_track >= ON_TRACK and share >= MAPPED:
                ranked.append((good_m * on_track * share, row, column, good_m, on_track, share))
    kept: list[Tile] = []
    for _, row, column, good_m, on_track, share in sorted(ranked, reverse=True):
        if all(abs(row - k["row"]) >= TILE or abs(column - k["column"]) >= TILE for k in kept):
            kept.append(
                {
                    "row": row,
                    "column": column,
                    "size": TILE,
                    "good_m": good_m,
                    "on_track": round(on_track, 2),
                    "mapped": round(share, 2),
                }
            )
    return kept
