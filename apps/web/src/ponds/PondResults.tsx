import type { PondSearch, PondSite } from "@tarn/api-client";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { api, errorMessage } from "../api";
import { type Place, useMap } from "../map/map-context";
import { SourceFiles } from "../SourceFiles";
import { type Layer, MapLayer } from "./MapLayer";
import { PondDetails } from "./PondDetails";
import { area, KINDS, meters, soilGrade, volume } from "./describe";

const POLL_MS = 1500;

interface Props {
  search: PondSearch;
  /** Whether a newer search is on its way. */
  isStale: boolean;
}

const toPlace = ({ outline, dams }: PondSite): Place => ({
  outline,
  lines: dams,
});

export function PondResults({ search, isStale }: Props) {
  const { setOverlay, zoomTo, setPlaces, selectedPlace, selectPlace } =
    useMap();
  const { preview } = search;
  const [layer, setLayer] = useState<Layer>("terrain");
  const results = useQuery({
    queryKey: ["pond-search", search.id],
    queryFn: async ({ signal }) => {
      const { data, error } = await api.GET("/api/pond-searches/{search_id}", {
        params: { path: { search_id: search.id } },
        signal,
      });
      if (!data) throw new Error(errorMessage(error));
      return data;
    },
    refetchInterval: ({ state }) =>
      state.data?.status === "searching" ? POLL_MS : false,
    staleTime: Infinity,
  });
  const ponds = results.data?.ponds;
  const soilStatus = results.data?.soil_status;
  const soilOverlay = results.data?.soil_overlay ?? null;
  const overlayUrl =
    layer === "soil" && soilOverlay ? soilOverlay.url : preview.url;

  useEffect(() => {
    const { west, south, east, north } = preview;
    setOverlay({ url: overlayUrl, west, south, east, north });
    return () => {
      setOverlay(null);
    };
  }, [setOverlay, preview, overlayUrl]);

  // Zoom once the results are on the page, since they take space from the globe.
  useEffect(() => {
    const { west, south, east, north } = preview;
    zoomTo([
      { longitude: west, latitude: south },
      { longitude: east, latitude: south },
      { longitude: east, latitude: north },
      { longitude: west, latitude: north },
    ]);
  }, [zoomTo, preview]);

  useEffect(() => {
    setPlaces(ponds?.map(toPlace) ?? []);
    return () => {
      setPlaces([]);
      selectPlace(null);
    };
  }, [setPlaces, selectPlace, ponds]);

  const missing = 100 - search.coverage_percent;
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
