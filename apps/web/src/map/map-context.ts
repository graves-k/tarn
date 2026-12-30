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

export interface MapControls {
  /** The line or area outline shown on the globe. */
  path: Path | null;
  setPath: (path: Path | null) => void;
  /** Fly to a path. */
  zoomTo: (path: Path) => void;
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
  drawingKind: ShapeKind;
  /** Let the user draw a shape. Calls back once if they finish it. */
  startDrawing: (kind: ShapeKind, onFinish: (path: Path) => void) => void;
  /** Whether the draft has enough points. */
  canFinish: boolean;
  finishDrawing: () => void;
  cancelDrawing: () => void;
}

export const MapContext = createContext<MapControls | null>(null);

export function useMap(): MapControls {
  const map = use(MapContext);
  if (!map) throw new Error("useMap needs a MapProvider");
  return map;
}
