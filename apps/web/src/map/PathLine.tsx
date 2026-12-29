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

const LINE = Color.fromCssColorString("#338ced");

/** A path on the globe, with a dot at each waypoint. */
export function PathLine({ path }: { path: Path }) {
  const line = useMemo(() => followGround(path), [path]);
  const vertices = useMemo(() => toCartesians(path), [path]);
  const [material] = useState(() =>
    Material.fromType("PolylineOutline", {
      color: LINE,
      outlineColor: Color.WHITE,
      outlineWidth: 2,
    }),
  );

  return (
    <>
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
