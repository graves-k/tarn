import createClient, { type Client } from "openapi-fetch";

import type { components, paths } from "./schema";

type Schemas = components["schemas"];

export type DatasetId = Schemas["DatasetId"];
export type DatasetSummary = Schemas["DatasetSummary"];
export type ExistingTrack = Schemas["ExistingTrack"];
export type Export = Schemas["Export"];
export type ExportRequest = Schemas["ExportRequest"];
export type FoundTracks = Schemas["FoundTracks"];
export type PondSearch = Schemas["PondSearch"];
export type PondSearchRequest = Schemas["PondSearchRequest"];
export type PondSearchResults = Schemas["PondSearchResults"];
export type PondSite = Schemas["PondSite"];
export type Profile = Schemas["Profile"];
export type ProfilePoint = Schemas["ProfilePoint"];
export type ProfileRequest = Schemas["ProfileRequest"];
export type Relief = Schemas["Relief"];
export type RoadAreaDetails = Schemas["RoadAreaDetails"];
export type RoadAreaRequest = Schemas["RoadAreaRequest"];
export type RoadCrossing = Schemas["RoadCrossing"];
export type SteepStretch = Schemas["SteepStretch"];
export type RoadPlanRequest = Schemas["RoadPlanRequest"];
export type RoadPlanResults = Schemas["RoadPlanResults"];
export type RoadPlanStart = Schemas["RoadPlanStart"];
export type RoadPoint = Schemas["RoadPoint"];
export type RoadProblem = Schemas["RoadProblem"];
export type RoadRoute = Schemas["RoadRoute"];
export type RoadSection = Schemas["RoadSection"];
export type SoilOverlay = Schemas["SoilOverlay"];

export type TarnClient = Client<paths>;

/** With no base URL, requests go to the origin that served the page. */
export function createTarnClient(baseUrl = ""): TarnClient {
  return createClient<paths>({ baseUrl });
}
