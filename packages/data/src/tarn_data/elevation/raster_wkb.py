"""Convert pixels to and from the binary form of a PostGIS raster.

This avoids PostGIS's GDAL functions, which are disabled by default and slower.
The format is described in PostGIS's ``raster/doc/RFC2-WellKnownBinaryFormat``.
"""

import struct
from typing import Any

import numpy as np
from numpy.typing import NDArray

type Transform = tuple[float, float, float, float, float, float]
"""Column and row to coordinates, in the order a, b, c, d, e, f."""

HEADER = struct.Struct("<BHH6diHH")
LITTLE_ENDIAN = 1
HAS_NODATA = 0x40
PIXEL_TYPE_MASK = 0x0F
PIXEL_TYPES = {
    3: np.dtype("<i1"),
    4: np.dtype("<u1"),
    5: np.dtype("<i2"),
    6: np.dtype("<u2"),
    7: np.dtype("<i4"),
    8: np.dtype("<u4"),
    10: np.dtype("<f4"),
    11: np.dtype("<f8"),
}


def encode(pixels: NDArray[Any], transform: Transform, srid: int, nodata: float | None) -> bytes:
    """Encode one band. ``transform`` places the tile's own top left corner."""
    dtype = pixels.dtype.newbyteorder("<")
    pixel_type = next((key for key, value in PIXEL_TYPES.items() if value == dtype), None)
    if pixel_type is None:
        raise ValueError(f"unsupported pixel type {pixels.dtype}")
    a, b, c, d, e, f = transform
    height, width = pixels.shape
    header = HEADER.pack(LITTLE_ENDIAN, 0, 1, a, e, c, f, b, d, srid, width, height)
    flags = pixel_type if nodata is None else pixel_type | HAS_NODATA
    nodata_value = np.array(0 if nodata is None else nodata, dtype=dtype)
    return header + bytes([flags]) + nodata_value.tobytes() + pixels.astype(dtype).tobytes()


def decode(data: bytes) -> NDArray[np.float64]:
    """Decode a one-band raster. Pixels without data are NaN."""
    byte_order, _, bands, *_, width, height = HEADER.unpack_from(data)
    if byte_order != LITTLE_ENDIAN or bands != 1:
        raise ValueError("expected a little-endian raster with one band")
    flags = data[HEADER.size]
    dtype = PIXEL_TYPES[flags & PIXEL_TYPE_MASK]
    nodata, *_ = np.frombuffer(data, dtype, count=1, offset=HEADER.size + 1)
    raw = np.frombuffer(data, dtype, offset=HEADER.size + 1 + dtype.itemsize)
    pixels = raw.reshape(height, width).astype(np.float64)
    if flags & HAS_NODATA:
        pixels[pixels == float(nodata)] = np.nan
    return pixels
