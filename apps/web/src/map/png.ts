/** Bytes per pixel: red, green, and blue. */
const CHANNELS = 3;
/** The PNG signature takes 8 bytes. */
const FIRST_CHUNK = 8;

/**
 * Read a PNG's pixels as RGB bytes, for pictures whose colors are really numbers.
 *
 * Drawing to a canvas and reading it back is shorter, but browsers that block fingerprinting change
 * the pixels that come back. Only reads 8-bit RGB without interlacing, which is what terrain tiles are.
 */
export async function readPng(file: ArrayBuffer): Promise<Uint8Array> {
  const view = new DataView(file);
  const width = view.getUint32(16);
  const height = view.getUint32(20);
  // Bit depth, color type (2 is RGB), compression, filter, and interlacing.
  const format = [24, 25, 26, 27, 28].map((at) => view.getUint8(at)).join();
  if (format !== "8,2,0,0,0") throw new Error(`Can't read PNG type ${format}`);

  // The compressed pixels, which can be split over several "IDAT" chunks.
  const parts: Uint8Array<ArrayBuffer>[] = [];
  for (let at = FIRST_CHUNK; at < file.byteLength;) {
    const length = view.getUint32(at);
    const type = String.fromCharCode(...new Uint8Array(file, at + 4, 4));
    if (type === "IDAT") parts.push(new Uint8Array(file, at + 8, length));
    at += length + 12; // The length, type, and checksum take 4 bytes each.
  }
  const lines = new Uint8Array(
    await new Response(
      new Blob(parts).stream().pipeThrough(new DecompressionStream("deflate")),
    ).arrayBuffer(),
  );

  const stride = width * CHANNELS;
  if (lines.length !== height * (stride + 1))
    throw new Error("The PNG is incomplete");
  const pixels = new Uint8Array(height * stride);
  for (let row = 0; row < height; row++) {
    // Each line starts with how its bytes were predicted. What follows is the difference.
    const filter = lines[row * (stride + 1)];
    for (let column = 0; column < stride; column++) {
      const at = row * stride + column;
      const hasLeft = column >= CHANNELS;
      const left = (hasLeft && pixels[at - CHANNELS]) || 0;
      const up = pixels[at - stride] ?? 0;
      const upLeft = (hasLeft && pixels[at - stride - CHANNELS]) || 0;
      // Storing into bytes drops anything over 255, as the format wants.
      pixels[at] =
        (lines[row * (stride + 1) + 1 + column] ?? 0) +
        predict(filter, left, up, upLeft);
    }
  }
  return pixels;
}

/** The five PNG filters. */
function predict(
  filter: number | undefined,
  left: number,
  up: number,
  upLeft: number,
): number {
  switch (filter) {
    case 0:
      return 0;
    case 1:
      return left;
    case 2:
      return up;
    case 3:
      return (left + up) >> 1;
    case 4: {
      // "Paeth": whichever of the three is closest to left + up - upLeft.
      const toLeft = Math.abs(up - upLeft);
      const toUp = Math.abs(left - upLeft);
      const toUpLeft = Math.abs(left + up - 2 * upLeft);
      if (toLeft <= toUp && toLeft <= toUpLeft) return left;
      return toUp <= toUpLeft ? up : upLeft;
    }
    default:
      throw new Error(`Unknown PNG filter ${String(filter)}`);
  }
}
