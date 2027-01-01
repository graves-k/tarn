"""Slide mapped lines onto the tracks they stand for, and turn them into labels.

Mapped roads and trails can be 40 m from the real ones, and many real ones aren't mapped.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import NotRequired, TypedDict

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage
from shapely.geometry import LineString

type Floats = NDArray[np.float32]
type Mask = NDArray[np.bool_]
type Points = NDArray[np.float64]
"""Rows and columns, in meters from the top left corner."""

STEP_M = 4
REACH_M = 40
"""How far a line may move sideways."""
CLOSE_REACH_M = 15
"""The same for lines from a source that is usually closer to the real track."""
SURVEYED_REACH_M = 8
"""The same for trails surveyed to within 5 m, which also leaves room for the lidar's own error."""
SHORTEST_M = 30
"""Shorter strips are more often rough ground than tracks."""
MAX_TURN = 3
"""How much further sideways a line may be from one step to the next."""
WINDOW = 9
"""Steps to average over when deciding whether a line follows a track."""
TRACK_M = 2.5
"""Half the width that is labeled as track."""
UNSURE_M = 7
"""Leave out cells between ``TRACK_M`` and this from a line: they may be track or not."""

BANK_M = 12
"""How far from the middle of a stream the model still mistakes banks for tracks."""
RIM_M = 10
"""How far from a cliff the model still mistakes its edge for a track."""
BESIDE_SHARE = 0.7
"""How much of a find must be that close. A road beside a stream or cliff soon leaves it."""

GROUND, TRACK, UNSURE, LOOKALIKE = 0, 1, 2, 3
"""``LOOKALIKE`` is ground that is easily mistaken for a track: stream banks and cliff edges.
Training looks at it more often."""


class Traced(TypedDict):
    """Part of a square, with every track in it, in rows and columns from the part's corner."""

    split: str
    square: str
    row: int
    column: int
    size: int
    lines: list[list[list[float]]]
    unsure: list[list[list[float]]]
    kinds: NotRequired[list[str | None]]
    """What each line is, as in ``types.NAMES``, or ``None`` if its shape doesn't show it."""


@dataclass(frozen=True, slots=True)
class Aligned:
    points: Points
    is_sure: NDArray[np.bool_]
    """Whether there is a visible track at each point."""
    moved_m: NDArray[np.float64]
    """How far each point is from the line as it was mapped."""


def align(
    line: Points, likeness: Floats, threshold: float, reach_m: int = REACH_M
) -> Aligned | None:
    """Find the path along a line that follows the most track, without sudden jumps."""
    path = LineString(line)
    if path.length < STEP_M * 5:
        return None
    count = int(path.length // STEP_M) + 1
    stations = np.array(
        [path.interpolate(distance).coords[0] for distance in np.linspace(0, path.length, count)]
    )
    ahead = np.gradient(ndimage.gaussian_filter1d(stations, 2, axis=0, mode="nearest"), axis=0)
    ahead /= np.maximum(np.linalg.norm(ahead, axis=1, keepdims=True), 1e-6)
    normals = np.stack((-ahead[:, 1], ahead[:, 0]), axis=1)
    offsets = np.arange(-reach_m, reach_m + 1)
    places = stations[:, None] + normals[:, None] * offsets[None, :, None]
    found = ndimage.map_coordinates(
        likeness, places.transpose(2, 0, 1) - 0.5, order=1, mode="constant"
    )

    # Moving away costs a little, so that a line prefers the closer of two similar tracks.
    gain = found - 0.15 * np.abs(offsets) / reach_m
    turns = np.arange(-MAX_TURN, MAX_TURN + 1)
    total = gain[0].copy()
    came_from = np.zeros(gain.shape, dtype=np.int64)
    for station in range(1, count):
        padded = np.pad(total, MAX_TURN, constant_values=-np.inf)
        choices = np.stack(
            [
                padded[MAX_TURN + turn : MAX_TURN + turn + len(offsets)] - 0.04 * abs(turn)
                for turn in turns
            ]
        )
        best = choices.argmax(axis=0)
        came_from[station] = np.arange(len(offsets)) + turns[best]
        total = choices[best, np.arange(len(offsets))] + gain[station]
    chosen = np.empty(count, dtype=np.int64)
    chosen[-1] = total.argmax()
    for station in range(count - 1, 0, -1):
        chosen[station - 1] = came_from[station, chosen[station]]
    every = np.arange(count)
    support = ndimage.uniform_filter1d(found[every, chosen], WINDOW, mode="nearest")
    moved_m = np.abs(offsets[chosen]).astype(np.float64)
    return Aligned(places[every, chosen], support >= threshold, moved_m)


def make_labels(
    lines: list[Points],
    likeness: Floats,
    threshold: float,
    streams: Mask | None = None,
    cliffs: Mask | None = None,
    close_lines: Sequence[Points] = (),
    strips: Floats | None = None,
    strip_threshold: float = 0.3,
    doubt_threshold: float | None = None,
    furthest_m: float = np.inf,
) -> NDArray[np.uint8]:
    """Label every cell as ground, track, unsure, or look-alike. Training ignores unsure cells.

    ``streams`` marks the middles of streams, from ``find_streams``, and ``cliffs`` marks cliffs.
    ``close_lines`` are mapped lines that need less sliding. ``strips`` is ``track_likeness``, which
    sees faint tracks that a model has yet to learn: mapped lines may follow them, and the others
    count as unsure, because calling them ground would teach the model to miss them. So is
    anything the model finds at least as likely as ``doubt_threshold``, and so are lines that have
    to move more than ``furthest_m``.
    """
    original, found = likeness, likeness >= threshold
    lookalikes = np.zeros(likeness.shape, dtype=np.bool_)
    if streams is not None:
        lookalikes |= find_beside(found, streams, BANK_M)
    if cliffs is not None:
        rims = find_beside(found, cliffs, RIM_M)
        lookalikes |= rims
        # Otherwise mapped lines nearby would slide onto the edge of the cliff.
        likeness = np.where(rims, 0, likeness)
    faint = np.zeros(likeness.shape, dtype=np.bool_)
    if strips is not None:
        faint = keep_long(strips >= strip_threshold)
        beside = np.zeros(likeness.shape, dtype=np.bool_)
        for feature, distance_m in ((streams, BANK_M), (cliffs, RIM_M)):
            if feature is not None:
                beside |= find_beside(faint, feature, distance_m)
        faint &= ~beside
        lookalikes |= beside
        likeness = np.maximum(likeness, np.where(beside, 0, strips))
    shape = likeness.shape
    track, mapped, unmatched = (np.zeros(shape, dtype=np.bool_) for _ in range(3))
    reaches = [REACH_M] * len(lines) + [CLOSE_REACH_M] * len(close_lines)
    for line, reach_m in zip([*lines, *close_lines], reaches, strict=True):
        draw(mapped, line, np.ones(len(line) - 1, dtype=np.bool_))
        aligned = align(line, likeness, threshold, reach_m)
        if aligned is None:
            draw(unmatched, line, np.ones(len(line) - 1, dtype=np.bool_))
            continue
        close = aligned.is_sure & (aligned.moved_m <= furthest_m)
        sure = close[1:] & close[:-1]
        draw(track, aligned.points, sure)
        draw(unmatched, aligned.points, ~sure)
    labels = np.full(shape, GROUND, dtype=np.uint8)
    # A track that isn't mapped would be a wrong example of ground.
    if doubt_threshold is not None:
        found = found | keep_long(original >= doubt_threshold)
    labels[ndimage.binary_dilation(found, iterations=3) | near(faint, 3)] = UNSURE
    labels[lookalikes] = LOOKALIKE
    labels[near(mapped, 10) | near(unmatched, 15) | near(track, UNSURE_M)] = UNSURE
    labels[near(track, TRACK_M)] = TRACK
    return labels


def label_traced(labels: NDArray[np.uint8], part: Traced) -> None:
    """Replace the labels in a part where every track was traced by eye."""
    size = part["size"]
    track, unsure = (np.zeros((size, size), dtype=np.bool_) for _ in range(2))
    for mask, lines in ((track, part["lines"]), (unsure, part["unsure"])):
        for line in lines:
            draw(mask, np.array(line, dtype=np.float64), np.ones(len(line) - 1, dtype=np.bool_))
    inside = np.full((size, size), GROUND, dtype=np.uint8)
    inside[near(unsure, 10) | near(track, UNSURE_M)] = UNSURE
    inside[near(track, TRACK_M)] = TRACK
    top, left = part["row"], part["column"]
    labels[top : top + size, left : left + size] = inside


def label_surveyed(labels: NDArray[np.uint8], lines: list[Points], likeness: Floats) -> None:
    """Make accurately surveyed trails the only tracks, along their whole length.

    They only slide a little, onto the track in the terrain. Every other track becomes unsure.
    """
    track = np.zeros(labels.shape, dtype=np.bool_)
    for line in lines:
        aligned = align(line, likeness, 0, SURVEYED_REACH_M)
        points = line if aligned is None else aligned.points
        draw(track, points, np.ones(len(points) - 1, dtype=np.bool_))
    labels[labels == TRACK] = UNSURE
    labels[near(track, UNSURE_M)] = UNSURE
    labels[near(track, TRACK_M)] = TRACK


def keep_long(mask: Mask) -> Mask:
    pieces, count = ndimage.label(mask, np.ones((3, 3)))
    keep = np.zeros(count + 1, dtype=np.bool_)
    for number, (rows, columns) in enumerate(ndimage.find_objects(pieces), 1):
        keep[number] = np.hypot(rows.stop - rows.start, columns.stop - columns.start) >= SHORTEST_M
    return keep[pieces]


def find_streams(lines: list[Points], channel: Floats, threshold: float) -> Mask:
    """Draw mapped streams where the terrain shows a channel, since they can be misplaced too."""
    streams = np.zeros(channel.shape, dtype=np.bool_)
    for line in lines:
        aligned = align(line, channel, threshold)
        if aligned is not None:
            draw(streams, aligned.points, aligned.is_sure[1:] & aligned.is_sure[:-1])
    return streams


def find_beside(found: Mask, feature: Mask, distance_m: float) -> Mask:
    """Return the finds that follow a stream or cliff for most of their length."""
    pieces, count = ndimage.label(found, np.ones((3, 3)))
    sizes = np.bincount(pieces.ravel(), minlength=count + 1)
    beside = np.bincount(pieces[near(feature, distance_m)], minlength=count + 1)
    follows = beside >= BESIDE_SHARE * sizes
    follows[0] = False
    return follows[pieces]


def near(mask: NDArray[np.bool_], distance_m: float) -> NDArray[np.bool_]:
    if not mask.any():
        return mask
    return ndimage.distance_transform_edt(~mask) <= distance_m


def draw(mask: NDArray[np.bool_], points: Points, segments: NDArray[np.bool_]) -> None:
    """Set the cells under a line, for the segments that are wanted."""
    for start, end in zip(points[:-1][segments], points[1:][segments], strict=True):
        count = int(np.abs(end - start).max()) + 2
        rows, columns = np.floor(np.linspace(start, end, count)).astype(np.int64).T
        inside = (rows >= 0) & (columns >= 0) & (rows < mask.shape[0]) & (columns < mask.shape[1])
        mask[rows[inside], columns[inside]] = True
