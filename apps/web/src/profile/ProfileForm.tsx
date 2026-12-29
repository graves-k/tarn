import type { DatasetId, ProfileRequest } from "@tarn/api-client";
import { useQuery } from "@tanstack/react-query";
import { type ChangeEvent, type SubmitEvent, useEffect, useState } from "react";

import { datasetsQuery } from "../api";
import { useMap } from "../map/map-context";
import { parseLineString, toLineString } from "../map/path";

const EXAMPLE = "LINESTRING(-105.62 40.25, -105.58 40.25)";

interface Props {
  isPending: boolean;
  error: string | null;
  onSubmit: (request: ProfileRequest) => void;
}

export function ProfileForm({ isPending, error, onSubmit }: Props) {
  const datasets = useQuery(datasetsQuery);
  const { draft, setPath, setMarker, zoomTo, startDrawing, cancelDrawing } =
    useMap();
  const [wkt, setWkt] = useState("");
  const [showPathError, setShowPathError] = useState(false);
  // The only dataset that covers most of the world.
  const [datasetId, setDatasetId] = useState<DatasetId>("nasadem");
  const [spacing, setSpacing] = useState("");
  const [minClimb, setMinClimb] = useState("3");

  const path = parseLineString(wkt);
  const dataset = datasets.data?.find(({ id }) => id === datasetId);

  // Take this page's path off the globe when leaving.
  useEffect(
    () => () => {
      setPath(null);
      setMarker(null);
      cancelDrawing();
    },
    [setPath, setMarker, cancelDrawing],
  );

  function changeWkt(event: ChangeEvent<HTMLTextAreaElement>) {
    const text = event.target.value;
    const typedPath = parseLineString(text);
    setWkt(text);
    setShowPathError(false);
    setPath(typedPath);
    const { nativeEvent } = event;
    if (
      typedPath &&
      nativeEvent instanceof InputEvent &&
      nativeEvent.inputType === "insertFromPaste"
    )
      zoomTo(typedPath);
  }

  function draw() {
    setShowPathError(false);
    startDrawing((drawn) => {
      setWkt(toLineString(drawn));
      setPath(drawn);
    });
  }

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!path) {
      setShowPathError(true);
      return;
    }
    cancelDrawing();
    onSubmit({
      wkt,
      dataset: datasetId,
      spacing_m: spacing === "" ? null : Number(spacing),
      min_climb_m: Number(minClimb),
    });
  }

  return (
    <form className="form" onSubmit={submit}>
      <div className="field">
        <label htmlFor="wkt">Path</label>
        <button
          type="button"
          onClick={draft ? cancelDrawing : draw}
          aria-pressed={draft !== null}
        >
          {draft ? "Stop drawing" : "Draw on globe"}
        </button>
        <textarea
          id="wkt"
          rows={4}
          spellCheck={false}
          placeholder={EXAMPLE}
          value={wkt}
          onChange={changeWkt}
          aria-invalid={showPathError}
          aria-describedby="wkt-hint"
        />
        <small id="wkt-hint" role={showPathError ? "alert" : undefined}>
          {showPathError
            ? "Draw a path, or paste a WKT LINESTRING with at least two points, longitude first."
            : "Or paste a WKT LINESTRING, longitude first."}
        </small>
      </div>

      <div className="field">
        <label htmlFor="dataset">Terrain data</label>
        <select
          id="dataset"
          value={datasetId}
          aria-describedby="dataset-hint"
          onChange={(event) => {
            const selected = datasets.data?.find(
              ({ id }) => id === event.target.value,
            );
            if (selected) setDatasetId(selected.id);
          }}
        >
          {datasets.data?.map(({ id, title, resolution_m }) => (
            <option key={id} value={id}>
              {title} ({resolution_m} m)
            </option>
          ))}
        </select>
        <small id="dataset-hint" role={datasets.isError ? "alert" : undefined}>
          {datasets.isError
            ? "Can’t reach the API. Is it running?"
            : dataset && `Covers: ${dataset.coverage}`}
        </small>
      </div>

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

      <button
        type="submit"
        className="primary"
        disabled={isPending || !datasets.data}
      >
        {isPending ? "Measuring…" : "Get profile"}
      </button>
      {error && !isPending && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}
