import { expect, test } from "vitest";

import {
  close,
  parseLineString,
  parsePolygon,
  toLineString,
  toPolygon,
} from "./path";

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

test.each([
  "POLYGON((0 0, 1 0, 0 0))",
  "POLYGON((0 0, 1 0, 1 1, 0 1))",
  "POLYGON((0 0, 9 0, 9 9, 0 0), (3 1, 4 1, 4 2, 3 1))",
  "LINESTRING(0 0, 1 0, 1 1, 0 0)",
])("rejects %j as an area", (wkt) => {
  expect(parsePolygon(wkt)).toBeNull();
});

test("closes and writes an area it can read", () => {
  const corners = [
    { longitude: 0, latitude: 0 },
    { longitude: 1, latitude: 0 },
    { longitude: 1, latitude: 1 },
  ];
  const wkt = toPolygon(close(corners));
  expect(wkt).toBe("POLYGON((0 0, 1 0, 1 1, 0 0))");
  expect(parsePolygon(wkt)).toEqual(close(corners));
});
