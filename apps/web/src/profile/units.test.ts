import { expect, test } from "vitest";

import { distanceScale, format, heightScale, ticks } from "./units";

test("ticks are round numbers inside the range", () => {
  expect(ticks(1613, 2514, 5)).toEqual([1800, 2000, 2200, 2400]);
  expect(ticks(0, 0.31, 4)).toEqual([0, 0.1, 0.2, 0.3]);
  expect(ticks(-12, 8, 4)).toEqual([-10, -5, 0, 5]);
});

test("picks a unit that suits the distance", () => {
  expect(distanceScale("metric", 999).symbol).toBe("m");
  expect(distanceScale("metric", 1000).symbol).toBe("km");
  expect(distanceScale("imperial", 1000).symbol).toBe("ft");
  expect(distanceScale("imperial", 2000).symbol).toBe("mi");
});

test("converts to feet", () => {
  expect(format(3.048, heightScale("imperial"))).toBe("10 ft");
});
