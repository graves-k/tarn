import { BoundingSphere, HeadingPitchRange, Math as CesiumMath } from "cesium";
import { useEffect } from "react";
import { useCesium } from "resium";

import { toCartesians } from "./geometry";
import type { Path } from "./path";

/** Cesium's default field of view, which spans the longer side of the canvas. */
const FIELD_OF_VIEW = CesiumMath.toRadians(60);
const MARGIN = 1.15;

export function ZoomToPath({ path }: { path: Path }) {
  const { camera, scene } = useCesium();
  useEffect(() => {
    if (!camera || !scene) return;
    const sphere = BoundingSphere.fromPoints(toCartesians(path));
    // Measure the canvas now: its size may have changed since Cesium's last frame.
    const { clientWidth, clientHeight } = scene.canvas;
    const shape =
      Math.min(clientWidth, clientHeight) / Math.max(clientWidth, clientHeight);
    const halfAngle = Math.atan(Math.tan(FIELD_OF_VIEW / 2) * shape);
    camera.flyToBoundingSphere(sphere, {
      duration: 1.5,
      offset: new HeadingPitchRange(
        0,
        -CesiumMath.PI_OVER_TWO,
        Math.max((sphere.radius * MARGIN) / Math.sin(halfAngle), 500),
      ),
    });
  }, [camera, scene, path]);
  return null;
}
