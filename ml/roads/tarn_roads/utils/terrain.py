"""Turn elevations into what the model sees, and find track-like shapes without a model."""

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage

type Floats = NDArray[np.float32]

CHANNELS = 4
ANGLES = 12
SUNKEN_M = 0.6
CLIFF_SLOPE = 1.0
CLIFF_EXTRA_SLOPE = 0.6
"""How much steeper a cliff is than the hillside it is on. Leaves out slopes that are all steep."""
CLIFF_CELLS = 150
"""Smaller steep patches are more often boulders, or the cut side of a road."""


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


def halve(cells: Floats) -> Floats:
    """Average 0.5 m cells into 1 m cells."""
    rows, columns = cells.shape
    return cells.reshape(rows // 2, 2, columns // 2, 2).mean(axis=(1, 3))


def double(cells: Floats) -> Floats:
    """Cut 1 m cells into 0.5 m cells, smoothly and without moving anything."""
    rows, columns = (np.arange(2 * size) / 2 - 0.25 for size in cells.shape)
    places = np.meshgrid(rows, columns, indexing="ij")
    return ndimage.map_coordinates(cells, places, order=1, mode="nearest").astype(np.float32)


def track_likeness(elevations_m: Floats, keep_sunken: bool = False) -> Floats:
    """Score long, narrow strips that are flatter than the ground on both sides, from 0 to 1.

    This is only good enough to slide a mapped line onto a track nearby, and as a baseline.
    Old roads can be worn as deep as a stream, so ``keep_sunken`` keeps those for lines that are
    known to be tracks.
    """
    ground = ndimage.gaussian_filter(fill(elevations_m), 0.7)
    rows, columns = np.gradient(ground)
    slope = np.hypot(rows, columns)
    # Steep ground varies more, so compare with what is usual nearby.
    usual = ndimage.gaussian_filter(slope, 12) + 0.05
    best = np.zeros(slope.shape, dtype=np.float32)
    for angle in np.arange(ANGLES) * np.pi / ANGLES:
        for half_width in (1.0, 2.5):
            response = ndimage.convolve(slope, strip(angle, half_width), mode="nearest")
            best = np.maximum(best, response / usual)
    if keep_sunken:
        return np.clip(best, 0, 1).astype(np.float32)
    # Streams are narrow and flat too, but lie well below the ground around them.
    return np.where(is_sunken(elevations_m), 0, np.clip(best, 0, 1)).astype(np.float32)


def is_sunken(elevations_m: Floats) -> NDArray[np.bool_]:
    return ndimage.binary_dilation(depth_m(elevations_m) > SUNKEN_M, iterations=2)


def channel_likeness(elevations_m: Floats) -> Floats:
    """Score how much each cell looks like the bottom of a stream channel, from 0 to 1."""
    return np.clip(depth_m(elevations_m) / SUNKEN_M, 0, 1).astype(np.float32)


def depth_m(elevations_m: Floats) -> Floats:
    """Measure how far each cell lies below the ground around it."""
    ground = fill(elevations_m)
    return ndimage.gaussian_filter(ground, 10) - ndimage.gaussian_filter(ground, 1)


def find_cliffs(elevations_m: Floats) -> NDArray[np.bool_]:
    """Mark long, narrow bands that are much steeper than the ground around them."""
    ground = fill(elevations_m)
    steepness = slope_of(ground, 1.5)
    cliff = (steepness >= CLIFF_SLOPE) & (steepness - slope_of(ground, 15) >= CLIFF_EXTRA_SLOPE)
    pieces, count = ndimage.label(cliff, np.ones((3, 3)))
    is_cliff = np.bincount(pieces.ravel(), minlength=count + 1) >= CLIFF_CELLS
    is_cliff[0] = False
    return is_cliff[pieces]


def slope_of(ground: Floats, blur_m: float) -> Floats:
    rows, columns = np.gradient(ndimage.gaussian_filter(ground, blur_m))
    return np.hypot(rows, columns)


def strip(angle: float, half_width: float, length: int = 21) -> Floats:
    """A kernel that is negative along a strip and positive on both sides of it."""
    reach = length // 2
    y, x = np.mgrid[-reach : reach + 1, -reach : reach + 1]
    across = np.abs(y * np.cos(angle) - x * np.sin(angle))
    near = np.hypot(x, y) <= reach
    middle = near & (across <= half_width)
    sides = near & (across > half_width + 0.5) & (across <= half_width * 2 + 2)
    return (sides / sides.sum() - middle / middle.sum()).astype(np.float32)
