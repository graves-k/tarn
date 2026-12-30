import { expect, test } from "vitest";

import { readHeights, TILE_HEIGHTS } from "./terrarium";

test("reads heights from the corners of a tile", () => {
  const rgb = new Uint8Array(256 * 256 * 3);
  rgb.set([128, 100, 128], 0); // Northwest: 100.5 m
  rgb.set([127, 206, 0], 255 * 3); // Northeast: 50 m below sea level
  rgb.set([145, 16, 0], (256 * 256 - 1) * 3); // Southeast: 4,368 m
  const heights = readHeights(rgb, 11);
  expect(heights).toHaveLength(TILE_HEIGHTS ** 2);
  expect(heights[0]).toBe(100.5);
  expect(heights[TILE_HEIGHTS - 1]).toBe(-50);
  expect(heights.at(-1)).toBe(4368);
});

test("removes spikes from the zoomed-out levels", () => {
  const rgb = new Uint8Array(256 * 256 * 3);
  for (let at = 0; at < rgb.length; at += 3) rgb.set([128, 200, 0], at);
  const spike = [133, 131, 0]; // 1,411 m, where the ground is at 200 m
  rgb.set(spike, 0);
  rgb.set(spike, 3 * (100 * 256 + 100));
  expect(Math.max(...readHeights(rgb, 11))).toBe(1411);
  expect(new Set(readHeights(rgb, 10))).toEqual(new Set([200]));
});
