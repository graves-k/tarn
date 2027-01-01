// Turns a road plan into words, colors, and lines for people.
import type {
  ExistingTrack,
  FoundTracks,
  RoadCrossing,
  RoadPoint,
  RoadProblem,
  RoadRoute,
  RoadSection,
  SteepStretch,
} from "@tarn/api-client";

import type { MapLine } from "../map/map-context";
import { meters } from "../ponds/describe";
import { distanceScale, format } from "../profile/units";

type Kind = RoadSection["kind"];

/** What to call each kind of section, and its color on the globe and in the table. */
export const KINDS: Record<Kind, { label: string; color: string }> = {
  new: { label: "New road", color: "#ff7a36" },
  trail: { label: "Widen trail", color: "#e05fd0" },
  found: { label: "Widen trail found by AI", color: "#ffd84a" },
  track: { label: "Existing track", color: "#7ddc6f" },
  road: { label: "Existing road", color: "#f2f5f7" },
  repeat: { label: "Go back the same way", color: "#9aa7ae" },
};

/** What to call the roads and trails that are already there. Their colors are those in `KINDS`. */
export const EXISTING: Record<ExistingTrack["kind"], string> = {
  road: "Road",
  track: "Unpaved or closed road",
  trail: "Trail",
  found: "Found by AI, on no map",
};

/** Roads and trails that the route may not use are thinner than the route. */
const EXISTING_WIDTH = 4;

/** The roads and trails in an area, as colored lines. */
export function toExistingLines(tracks: readonly ExistingTrack[]): MapLine[] {
  return tracks.map(({ kind, points }) => ({
    path: points,
    color: KINDS[kind].color,
    width: EXISTING_WIDTH,
  }));
}

/** The color of water bars on the globe. */
export const WATER_BAR_COLOR = "#3fd0f5";

/** The color of tracks that the user drew. */
export const DRAWN_COLOR = KINDS.track.color;

/** A share from 0 to 1 as a percentage. */
export function percent(share: number): string {
  return `${(share * 100).toLocaleString(undefined, { maximumFractionDigits: 0 })}%`;
}

/** What to do along a section, one instruction per sentence. */
export function advice(
  section: RoadSection,
  steepStretches: readonly SteepStretch[],
): string[] {
  if (section.kind === "road") return ["Use as it is."];
  const isSteep = steepStretches.some(
    ({ start_m, length_m }) =>
      start_m < section.start_m + section.length_m &&
      start_m + length_m > section.start_m,
  );
  if (section.kind === "track")
    return [
      "Clear and regrade where needed.",
      ...(isSteep ? ["Add water bars on the steep parts listed below."] : []),
    ];
  if (section.kind === "repeat") return ["Leave room to turn around."];
  const steps: string[] = [];
  if (section.kind === "found")
    steps.push(
      "Check that this is there. AI found it in lidar, and it is on no map.",
    );
  if (section.kind === "trail" || section.kind === "found")
    steps.push("Widen into the uphill side.");
  else if (section.build === "level")
    steps.push("Raise the middle a little, so that water runs off both sides.");
  else if (section.build === "cut_and_fill")
    steps.push(
      "Cut into the hillside, and pack that earth into the outer half. Slope the road slightly outward.",
    );
  else
    steps.push(
      "Cut the full width into the hillside, and haul the earth away. It won’t hold on a slope this steep.",
    );
  if (section.drain_spacing_m !== null)
    steps.push(
      `Lead water off about every ${meters(roundTo5(section.drain_spacing_m), 0)}, with broad dips${isSteep ? ", and with water bars on the steep parts listed below" : ""}.`,
    );
  // Bigger than an excavator does in passing.
  if (section.deepest_cut_m >= 1)
    steps.push(`Dig up to ${meters(section.deepest_cut_m)} at the center.`);
  if (section.highest_fill_m >= 1)
    steps.push(`Fill up to ${meters(section.highest_fill_m)} at the center.`);
  return steps;
}

/** How the search for unmapped roads and trails is going, or what it found. */
export function describeSearch(
  found: FoundTracks | undefined,
  isError: boolean,
): string {
  if (isError || found?.status === "failed")
    return "⚠ The AI couldn’t look for unmapped trails. Plans use the mapped ones.";
  if (found?.status === "no_lidar")
    return "There is no 1 m lidar here for the AI to look in. Plans use the mapped roads and trails.";
  if (found?.status !== "done")
    return "The AI is looking for unmapped trails in the lidar…";
  const moved = found.moved_lines;
  const lidar = Math.floor(found.lidar_percent);
  return [
    found.found_m === 0
      ? "The AI found no unmapped trails here."
      : `The AI found ${format(found.found_m, distanceScale("metric", found.found_m), 2)} of road or trail that no map shows.`,
    ...(moved > 0
      ? [
          `It also moved ${String(moved)} mapped ${moved === 1 ? "line" : "lines"} onto the track in the lidar, by up to ${meters(found.furthest_move_m, 0)}.`,
        ]
      : []),
    // A few missing cells don't matter.
    ...(lidar < 99
      ? [
          `⚠ It could only look in ${lidar < 1 ? "less than 1" : String(lidar)}% of the area, because the rest has no 1 m lidar.`,
        ]
      : []),
  ].join(" ");
}

function roundTo5(value: number): number {
  return Math.round(value / 5) * 5;
}

/** Above this, a stream usually needs more than a pipe. */
const LARGE_CATCHMENT_M2 = 1_000_000;

/** What to build where the road goes over water. */
export function crossingAdvice(crossing: RoadCrossing): string {
  if (crossing.is_mapped && crossing.catchment_is_partial)
    return "Stream. Much more land may drain here than was measured, so check whether a culvert is enough.";
  if (crossing.catchment_m2 >= LARGE_CATCHMENT_M2)
    return "Large stream or channel. Plan for a bridge, a big culvert, or a hardened ford.";
  return crossing.is_mapped
    ? "Stream. Plan for a culvert or a hardened ford."
    : "Channel that maps don’t show. Plan for a culvert or a rock-lined dip.";
}

const LIMITS = {
  grade: "a steeper grade",
  side_slope: "a steeper hillside",
  turn_radius: "a tighter turn",
} as const;

/** Why there is no road, and what to try. */
export function explain(problem: RoadProblem): string {
  const { kind, waypoint, relief } = problem;
  const number = waypoint ?? 1;
  switch (kind) {
    case "blocked_waypoint":
      return `Waypoint ${String(number)} can’t be reached. It is in water, on ground that is too steep, or has no terrain data. Move it.`;
    case "same_place":
      return "The waypoints are too close together. Move them apart.";
    case "failed":
      return "The plan failed. Try again.";
    case "no_route": {
      const start = `No road fits these limits between waypoints ${String(number)} and ${String(number + 1)}.`;
      const limits = (relief?.limits ?? []).map((limit) => LIMITS[limit]);
      const tips: string[] = [];
      if (limits.length > 0)
        tips.push(
          `Allow ${limits.join(relief?.is_together ? " and " : " or ")}.`,
        );
      if (relief?.is_barrier)
        tips.push(
          "Water, a railway, or a freeway is in the way. If there is a crossing that maps don’t show, draw it as an existing track.",
        );
      return [
        start,
        ...(tips.length > 0
          ? tips
          : ["Looser limits don’t help much. Move or add waypoints."]),
      ].join(" ");
    }
  }
}

/** The part of the route between two distances, with its ends worked out exactly. */
export function between(
  points: readonly RoadPoint[],
  start_m: number,
  end_m: number,
): RoadPoint[] {
  const inner = points.filter(
    ({ distance_m }) => distance_m > start_m && distance_m < end_m,
  );
  return [pointAt(points, start_m), ...inner, pointAt(points, end_m)].filter(
    (point) => point !== undefined,
  );
}

/** The place at a distance along the route. */
export function pointAt(
  points: readonly RoadPoint[],
  distance_m: number,
): RoadPoint | undefined {
  const index = points.findIndex((point) => point.distance_m >= distance_m);
  const after = points[index] ?? points.at(-1);
  const before = points[index - 1];
  if (!after || !before) return after;
  const share =
    (distance_m - before.distance_m) / (after.distance_m - before.distance_m);
  const mix = (a: number, b: number) => a + (b - a) * share;
  return {
    distance_m,
    longitude: mix(before.longitude, after.longitude),
    latitude: mix(before.latitude, after.latitude),
    elevation_m:
      before.elevation_m === null || after.elevation_m === null
        ? null
        : mix(before.elevation_m, after.elevation_m),
  };
}

/**
 * Where to build water bars: at the top of each steep part, then downhill at even distances. Uses
 * the wider spacing, for firm soil, since the closer one crowds the road.
 */
export function waterBars(route: RoadRoute): RoadPoint[] {
  return route.steep_stretches.flatMap((stretch) => {
    const { start_m, length_m, top_m, firm_spacing_m } = stretch;
    const downhill = top_m > start_m ? -1 : 1;
    const count = Math.floor(length_m / firm_spacing_m) + 1;
    return Array.from({ length: count }, (_, index) =>
      pointAt(route.points, top_m + downhill * index * firm_spacing_m),
    ).filter((point) => point !== undefined);
  });
}

/** The route as colored lines. Neighbors of the same kind are one line. */
export function toLines(route: RoadRoute): MapLine[] {
  const spans: { kind: Kind; start: number; end: number }[] = [];
  for (const { kind, start_m, length_m } of route.sections) {
    const last = spans.at(-1);
    if (last?.kind === kind) last.end = start_m + length_m;
    else spans.push({ kind, start: start_m, end: start_m + length_m });
  }
  return (
    spans
      // Going back over a road would hide it.
      .filter(({ kind }) => kind !== "repeat")
      .map(({ kind, start, end }) => ({
        path: between(route.points, start, end),
        color: KINDS[kind].color,
      }))
  );
}
