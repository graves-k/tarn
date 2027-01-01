import { api, unwrap } from "../api";
import { usePolling } from "../usePolling";

/** Ask for a road plan until it is ready. It takes seconds to a few minutes. */
export function useRoadPlan(id: string | undefined) {
  return usePolling({
    name: "road-plan",
    id,
    load: (plan_id, signal) =>
      unwrap(
        api.GET("/api/road-plans/{plan_id}", {
          params: { path: { plan_id } },
          signal,
        }),
      ),
    running: "planning",
    interval_ms: 1500,
  });
}
