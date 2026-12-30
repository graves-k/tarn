import type { PondSearch, SoilOverlay } from "@tarn/api-client";

import { Ramp } from "../Ramp";
import { meters } from "./describe";

/** The pictures that can lie over the search area. */
export type Layer = "terrain" | "soil";

/** What each button says. */
const LABELS: Record<Layer, string> = {
  terrain: "Terrain",
  soil: "Soil",
};

interface Props {
  search: PondSearch;
  /** Null until the search is over, or if it had no soil map. */
  soil: SoilOverlay | null;
  layer: Layer;
  onChange: (layer: Layer) => void;
}

/** Chooses the picture on the map, and explains its colors. */
export function MapLayer({ search, soil, layer, onChange }: Props) {
  return (
    <div className="map-layer">
      {/* Without a soil map there is nothing to choose. */}
      {soil && (
        <div className="choices" role="group" aria-label="Show on the map">
          {(["terrain", "soil"] as const).map((choice) => (
            <button
              key={choice}
              type="button"
              aria-pressed={choice === layer}
              onClick={() => {
                onChange(choice);
              }}
            >
              {LABELS[choice]}
            </button>
          ))}
        </div>
      )}
      {/* What the colors on the map mean. */}
      {soil && layer === "soil" ? (
        <div className="legend">
          <span>Soil holds water:</span>
          <span>Poor</span>
          <Ramp colors={soil.colors} />
          <span>Good</span>
          <span
            className="swatch"
            style={{ background: stripes(soil.unrated_colors) }}
          />
          <span>Not rated</span>
        </div>
      ) : (
        <div className="legend">
          <span>{meters(search.min_elevation_m, 0)}</span>
          <Ramp colors={search.preview.colors} />
          <span>{meters(search.max_elevation_m, 0)}</span>
        </div>
      )}
    </div>
  );
}

/** Diagonal stripes, 3 pixels each, like those on the map where soil isn't rated. */
function stripes(colors: string[]): string {
  const stops = colors.map(
    (color, index) =>
      `${color} ${String(index * 3)}px ${String(index * 3 + 3)}px`,
  );
  return `repeating-linear-gradient(135deg, ${stops.join(", ")})`;
}
