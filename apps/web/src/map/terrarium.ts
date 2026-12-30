/** Pixels along each side of a tile. */
const TILE_PIXELS = 256;
/** Heights along each side of a tile that Cesium draws. More would show more detail, but slower. */
export const TILE_HEIGHTS = 129;
/** Tiles up to this level have single pixels that are wrong by up to 3 km. Later ones are clean. */
const LAST_SPIKY_LEVEL = 10;
/** How far around a pixel to look for its usual height. One less leaves some spikes. */
const REACH = 2;

/**
 * Read heights in meters from a tile's RGB pixels, row by row from the north.
 *
 * These "Terrarium" tiles store a height across the three colors, plus 32,768 so it is never negative.
 */
export function readHeights(rgb: Uint8Array, level: number): Float32Array {
  const readPixel = (row: number, column: number) => {
    const at = 3 * (row * TILE_PIXELS + column);
    const [red = 0, green = 0, blue = 0] = rgb.subarray(at, at + 3);
    return red * 256 + green + blue / 256 - 32_768;
  };
  const read = level > LAST_SPIKY_LEVEL ? readPixel : withoutSpikes(readPixel);
  // Spread the samples from the first pixel to the last, so that neighboring tiles meet.
  const toPixel = (index: number) =>
    Math.round((index * (TILE_PIXELS - 1)) / (TILE_HEIGHTS - 1));
  const heights = new Float32Array(TILE_HEIGHTS ** 2);
  for (let row = 0; row < TILE_HEIGHTS; row++) {
    for (let column = 0; column < TILE_HEIGHTS; column++) {
      heights[row * TILE_HEIGHTS + column] = read(
        toPixel(row),
        toPixel(column),
      );
    }
  }
  return heights;
}

/** Read the median of the pixels around each one, which a few wrong pixels can't change. */
function withoutSpikes(readPixel: (row: number, column: number) => number) {
  const nearby = new Float32Array((2 * REACH + 1) ** 2);
  // At the edges of the tile, use the outermost pixels again.
  const inside = (index: number) =>
    Math.min(Math.max(index, 0), TILE_PIXELS - 1);
  return (row: number, column: number) => {
    let count = 0;
    for (let down = -REACH; down <= REACH; down++)
      for (let right = -REACH; right <= REACH; right++)
        nearby[count++] = readPixel(inside(row + down), inside(column + right));
    return nearby.sort()[(nearby.length - 1) / 2] ?? 0;
  };
}
