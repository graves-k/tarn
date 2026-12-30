export type Units = "metric" | "imperial";

const METERS_PER_FOOT = 0.3048;
const METERS_PER_MILE = 1609.344;

/** A unit, and how many meters it is. */
export interface UnitScale {
  symbol: string;
  meters: number;
}

/** The unit for elevations. */
export function heightScale(units: Units): UnitScale {
  return units === "metric"
    ? { symbol: "m", meters: 1 }
    : { symbol: "ft", meters: METERS_PER_FOOT };
}

/** Use the larger unit once a distance reaches one of them. */
export function distanceScale(units: Units, longest_m: number): UnitScale {
  if (units === "metric") {
    return longest_m >= 1000
      ? { symbol: "km", meters: 1000 }
      : { symbol: "m", meters: 1 };
  }
  return longest_m >= METERS_PER_MILE
    ? { symbol: "mi", meters: METERS_PER_MILE }
    : { symbol: "ft", meters: METERS_PER_FOOT };
}

/** A length in the given unit. By default, one decimal for values under 100. */
export function format(
  value_m: number,
  scale: UnitScale,
  digits?: number,
): string {
  const value = value_m / scale.meters;
  const text = value.toLocaleString(undefined, {
    maximumFractionDigits: digits ?? (Math.abs(value) < 100 ? 1 : 0),
  });
  return `${text} ${scale.symbol}`;
}

/** Between about `count / 2` and `count` round numbers that lie within a range. */
export function ticks(low: number, high: number, count: number): number[] {
  // Round the ideal step up to 1, 2, 5, or 10 times a power of ten.
  const rough = (high - low) / Math.max(1, count);
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = ([1, 2, 5, 10].find((n) => n * power >= rough) ?? 10) * power;
  // Count in whole steps, since adding decimals up would drift. The 1e-9 keeps a last tick that
  // rounding puts just outside.
  const first = Math.ceil(low / step);
  const last = Math.floor(high / step + 1e-9);
  return Array.from({ length: last - first + 1 }, (_, index) =>
    Number(((first + index) * step).toPrecision(12)),
  );
}
