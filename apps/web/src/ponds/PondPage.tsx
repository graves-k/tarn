import type {
  DatasetId,
  PondSearch,
  PondSearchRequest,
} from "@tarn/api-client";
import { useMutation } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { api, errorMessage } from "../api";
import { DatasetField } from "../form/DatasetField";
import { isShape, ShapeField } from "../form/ShapeField";
import { SubmitButton } from "../form/SubmitButton";
import { useMap } from "../map/map-context";
import { NumberField } from "./NumberField";
import { PondResults } from "./PondResults";
import { PRESETS } from "./presets";
import { usePondSearch } from "./usePondSearch";

/** From the .env file. Vite puts it in the code when it builds or starts. */
const DEFAULT_AREA =
  (import.meta.env.VITE_DEFAULT_POND_AREA as string | undefined) ?? "";

/** The number fields. Kept as text, so that people can clear a field while typing. */
type Values = Record<
  keyof (typeof PRESETS)[number]["values"] | "rainfall_mm",
  string
>;

const DEFAULTS: Values = { ...PRESETS[0].values, rainfall_mm: "750" };

type FieldName = keyof Values;

/**
 * Finds places for a pond. This takes two steps: the API reads the terrain and answers with a
 * preview, then a worker searches it while the page asks for the results.
 */
export function PondPage() {
  const { cancelDrawing } = useMap();
  const [wkt, setWkt] = useState(DEFAULT_AREA);
  const [showAreaError, setShowAreaError] = useState(false);
  const [datasetId, setDatasetId] = useState<DatasetId>("3dep-1m");
  // All the number fields together. `field` below connects each one to its value.
  const [values, setValues] = useState(DEFAULTS);
  const [mustDrain, setMustDrain] = useState(false);
  // Kept apart from the request, so the last search stays up while the next one starts.
  const [search, setSearch] = useState<PondSearch | null>(null);
  // Step 1: send the form, and get back an id and a preview.
  const request = useMutation({
    mutationFn: async (body: PondSearchRequest) => {
      const { data, error } = await api.POST("/api/pond-searches", { body });
      if (!data) throw new Error(errorMessage(error));
      return data;
    },
    onSuccess: setSearch,
    onError: () => {
      setSearch(null);
    },
  });

  // Step 2: ask for the ponds until they are ready.
  const results = usePondSearch(search?.id);
  // True through both steps. Not after an error, so that people can try again.
  const isSearching =
    request.isPending ||
    (search !== null &&
      (results.isPending ||
        (results.isSuccess && results.data.status === "searching")));

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!isShape("area", wkt)) {
      setShowAreaError(true);
      // It may be scrolled out of view.
      document.getElementById("wkt")?.focus();
      return;
    }
    // Drop a half-drawn shape, since the search uses the finished one.
    cancelDrawing();
    request.mutate({
      wkt,
      dataset: datasetId,
      min_area_m2: Number(values.min_area_m2),
      max_area_m2: Number(values.max_area_m2),
      min_depth_m: Number(values.min_depth_m),
      max_depth_m: Number(values.max_depth_m),
      depth_share_percent: Number(values.depth_share_percent),
      max_dam_height_m: Number(values.max_dam_height_m),
      max_dam_length_m: Number(values.max_dam_length_m),
      max_dig_depth_m: Number(values.max_dig_depth_m),
      must_drain: mustDrain,
      rainfall_mm: Number(values.rainfall_mm),
    });
  }

  /** The value and change handler for one number field. */
  const field = (name: FieldName) => ({
    value: values[name],
    onChange: (value: string) => {
      setValues((current) => ({ ...current, [name]: value }));
    },
  });

  return (
    <>
      <main className="panel">
        <h2>Find pond sites</h2>
        <form className="form" onSubmit={submit}>
          <ShapeField
            kind="area"
            wkt={wkt}
            onChange={(text) => {
              setWkt(text);
              setShowAreaError(false);
            }}
            showError={showAreaError}
          />
          <DatasetField
            value={datasetId}
            onChange={setDatasetId}
            isOffered={(dataset) => dataset.supports_pond_siting}
          />

          <div className="field" role="group" aria-labelledby="presets-label">
            <strong id="presets-label">Start from</strong>
            <div className="presets">
              {PRESETS.map((preset) => (
                <button
                  key={preset.name}
                  type="button"
                  // Pressed while the form still matches the preset.
                  aria-pressed={
                    mustDrain === preset.mustDrain &&
                    Object.entries(preset.values).every(
                      ([name, value]) => values[name as FieldName] === value,
                    )
                  }
                  onClick={() => {
                    setValues((current) => ({ ...current, ...preset.values }));
                    setMustDrain(preset.mustDrain);
                  }}
                >
                  {preset.name}
                </button>
              ))}
            </div>
            <small>Fills in the pond and earthwork settings below.</small>
          </div>

          <fieldset>
            <legend>Pond</legend>
            <div className="field-pair">
              <NumberField
                label="Smallest"
                unit="m²"
                min={20}
                max={200_000}
                {...field("min_area_m2")}
              />
              <NumberField
                label="Largest"
                unit="m²"
                min={20}
                max={200_000}
                {...field("max_area_m2")}
              />
              <NumberField
                label="Depth from"
                unit="m"
                min={0.05}
                max={10}
                {...field("min_depth_m")}
              />
              <NumberField
                label="Depth to"
                unit="m"
                min={0.05}
                max={10}
                {...field("max_depth_m")}
              />
            </div>
            <NumberField
              label="Share at that depth"
              unit="%"
              min={1}
              max={100}
              hint="At least this much of the pond is between those depths. Use a high share for an even, shallow pond."
              {...field("depth_share_percent")}
            />
            <label className="check">
              <input
                type="checkbox"
                checked={mustDrain}
                onChange={(event) => {
                  setMustDrain(event.target.checked);
                }}
              />
              Must drain without a pump
            </label>
          </fieldset>

          <fieldset>
            <legend>Earthwork</legend>
            <div className="field-pair">
              <NumberField
                label="Dam height"
                unit="m"
                min={0}
                max={4}
                {...field("max_dam_height_m")}
              />
              <NumberField
                label="Dam length"
                unit="m"
                min={0}
                max={1000}
                {...field("max_dam_length_m")}
              />
            </div>
            <NumberField
              label="Dig depth"
              unit="m"
              min={0}
              max={4}
              hint="The most you would build or dig. Use 0 for no dams or no digging."
              {...field("max_dig_depth_m")}
            />
          </fieldset>

          <NumberField
            label="Rainfall"
            unit="mm a year"
            min={1}
            max={12_000}
            hint="Used to estimate whether enough water runs in."
            {...field("rainfall_mm")}
          />

          <SubmitButton
            label="Find ponds"
            progress={
              request.isPending
                ? "Reading terrain…"
                : isSearching
                  ? "Finding ponds…"
                  : null
            }
            error={request.error?.message}
          />
        </form>
      </main>
      {search && (
        <PondResults
          // A new search starts with fresh state, such as which layer is on the map.
          key={search.id}
          search={search}
          results={results}
          isStale={request.isPending}
        />
      )}
    </>
  );
}
