import { ImageryLayer, Rectangle, SingleTileImageryProvider } from "cesium";
import { useEffect } from "react";
import { useCesium } from "resium";

import type { Overlay } from "./map-context";

/** Lays a picture over the base map, under any lines and points. */
export function ImageOverlay({ overlay }: { overlay: Overlay }) {
  const { scene } = useCesium();
  useEffect(() => {
    if (!scene) return;
    const { url, west, south, east, north } = overlay;
    const layer = ImageryLayer.fromProviderAsync(
      // Cesium's types don't declare that its providers extend ImageryProvider.
      // eslint-disable-next-line @typescript-eslint/no-unsafe-class-instance-assignment
      SingleTileImageryProvider.fromUrl(url, {
        rectangle: Rectangle.fromDegrees(west, south, east, north),
      }),
    );
    // Later layers go on top, so this covers the base map.
    scene.imageryLayers.add(layer);
    return () => {
      // When the whole globe closes, it has already cleaned up its layers.
      if (!scene.isDestroyed()) scene.imageryLayers.remove(layer);
    };
  }, [scene, overlay]);
  return null;
}
