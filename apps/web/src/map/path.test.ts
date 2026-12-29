import { expect, test } from "vitest";

import { parseLineString, toLineString } from "./path";

test("reads a line string", () => {
  expect(
    parseLineString(" linestring Z (-105.3 39.9 5,\n-105.2 40 6) "),
  ).toEqual([
    { longitude: -105.3, latitude: 39.9 },
    { longitude: -105.2, latitude: 40 },
  ]);
});

test.each([
  "",
  "POINT(1 2)",
  "LINESTRING(1 2)",
  "LINESTRING(1 2, 3)",
  "LINESTRING(1 2, x y)",
  "LINESTRING(39.9 -105.3, 40 -105.2)",
  "LINESTRING(1 2, 3 4",
])("rejects %j", (wkt) => {
  expect(parseLineString(wkt)).toBeNull();
});

test("writes what it reads", () => {
  const wkt = "LINESTRING(-105.3 39.9, 0 0.000001)";
  expect(toLineString(parseLineString(wkt) ?? [])).toBe(wkt);
});
