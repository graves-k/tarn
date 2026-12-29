"""Draw elevations as a shaded, colored image."""

import numpy as np
from numpy.typing import NDArray

COLORS = ("#3a2416", "#7a4a26", "#b9793f", "#e2b57c", "#fbecd2")
"""Lowest to highest elevation, evenly spaced."""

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
    stops = np.linspace(0, 1, len(COLORS))
    channels = np.array([[int(color[i : i + 2], 16) for i in (1, 3, 5)] for color in COLORS])
    shade = hillshade(elevations, cell_m)[present]
    for channel in range(3):
        color = np.interp(position, stops, channels[:, channel])
        image[present, channel] = np.clip(color * shade, 0, 255)
    image[present, 3] = 255
    return image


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
