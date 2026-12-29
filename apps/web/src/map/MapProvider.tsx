import { type ReactNode, useCallback, useMemo, useState } from "react";

import { MapContext, type MapControls } from "./map-context";
import type { Path, Position } from "./path";

export function MapProvider({ children }: { children: ReactNode }) {
  const [path, setPath] = useState<Path | null>(null);
  const [zoomTarget, setZoomTarget] = useState<Path | null>(null);
  const [marker, setMarker] = useState<Position | null>(null);
  const [draft, setDraft] = useState<Path | null>(null);
  const [onFinish, setOnFinish] = useState<((path: Path) => void) | null>(null);

  // A new array each time, so zooming to the same path again still works.
  const zoomTo = useCallback((target: Path) => {
    setZoomTarget([...target]);
  }, []);
  const startDrawing = useCallback((callback: (path: Path) => void) => {
    setDraft([]);
    setOnFinish(() => callback);
  }, []);
  const cancelDrawing = useCallback(() => {
    setDraft(null);
    setOnFinish(null);
  }, []);
  const finishDrawing = useCallback(() => {
    if (!draft || draft.length < 2) return;
    cancelDrawing();
    onFinish?.(draft);
  }, [draft, onFinish, cancelDrawing]);

  const controls = useMemo<MapControls>(
    () => ({
      path,
      setPath,
      zoomTo,
      zoomTarget,
      marker,
      setMarker,
      draft,
      setDraft,
      startDrawing,
      finishDrawing,
      cancelDrawing,
    }),
    [
      path,
      zoomTo,
      zoomTarget,
      marker,
      draft,
      startDrawing,
      finishDrawing,
      cancelDrawing,
    ],
  );
  return <MapContext value={controls}>{children}</MapContext>;
}
