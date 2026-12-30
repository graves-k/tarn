import type { PondSearch, PondSite } from "@tarn/api-client";
import { useEffect, useState } from "react";

import { type Place, useMap } from "../map/map-context";
import { corners } from "../map/path";
import { SourceFiles } from "../SourceFiles";
import { type Layer, MapLayer } from "./MapLayer";
import { PondDetails } from "./PondDetails";
import { area, KINDS, meters, soilGrade, volume } from "./describe";
import type { usePondSearch } from "./usePondSearch";

interface Props {
  search: PondSearch;
  /** The ponds, or how far the search is. The page loads them, since its button needs them too. */
  results: ReturnType<typeof usePondSearch>;
  /** Whether a newer search is on its way. */
  isStale: boolean;
}

/** Keep only what the globe draws: the pond's outline and its dams. */
const toPlace = ({ outline, dams }: PondSite): Place => ({
  outline,
  lines: dams,
});

/** The ponds a search found, in a table and on the globe. Choosing one shows its details. */
export function PondResults({ search, results, isStale }: Props) {
  const { setOverlay, zoomTo, setPlaces, selectedPlace, selectPlace } =
    useMap();
  const { preview } = search;
  const [layer, setLayer] = useState<Layer>("terrain");
  const ponds = results.data?.ponds;
  const soilStatus = results.data?.soil_status;
  const soilOverlay = results.data?.soil_overlay ?? null;
  // Fall back to the terrain while the soil picture isn't ready.
  const overlayUrl =
    layer === "soil" && soilOverlay ? soilOverlay.url : preview.url;

  // Lay the chosen picture over the globe, and take it off when leaving.
  useEffect(() => {
    const { west, south, east, north } = preview;
    setOverlay({ url: overlayUrl, west, south, east, north });
    return () => {
      setOverlay(null);
    };
  }, [setOverlay, preview, overlayUrl]);

  // Zoom once the results are on the page, since they take space from the globe.
  useEffect(() => {
    zoomTo(corners(preview));
  }, [zoomTo, preview]);

  // Draw the ponds on the globe. When they change or the page closes, clear them and the choice.
  useEffect(() => {
    setPlaces(ponds?.map(toPlace) ?? []);
    return () => {
      setPlaces([]);
      selectPlace(null);
    };
  }, [setPlaces, selectPlace, ponds]);

  // Share of the area that has no elevations, in percent.
  const missing = 100 - search.coverage_percent;
  // The globe and the table share the choice, so a click on either one selects a pond.
  const selected = selectedPlace === null ? undefined : ponds?.[selectedPlace];

  return (
    <section
      className={isStale ? "results stale" : "results"}
      aria-label="Pond sites"
      aria-busy={isStale || results.data?.status === "searching"}
    >
      <div className="results-heading">
        <h2>Pond sites</h2>
        <small>
          Searched in {search.cell_m.toFixed(1)} m cells ·{" "}
          {search.vertical_datum} heights
        </small>
        <MapLayer
          search={search}
          soil={soilOverlay}
          layer={layer}
          onChange={setLayer}
        />
      </div>

      {missing > 0 && (
        <p className="notice">
          ⚠ {missing < 0.1 ? "Less than 0.1" : missing.toFixed(1)}% of the area
          has no terrain data, and wasn’t searched.
        </p>
      )}

      {/* Screen readers announce changes in here. */}
      <div role="status">
        {results.isError && <p className="error">{results.error.message}</p>}
        {results.data?.status === "failed" && (
          <p className="error">The search failed. Try again.</p>
        )}
        {(results.isPending || results.data?.status === "searching") && (
          <p>Searching for ponds… this can take a minute.</p>
        )}
        {results.data?.status === "done" && ponds?.length === 0 && (
          <p>
            No sites fit. Try a wider range of sizes or depths, a longer dam, or
            a larger area. Ponds under {area(search.smallest_area_m2)} are too
            small to find in this terrain data.
          </p>
        )}
      </div>

      {ponds && ponds.length > 0 && (
        <>
          {soilStatus === "missing" && (
            <p className="notice">
              No soil ratings here, so the scores leave soil out.
            </p>
          )}
          {soilStatus === "unavailable" && (
            <p className="notice">
              ⚠ The soil data couldn’t be read, so the scores leave soil out.
              Search again later to include it.
            </p>
          )}
          <table className="ponds">
            <thead>
              <tr>
                <th scope="col">Site</th>
                <th scope="col">Score</th>
                <th scope="col">Surface</th>
                <th scope="col">Deepest</th>
                <th scope="col">Water</th>
                <th scope="col">Earth to move</th>
                {soilStatus === "used" && <th scope="col">Soil</th>}
              </tr>
            </thead>
            <tbody>
              {ponds.map((pond, index) => (
                <tr
                  key={index}
                  className={index === selectedPlace ? "selected" : undefined}
                >
                  <th scope="row">
                    <button
                      type="button"
                      aria-pressed={index === selectedPlace}
                      onClick={() => {
                        selectPlace(index);
                        zoomTo(pond.outline);
                      }}
                    >
                      {index + 1}. {KINDS[pond.kind]}
                    </button>
                  </th>
                  <td>{pond.score.toFixed(0)}</td>
                  <td>{area(pond.area_m2)}</td>
                  <td>{meters(pond.max_depth_m)}</td>
                  <td>{volume(pond.volume_m3)}</td>
                  <td>{volume(Math.max(pond.fill_m3, pond.cut_m3))}</td>
                  {soilStatus === "used" && (
                    <td>{soilGrade(pond.soil?.holding)}</td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
          {selected && <PondDetails pond={selected} />}
          <p className="notice">
            <small>
              A first screening from the shape of the ground
              {soilStatus === "used" && " and soil maps"}. It doesn’t know
              property lines or water rights.{" "}
              {soilStatus === "used" &&
                "Soil maps are too coarse to trust at one spot, so dig test pits. "}
              Have an engineer check a site before building a dam.
            </small>
          </p>
        </>
      )}

      <SourceFiles
        sources={[...search.sources, ...(results.data?.soil_sources ?? [])]}
      />
    </section>
  );
}
