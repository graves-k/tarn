import type { DatasetId, DatasetSummary } from "@tarn/api-client";
import { useQuery } from "@tanstack/react-query";

import { datasetsQuery } from "../api";

interface Props {
  value: DatasetId;
  onChange: (id: DatasetId) => void;
  /** Which datasets to offer. All of them by default. */
  isOffered?: (dataset: DatasetSummary) => boolean;
}

/** Chooses the elevation data, and says which places it covers. */
export function DatasetField({ value, onChange, isOffered }: Props) {
  const datasets = useQuery(datasetsQuery);
  // Looked up in the whole list, since the chosen one is not always on offer.
  const dataset = datasets.data?.find(({ id }) => id === value);
  const offered = datasets.data?.filter(
    (dataset) => isOffered?.(dataset) ?? true,
  );
  return (
    <div className="field">
      <label htmlFor="dataset">Terrain data</label>
      <select
        id="dataset"
        value={value}
        aria-describedby="dataset-hint"
        onChange={(event) => {
          // The browser gives any text. Finding it in the list proves that it is a dataset's id.
          const selected = datasets.data?.find(
            ({ id }) => id === event.target.value,
          );
          if (selected) onChange(selected.id);
        }}
      >
        {offered?.map(({ id, title, resolution_m }) => (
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
  );
}
