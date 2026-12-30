import { type ReactNode, useCallback, useMemo, useState } from "react";

import {
  MapContext,
  type MapControls,
  type Overlay,
  type Place,
} from "./map-context";
import { close, type Path, type Position, type ShapeKind } from "./path";

export function MapProvider({ children }: { children: ReactNode }) {
  const [path, setPath] = useState<Path | null>(null);
  const [zoomTarget, setZoomTarget] = useState<Path | null>(null);
  const [marker, setMarker] = useState<Position | null>(null);
  const [overlay, setOverlay] = useState<Overlay | null>(null);
  const [places, setPlaces] = useState<readonly Place[]>([]);
  const [selectedPlace, selectPlace] = useState<number | null>(null);
  const [drawingKind, setDrawingKind] = useState<ShapeKind>("line");
  const [draft, setDraft] = useState<Path | null>(null);
  const [onFinish, setOnFinish] = useState<((path: Path) => void) | null>(null);

  // A new array each time, so zooming to the same path again still works.
  const zoomTo = useCallback((target: Path) => {
    setZoomTarget([...target]);
  }, []);
  const startDrawing = useCallback(
    (kind: ShapeKind, callback: (path: Path) => void) => {
      setDrawingKind(kind);
      setDraft([]);
      setOnFinish(() => callback);
    },
    [],
  );
  const cancelDrawing = useCallback(() => {
    setDraft(null);
    setOnFinish(null);
  }, []);
  const canFinish =
    draft !== null && draft.length >= (drawingKind === "area" ? 3 : 2);
  const finishDrawing = useCallback(() => {
    if (!draft || !canFinish) return;
    cancelDrawing();
    onFinish?.(drawingKind === "area" ? close(draft) : draft);
  }, [draft, canFinish, drawingKind, onFinish, cancelDrawing]);

  const controls = useMemo<MapControls>(
    () => ({
      path,
      setPath,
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
