import {
  Cartesian3,
  Color,
  HeightReference,
  PolylineOutlineMaterialProperty,
} from "cesium";
import { useMemo } from "react";
import { Entity, PointGraphics, PolylineGraphics } from "resium";

import { followGround, toCartesians } from "./geometry";
import type { Path, Position } from "./path";

/** The same blue as `--accent` in styles.css. */
const LINE = Color.fromCssColorString("#338ced");
const LINE_MATERIAL = new PolylineOutlineMaterialProperty({
  color: LINE,
  outlineColor: Color.WHITE,
  outlineWidth: 2,
});

/** A path on the globe, with a dot at each waypoint. */
export function PathLine({ path }: { path: Path }) {
  // Working out the route takes time, so only do it when the path changes.
  const line = useMemo(() => followGround(path), [path]);
  const vertices = useMemo(() => toCartesians(path), [path]);

  return (
    <>
      {/* A single point has no line yet, such as after the first click. */}
      {line.length >= 2 && (
        <Entity>
          <PolylineGraphics
            positions={line}
            width={7}
            // Cesium's types don't declare that this extends MaterialProperty.
            // eslint-disable-next-line @typescript-eslint/no-unsafe-class-instance-assignment
            material={LINE_MATERIAL}
            clampToGround
          />
        </Entity>
      )}
      {vertices.map((position, index) => (
        <Entity key={index} position={position}>
          <PointGraphics
            pixelSize={9}
            color={LINE}
            outlineColor={Color.WHITE}
            outlineWidth={2}
            heightReference={HeightReference.CLAMP_TO_GROUND}
            // Never hidden behind the ground or the line.
            disableDepthTestDistance={Number.POSITIVE_INFINITY}
          />
        </Entity>
      ))}
    </>
  );
}

/** One dot, for the place on the globe that matches the chart's crosshair. */
export function Marker({ position }: { position: Position }) {
  return (
    <Entity
      position={Cartesian3.fromDegrees(position.longitude, position.latitude)}
    >
      <PointGraphics
        pixelSize={13}
        color={Color.WHITE}
        outlineColor={Color.BLACK}
        outlineWidth={3}
        heightReference={HeightReference.CLAMP_TO_GROUND}
        disableDepthTestDistance={Number.POSITIVE_INFINITY}
      />
    </Entity>
  );
}
