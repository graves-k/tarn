import createClient, { type Client } from "openapi-fetch";

import type { components, paths } from "./schema";

export type DatasetSummary = components["schemas"]["DatasetSummary"];

export type TarnClient = Client<paths>;

/** With no base URL, requests go to the origin that served the page. */
export function createTarnClient(baseUrl = ""): TarnClient {
  return createClient<paths>({ baseUrl });
}
