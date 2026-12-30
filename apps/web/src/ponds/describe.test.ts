import type { PondSite } from "@tarn/api-client";
import { expect, test } from "vitest";

import { area, volume, warnings } from "./describe";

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
};

test("rounds estimates to two digits", () => {
  expect(area(4466)).toBe(`${(4500).toLocaleString()} m²`);
  expect(area(103_000)).toBe("10.3 ha");
  expect(volume(78.4)).toBe("78 m³");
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
