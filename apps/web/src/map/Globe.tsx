import { Scene, Viewer } from "resium";

import { DrawPath } from "./DrawPath";
import { DrawToolbar } from "./DrawToolbar";
import { FollowTerrain } from "./FollowTerrain";
import { ImageOverlay } from "./ImageOverlay";
import { useMap } from "./map-context";
import { ColorLine, Dots, Marker, PathLine } from "./PathLine";
import { Places } from "./Places";
import { FLAT, IMAGERY, STREET_MAP, TERRAIN } from "./sources";
import { ZoomToPath } from "./ZoomToPath";

/** The 3D globe. None of the maps in its layer picker need a Cesium ion token. */
export function Globe() {
  const {
    path,
    isPathJoined,
    lines,
    dots,
    marker,
    overlay,
    draft,
    zoomTarget,
  } = useMap();

  return (
    <section className={draft ? "globe drawing" : "globe"} aria-label="Globe">
      <Viewer
        full
        imageryProviderViewModels={IMAGERY}
        terrainProviderViewModels={TERRAIN}
        // Without this, Cesium also loads its own map, which uses an ion token.
        selectedImageryProviderViewModel={STREET_MAP}
        selectedTerrainProviderViewModel={FLAT}
        geocoder={false}
        animation={false}
        timeline={false}
        infoBox={false}
        selectionIndicator={false}
      >
        {/* With it, Cesium leaves gaps in lines on the ground that are right below the camera. */}
        <Scene logarithmicDepthBuffer={false} />
        <FollowTerrain />
        {/* Pages choose what to show here, through `useMap`. */}
        {overlay && <ImageOverlay overlay={overlay} />}
        <Places />
        {lines.map((line, index) => (
          <ColorLine key={index} {...line} />
        ))}
        {/* While drawing, the draft takes the place of the finished path. */}
        {draft ? (
          <DrawPath draft={draft} />
        ) : (
          path && <PathLine path={path} isJoined={isPathJoined} />
        )}
        {dots && <Dots {...dots} />}
        {marker && <Marker position={marker} />}
        {zoomTarget && <ZoomToPath path={zoomTarget} />}
      </Viewer>
      {draft && <DrawToolbar pointCount={draft.length} />}
    </section>
  );
}
