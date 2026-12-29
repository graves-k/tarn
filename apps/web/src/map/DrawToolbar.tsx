import { useMap } from "./map-context";

export function DrawToolbar({ pointCount }: { pointCount: number }) {
  const { setDraft, finishDrawing, cancelDrawing } = useMap();
  return (
    <div className="draw-toolbar">
      <span role="status">
        {pointCount < 2
          ? "Click the globe to add points"
          : "Double-click to finish"}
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
        disabled={pointCount < 2}
        onClick={finishDrawing}
      >
        Finish
      </button>
    </div>
  );
}
