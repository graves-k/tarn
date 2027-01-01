import {
  Cartesian3,
  Color,
  HeightReference,
  NearFarScalar,
  PolylineOutlineMaterialProperty,
} from "cesium";
import { useMemo } from "react";
import { Entity, PointGraphics, PolylineGraphics } from "resium";

import { followGround, toCartesians } from "./geometry";
import type { MapDots, MapLine } from "./map-context";
import type { Path, Position } from "./path";

/** The same blue as `--accent` in styles.css. */
const LINE = Color.fromCssColorString("#338ced");
const LINE_MATERIAL = new PolylineOutlineMaterialProperty({
  color: LINE,
  outlineColor: Color.WHITE,
  outlineWidth: 2,
});

interface Props {
  path: Path;
  /** Whether to draw the line, and not only the dots. */
  isJoined?: boolean;
}

/** A path on the globe, with a dot at each waypoint. */
export function PathLine({ path, isJoined = true }: Props) {
  // Working out the route takes time, so only do it when the path changes.
  const line = useMemo(() => followGround(path), [path]);
  const vertices = useMemo(() => toCartesians(path), [path]);

  return (
    <>
      {/* A single point has no line yet, such as after the first click. */}
      {isJoined && line.length >= 2 && (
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

/** A plain line in one color, with a dark edge so that it shows on any map. */
export function ColorLine({ path, color, width = 7 }: MapLine) {
  // Cesium rebuilds a line when it gets new positions, so keep them until the path changes.
  const positions = useMemo(() => toCartesians(path), [path]);
  const material = useMemo(
    () =>
      new PolylineOutlineMaterialProperty({
        color: Color.fromCssColorString(color),
        outlineColor: Color.BLACK,
        outlineWidth: 1,
      }),
    [color],
  );
  if (positions.length < 2) return null;
  return (
    <Entity>
      <PolylineGraphics
        positions={positions}
        width={width}
        // Cesium's types don't declare that this extends MaterialProperty.
        // eslint-disable-next-line @typescript-eslint/no-unsafe-class-instance-assignment
        material={material}
        clampToGround
      />
    </Entity>
  );
}

/** Full size from close up, and smaller from far away, where they would hide the route. */
const DOT_SCALE = new NearFarScalar(800, 1, 6000, 0.4);

/** Many small dots in one color. */
export function Dots({ positions, color }: MapDots) {
  const points = useMemo(() => toCartesians(positions), [positions]);
  const fill = useMemo(() => Color.fromCssColorString(color), [color]);
  return points.map((position, index) => (
    <Entity key={index} position={position}>
      <PointGraphics
        pixelSize={6}
        color={fill}
        outlineColor={Color.BLACK}
        outlineWidth={1}
        scaleByDistance={DOT_SCALE}
        heightReference={HeightReference.CLAMP_TO_GROUND}
        disableDepthTestDistance={Number.POSITIVE_INFINITY}
      />
    </Entity>
  ));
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
