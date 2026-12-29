import type { DatasetId } from "@tarn/api-client";
import { useQuery } from "@tanstack/react-query";

import { datasetsQuery } from "../api";

interface Props {
  value: DatasetId;
  onChange: (id: DatasetId) => void;
}

export function DatasetField({ value, onChange }: Props) {
  const datasets = useQuery(datasetsQuery);
  const dataset = datasets.data?.find(({ id }) => id === value);
  return (
    <div className="field">
      <label htmlFor="dataset">Terrain data</label>
      <select
        id="dataset"
        value={value}
        aria-describedby="dataset-hint"
        onChange={(event) => {
          const selected = datasets.data?.find(
            ({ id }) => id === event.target.value,
          );
          if (selected) onChange(selected.id);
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
  );
}
