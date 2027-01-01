import type { DatasetId, RoadAreaDetails } from "@tarn/api-client";
import { useMutation } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { api, unwrap } from "../api";
import { DatasetField } from "../form/DatasetField";
import { isShape, ShapeField } from "../form/ShapeField";
import { SubmitButton } from "../form/SubmitButton";
import { useMap } from "../map/map-context";
import { FoundTracksField } from "./FoundTracksField";

interface Props {
  wkt: string;
  onChange: (wkt: string) => void;
  datasetId: DatasetId;
  onDatasetChange: (id: DatasetId) => void;
  useFound: boolean;
  onUseFoundChange: (useFound: boolean) => void;
  /** Called with the area's shape as it was sent, since the text can change while it loads. */
  onLoad: (area: RoadAreaDetails, wkt: string) => void;
}

/** The first step: choose the land to plan roads on, and load its terrain and existing roads. */
export function AreaForm({
  wkt,
  onChange,
  datasetId,
  onDatasetChange,
  useFound,
  onUseFoundChange,
  onLoad,
}: Props) {
  const { cancelDrawing } = useMap();
  const [showError, setShowError] = useState(false);
  const request = useMutation({
    mutationFn: (body: { wkt: string; dataset: DatasetId }) =>
      unwrap(api.POST("/api/road-areas", { body })),
  });

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!isShape("area", wkt)) {
      setShowError(true);
      // It may be scrolled out of view.
      document.getElementById("wkt")?.focus();
      return;
    }
    // Drop a half-drawn shape, since the request uses the finished one.
    cancelDrawing();
    request.mutate(
      { wkt, dataset: datasetId },
      // Given here rather than above, so that it doesn't run after leaving the page.
      {
        onSuccess: (area) => {
          onLoad(area, wkt);
        },
      },
    );
  }

  return (
    <form className="form" onSubmit={submit}>
      <p>
        First choose an area. Tarn loads its terrain and the roads and trails
        that are already there, and new roads stay inside it.
      </p>
      <ShapeField
        kind="area"
        wkt={wkt}
        onChange={(text) => {
          onChange(text);
          setShowError(false);
        }}
        showError={showError}
      />
      <DatasetField
        value={datasetId}
        onChange={onDatasetChange}
        isOffered={(dataset) => dataset.supports_road_planning}
      />
      <FoundTracksField checked={useFound} onChange={onUseFoundChange} />
      <SubmitButton
        label="Load area"
        progress={request.isPending ? "Loading terrain and roads…" : null}
        error={request.error?.message}
      />
    </form>
  );
}
