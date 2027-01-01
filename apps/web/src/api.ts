import { createTarnClient } from "@tarn/api-client";
import { queryOptions } from "@tanstack/react-query";

/** Calls the API. Its types come from the API's own description, so mistakes fail the build. */
export const api = createTarnClient();

/** The elevation datasets to choose from. Components that use it share one request. */
export const datasetsQuery = queryOptions({
  queryKey: ["datasets"],
  queryFn: async ({ signal }) => {
    const { data } = await api.GET("/api/datasets", { signal });
    if (!data) throw new Error("Could not load datasets");
    return data;
  },
  // The list only changes when the API is updated, so never load it again.
  staleTime: Infinity,
});

/** Return what the API answered, or throw an error with text for people. */
export async function unwrap<T>(
  request: Promise<{ data?: T; error?: unknown }>,
): Promise<T> {
  const { data, error } = await request;
  if (!data) throw new Error(errorMessage(error));
  return data;
}

/** Turn an API error body into text for people. */
function errorMessage(error: unknown): string {
  if (typeof error === "object" && error !== null && "detail" in error) {
    const { detail } = error;
    // Errors that the API raises itself are a sentence.
    if (typeof detail === "string") return detail;
    // Invalid requests are a list of problems, whose text Pydantic starts with "Value error, ".
    if (Array.isArray(detail)) {
      return detail
        .map((item: { msg?: string }) =>
          (item.msg ?? "Invalid value").replace(/^Value error, /, ""),
        )
        .join(". ");
    }
  }
  return "Something went wrong. Is the API running?";
}
