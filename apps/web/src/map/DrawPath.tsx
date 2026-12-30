import {
  Cartesian2,
  Cartographic,
  Cartesian3,
  Math as CesiumMath,
  type Scene,
  ScreenSpaceEventHandler,
  ScreenSpaceEventType,
} from "cesium";
import { useEffect, useEffectEvent, useState } from "react";
import { useCesium } from "resium";

import { useMap } from "./map-context";
import { close, type Path, type Position } from "./path";
import { PathLine } from "./PathLine";

/** Clicks closer than this to the last point are ignored, such as the second of a double-click. */
const SAME_POINT_PIXELS = 5;

/** The place on the globe under a point on the screen, or null if that is sky. */
function pick(scene: Scene, screen: Cartesian2): Position | null {
  const ray = scene.camera.getPickRay(screen);
  // The ground may not have loaded yet. The smooth globe is close enough then.
  const cartesian =
    (ray && scene.globe.pick(ray, scene)) ?? scene.camera.pickEllipsoid(screen);
  if (!cartesian) return null;
  const { longitude, latitude } = Cartographic.fromCartesian(cartesian);
  return {
    longitude: CesiumMath.toDegrees(longitude),
    latitude: CesiumMath.toDegrees(latitude),
  };
}

/** Whether a click is on the last point. */
function isLastPoint(scene: Scene, draft: Path, screen: Cartesian2): boolean {
  const last = draft.at(-1);
  if (!last) return false;
  const lastScreen = scene.cartesianToCanvasCoordinates(
    Cartesian3.fromDegrees(
      last.longitude,
      last.latitude,
      scene.globe.getHeight(
        Cartographic.fromDegrees(last.longitude, last.latitude),
      ),
    ),
  );
  return (
    lastScreen !== undefined &&
    Cartesian2.distance(lastScreen, screen) < SAME_POINT_PIXELS
  );
}

/** Adds a point per click, and previews the next segment. */
export function DrawPath({ draft }: { draft: Path }) {
  const { scene } = useCesium();
  const { drawingKind, setDraft, finishDrawing, cancelDrawing } = useMap();
  // Where the pointer is, for previewing the next segment.
  const [cursor, setCursor] = useState<Position | null>(null);

  // Effect events always see the latest draft. The effect below can then set up its handlers once,
  // instead of after every click.
  const addPoint = useEffectEvent((scene: Scene, screen: Cartesian2) => {
    const position = pick(scene, screen);
    if (!position) return;
    setDraft((points) =>
      points && !isLastPoint(scene, points, screen)
        ? [...points, position]
        : points,
    );
  });
  const finish = useEffectEvent(finishDrawing);
  const onKeyDown = useEffectEvent((event: KeyboardEvent) => {
    // Leave keys alone while the user types or works a button.
    if (
      event.target instanceof Element &&
      event.target.closest("input, textarea, select, button, a")
    )
      return;
    if (event.key === "Enter") finishDrawing();
    else if (event.key === "Escape") cancelDrawing();
    else if (event.key === "Backspace")
      setDraft((points) => points && points.slice(0, -1));
  });

  useEffect(() => {
    if (!scene) return;
    const handler = new ScreenSpaceEventHandler(scene.canvas);
    handler.setInputAction((event: ScreenSpaceEventHandler.PositionedEvent) => {
      addPoint(scene, event.position);
    }, ScreenSpaceEventType.LEFT_CLICK);
    handler.setInputAction((event: ScreenSpaceEventHandler.MotionEvent) => {
      setCursor(pick(scene, event.endPosition));
    }, ScreenSpaceEventType.MOUSE_MOVE);
    // The two clicks of a double-click have already added its point.
    handler.setInputAction(() => {
      finish();
    }, ScreenSpaceEventType.LEFT_DOUBLE_CLICK);
    const keyDown = (event: KeyboardEvent) => {
      onKeyDown(event);
    };
    // On the window, since the globe itself never has the keyboard's focus.
    window.addEventListener("keydown", keyDown);
    return () => {
      handler.destroy();
      window.removeEventListener("keydown", keyDown);
    };
  }, [scene]);

  // Draw as if the user clicked here next. An area also shows its closing side.
  const preview = cursor && draft.length > 0 ? [...draft, cursor] : draft;
  const isArea = drawingKind === "area" && preview.length >= 3;
  return <PathLine path={isArea ? close(preview) : preview} />;
}
