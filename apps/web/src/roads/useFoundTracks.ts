import { skipToken, useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../api";

/** Time between requests. A search takes seconds to a few minutes. */
const POLL_MS = 3000;

/** Have the lidar of an area searched for roads and trails, and ask for them until they are ready. */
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
  const hasStarted = start.data?.status === "searching";
  const search = useQuery({
    queryKey: ["found-tracks", areaId],
    queryFn:
      areaId && hasStarted
        ? ({ signal }) =>
            unwrap(
              api.GET("/api/road-areas/{area_id}/found-tracks", {
                params: { path: { area_id: areaId } },
                signal,
              }),
            )
        : skipToken,
    refetchInterval: ({ state }) =>
      state.data && state.data.status !== "searching" ? false : POLL_MS,
    staleTime: Infinity,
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
