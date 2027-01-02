import { skipToken, useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../api";
import { usePolling } from "../usePolling";

/**
 * Have the lidar of an area searched for roads and trails, and ask for them until they are ready. It
 * takes seconds to a few minutes.
 */
export function useFoundTracks(areaId: string | undefined) {
  const start = useQuery({
    queryKey: ["found-tracks-start", areaId],
    queryFn: areaId
      ? ({ signal }) =>
          unwrap(
            api.POST("/api/road-areas/{area_id}/found-tracks", {
              params: { path: { area_id: areaId } },
              signal,
            }),
          )
      : skipToken,
    // Once is enough: asking again after a failure would start over.
    staleTime: Infinity,
  });
  const search = usePolling({
    name: "found-tracks",
    // Nothing to wait for if an earlier search already has the answer.
    id: start.data?.status === "searching" ? areaId : undefined,
    load: (area_id, signal) =>
      unwrap(
        api.GET("/api/road-areas/{area_id}/found-tracks", {
          params: { path: { area_id } },
          signal,
        }),
      ),
    running: "searching",
    interval_ms: 3000,
  });
  const data = areaId ? (search.data ?? start.data) : undefined;
  const isError = start.isError || search.isError;
  return {
    /** Undefined until the first answer, or while the search is off. */
    data,
    isError,
    /** True from the request until the tracks are here. */
    isSearching:
      areaId !== undefined &&
      !isError &&
      (data === undefined || data.status === "searching"),
  };
}
