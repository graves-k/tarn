import type { Export } from "@tarn/api-client";
import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";

import { datasetsQuery } from "../api";
import { useMap } from "../map/map-context";
import { corners } from "../map/path";
import { meters } from "../ponds/describe";
import { Ramp } from "../Ramp";
import { SourceFiles } from "../SourceFiles";

interface Props {
  result: Export;
  /** Whether a newer export is on its way. */
  isStale: boolean;
}

/** A size in kB or MB, in steps of 1,000 as browsers show downloads. */
function fileSize(bytes: number): string {
  const [value, unit] =
    bytes >= 1e6 ? [bytes / 1e6, "MB"] : [bytes / 1e3, "kB"];
  return `${value.toLocaleString(undefined, { maximumFractionDigits: 1 })} ${unit}`;
}

/** The finished GeoTIFF: a preview on the globe, a download link, and what is in it. */
export function ExportResults({ result, isStale }: Props) {
  const { setOverlay, zoomTo } = useMap();
  const datasets = useQuery(datasetsQuery);
  const { preview } = result;

  // Zoom once the results are on the page, since they take space from the globe.
  useEffect(() => {
    setOverlay(preview);
    zoomTo(corners(preview));
    return () => {
      setOverlay(null);
    };
  }, [setOverlay, zoomTo, preview]);

  // Until the datasets load, the heading shows the id instead.
  const title = datasets.data?.find(({ id }) => id === result.dataset)?.title;
  const missing = 100 - result.coverage_percent;

  return (
    <section
      className={isStale ? "results stale" : "results"}
      aria-label="Export results"
      aria-busy={isStale}
    >
      <div className="results-heading">
        <h2>GeoTIFF</h2>
        <small>
          {title ?? result.dataset} · {result.vertical_datum} heights in meters
          · {result.crs} · {result.width.toLocaleString()} ×{" "}
          {result.height.toLocaleString()} pixels
        </small>
      </div>

      {missing > 0 && (
        <p className="notice">
          ⚠ {missing < 0.1 ? "Less than 0.1" : missing.toFixed(1)}% of the area
          has no data. Those pixels are empty in the file.
        </p>
      )}

      <div className="export-actions">
        <a className="button primary" href={result.tiff_url} download>
          Download GeoTIFF ({fileSize(result.tiff_bytes)})
        </a>
        <div className="legend">
          <span>{meters(result.min_elevation_m, 0)}</span>
          {/* What the preview's colors mean. */}
          <Ramp colors={preview.colors} />
          <span>{meters(result.max_elevation_m, 0)}</span>
        </div>
      </div>

      <SourceFiles sources={result.sources} />
    </section>
  );
}
