import type { DatasetId, ProfileRequest } from "@tarn/api-client";
import { useQuery } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { datasetsQuery } from "../api";
import { DatasetField } from "../form/DatasetField";
import { isShape, ShapeField } from "../form/ShapeField";
import { SubmitButton } from "../form/SubmitButton";
import { useMap } from "../map/map-context";

/** From the .env file. Vite puts it in the code when it builds or starts. */
const DEFAULT_PATH =
  (import.meta.env.VITE_DEFAULT_PROFILE_PATH as string | undefined) ?? "";

interface Props {
  isPending: boolean;
  error: string | undefined;
  /** Called with a valid path only. */
  onSubmit: (request: ProfileRequest) => void;
}

/** The path to measure, the data to use, and how to sample it. */
export function ProfileForm({ isPending, error, onSubmit }: Props) {
  const datasets = useQuery(datasetsQuery);
  const { cancelDrawing } = useMap();
  const [wkt, setWkt] = useState(DEFAULT_PATH);
  const [showPathError, setShowPathError] = useState(false);
  // The only dataset that covers most of the world.
  const [datasetId, setDatasetId] = useState<DatasetId>("nasadem");
  // Numbers are kept as text, so that people can clear a field while typing.
  const [spacing, setSpacing] = useState("");
  const [minClimb, setMinClimb] = useState("3");

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!isShape("line", wkt)) {
      setShowPathError(true);
      // It may be scrolled out of view.
      document.getElementById("wkt")?.focus();
      return;
    }
    // Drop a half-drawn shape, since the request uses the finished one.
    cancelDrawing();
    onSubmit({
      wkt,
      dataset: datasetId,
      // Empty lets the API choose.
      spacing_m: spacing === "" ? null : Number(spacing),
      min_climb_m: Number(minClimb),
    });
  }

  return (
    <form className="form" onSubmit={submit}>
      <ShapeField
        kind="line"
        wkt={wkt}
        onChange={(text) => {
          setWkt(text);
          setShowPathError(false);
        }}
        showError={showPathError}
      />

      <DatasetField value={datasetId} onChange={setDatasetId} />

      <div className="field">
        <label htmlFor="spacing">Sample spacing (m)</label>
        <input
          id="spacing"
          type="number"
          min="0.1"
          step="any"
          placeholder="Automatic"
          value={spacing}
          aria-describedby="spacing-hint"
          onChange={(event) => {
            setSpacing(event.target.value);
          }}
        />
        <small id="spacing-hint">
          Automatic matches the data’s resolution, up to 1,000 samples.
        </small>
      </div>

      <div className="field">
        <label htmlFor="min-climb">Ignore bumps under (m)</label>
        <input
          id="min-climb"
          type="number"
          min="0"
          step="any"
          required
          value={minClimb}
          aria-describedby="min-climb-hint"
          onChange={(event) => {
            setMinClimb(event.target.value);
          }}
        />
        <small id="min-climb-hint">
          Keeps noise in the data out of total ascent and descent.
        </small>
      </div>

      <SubmitButton
        label="Get profile"
        progress={isPending ? "Measuring…" : null}
        error={error}
        // The list of datasets shows whether the API can be reached.
        disabled={!datasets.data}
      />
    </form>
  );
}
