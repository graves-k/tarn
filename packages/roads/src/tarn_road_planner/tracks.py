"""Find roads and trails in 1 m lidar with a neural network, and move mapped ones onto them.

The network comes from ``ml/roads``, which trains it and exports ``tracks.onnx``. What it sees must
be the same there and here, so keep ``to_channels``, ``find_likeness``, ``to_center_lines``, and
``align`` in step with that project's ``utils/terrain.py``, ``model.py``, ``evaluate.py``, and
``labels/align.py``.
"""

# These packages have no type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false
# pyright: reportArgumentType=false, reportGeneralTypeIssues=false

import logging
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import numpy as np
import onnxruntime
from numpy.typing import NDArray
from scipy import ndimage
from scipy.sparse import coo_array
from scipy.sparse.csgraph import connected_components
from scipy.spatial import KDTree
from skimage.morphology import skeletonize

from tarn_road_planner.routing import resample_line

type Floats = NDArray[np.float32]
type Mask = NDArray[np.bool_]
type Points = NDArray[np.float64]
"""Rows and columns in meters, from the top left corner of the first cell."""

MODEL_STEPS = 5
"""Raise this when finds are turned into lines differently, so that areas are searched again."""
MODEL = Path(__file__).with_name("tracks.onnx")
GPU = "CUDAExecutionProvider"
THRESHOLD = 0.5
TILE = 512
OVERLAP = 64
"""Tile edges lack context, so tiles overlap and only their middles count."""
MARGIN_M = 200
"""Terrain to read around an area, so that its edges have context. The widest blur reaches 120 m."""
SHORTEST_M = 25
"""Shorter pieces are dropped before joining. ``ml/roads`` uses 40, because it joins nothing."""
JOIN_GAP_M = 60
"""The widest gap to bridge between two lines that head for each other."""
JOIN_TURN_DEGREES = 30
"""How far each line may turn to cross the gap."""
HEADING_POINTS = 20
"""About how many meters at the end of a line show where it is heading."""
SHORTEST_NETWORK_M = 100
"""Connected lines that are shorter than this in total, after joining, are left out. A single line
this long is kept even in a tangle."""
SPUR_M = 10
"""Shorter branches come from thinning a wide strip."""
TANGLE_M = 40
"""Lines that fork more often than this, on average, are boulders, quarries, or rough ground."""
THREADS = 4

STEP_M = 4
MAX_TURN = 3
"""How much further sideways a line may be from one step to the next."""
WINDOW = 9
"""Steps to average over when deciding whether a line follows a track."""

logger = logging.getLogger(__name__)


@cache
def load_model() -> onnxruntime.InferenceSession:
    """Load the network onto the CPU."""
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = THREADS
    return onnxruntime.InferenceSession(MODEL, options, ["CPUExecutionProvider"])


def load_on_gpu() -> onnxruntime.InferenceSession:
    """Load the network onto an NVIDIA GPU. Not kept, so that other programs can use its memory."""
    onnxruntime.preload_dlls()
    # Only errors. It warns about each layer that the setting below makes slower.
    onnxruntime.set_default_logger_severity(3)
    # The faster methods differ by up to 0.008 from the CPU, which can move or drop a line.
    settings = {"cudnn_conv_algo_search": "DEFAULT"}
    session = onnxruntime.InferenceSession(MODEL, providers=[(GPU, settings)])
    # It goes to the CPU without an error if the GPU can't be used.
    if GPU not in session.get_providers():
        raise RuntimeError("the GPU can't be used")
    return session


def model_name() -> str:
    """Name the network, and the version of the steps after it."""
    return f"{MODEL_STEPS}/" + load_model().get_modelmeta().custom_metadata_map["name"]


def to_channels(elevations_m: Floats) -> Floats:
    """Describe the shape of the ground around each 1 m cell, whatever its height."""
    ground = fill(elevations_m)
    # 0.7 m of blur removes the scanner's noise, but not a footpath.
    rows, columns = np.gradient(ndimage.gaussian_filter(ground, 0.7))
    channels = [np.hypot(rows, columns) - 0.3]
    # Height above the average nearby: paths, roads, then valleys and ridges.
    for blur_m, scale_m in ((3, 0.15), (10, 0.7), (30, 4.0)):
        channels.append((ground - ndimage.gaussian_filter(ground, blur_m)) / scale_m)
    return np.clip(np.stack(channels), -4, 4).astype(np.float32)


def fill(elevations_m: Floats) -> Floats:
    """Fill gaps with the nearest elevation."""
    missing = np.isnan(elevations_m)
    if not missing.any():
        return elevations_m
    nearest = ndimage.distance_transform_edt(missing, return_distances=False, return_indices=True)
    return elevations_m[tuple(nearest)]


def find_likeness(elevations_m: Floats) -> Floats:
    """Return how likely each 1 m cell is to be a track, from 0 to 1."""
    channels = to_channels(elevations_m)
    _, height, width = channels.shape
    step = TILE - 2 * OVERLAP
    below, right = -height % step, -width % step
    padding = ((0, 0), (OVERLAP, OVERLAP + below), (OVERLAP, OVERLAP + right))
    padded = np.pad(channels, padding, mode="edge")
    likeness = run_network(padded, height + below, width + right)[:height, :width]
    likeness[np.isnan(elevations_m)] = 0
    return likeness


def run_network(padded: Floats, height: int, width: int) -> Floats:
    """Use the GPU if this has the version of ONNX Runtime for it, and the CPU if that fails."""
    if GPU in onnxruntime.get_available_providers():
        try:
            likeness = run_tiles(load_on_gpu(), padded, height, width)
        except Exception:
            # Its memory may be full, such as while a model is training.
            logger.warning("Looking for tracks on the CPU, because the GPU failed", exc_info=True)
        else:
            logger.info("Looked for tracks on the GPU")
            return likeness
    return run_tiles(load_model(), padded, height, width)


def run_tiles(
    model: onnxruntime.InferenceSession, padded: Floats, height: int, width: int
) -> Floats:
    step = TILE - 2 * OVERLAP
    likeness = np.empty((height, width), dtype=np.float32)
    for row in range(0, height, step):
        for column in range(0, width, step):
            tile = padded[None, :, row : row + TILE, column : column + TILE]
            output = np.asarray(model.run(None, {"terrain": tile})[0])[0]
            likeness[row : row + step, column : column + step] = output[
                OVERLAP:-OVERLAP, OVERLAP:-OVERLAP
            ]
    return likeness


def to_center_lines(found: Mask) -> Mask:
    """Thin finds to lines one cell wide, without the short pieces."""
    thin = np.asarray(skeletonize(found), dtype=np.bool_)
    pieces, count = ndimage.label(thin, np.ones((3, 3)))
    sizes = np.bincount(pieces.ravel(), minlength=count + 1)
    return thin & (sizes >= SHORTEST_M)[pieces]


def trace_lines(thin: Mask) -> list[Points]:
    """Turn lines one cell wide into points. Lines split where they meet, and share that point."""
    cells = np.argwhere(thin)
    number = {(int(row), int(column)): index for index, (row, column) in enumerate(cells)}
    around = [(down, right) for down in (-1, 0, 1) for right in (-1, 0, 1) if down or right]
    near = [
        [
            number[row + down, column + right]
            for down, right in around
            if (row + down, column + right) in number
        ]
        for row, column in number
    ]
    # Several cells can touch where lines meet, so treat each group as one place.
    forks = np.zeros_like(thin)
    busy = np.array([len(found) > 2 for found in near], dtype=np.bool_)
    forks[tuple(cells[busy].T)] = True
    groups, count = ndimage.label(forks, np.ones((3, 3)))
    group_of = groups[tuple(cells.T)]
    middles = np.array(ndimage.center_of_mass(forks, groups, np.arange(1, count + 1)))

    lines: list[Points] = []
    visited = np.zeros(len(cells), dtype=np.bool_)

    def follow(start: int, following: int) -> None:
        """Walk from a fork or an end to the next one."""
        path = [start, following]
        while not group_of[path[-1]]:
            visited[path[-1]] = True
            # Right after a fork, a cell can touch two of the fork's cells.
            ahead = [
                index
                for index in near[path[-1]]
                if index not in path[-2:]
                and not (len(path) == 2 and group_of[start] and group_of[index] == group_of[start])
                and (group_of[index] or not visited[index])
            ]
            if not ahead:
                break
            path.append(next((index for index in ahead if group_of[index]), ahead[0]))
        points = cells[path].astype(np.float64)
        ends = [int(group_of[path[0]]), int(group_of[path[-1]])]
        for end, group in zip((0, -1), ends, strict=True):
            if group:
                points[end] = middles[group - 1]
        # A short branch with a loose end is a leftover of thinning.
        if sum(group > 0 for group in ends) != 1 or len(path) > SPUR_M:
            lines.append(points + 0.5)

    for index in np.flatnonzero(group_of):
        for following in near[index]:
            if not group_of[following] and not visited[following]:
                follow(int(index), following)
    for index, found in enumerate(near):
        if len(found) == 1 and not visited[index] and not group_of[index]:
            visited[index] = True
            follow(index, found[0])
    # What is left are loops without a fork.
    for index, found in enumerate(near):
        if found and not visited[index] and not group_of[index]:
            visited[index] = True
            before = len(lines)
            follow(index, found[0])
            if len(lines) > before and np.abs(lines[-1][-1] - lines[-1][0]).max() <= 1:
                lines[-1] = np.concatenate((lines[-1], lines[-1][:1]))
    return lines


def group_lines(lines: list[Points]) -> tuple[NDArray[np.int64], NDArray[np.float64]]:
    """Number the groups of connected lines, and return each line's group and length."""
    first_at: dict[tuple[float, float], int] = {}
    pairs = [
        (index, first_at.setdefault((float(line[end, 0]), float(line[end, 1])), index))
        for index, line in enumerate(lines)
        for end in (0, -1)
    ]
    one, other = np.array(pairs).T
    links = coo_array((np.ones(len(one)), (one, other)), shape=(len(lines), len(lines)))
    group = connected_components(links, directed=False)[1]
    lengths = [float(np.linalg.norm(np.diff(line, axis=0), axis=1).sum()) for line in lines]
    return group, np.array(lengths)


def drop_tangles(lines: list[Points]) -> list[Points]:
    """Leave out connected lines that keep forking, as on rocky ground or in a quarry.

    Long ones among them stay, such as the road that leads there.
    """
    if not lines:
        return []
    group, lengths = group_lines(lines)
    counts = np.bincount(group)
    is_tangle = (counts >= 3) & (np.bincount(group, lengths) / counts < TANGLE_M)
    keep = ~is_tangle[group] | (lengths >= SHORTEST_NETWORK_M)
    return [line for line, is_kept in zip(lines, keep, strict=True) if is_kept]


def join_lines(lines: list[Points]) -> list[Points]:
    """Add a straight line across each short gap between two loose ends that head for each other."""
    if not lines:
        return []
    ends = np.array([line[end] for line in lines for end in (0, -1)])
    inner = np.array(
        [side[min(HEADING_POINTS, len(side) - 1)] for line in lines for side in (line, line[::-1])]
    )
    ahead = ends - inner
    ahead /= np.maximum(np.linalg.norm(ahead, axis=1, keepdims=True), 1e-6)
    _, place, uses = np.unique(ends, axis=0, return_inverse=True, return_counts=True)
    is_loose = uses[place.ravel()] == 1

    straight = np.cos(np.radians(JOIN_TURN_DEGREES))
    gaps: list[tuple[float, int, int]] = []
    for one, other in KDTree(ends).query_pairs(JOIN_GAP_M):
        across = ends[other] - ends[one]
        width = float(np.linalg.norm(across))
        if (
            is_loose[one]
            and is_loose[other]
            and one // 2 != other // 2  # Not the two ends of one line.
            and min(ahead[one] @ across, -ahead[other] @ across) >= straight * width
        ):
            gaps.append((width, one, other))
    bridges: list[Points] = []
    for _, one, other in sorted(gaps):
        if is_loose[one] and is_loose[other]:
            is_loose[[one, other]] = False
            bridges.append(ends[[one, other]])
    return [*lines, *bridges]


def drop_short_networks(lines: list[Points]) -> list[Points]:
    """Leave out groups of connected lines that are short in total."""
    if not lines:
        return []
    group, lengths = group_lines(lines)
    is_long = np.bincount(group, lengths) >= SHORTEST_NETWORK_M
    return [line for line, number in zip(lines, group, strict=True) if is_long[number]]


@dataclass(frozen=True, slots=True)
class Aligned:
    stations: Points
    """Evenly spaced points along the line as it was mapped."""
    shifts: Points
    """How far to move each, down and right."""
    is_sure: Mask
    """Whether there is a visible track there."""


def align(line: Points, likeness: NDArray[np.generic], reach_m: int) -> Aligned | None:
    """Find the path beside a line that follows the most track, without sudden jumps.

    Return None for lines that are too short to tell.
    """
    length = float(np.linalg.norm(np.diff(line, axis=0), axis=1).sum())
    if length < STEP_M * 5:
        return None
    stations = resample_line(line, STEP_M)
    count = len(stations)
    ahead = np.gradient(ndimage.gaussian_filter1d(stations, 2, axis=0, mode="nearest"), axis=0)
    ahead /= np.maximum(np.linalg.norm(ahead, axis=1, keepdims=True), 1e-6)
    normals = np.stack((-ahead[:, 1], ahead[:, 0]), axis=1)
    offsets = np.arange(-reach_m, reach_m + 1)
    places = stations[:, None] + normals[:, None] * offsets[None, :, None]
    found = ndimage.map_coordinates(
        likeness, places.transpose(2, 0, 1) - 0.5, output=np.float64, order=1, mode="constant"
    )

    # Moving away costs a little, so that a line prefers the closer of two similar tracks.
    gain = found - 0.15 * np.abs(offsets) / reach_m
    turns = np.arange(-MAX_TURN, MAX_TURN + 1)
    every = np.arange(len(offsets))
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
        came_from[station] = every + turns[best]
        total = choices[best, every] + gain[station]
    chosen = np.empty(count, dtype=np.int64)
    chosen[-1] = total.argmax()
    for station in range(count - 1, 0, -1):
        chosen[station - 1] = came_from[station, chosen[station]]
    support = ndimage.uniform_filter1d(found[np.arange(count), chosen], WINDOW, mode="nearest")
    return Aligned(stations, normals * offsets[chosen, None], support >= THRESHOLD)
