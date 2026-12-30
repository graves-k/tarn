import { skipToken, useQuery } from "@tanstack/react-query";

import { api, errorMessage } from "../api";

/** Time between requests. A search takes seconds to a minute. */
const POLL_MS = 1500;

/** Ask for a search's results until they are ready. */
export function usePondSearch(id: string | undefined) {
  return useQuery({
    queryKey: ["pond-search", id],
    // Without a search there is nothing to ask for yet.
    queryFn: id
      ? async ({ signal }) => {
          const { data, error } = await api.GET(
            "/api/pond-searches/{search_id}",
            { params: { path: { search_id: id } }, signal },
          );
          if (!data) throw new Error(errorMessage(error));
          return data;
        }
      : skipToken,
    // Stop asking once the search is done or has failed.
    refetchInterval: ({ state }) =>
      state.data?.status === "searching" ? POLL_MS : false,
    // Finished results never change.
    staleTime: Infinity,
  });
}
