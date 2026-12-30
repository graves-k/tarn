import { Cartesian3, Color, HeightReference, PolygonHierarchy } from "cesium";
import { useMemo } from "react";
import {
  BillboardGraphics,
  Entity,
  PolygonGraphics,
  PolylineGraphics,
} from "resium";

import { toCartesians } from "./geometry";
import { type Place, useMap } from "./map-context";

/** Ponds in blue, dams in red, and yellow around the selected one. */
const WATER = Color.fromCssColorString("#2f9bff");
const SELECTED = Color.fromCssColorString("#ffd84d");
const LINE = Color.fromCssColorString("#ff5a36");

/** How wide a badge appears on the screen. */
const BADGE_PIXELS = 26;
/** Draw badges larger than they appear, so they stay sharp on dense screens. */
const BADGE_SCALE = 2;

/** A number on a solid disc. Cesium's own labels let the map show through their outlines. */
function drawBadge(number: number, isSelected: boolean): HTMLCanvasElement {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = BADGE_PIXELS * BADGE_SCALE;
  const context = canvas.getContext("2d");
  if (!context) return canvas;
  context.scale(BADGE_SCALE, BADGE_SCALE);
  const center = BADGE_PIXELS / 2;
  context.beginPath();
  context.arc(center, center, center - 2, 0, 2 * Math.PI);
  context.fillStyle = isSelected ? "#ffd84d" : "#11181c";
  context.fill();
  context.lineWidth = 2;
  context.strokeStyle = isSelected ? "#11181c" : "#ffffff";
  context.stroke();
  context.fillStyle = isSelected ? "#11181c" : "#ffffff";
  context.font = "600 13px system-ui, sans-serif";
  context.textAlign = "center";
  context.textBaseline = "middle";
  context.fillText(String(number), center, center + 0.5);
  return canvas;
}

/** Outlined, numbered places. Clicking one selects it, except while drawing. */
export function Places() {
  const { places, selectedPlace, selectPlace, draft } = useMap();
  return places.map((place, index) => (
    <PlaceShape
      key={index}
      place={place}
      number={index + 1}
      isSelected={index === selectedPlace}
      onClick={
        draft
          ? undefined
          : () => {
              selectPlace(index);
            }
      }
    />
  ));
}

interface Props {
  place: Place;
  number: number;
  isSelected: boolean;
  onClick: (() => void) | undefined;
}

/** One place: its water, outline, dams, and badge. Clicking any of them selects it. */
function PlaceShape({ place, number, isSelected, onClick }: Props) {
  // Cesium rebuilds a shape when it gets new positions, so keep them until the place changes.
  const outline = useMemo(() => toCartesians(place.outline), [place]);
  const hierarchy = useMemo(() => new PolygonHierarchy(outline), [outline]);
  const lines = useMemo(() => place.lines.map(toCartesians), [place]);
  // The middle of the outline's box, for the badge.
  const center = useMemo(() => {
    const longitudes = place.outline.map(({ longitude }) => longitude);
    const latitudes = place.outline.map(({ latitude }) => latitude);
    return Cartesian3.fromDegrees(
      (Math.min(...longitudes) + Math.max(...longitudes)) / 2,
      (Math.min(...latitudes) + Math.max(...latitudes)) / 2,
    );
  }, [place]);
  const badge = useMemo(
    () => drawBadge(number, isSelected),
    [number, isSelected],
  );
  // Leave the handler out while drawing, so that clicks only add points.
  const click = onClick && { onClick };

  return (
    <>
      <Entity {...click}>
        <PolygonGraphics
          hierarchy={hierarchy}
          material={WATER.withAlpha(isSelected ? 0.75 : 0.5)}
        />
      </Entity>
      <Entity {...click}>
        <PolylineGraphics
          positions={outline}
          width={isSelected ? 4 : 2}
          material={isSelected ? SELECTED : Color.WHITE}
          clampToGround
        />
      </Entity>
      {lines.map((positions, index) => (
        <Entity key={index} {...click}>
          <PolylineGraphics
            positions={positions}
            width={5}
            material={LINE}
            clampToGround
          />
        </Entity>
      ))}
      <Entity position={center} {...click}>
        <BillboardGraphics
          image={badge}
          scale={1 / BADGE_SCALE}
          heightReference={HeightReference.CLAMP_TO_GROUND}
          // Never hidden behind the ground or other shapes.
          disableDepthTestDistance={Number.POSITIVE_INFINITY}
        />
      </Entity>
    </>
  );
}
