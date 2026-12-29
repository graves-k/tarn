import type { DatasetId, Export, ExportRequest } from "@tarn/api-client";
import { useMutation } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { api, errorMessage } from "../api";
import { DatasetField } from "../form/DatasetField";
import { isShape, ShapeField } from "../form/ShapeField";
import { useMap } from "../map/map-context";
import { ExportResults } from "./ExportResults";

export function ExportPage() {
  const { cancelDrawing } = useMap();
  const [wkt, setWkt] = useState("");
  const [showAreaError, setShowAreaError] = useState(false);
  // The only dataset that covers most of the world.
  const [datasetId, setDatasetId] = useState<DatasetId>("nasadem");
  // Kept apart from the request, so the last export stays up while the next one loads.
  const [result, setResult] = useState<Export | null>(null);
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
      return;
    }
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
          <button
            type="submit"
            className="primary"
            disabled={request.isPending}
          >
            {request.isPending
              ? "Creating… this can take a minute"
              : "Create GeoTIFF"}
          </button>
          {request.isError && (
            <p className="error" role="alert">
              {request.error.message}
            </p>
          )}
        </form>
      </main>
      {result && <ExportResults result={result} isStale={request.isPending} />}
    </>
  );
}
