import type { RoadPoint, RoadRoute, RoadSection } from "@tarn/api-client";
import { expect, test } from "vitest";

import {
  advice,
  between,
  describeSearch,
  explain,
  KINDS,
  toExistingLines,
  toLines,
  waterBars,
} from "./describe";

const SECTION: RoadSection = {
  kind: "new",
  build: "cut_and_fill",
  start_m: 0,
  length_m: 100,
  mean_grade: 0.05,
  max_grade: 0.1,
  side_slope: 0.3,
  cut_m3: 80,
  fill_m3: 70,
  deepest_cut_m: 0.4,
  highest_fill_m: 0.2,
  drain_spacing_m: 42.7,
};

const ROUTE: RoadRoute = {
  length_m: 300,
  new_m: 200,
  widened_m: 0,
  existing_m: 0,
  cut_m3: 0,
  fill_m3: 0,
  max_new_grade: 0.1,
  points: [],
  sections: [],
  steep_stretches: [],
  crossings: [],
  switchbacks: [],
  cell_m: 3,
};

const POINTS: RoadPoint[] = [0, 1, 2, 3].map((index) => ({
  distance_m: index * 100,
  longitude: index,
  latitude: 40,
  elevation_m: index * 10,
}));

test("gives building advice only where there is something to build", () => {
  expect(advice(SECTION, [])).toEqual([
    expect.stringContaining("outer half"),
    expect.stringContaining("every 45 m"),
  ]);
  expect(advice({ ...SECTION, deepest_cut_m: 2 }, [])).toContain(
    "Dig up to 2 m at the center.",
  );
  expect(advice({ ...SECTION, kind: "road", build: null }, [])).toEqual([
    "Use as it is.",
  ]);
});

test("asks for water bars only in sections with a steep part", () => {
  const steep = {
    start_m: 80,
    length_m: 50,
    max_grade: 0.12,
    top_m: 130,
    spacing_m: 20,
    firm_spacing_m: 45,
  };
  const track = { ...SECTION, kind: "track", build: null } as const;
  expect(advice(SECTION, [steep])[1]).toContain("water bars");
  expect(advice(track, [steep])[1]).toContain("water bars");
  expect(advice({ ...SECTION, start_m: 130 }, [steep])[1]).not.toContain(
    "water bars",
  );
});

test("warns to check sections that AI found", () => {
  const steps = advice({ ...SECTION, kind: "found", build: null }, []);
  expect(steps[0]).toContain("Check that this is there");
  expect(steps[1]).toContain("Widen");
});

test("tells how the search for trails went", () => {
  const found = {
    status: "done",
    found_m: 1250,
    moved_lines: 2,
    furthest_move_m: 18.4,
    lidar_percent: 99.8,
  } as const;
  const points = [{ longitude: 0, latitude: 40 }];
  const tracks = [
    { kind: "found", points },
    { kind: "road", points },
  ] as const;
  const text = describeSearch({ ...found, tracks: [...tracks] }, false);
  expect(text).toContain("found 1.25 km of road");
  expect(text).toContain("moved 2 mapped lines");
  expect(text).toContain("up to 18 m");
  expect(text).not.toContain("lidar.");
  const partial = { ...found, tracks: [], found_m: 0, lidar_percent: 5.2 };
  expect(describeSearch(partial, false)).toContain("only look in 5%");
  expect(describeSearch(undefined, false)).toContain("looking");
  expect(describeSearch(undefined, true)).toContain("couldn’t");
});

test("explains what to change when no road fits", () => {
  const problem = { kind: "no_route", waypoint: 2 } as const;
  const text = explain({
    ...problem,
    relief: {
      limits: ["grade", "turn_radius"],
      is_together: false,
      is_barrier: false,
    },
  });
  expect(text).toContain("waypoints 2 and 3");
  expect(text).toContain("a steeper grade or a tighter turn");
  expect(
    explain({
      ...problem,
      relief: { limits: [], is_together: false, is_barrier: true },
    }),
  ).toContain("in the way");
  expect(explain({ ...problem, relief: null })).toContain("Move or add");
});

test("cuts the route at exact distances", () => {
  const part = between(POINTS, 50, 250);
  expect(part.map(({ longitude }) => longitude)).toEqual([0.5, 1, 2, 2.5]);
  expect(part[0]?.elevation_m).toBe(5);
  expect(between(POINTS, 0, 300)).toHaveLength(4);
});

test("joins sections of the same kind, and leaves out repeats", () => {
  const route: RoadRoute = {
    ...ROUTE,
    points: POINTS,
    sections: [
      SECTION,
      { ...SECTION, build: "level", start_m: 100 },
      { ...SECTION, kind: "repeat", build: null, start_m: 200 },
    ],
  };
  const lines = toLines(route);
  expect(lines.map(({ color }) => color)).toEqual([KINDS.new.color]);
  expect(lines[0]?.path.at(-1)?.longitude).toBe(2);
});

test("puts water bars from the top of each steep part down", () => {
  const steep = { max_grade: 0.12, spacing_m: 20, firm_spacing_m: 45 };
  const bars = waterBars({
    ...ROUTE,
    points: POINTS,
    steep_stretches: [
      { ...steep, start_m: 80, length_m: 50, top_m: 130 },
      { ...steep, start_m: 200, length_m: 40, top_m: 200 },
    ],
  });
  expect(bars.map(({ distance_m }) => distance_m)).toEqual([130, 85, 200]);
  expect(bars[0]?.longitude).toBeCloseTo(1.3);
});

test("draws existing roads thinner than the route", () => {
  const points = [
    { longitude: 0, latitude: 40 },
    { longitude: 1, latitude: 40 },
  ];
  expect(toExistingLines([{ kind: "trail", points }])).toEqual([
    { path: points, color: KINDS.trail.color, width: 4 },
  ]);
});
