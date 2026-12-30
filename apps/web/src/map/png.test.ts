import { expect, test } from "vitest";

import { readPng } from "./png";

// 4 by 5 random pixels. Each row uses another one of the five filters.
const FILE =
  "iVBORw0KGgoAAAANSUhEUgAAAAQAAAAFCAIAAADtz9qMAAAAFElEQVR4nAFBAL7/AEQggjz95vHCazD5DsFQ4tMAAAA4SURBVAHH3QEdq3RQGprXa/UC/JHXKulrydWha2PnAzPUaeIhvaU/NQgOsARrvjxhs73fruPr1E8cQSEar6xMFgAAAABJRU5ErkJggg==";
const ROWS = [
  [68, 32, 130, 60, 253, 230, 241, 194, 107, 48, 249, 14],
  [199, 221, 1, 228, 136, 117, 52, 162, 15, 11, 13, 4],
  [195, 110, 216, 14, 113, 224, 253, 119, 176, 118, 112, 235],
  [148, 11, 213, 51, 95, 151, 61, 170, 216, 97, 155, 145],
  [255, 201, 17, 245, 124, 206, 212, 88, 187, 191, 44, 224],
];

const toBytes = (base64: string) =>
  Uint8Array.from(atob(base64), (letter) => letter.charCodeAt(0));

test("reads the exact pixels, whatever the filter", async () => {
  expect([...(await readPng(toBytes(FILE).buffer))]).toEqual(ROWS.flat());
});

test("turns down other kinds of PNG", async () => {
  const file = toBytes(FILE);
  file[25] = 6; // RGB with transparency
  await expect(readPng(file.buffer)).rejects.toThrow("Can't read PNG type");
});
