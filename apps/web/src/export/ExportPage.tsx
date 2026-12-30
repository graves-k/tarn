import type { DatasetId, Export, ExportRequest } from "@tarn/api-client";
import { useMutation } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { api, errorMessage } from "../api";
import { DatasetField } from "../form/DatasetField";
import { isShape, ShapeField } from "../form/ShapeField";
import { SubmitButton } from "../form/SubmitButton";
import { useMap } from "../map/map-context";
import { ExportResults } from "./ExportResults";

/** From the .env file. Vite puts it in the code when it builds or starts. */
const DEFAULT_AREA =
  (import.meta.env.VITE_DEFAULT_MOSAIC_AREA as string | undefined) ?? "";

/** Joins the elevation files over an area into one GeoTIFF to download. */
export function ExportPage() {
  const { cancelDrawing } = useMap();
  const [wkt, setWkt] = useState(DEFAULT_AREA);
  const [showAreaError, setShowAreaError] = useState(false);
  // The only dataset that covers most of the world.
  const [datasetId, setDatasetId] = useState<DatasetId>("nasadem");
  // Kept apart from the request, so the last export stays up while the next one loads.
  const [result, setResult] = useState<Export | null>(null);
  // The API makes the whole file before it answers, so there is nothing to poll.
  const request = useMutation({
    mutationFn: async (body: ExportRequest) => {
      const { data, error } = await api.POST("/api/exports", { body });
      if (!data) throw new Error(errorMessage(error));
      return data;
    },
    onSuccess: setResult,
    onError: () => {
      setResult(null);
    },
  });

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!isShape("area", wkt)) {
      setShowAreaError(true);
      // It may be scrolled out of view.
      document.getElementById("wkt")?.focus();
      return;
    }
    // Drop a half-drawn shape, since the request uses the finished one.
    cancelDrawing();
    request.mutate({ wkt, dataset: datasetId });
  }

  return (
    <>
      <main className="panel">
        <h2>Export terrain</h2>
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
          <DatasetField value={datasetId} onChange={setDatasetId} />
          <SubmitButton
            label="Create GeoTIFF"
            progress={
              request.isPending ? "Creating… this can take a minute" : null
            }
            error={request.error?.message}
          />
        </form>
      </main>
      {result && <ExportResults result={result} isStale={request.isPending} />}
    </>
  );
}
