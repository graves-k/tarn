import {
  Cartesian3,
  Cartographic,
  EllipsoidGeodesic,
  sampleTerrain,
  type TerrainProvider,
} from "cesium";

import type { Path } from "./path";

/** Short enough that a straight chord stays within 50 m of the globe's surface. */
const MAX_CHORD_M = 50_000;
/** Detailed enough to place the camera, with tiles about 10 km wide. */
const CAMERA_TERRAIN_LEVEL = 12;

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

/** How high the ground is at a place, or 0 if that can't be loaded. */
export async function groundHeight(
  terrain: TerrainProvider,
  place: Cartographic,
): Promise<number> {
  try {
    // A copy, since Cesium writes the height into what it is given.
    const [ground] = await sampleTerrain(terrain, CAMERA_TERRAIN_LEVEL, [
      place.clone(),
    ]);
    // Cesium's types don't say so, but the height is missing if the tile didn't load.
    return ground?.height ?? 0;
  } catch {
    return 0;
  }
}
