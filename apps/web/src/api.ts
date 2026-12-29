import { createTarnClient } from "@tarn/api-client";
import { queryOptions } from "@tanstack/react-query";

export const api = createTarnClient();

export const datasetsQuery = queryOptions({
  queryKey: ["datasets"],
  queryFn: async ({ signal }) => {
    const { data } = await api.GET("/api/datasets", { signal });
    if (!data) throw new Error("Could not load datasets");
    return data;
  },
  staleTime: Infinity,
});

/** Turn an API error body into text for people. */
export function errorMessage(error: unknown): string {
  if (typeof error === "object" && error !== null && "detail" in error) {
    const { detail } = error;
    if (typeof detail === "string") return detail;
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
