import type { PondSite } from "@tarn/api-client";
import { expect, test } from "vitest";

import { area, soilGrade, soilLimits, volume, warnings } from "./describe";

const POND: PondSite = {
  kind: "dam",
  score: 80,
  outline: [],
  dams: [],
  water_level_m: 100,
  area_m2: 2000,
  volume_m3: 1500,
  max_depth_m: 2,
  mean_depth_m: 1,
  share_in_depth_range: 0.5,
  dam_height_m: 3,
  dam_length_m: 60,
  fill_m3: 810,
  cut_m3: 0,
  drains: true,
  held_already: 0,
  catchment_m2: 100_000,
  catchment_is_partial: false,
  fills_per_year: 5,
  soil: null,
};

test("rounds estimates to two digits", () => {
  expect(area(4466)).toBe(`${(4500).toLocaleString()} m²`);
  expect(area(103_000)).toBe("10.3 ha");
  expect(volume(78.4)).toBe("78 m³");
});

test("describes soil in plain words", () => {
  expect(soilGrade(null)).toBe("Unknown");
  expect(soilGrade({ suitability: 0.9, limits: [] })).toBe("Good");
  expect(soilGrade({ suitability: 0.5, limits: [] })).toBe("Fair");
  const poor = { suitability: 0.1, limits: ["Seepage", "Gypsum content"] };
  expect(soilGrade(poor)).toBe("Poor");
  expect(soilLimits(poor)).toBe("Leaks, gypsum content");
  expect(
    warnings({ ...POND, soil: { names: ["Water"], holding: poor, dam: null } }),
  ).toEqual([
    expect.stringContaining("liner"),
    expect.stringContaining("shows water"),
  ]);
});

test("warns only when something needs a check", () => {
  expect(warnings(POND)).toEqual([]);
  expect(warnings({ ...POND, held_already: 0.7 })).toEqual([
    expect.stringContaining("already holds 70%"),
  ]);
  expect(warnings({ ...POND, fills_per_year: 1 })).toEqual([
    expect.stringContaining("Little water"),
  ]);
  expect(warnings({ ...POND, fills_per_year: 50 })).toEqual([
    expect.stringContaining("spillway"),
  ]);
});
