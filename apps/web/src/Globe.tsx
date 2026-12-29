import { ImageryLayer, OpenStreetMapImageryProvider } from "cesium";
import { useState } from "react";
import { Viewer } from "resium";

/** The 3D globe. Uses OpenStreetMap imagery, so no Cesium ion token is needed. */
export function Globe() {
  const [baseLayer] = useState(
    () =>
      new ImageryLayer(
        // Cesium's types don't declare that its providers extend ImageryProvider.
        // eslint-disable-next-line @typescript-eslint/no-unsafe-class-instance-assignment
        new OpenStreetMapImageryProvider({
          url: "https://tile.openstreetmap.org/",
        }),
      ),
  );

  return (
    <Viewer
      full
      baseLayer={baseLayer}
      baseLayerPicker={false}
      geocoder={false}
      animation={false}
      timeline={false}
    />
  );
}
