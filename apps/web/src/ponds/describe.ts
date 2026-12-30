import type { PondSite } from "@tarn/api-client";

export const KINDS: Record<PondSite["kind"], string> = {
  dam: "Dam",
  levee: "Levee",
  dug: "Dug",
  hollow: "Hollow",
};

const M2_PER_HECTARE = 10_000;

export function meters(value: number, digits = 1): string {
  return `${value.toLocaleString(undefined, { maximumFractionDigits: digits })} m`;
}

export function area(value_m2: number): string {
  return value_m2 >= M2_PER_HECTARE
    ? `${(value_m2 / M2_PER_HECTARE).toLocaleString(undefined, { maximumFractionDigits: 1 })} ha`
    : `${roundOff(value_m2)} m²`;
}

export function volume(value_m3: number): string {
  return `${roundOff(value_m3)} m³`;
}

/** Two significant digits. The estimates are no better than that. */
function roundOff(value: number): string {
  return Number(value.toPrecision(2)).toLocaleString();
}

/** What to check about a site before trusting its score. */
export function warnings(pond: PondSite): string[] {
  const found: string[] = [];
  if (pond.held_already >= 0.3) {
    found.push(
      `The ground already holds ${(pond.held_already * 100).toFixed(0)}% of this water. There may be a pond here now, or a road over a culvert that the terrain data doesn’t show.`,
    );
  }
  if (pond.fills_per_year < 2) {
    found.push("Little water runs in. It may be low in dry years.");
  } else if (pond.fills_per_year > 30) {
    found.push(
      "Far more water runs in than the pond holds. It needs a large spillway.",
    );
  }
  return found;
}
