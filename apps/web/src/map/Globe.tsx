import { ImageryLayer, OpenStreetMapImageryProvider } from "cesium";
import { useState } from "react";
import { Viewer } from "resium";

import { DrawPath } from "./DrawPath";
import { DrawToolbar } from "./DrawToolbar";
import { ImageOverlay } from "./ImageOverlay";
import { useMap } from "./map-context";
import { Marker, PathLine } from "./PathLine";
import { Places } from "./Places";
import { ZoomToPath } from "./ZoomToPath";

/** The 3D globe. Uses OpenStreetMap imagery, so no Cesium ion token is needed. */
export function Globe() {
  const { path, marker, overlay, draft, zoomTarget } = useMap();
  // Made once, since a new layer would load all of the map again.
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
    <section className={draft ? "globe drawing" : "globe"} aria-label="Globe">
      <Viewer
        full
        baseLayer={baseLayer}
        baseLayerPicker={false}
        geocoder={false}
        animation={false}
        timeline={false}
        infoBox={false}
        selectionIndicator={false}
      >
        {/* Pages choose what to show here, through `useMap`. */}
        {overlay && <ImageOverlay overlay={overlay} />}
        <Places />
        {/* While drawing, the draft takes the place of the finished path. */}
        {draft ? <DrawPath draft={draft} /> : path && <PathLine path={path} />}
        {marker && <Marker position={marker} />}
        {zoomTarget && <ZoomToPath path={zoomTarget} />}
      </Viewer>
      {draft && <DrawToolbar pointCount={draft.length} />}
    </section>
  );
}
