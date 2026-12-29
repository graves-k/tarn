export interface Position {
  longitude: number;
  latitude: number;
}

export type Path = readonly Position[];

const LINESTRING = /^\s*LINESTRING\s*(?:ZM|Z|M)?\s*\(([^()]+)\)\s*$/i;

/** Read a WKT LINESTRING, or return null if it isn't one. The API has the final say. */
export function parseLineString(wkt: string): Path | null {
  const body = LINESTRING.exec(wkt)?.[1];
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
  return path.length >= 2 ? path : null;
}

/** Six decimals is about 10 cm. */
export function toLineString(path: Path): string {
  const positions = path.map(
    ({ longitude, latitude }) =>
      `${String(Number(longitude.toFixed(6)))} ${String(Number(latitude.toFixed(6)))}`,
  );
  return `LINESTRING(${positions.join(", ")})`;
}
