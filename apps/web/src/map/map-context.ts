import { createContext, use } from "react";

import type { Path, Position } from "./path";

export interface MapControls {
  /** The path shown on the globe. */
  path: Path | null;
  setPath: (path: Path | null) => void;
  /** Fly to a path. */
  zoomTo: (path: Path) => void;
  zoomTarget: Path | null;
  /** A position to point out, such as the one under the chart's crosshair. */
  marker: Position | null;
  setMarker: (marker: Position | null) => void;
  /** The points drawn so far, or null when not drawing. */
  draft: Path | null;
  setDraft: (update: (draft: Path | null) => Path | null) => void;
  /** Let the user draw a path. Calls back once if they finish it. */
  startDrawing: (onFinish: (path: Path) => void) => void;
  finishDrawing: () => void;
  cancelDrawing: () => void;
}

export const MapContext = createContext<MapControls | null>(null);

export function useMap(): MapControls {
  const map = use(MapContext);
  if (!map) throw new Error("useMap needs a MapProvider");
  return map;
}
