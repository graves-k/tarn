import { useQuery } from "@tanstack/react-query";

import { datasetsQuery } from "./api";

export function DatasetList() {
  const datasets = useQuery(datasetsQuery);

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
              {dataset.title}
              <small>
                {dataset.resolution_m} m · {dataset.coverage}
              </small>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
