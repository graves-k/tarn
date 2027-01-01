import { createContext, use } from "react";

import type { Path, Position, ShapeKind } from "./path";

/** A picture laid over part of the globe, with bounds in degrees. */
export interface Overlay {
  url: string;
  west: number;
  south: number;
  east: number;
  north: number;
}

/** A numbered place on the globe that can be clicked. */
export interface Place {
  outline: Path;
  /** Extra lines that belong to it, such as dams. */
  lines: readonly Path[];
}

/** A colored line on the globe, such as a part of a route. */
export interface MapLine {
  path: Path;
  /** A CSS color. */
  color: string;
  /** In pixels. */
  width?: number;
}

/** Small dots of one color on the globe, such as water bars along a route. */
export interface MapDots {
  positions: readonly Position[];
  /** A CSS color. */
  color: string;
}

/**
 * How pages and the globe talk to each other. Pages set what to show, and the globe draws it.
 * `MapProvider` holds the state.
 */
export interface MapControls {
  /** The line or area outline shown on the globe. */
  path: Path | null;
  setPath: (path: Path | null) => void;
  /** Whether to join the path's points with a line. Pages turn it off when they draw a route. */
  isPathJoined: boolean;
  setPathJoined: (isJoined: boolean) => void;
  /** More lines, drawn below the path. */
  lines: readonly MapLine[];
  setLines: (lines: readonly MapLine[]) => void;
  dots: MapDots | null;
  setDots: (dots: MapDots | null) => void;
  /** Fly to a path. */
  zoomTo: (path: Path) => void;
  /** The path to fly to, for the globe. Pages use `zoomTo`. */
  zoomTarget: Path | null;
  /** A position to point out, such as the one under the chart's crosshair. */
  marker: Position | null;
  setMarker: (marker: Position | null) => void;
  overlay: Overlay | null;
  setOverlay: (overlay: Overlay | null) => void;
  /** Numbered from 1 in this order. */
  places: readonly Place[];
  setPlaces: (places: readonly Place[]) => void;
  /** The index of the highlighted place. */
  selectedPlace: number | null;
  selectPlace: (index: number | null) => void;
  /** The points drawn so far, or null when not drawing. */
  draft: Path | null;
  setDraft: (update: (draft: Path | null) => Path | null) => void;
  /** What the draft will become. */
  drawingKind: ShapeKind;
  /** Let the user draw a shape. Calls back once if they finish it. */
  startDrawing: (kind: ShapeKind, onFinish: (path: Path) => void) => void;
  /** Whether the draft has enough points. */
  canFinish: boolean;
  /** Hand the draft to whoever started drawing. Does nothing if it has too few points. */
  finishDrawing: () => void;
  /** Stop drawing and drop the draft. */
  cancelDrawing: () => void;
}

/** Null outside a `MapProvider`. Use `useMap`, which checks for that. */
export const MapContext = createContext<MapControls | null>(null);

/** Read and change what the globe shows. */
export function useMap(): MapControls {
  const map = use(MapContext);
  if (!map) throw new Error("useMap needs a MapProvider");
  return map;
}
