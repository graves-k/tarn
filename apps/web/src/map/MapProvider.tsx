import { type ReactNode, useCallback, useMemo, useState } from "react";

import {
  MapContext,
  type MapControls,
  type MapDots,
  type MapLine,
  type Overlay,
  type Place,
} from "./map-context";
import { close, type Path, type Position, type ShapeKind } from "./path";

/**
 * Holds what the globe shows, so that pages can change it without owning the globe.
 *
 * The functions stay the same between renders, so effects that use them don't run again. Only
 * `finishDrawing` changes, with each point drawn.
 */
export function MapProvider({ children }: { children: ReactNode }) {
  const [path, setPath] = useState<Path | null>(null);
  const [isPathJoined, setPathJoined] = useState(true);
  const [lines, setLines] = useState<readonly MapLine[]>([]);
  const [dots, setDots] = useState<MapDots | null>(null);
  const [zoomTarget, setZoomTarget] = useState<Path | null>(null);
  const [marker, setMarker] = useState<Position | null>(null);
  const [overlay, setOverlay] = useState<Overlay | null>(null);
  const [places, setPlaces] = useState<readonly Place[]>([]);
  const [selectedPlace, selectPlace] = useState<number | null>(null);
  const [drawingKind, setDrawingKind] = useState<ShapeKind>("line");
  const [draft, setDraft] = useState<Path | null>(null);
  // Who to give the finished shape to.
  const [onFinish, setOnFinish] = useState<((path: Path) => void) | null>(null);

  // A new array each time, so zooming to the same path again still works.
  const zoomTo = useCallback((target: Path) => {
    setZoomTarget([...target]);
  }, []);
  const startDrawing = useCallback(
    (kind: ShapeKind, callback: (path: Path) => void) => {
      setDrawingKind(kind);
      setDraft([]);
      // Wrapped, because React calls a function passed to a setter instead of storing it.
      setOnFinish(() => callback);
    },
    [],
  );
  const cancelDrawing = useCallback(() => {
    setDraft(null);
    setOnFinish(null);
  }, []);
  // An area needs three corners, and a line needs two ends.
  const canFinish =
    draft !== null && draft.length >= (drawingKind === "area" ? 3 : 2);
  const finishDrawing = useCallback(() => {
    if (!draft || !canFinish) return;
    cancelDrawing();
    // Areas are drawn without their last side, so join the end to the start.
    onFinish?.(drawingKind === "area" ? close(draft) : draft);
  }, [draft, canFinish, drawingKind, onFinish, cancelDrawing]);

  // Without this, every render would make a new object, and so render all users of the map again.
  const controls = useMemo<MapControls>(
    () => ({
      path,
      setPath,
      isPathJoined,
      setPathJoined,
      lines,
      setLines,
      dots,
      setDots,
      zoomTo,
      zoomTarget,
      marker,
      setMarker,
      overlay,
      setOverlay,
      places,
      setPlaces,
      selectedPlace,
      selectPlace,
      draft,
      setDraft,
      drawingKind,
      startDrawing,
      canFinish,
      finishDrawing,
      cancelDrawing,
    }),
    [
      path,
      isPathJoined,
      lines,
      dots,
      zoomTo,
      zoomTarget,
      marker,
      overlay,
      places,
      selectedPlace,
      draft,
      drawingKind,
      startDrawing,
      canFinish,
      finishDrawing,
      cancelDrawing,
    ],
  );
  return <MapContext value={controls}>{children}</MapContext>;
}
