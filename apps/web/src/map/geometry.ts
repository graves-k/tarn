import { Cartesian3, Cartographic, EllipsoidGeodesic } from "cesium";

import type { Path } from "./path";

/** Short enough that a straight chord stays within 50 m of the globe's surface. */
const MAX_CHORD_M = 50_000;

/** Turn degrees into the x, y, z positions that Cesium draws with, on the globe's surface. */
export function toCartesians(path: Path): Cartesian3[] {
  return path.map(({ longitude, latitude }) =>
    Cartesian3.fromDegrees(longitude, latitude),
  );
}

/** Follow the ground between vertices, along the same shortest route the API measures. */
export function followGround(path: Path): Cartesian3[] {
  const vertices = path.map(({ longitude, latitude }) =>
    Cartographic.fromDegrees(longitude, latitude),
  );
  const positions: Cartesian3[] = [];
  vertices.forEach((end, index) => {
    const start = vertices[index - 1];
    if (start && !start.equals(end)) {
      const geodesic = new EllipsoidGeodesic(start, end);
      const chords = Math.ceil(geodesic.surfaceDistance / MAX_CHORD_M);
      // Add points along the way. Without them, a long line would cut through the globe.
      for (let chord = 1; chord < chords; chord++) {
        positions.push(
          Cartographic.toCartesian(
            geodesic.interpolateUsingFraction(chord / chords),
          ),
        );
      }
    }
    positions.push(Cartographic.toCartesian(end));
  });
  return positions;
}
