import { useMap } from "../map/map-context";
import type { Path } from "../map/path";

interface Props {
  tracks: readonly Path[];
  onChange: (update: (tracks: readonly Path[]) => readonly Path[]) => void;
}

/** Most tracks in one plan. Keep in step with the API. */
const MAX_TRACKS = 50;

/** Draws existing tracks that maps don't show, one at a time. */
export function TracksField({ tracks, onChange }: Props) {
  const { draft, startDrawing, zoomTo } = useMap();
  return (
    <div className="field" role="group" aria-labelledby="tracks-label">
      <strong id="tracks-label">Tracks missing from maps</strong>
      <button
        type="button"
        // The button above stops a drawing, whichever one it is.
        disabled={draft !== null || tracks.length >= MAX_TRACKS}
        onClick={() => {
          startDrawing("line", (drawn) => {
            onChange((current) => [...current, drawn]);
          });
        }}
      >
        Draw a track
      </button>
      {tracks.length > 0 && (
        <ul className="tracks">
          {tracks.map((track, index) => (
            <li key={index}>
              <button
                type="button"
                onClick={() => {
                  zoomTo(track);
                }}
              >
                Track {index + 1}
              </button>
              <button
                type="button"
                aria-label={`Remove track ${String(index + 1)}`}
                onClick={() => {
                  onChange((current) => current.filter((_, i) => i !== index));
                }}
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}
      <small>
        The plan already uses the roads and trails shown on the globe. Add
        others you know of that are wide enough to drive.
      </small>
    </div>
  );
}
