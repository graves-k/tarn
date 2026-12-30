import {
  BoundingSphere,
  Cartographic,
  HeadingPitchRange,
  Math as CesiumMath,
} from "cesium";
import { useEffect } from "react";
import { useCesium } from "resium";

import { groundHeight, toCartesians } from "./geometry";
import type { Path } from "./path";

/** Cesium's default field of view, which spans the longer side of the canvas. */
const FIELD_OF_VIEW = CesiumMath.toRadians(60);
/** Leaves some room around the path. */
const MARGIN = 1.15;

/** Flies the camera to look straight down at a path. Draws nothing itself. */
export function ZoomToPath({ path }: { path: Path }) {
  const { camera, scene } = useCesium();
  useEffect(() => {
    if (!camera || !scene) return;
    let isCurrent = true;
    const sphere = BoundingSphere.fromPoints(toCartesians(path));
    const center = Cartographic.fromCartesian(sphere.center);
    void groundHeight(scene.terrainProvider, center).then((height) => {
      if (!isCurrent || scene.isDestroyed()) return;
      // Without the ground's height, the camera could end up inside a mountain.
      center.height = height;
      sphere.center = Cartographic.toCartesian(center);
      // Measure the canvas now: its size may have changed since Cesium's last frame.
      const { clientWidth, clientHeight } = scene.canvas;
      // The shorter side sees less, so its angle decides how far away to stay.
      const shape =
        Math.min(clientWidth, clientHeight) /
        Math.max(clientWidth, clientHeight);
      const halfAngle = Math.atan(Math.tan(FIELD_OF_VIEW / 2) * shape);
      camera.flyToBoundingSphere(sphere, {
        duration: 1.5,
        offset: new HeadingPitchRange(
          0,
          -CesiumMath.PI_OVER_TWO,
          // At least 500 m up, so that a tiny shape still has some map around it.
          Math.max((sphere.radius * MARGIN) / Math.sin(halfAngle), 500),
        ),
      });
    });
    return () => {
      isCurrent = false;
    };
  }, [camera, scene, path]);
  return null;
}
