"""Where water goes: which way each cell drains, and how much land drains through it."""

import heapq
from collections import deque
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

type FloatArray = NDArray[np.float64]
type IntArray = NDArray[np.int64]
type Mask = NDArray[np.bool_]

NEIGHBORS = ((-1, 0), (0, -1), (0, 1), (1, 0), (-1, -1), (-1, 1), (1, -1), (1, 1))
"""Rows and columns to add to reach each neighbor."""


@dataclass(frozen=True, slots=True)
class Drainage:
    """Arrays have the terrain's shape, and refer to cells by their flat index."""

    filled_m: FloatArray
    """Elevations with every hollow filled to the level where it would spill. NaN without data."""
    downstream: IntArray
    """The cell each cell drains to, or -1 where water leaves the terrain."""
    cells: IntArray
    """How many cells drain through each cell, including itself."""
    reaches_edge: Mask
    """Whether some of that land is at the edge of the data, so there may be more beyond it."""
    rank: IntArray
    """Numbers the cells so that everything upstream of a cell directly follows it: the land that
    drains through ``c`` has ranks from ``rank[c]`` up to ``rank[c] + cells[c]``."""


def drain(elevations_m: FloatArray) -> Drainage:
    """Trace water over terrain. Hollows fill up and spill over their lowest edge."""
    width = elevations_m.shape[1]
    # A border without data means every real cell has eight neighbors.
    padded = np.pad(elevations_m, 1, constant_values=np.nan)
    stride = width + 2
    steps = [row * stride + column for row, column in NEIGHBORS]

    filled, parents, order = _flood(padded, steps)
    downstream = _steepest(filled, parents, steps)
    present = ~np.isnan(padded)
    edge = present & (downstream < 0)

    targets: list[int] = downstream.ravel().tolist()
    cells: list[int] = present.ravel().astype(np.int64).tolist()
    touches: list[bool] = edge.ravel().tolist()
    for cell in reversed(order):
        target = targets[cell]
        if target >= 0:
            cells[target] += cells[cell]
            touches[target] = touches[target] or touches[cell]

    rank = [0] * padded.size
    free = [0] * padded.size
    next_root = 0
    for cell in order:
        target = targets[cell]
        if target < 0:
            rank[cell] = next_root
            next_root += cells[cell]
        else:
            rank[cell] = free[target]
            free[target] += cells[cell]
        free[cell] = rank[cell] + 1

    inner = (slice(1, -1), slice(1, -1))
    rows, columns = np.divmod(downstream[inner], stride)
    # Copies, since flattening a slice of a larger array would copy it each time.
    return Drainage(
        filled_m=filled[inner].copy(),
        downstream=np.where(downstream[inner] < 0, -1, (rows - 1) * width + columns - 1),
        cells=np.array(cells, dtype=np.int64).reshape(padded.shape)[inner].copy(),
        reaches_edge=np.array(touches, dtype=np.bool_).reshape(padded.shape)[inner].copy(),
        rank=np.array(rank, dtype=np.int64).reshape(padded.shape)[inner].copy(),
    )


def _flood(padded: FloatArray, steps: list[int]) -> tuple[FloatArray, IntArray, list[int]]:
    """Fill hollows, working inward from the edges of the data and always from the lowest cell.

    Also returns the cell that each cell was reached from, and the order they were reached in,
    which never goes down (Barnes et al., 2014, "Priority-flood").
    """
    present = ~np.isnan(padded)
    surrounded = present.copy()
    for step in steps:
        surrounded &= np.roll(present, -step)
    seeds: list[int] = np.flatnonzero(present & ~surrounded).tolist()

    levels: list[float] = padded.ravel().tolist()
    done: list[bool] = (~present).ravel().tolist()
    parents = [-1] * padded.size
    order: list[int] = []
    heap = [(levels[cell], cell) for cell in seeds]
    heapq.heapify(heap)
    for cell in seeds:
        done[cell] = True
    hollow: deque[int] = deque()
    while heap or hollow:
        cell = hollow.popleft() if hollow else heapq.heappop(heap)[1]
        order.append(cell)
        level = levels[cell]
        for step in steps:
            neighbor = cell + step
            if done[neighbor]:
                continue
            done[neighbor] = True
            parents[neighbor] = cell
            if levels[neighbor] <= level:
                levels[neighbor] = level
                hollow.append(neighbor)
            else:
                heapq.heappush(heap, (levels[neighbor], neighbor))
    shape = padded.shape
    return (
        np.array(levels, dtype=np.float64).reshape(shape),
        np.array(parents, dtype=np.int64).reshape(shape),
        order,
    )


def _steepest(filled: FloatArray, parents: IntArray, steps: list[int]) -> IntArray:
    """Drain each cell to its steepest neighbor, or across flat ground the way it was reached."""
    downstream = parents.copy()
    best = np.zeros(filled.shape)
    index = np.arange(filled.size).reshape(filled.shape)
    for step, (row, column) in zip(steps, NEIGHBORS, strict=True):
        slope = (filled - np.roll(filled, -step)) / np.hypot(row, column)
        # Comparisons with NaN are false, so water never enters missing data here.
        steeper = (slope > best) & (parents >= 0)
        best[steeper] = slope[steeper]
        downstream[steeper] = index[steeper] + step
    return downstream
