// Turns the numbers about a pond into words for people.
import type { PondSite } from "@tarn/api-client";

/** What to call each kind of pond. `docs/pond-siting.md` explains them. */
export const KINDS: Record<PondSite["kind"], string> = {
  dam: "Dam",
  levee: "Levee",
  dug: "Dug",
  hollow: "Hollow",
};

const M2_PER_HECTARE = 10_000;

/** A length or height, with the reader's own decimal and thousands marks. */
export function meters(value: number, digits = 1): string {
  return `${value.toLocaleString(undefined, { maximumFractionDigits: digits })} m`;
}

/** An area in m², or in hectares once it reaches one. */
export function area(value_m2: number): string {
  return value_m2 >= M2_PER_HECTARE
    ? `${(value_m2 / M2_PER_HECTARE).toLocaleString(undefined, { maximumFractionDigits: 1 })} ha`
    : `${roundOff(value_m2)} m²`;
}

/** A volume in m³, rounded like areas are. */
export function volume(value_m3: number): string {
  return `${roundOff(value_m3)} m³`;
}

/** Two significant digits. The estimates are no better than that. */
function roundOff(value: number): string {
  return Number(value.toPrecision(2)).toLocaleString();
}

/** How well soil suits one use, from 0 to 1, and which problems limit it. */
export type SoilRating = NonNullable<NonNullable<PondSite["soil"]>["holding"]>;

/** The thirds that the results call Good, Fair, and Poor. */
export function soilGrade(rating: SoilRating | null | undefined): string {
  if (!rating) return "Unknown";
  if (rating.suitability >= 2 / 3) return "Good";
  return rating.suitability >= 1 / 3 ? "Fair" : "Poor";
}

/** Plain words for the USDA's. Any others are shown as they are. */
const SOIL_LIMITS: Record<string, string> = {
  Seepage: "leaks",
  "Depth to bedrock": "shallow bedrock",
  "Depth to cemented pan": "shallow hard layer",
  "Depth to saturated zone": "wet ground",
  "Thin layer": "thin soil",
  "Hard to pack": "hard to compact",
  Piping: "washes out easily",
  Ponding: "standing water",
  "Large stones": "large stones",
  "Organic matter content": "too much organic matter",
  Permafrost: "permafrost",
  Salinity: "salty",
};

/** A soil's problems in plain words, as one sentence. Empty if it has none. */
export function soilLimits(rating: SoilRating | null | undefined): string {
  const text = (rating?.limits ?? [])
    .map((limit) => SOIL_LIMITS[limit] ?? limit.toLowerCase())
    .join(", ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** What to check about a site before trusting its score. */
export function warnings(pond: PondSite): string[] {
  const found: string[] = [];
  if (pond.held_already >= 0.3) {
    found.push(
      `The ground already holds ${(pond.held_already * 100).toFixed(0)}% of this water. There may be a pond here now, or a road over a culvert that the terrain data doesn’t show.`,
    );
  }
  // These limits match those in the score, `IDEAL_FILLS_PER_YEAR` in `ponds.py`.
  if (pond.fills_per_year < 2) {
    found.push("Little water runs in. It may be low in dry years.");
  } else if (pond.fills_per_year > 30) {
    found.push(
      "Far more water runs in than the pond holds. It needs a large spillway.",
    );
  }
  if (pond.soil?.holding && soilGrade(pond.soil.holding) === "Poor") {
    found.push(
      "The soil may not hold water. The pond could need a clay or plastic liner.",
    );
  }
  // The soil map names its lakes and ponds "Water", sometimes with more after a comma.
  if (pond.soil?.names.some((name) => /^water(,|$)/i.test(name))) {
    found.push("The soil map shows water here already.");
  }
  return found;
}
