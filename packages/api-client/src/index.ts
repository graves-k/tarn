import createClient, { type Client } from "openapi-fetch";

import type { components, paths } from "./schema";

type Schemas = components["schemas"];

export type DatasetId = Schemas["DatasetId"];
export type DatasetSummary = Schemas["DatasetSummary"];
export type Export = Schemas["Export"];
export type ExportRequest = Schemas["ExportRequest"];
export type PondSearch = Schemas["PondSearch"];
export type PondSearchRequest = Schemas["PondSearchRequest"];
export type PondSearchResults = Schemas["PondSearchResults"];
export type PondSite = Schemas["PondSite"];
export type Profile = Schemas["Profile"];
export type ProfilePoint = Schemas["ProfilePoint"];
export type ProfileRequest = Schemas["ProfileRequest"];
export type SoilOverlay = Schemas["SoilOverlay"];

export type TarnClient = Client<paths>;

/** With no base URL, requests go to the origin that served the page. */
export function createTarnClient(baseUrl = ""): TarnClient {
  return createClient<paths>({ baseUrl });
}
