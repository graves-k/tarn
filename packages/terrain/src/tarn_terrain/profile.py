"""Terrain profiles: elevation along a path."""

from collections.abc import Sequence
from dataclasses import dataclass
from math import ceil

import numpy as np
from numpy.typing import NDArray
from pyproj import Geod

type FloatArray = NDArray[np.float64]

WGS84 = Geod(ellps="WGS84")


@dataclass(frozen=True, slots=True)
class PathSamples:
    """Evenly spaced points along a path, including both ends."""

    longitudes: FloatArray
    latitudes: FloatArray
    distances_m: FloatArray
    spacing_m: float


@dataclass(frozen=True, slots=True)
class ProfileStats:
    length_m: float
    min_elevation_m: float
    min_elevation_distance_m: float
    max_elevation_m: float
    max_elevation_distance_m: float
    mean_elevation_m: float
    net_change_m: float
    """Last elevation minus first."""
    ascent_m: float
    descent_m: float
    steepest_climb_percent: float
    steepest_descent_percent: float
    coverage_percent: float
    """Share of samples that have an elevation."""


class Path:
    """A line of longitude and latitude vertices, joined by the shortest route on the ellipsoid."""

    def __init__(self, coordinates: Sequence[tuple[float, float]]) -> None:
        self._longitudes = np.array([longitude for longitude, _ in coordinates], dtype=np.float64)
        self._latitudes = np.array([latitude for _, latitude in coordinates], dtype=np.float64)
        if np.any(np.abs(np.diff(self._longitudes)) > 180):
            raise ValueError("paths across the 180° meridian are not supported")
        azimuths, _, lengths = WGS84.inv(
            self._longitudes[:-1], self._latitudes[:-1], self._longitudes[1:], self._latitudes[1:]
        )
        self._azimuths = np.asarray(azimuths, dtype=np.float64)
        self._vertex_distances = np.concatenate(([0.0], np.cumsum(lengths)))
        self.length_m = float(self._vertex_distances[-1])

    def sample_count(self, spacing_m: float) -> int:
        return ceil(self.length_m / spacing_m) + 1

    def sample(self, spacing_m: float) -> PathSamples:
        """Sample at ``spacing_m`` or slightly less, so that the samples divide the path evenly."""
        distances = np.linspace(0, self.length_m, max(2, self.sample_count(spacing_m)))
        segments = np.searchsorted(self._vertex_distances, distances, side="right") - 1
        segments = np.clip(segments, 0, len(self._azimuths) - 1)
        longitudes, latitudes, _ = WGS84.fwd(
            self._longitudes[segments],
            self._latitudes[segments],
            self._azimuths[segments],
            distances - self._vertex_distances[segments],
        )
        return PathSamples(
            longitudes=np.asarray(longitudes, dtype=np.float64),
            latitudes=np.asarray(latitudes, dtype=np.float64),
            distances_m=distances,
            spacing_m=float(distances[1]),
        )


def climb(elevations: FloatArray, min_climb_m: float) -> tuple[float, float]:
    """Return total ascent and descent, ignoring rises and dips smaller than ``min_climb_m``.

    Without a threshold, noise in the data adds up to a large false climb.
    """
    totals = {1: 0.0, -1: 0.0}
    low = high = turn = extreme = float(elevations[0])
    direction = 0
    for value in elevations.tolist():
        if direction == 0:
            low, high = min(low, value), max(high, value)
            if value > low and value - low >= min_climb_m:
                direction, turn, extreme = 1, low, value
            elif value < high and high - value >= min_climb_m:
                direction, turn, extreme = -1, high, value
        elif (value - extreme) * direction >= 0:
            extreme = value
        elif abs(value - extreme) >= min_climb_m:
            totals[direction] += abs(extreme - turn)
            direction, turn, extreme = -direction, extreme, value
    if direction != 0:
        totals[direction] += abs(extreme - turn)
    return totals[1], totals[-1]


def summarize(distances_m: FloatArray, elevations: FloatArray, min_climb_m: float) -> ProfileStats:
    """Describe a profile. Missing elevations are NaN, and at least one must be present."""
    present = ~np.isnan(elevations)
    known, known_distances = elevations[present], distances_m[present]
    if known.size == 0:
        raise ValueError("the profile has no elevations")
    lowest, highest = int(np.argmin(known)), int(np.argmax(known))
    ascent, descent = climb(known, min_climb_m)

    # Differences next to a gap are NaN, so grades never span missing data.
    grades = np.diff(elevations) / np.diff(distances_m) * 100
    grades = grades[~np.isnan(grades)]
    return ProfileStats(
        length_m=float(distances_m[-1]),
        min_elevation_m=float(known[lowest]),
        min_elevation_distance_m=float(known_distances[lowest]),
        max_elevation_m=float(known[highest]),
        max_elevation_distance_m=float(known_distances[highest]),
        mean_elevation_m=float(known.mean()),
        net_change_m=float(known[-1] - known[0]),
        ascent_m=ascent,
        descent_m=descent,
        steepest_climb_percent=float(grades.max(initial=0.0)),
        steepest_descent_percent=float(-grades.min(initial=0.0)),
        coverage_percent=float(present.mean() * 100),
    )
