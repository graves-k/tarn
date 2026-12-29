import { useQuery } from "@tanstack/react-query";

import { api } from "./api";

export function DatasetList() {
  const datasets = useQuery({
    queryKey: ["datasets"],
    queryFn: async ({ signal }) => {
      const { data } = await api.GET("/api/datasets", { signal });
      if (!data) throw new Error("Could not load datasets");
      return data;
    },
  });

  return (
    <section>
      <h2>Terrain data</h2>
      {datasets.isPending && <p>Loading…</p>}
      {datasets.isError && (
        <p role="alert">Can’t reach the API. Is it running?</p>
      )}
      {datasets.data && (
        <ul>
          {datasets.data.map((dataset) => (
            <li key={dataset.id}>
              {dataset.title} <small>{dataset.resolution_m} m</small>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
