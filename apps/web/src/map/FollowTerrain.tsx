import { Cartesian3, type TerrainProvider } from "cesium";
import { useEffect } from "react";
import { useCesium } from "resium";

import { groundHeight } from "./geometry";

/**
 * Keeps the camera as far above the ground when the terrain changes. Cesium leaves it where it is,
 * which can be inside a mountain. Draws nothing itself.
 */
export function FollowTerrain() {
  const { camera, scene } = useCesium();
  useEffect(() => {
    if (!camera || !scene) return;
    let current = scene.terrainProvider;
    const follow = async (next: TerrainProvider) => {
      const previous = current;
      current = next;
      const place = camera.positionCartographic.clone();
      const [before, after] = await Promise.all([
        groundHeight(previous, place),
        groundHeight(next, place),
      ]);
      if (scene.isDestroyed()) return;
      const { longitude, latitude, height } = camera.positionCartographic;
      const { heading, pitch, roll } = camera;
      camera.setView({
        destination: Cartesian3.fromRadians(
          longitude,
          latitude,
          height + after - before,
        ),
        orientation: { heading, pitch, roll },
      });
    };
    return scene.terrainProviderChanged.addEventListener(
      (next: TerrainProvider) => {
        void follow(next);
      },
    );
  }, [camera, scene]);
  return null;
}
