"""Read values from a grid of cells."""

# SciPy has no type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage

type FloatArray = NDArray[np.float64]


def sample(values: NDArray[np.floating], points: FloatArray) -> FloatArray:
    """Interpolate linearly between cell centers, or use the nearest cell beside missing data.

    Points are rows and columns. Those outside the grid get the value at its edge.
    """

    def read(order: int) -> FloatArray:
        # Without an output type, the result would be as coarse as 32-bit elevations.
        found = ndimage.map_coordinates(
            values, points.T, output=np.float64, order=order, mode="nearest"
        )
        return np.asarray(found, dtype=np.float64)

    result = read(1)
    missing = np.isnan(result)
    return np.where(missing, read(0), result) if missing.any() else result
