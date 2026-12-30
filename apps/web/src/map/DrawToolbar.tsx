import { useMap } from "./map-context";

/** What to do next while drawing, and buttons for those who don't use the keys. */
export function DrawToolbar({ pointCount }: { pointCount: number }) {
  const { canFinish, setDraft, finishDrawing, cancelDrawing } = useMap();
  return (
    <div className="draw-toolbar">
      <span role="status">
        {canFinish ? "Double-click to finish" : "Click the globe to add points"}
      </span>
      <button
        type="button"
        disabled={pointCount === 0}
        onClick={() => {
          setDraft((points) => points && points.slice(0, -1));
        }}
      >
        Undo
      </button>
      <button type="button" onClick={cancelDrawing}>
        Cancel
      </button>
      <button
        type="button"
        className="primary"
        disabled={!canFinish}
        onClick={finishDrawing}
      >
        Finish
      </button>
    </div>
  );
}
