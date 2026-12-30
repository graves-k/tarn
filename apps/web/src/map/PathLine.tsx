import { Cartesian3, Color, Material } from "cesium";
import { useMemo, useState } from "react";
import {
  PointPrimitive,
  PointPrimitiveCollection,
  Polyline,
  PolylineCollection,
} from "resium";

import { followGround, toCartesians } from "./geometry";
import type { Path, Position } from "./path";

/** The same blue as `--accent` in styles.css. */
const LINE = Color.fromCssColorString("#338ced");

/** A path on the globe, with a dot at each waypoint. */
export function PathLine({ path }: { path: Path }) {
  // Working out the route takes time, so only do it when the path changes.
  const line = useMemo(() => followGround(path), [path]);
  const vertices = useMemo(() => toCartesians(path), [path]);
  // Made once and reused, since each material takes up graphics memory.
  const [material] = useState(() =>
    Material.fromType("PolylineOutline", {
      color: LINE,
      outlineColor: Color.WHITE,
      outlineWidth: 2,
    }),
  );

  return (
    <>
      {/* A single point has no line yet, such as after the first click. */}
      {line.length >= 2 && (
        <PolylineCollection>
          <Polyline positions={line} width={7} material={material} />
        </PolylineCollection>
      )}
      <PointPrimitiveCollection>
        {vertices.map((position, index) => (
          <PointPrimitive
            key={index}
            position={position}
            pixelSize={9}
            color={LINE}
            outlineColor={Color.WHITE}
            outlineWidth={2}
          />
        ))}
      </PointPrimitiveCollection>
    </>
  );
}

/** One dot, for the place on the globe that matches the chart's crosshair. */
export function Marker({ position }: { position: Position }) {
  return (
    <PointPrimitiveCollection>
      <PointPrimitive
        position={Cartesian3.fromDegrees(position.longitude, position.latitude)}
        pixelSize={13}
        color={Color.WHITE}
        outlineColor={Color.BLACK}
        outlineWidth={3}
      />
    </PointPrimitiveCollection>
  );
}
