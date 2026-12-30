"""Draw elevations as a shaded, colored image, and ratings as a heatmap."""

from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

COLORS = ("#3a2416", "#7a4a26", "#b9793f", "#e2b57c", "#fbecd2")
"""Lowest to highest elevation, evenly spaced."""

RATING_COLORS = ("#22643d", "#378a58", "#5fb07c", "#98d3a9", "#dcf6e0")
"""Ratings from 0 to 1, evenly spaced. One hue, so that only lightness carries the meaning."""
UNRATED = -1.0
UNRATED_COLORS = ("#5a5f63", "#83898d")
"""Stripes, so that they don't pass for a rating."""
STRIPE_PIXELS = 4

SUN_AZIMUTH = np.radians(315)
SUN_ALTITUDE = np.radians(45)


def render(elevations: NDArray[np.float32], cell_m: float) -> NDArray[np.uint8]:
    """Return red, green, blue, and alpha. Pixels without data (NaN) are transparent."""
    present = ~np.isnan(elevations)
    image = np.zeros((*elevations.shape, 4), dtype=np.uint8)
    if not present.any():
        return image
    low, high = float(elevations[present].min()), float(elevations[present].max())
    position = (elevations[present] - low) / max(high - low, 1e-6)
    shade = hillshade(elevations, cell_m)[present]
    image[present, :3] = np.clip(blend(position, COLORS) * shade[:, None], 0, 255)
    image[present, 3] = 255
    return image


def render_ratings(ratings: NDArray[np.float32]) -> NDArray[np.uint8]:
    """Color ratings from 0 to 1. ``UNRATED`` pixels are striped, and NaN ones transparent.

    There is no shading, since it would look like a change in the rating.
    """
    image = np.zeros((*ratings.shape, 4), dtype=np.uint8)
    rated, unrated = ratings >= 0, ratings == UNRATED
    image[rated, :3] = np.rint(blend(ratings[rated], RATING_COLORS))
    rows, columns = np.nonzero(unrated)
    image[unrated, :3] = parse_colors(UNRATED_COLORS)[(rows + columns) // STRIPE_PIXELS % 2]
    image[rated | unrated, 3] = 255
    return image


def parse_colors(colors: Sequence[str]) -> NDArray[np.int64]:
    return np.array([[int(color[i : i + 2], 16) for i in (1, 3, 5)] for color in colors])


def blend(positions: NDArray[np.floating], colors: Sequence[str]) -> NDArray[np.float64]:
    """Return the red, green, and blue at positions from 0 to 1 along evenly spaced colors."""
    stops, channels = np.linspace(0, 1, len(colors)), parse_colors(colors)
    return np.stack([np.interp(positions, stops, channels[:, i]) for i in range(3)], axis=-1)


def hillshade(elevations: NDArray[np.float32], cell_m: float) -> NDArray[np.float64]:
    """Return a brightness for each pixel, where flat ground is 1."""
    # Repeat the edges, so that one row or column is enough to measure a slope.
    padded = np.pad(elevations.astype(np.float64), 1, mode="edge")
    south = np.nan_to_num((padded[2:, 1:-1] - padded[:-2, 1:-1]) / (2 * cell_m))
    east = np.nan_to_num((padded[1:-1, 2:] - padded[1:-1, :-2]) / (2 * cell_m))
    # The surface normal is (-east, south, 1) in east, north, up.
    toward_sun = (
        -east * np.sin(SUN_AZIMUTH) * np.cos(SUN_ALTITUDE)
        + south * np.cos(SUN_AZIMUTH) * np.cos(SUN_ALTITUDE)
        + np.sin(SUN_ALTITUDE)
    ) / np.sqrt(east**2 + south**2 + 1)
    return 0.35 + 0.65 * np.clip(toward_sun, 0, None) / np.sin(SUN_ALTITUDE)
