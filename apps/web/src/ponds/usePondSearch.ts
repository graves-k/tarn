import { api, unwrap } from "../api";
import { usePolling } from "../usePolling";

/** Ask for a search's results until they are ready. It takes seconds to a minute. */
export function usePondSearch(id: string | undefined) {
  return usePolling({
    name: "pond-search",
    id,
    load: (search_id, signal) =>
      unwrap(
        api.GET("/api/pond-searches/{search_id}", {
          params: { path: { search_id } },
          signal,
        }),
      ),
    running: "searching",
    interval_ms: 1500,
  });
}
