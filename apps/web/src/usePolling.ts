import { skipToken, useQuery } from "@tanstack/react-query";

interface Options<T extends { status: string }> {
  /** Names the kind of job in the cache. */
  name: string;
  /** Without one there is nothing to ask for yet. */
  id: string | undefined;
  load: (id: string, signal: AbortSignal) => Promise<T>;
  /** The status of a job that is still running. */
  running: T["status"];
  /** Time between requests. */
  interval_ms: number;
}

/** Ask for the results of a job in the worker until they are ready. */
export function usePolling<T extends { status: string }>({
  name,
  id,
  load,
  running,
  interval_ms,
}: Options<T>) {
  return useQuery({
    queryKey: [name, id],
    queryFn: id ? ({ signal }) => load(id, signal) : skipToken,
    // Stop asking once the job is done or has failed.
    refetchInterval: ({ state }) =>
      state.data?.status === running ? interval_ms : false,
    // Finished results never change.
    staleTime: Infinity,
  });
}
