export interface Position {
  longitude: number;
  latitude: number;
}

export type Path = readonly Position[];

/** What a user can draw. An area is a path that ends where it starts. */
export type ShapeKind = "line" | "area";

const LINESTRING = /^\s*LINESTRING\s*(?:ZM|Z|M)?\s*\(([^()]+)\)\s*$/i;
const POLYGON = /^\s*POLYGON\s*(?:ZM|Z|M)?\s*\(\s*\(([^()]+)\)\s*\)\s*$/i;

/** Read a WKT LINESTRING, or return null if it isn't one. The API has the final say. */
export function parseLineString(wkt: string): Path | null {
  const path = parsePositions(LINESTRING.exec(wkt)?.[1]);
  return path && path.length >= 2 ? path : null;
}

/** Read the outline of a WKT POLYGON without holes, or return null if it isn't one. */
export function parsePolygon(wkt: string): Path | null {
  const path = parsePositions(POLYGON.exec(wkt)?.[1]);
  const first = path?.[0];
  const last = path?.at(-1);
  if (!path || path.length < 4 || !first || !last) return null;
  return first.longitude === last.longitude && first.latitude === last.latitude
    ? path
    : null;
}

function parsePositions(body: string | undefined): Path | null {
  if (body === undefined) return null;
  const path: Position[] = [];
  for (const position of body.split(",")) {
    const [longitude = NaN, latitude = NaN] = position
      .trim()
      .split(/\s+/)
      .map(Number);
    if (!(Math.abs(longitude) <= 180 && Math.abs(latitude) <= 90)) return null;
    path.push({ longitude, latitude });
  }
  return path;
}

export function toLineString(path: Path): string {
  return `LINESTRING(${writePositions(path)})`;
}

export function toPolygon(outline: Path): string {
  return `POLYGON((${writePositions(outline)}))`;
}

/** Add the first point again at the end. */
export function close(path: Path): Path {
  return [...path, ...path.slice(0, 1)];
}

/** The corners of a box in degrees. */
export function corners(box: {
  west: number;
  south: number;
  east: number;
  north: number;
}): Path {
  return [
    { longitude: box.west, latitude: box.south },
    { longitude: box.east, latitude: box.south },
    { longitude: box.east, latitude: box.north },
    { longitude: box.west, latitude: box.north },
  ];
}

/** Six decimals is about 10 cm. */
function writePositions(path: Path): string {
  return path
    .map(
      ({ longitude, latitude }) =>
        `${String(Number(longitude.toFixed(6)))} ${String(Number(latitude.toFixed(6)))}`,
    )
    .join(", ");
}
