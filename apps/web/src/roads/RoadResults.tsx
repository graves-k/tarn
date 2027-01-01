import type {
  ExistingTrack,
  RoadAreaDetails,
  RoadPoint,
  RoadRoute,
} from "@tarn/api-client";
import { useEffect } from "react";

import { useMap } from "../map/map-context";
import { area, meters, volume } from "../ponds/describe";
import { ProfileChart } from "../profile/ProfileChart";
import { distanceScale, format, heightScale } from "../profile/units";
import { Ramp } from "../Ramp";
import { SourceFiles } from "../SourceFiles";
import {
  advice,
  between,
  crossingAdvice,
  describeSearch,
  EXISTING,
  explain,
  KINDS,
  percent,
  WATER_BAR_COLOR,
  waterBars,
} from "./describe";
import type { useFoundTracks } from "./useFoundTracks";
import type { useRoadPlan } from "./useRoadPlan";

interface Props {
  area: RoadAreaDetails;
  /** The roads and trails shown on the globe. */
  existing: readonly ExistingTrack[];
  /** The search for unmapped ones, or null if it is off. */
  found: ReturnType<typeof useFoundTracks> | null;
  /** Undefined until the user asks for a plan. */
  planId: string | undefined;
  /** The road, or how far the plan is. The page loads it, since it draws the route. */
  results: ReturnType<typeof useRoadPlan>;
  /** Whether a newer plan is on its way. */
  isStale: boolean;
  /** Whether the globe shows where to build water bars. */
  showWaterBars: boolean;
  onShowWaterBarsChange: (show: boolean) => void;
}

/** The loaded area, and once there is a plan, how it went and the road it found. */
export function RoadResults({
  area,
  existing,
  found,
  planId,
  results,
  isStale,
  showWaterBars,
  onShowWaterBarsChange,
}: Props) {
  const { setMarker } = useMap();
  const data = results.data;

  // A place on one route means nothing on the next.
  useEffect(
    () => () => {
      setMarker(null);
    },
    [setMarker, planId],
  );

  const missing = 100 - area.coverage_percent;
  const isPlanning =
    planId !== undefined && (results.isPending || data?.status === "planning");
  const existingKinds = new Set(existing.map(({ kind }) => kind));

  return (
    <section
      className={isStale ? "results stale" : "results"}
      aria-label={planId ? "Road plan" : "Area"}
      aria-busy={isStale || isPlanning || found?.isSearching === true}
    >
      <div className="results-heading">
        <h2>{planId ? "Road plan" : "Area"}</h2>
        <small>
          {data?.route &&
            `Planned in ${data.route.cell_m.toFixed(1)} m cells · `}
          {area.vertical_datum} heights
        </small>
        <div className="legend">
          <span>{meters(area.min_elevation_m, 0)}</span>
          <Ramp colors={area.preview.colors} />
          <span>{meters(area.max_elevation_m, 0)}</span>
        </div>
      </div>

      {missing > 0 && (
        <p className="notice">
          ⚠ {missing < 0.1 ? "Less than 0.1" : missing.toFixed(1)}% of the area
          has no terrain data. New road avoids it.
        </p>
      )}

      {!area.used_overture && (
        <p className="notice">
          ⚠ Overture Maps couldn’t be read, so plans here only know the roads
          and trails on USGS maps. Load the area again later to use more.
        </p>
      )}
      {existingKinds.size > 0 && (
        <ul className="route-key" aria-label="Existing roads on the map">
          <li>Already there:</li>
          {Object.entries(EXISTING).map(
            ([kind, label]) =>
              existingKinds.has(kind as keyof typeof EXISTING) && (
                <li key={kind}>
                  <span
                    className="swatch"
                    style={{
                      background: KINDS[kind as keyof typeof EXISTING].color,
                    }}
                  />
                  {label}
                </li>
              ),
          )}
        </ul>
      )}

      {/* Screen readers announce changes in here. */}
      <div role="status">
        {results.isError && <p className="error">{results.error.message}</p>}
        {data?.problem && <p className="error">{explain(data.problem)}</p>}
        {planId === undefined && (
          <p>
            {area.tracks.length === 0 && "Maps show no roads or trails here. "}
            Add waypoints inside the area, then plan a road.
          </p>
        )}
        {found && (
          <p>
            {found.isSearching && <span className="spinner" aria-hidden />}
            {describeSearch(found.data, found.isError)}
          </p>
        )}
        {isPlanning && (
          <p>
            {found?.isSearching
              ? "The plan starts once the AI has looked for trails."
              : "Looking for the best way… this can take a few minutes."}
          </p>
        )}
      </div>

      {/* A new plan starts with fresh state, such as the chart's crosshair. */}
      {data?.route && (
        <Route
          key={planId}
          route={data.route}
          showWaterBars={showWaterBars}
          onShowWaterBarsChange={onShowWaterBarsChange}
        />
      )}
      {area.used_overture && existingKinds.size > 0 && (
        <p className="notice">
          <small>
            Roads and trails: USGS, and ©{" "}
            <a href="https://www.openstreetmap.org/copyright">
              OpenStreetMap contributors
            </a>
            ,{" "}
            <a href="https://docs.overturemaps.org/attribution/">
              Overture Maps Foundation
            </a>
            .
          </small>
        </p>
      )}
      <SourceFiles sources={area.sources} />
    </section>
  );
}

/** A finished road: its totals, grade profile, sections, and crossings. */
function Route({
  route,
  showWaterBars,
  onShowWaterBarsChange,
}: { route: RoadRoute } & Pick<
  Props,
  "showWaterBars" | "onShowWaterBarsChange"
>) {
  const { setMarker, zoomTo } = useMap();
  const distance = distanceScale("metric", route.length_m);
  const at = (distance_m: number) => format(distance_m, distance, 2);
  const bars = waterBars(route).length;
  const kinds = new Set(route.sections.map(({ kind }) => kind));

  /** Point out a place on the globe. */
  function show(point: Pick<RoadPoint, "longitude" | "latitude">) {
    setMarker(point);
    zoomTo([point]);
  }

  const tiles: { label: string; value: string }[] = [
    { label: "Length", value: at(route.length_m) },
    { label: "New road", value: at(route.new_m) },
    { label: "Trail to widen", value: at(route.widened_m) },
    { label: "Existing", value: at(route.existing_m) },
    { label: "Steepest new part", value: percent(route.max_new_grade) },
    { label: "Dig out", value: volume(route.cut_m3) },
    { label: "Fill in", value: volume(route.fill_m3) },
    { label: "Switchbacks", value: String(route.switchbacks.length) },
  ];

  return (
    <>
      <dl className="stats">
        {tiles.map(({ label, value }) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <ul className="route-key" aria-label="The route on the map">
        <li>Your route, in thicker lines:</li>
        {Object.entries(KINDS).map(
          ([kind, { label, color }]) =>
            // Going back isn’t drawn, since it would hide the road below it.
            kind !== "repeat" &&
            kinds.has(kind as keyof typeof KINDS) && (
              <li key={kind}>
                <span className="swatch" style={{ background: color }} />
                {label}
              </li>
            ),
        )}
        {bars > 0 && (
          <li>
            <label>
              <input
                type="checkbox"
                checked={showWaterBars}
                onChange={(event) => {
                  onShowWaterBarsChange(event.target.checked);
                }}
              />{" "}
              <span className="dot" style={{ background: WATER_BAR_COLOR }} />
              Show water bars ({bars})
            </label>
          </li>
        )}
      </ul>

      <ProfileChart
        points={route.points}
        distance={distance}
        height={heightScale("metric")}
        onHighlight={setMarker}
      />

      <h3>How to build it</h3>
      <table className="route">
        <thead>
          <tr>
            <th scope="col">Section</th>
            <th scope="col">Starts at</th>
            <th scope="col">Length</th>
            <th scope="col">Steepest</th>
            <th scope="col">Hillside</th>
            <th scope="col">Dig / fill</th>
            <th scope="col">What to do</th>
          </tr>
        </thead>
        <tbody>
          {route.sections.map((section, index) => (
            <tr key={index}>
              <th scope="row">
                <button
                  type="button"
                  onClick={() => {
                    const { start_m, length_m } = section;
                    zoomTo(between(route.points, start_m, start_m + length_m));
                  }}
                >
                  <span
                    className="swatch"
                    style={{ background: KINDS[section.kind].color }}
                  />
                  {index + 1}. {KINDS[section.kind].label}
                </button>
              </th>
              <td>{at(section.start_m)}</td>
              <td>{meters(section.length_m, 0)}</td>
              <td>{percent(section.max_grade)}</td>
              <td>{percent(section.side_slope)}</td>
              <td>
                {section.drain_spacing_m === null
                  ? "–"
                  : `${volume(section.cut_m3)} / ${volume(section.fill_m3)}`}
              </td>
              <td className="advice">
                {advice(section, route.steep_stretches).join(" ")}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      {route.steep_stretches.length > 0 && (
        <>
          <h3>Water bars</h3>
          <p>
            Rain washes out steep unpaved road. Build water bars, which are
            shallow trenches with a mound below them, to lead it off. The map
            can show them at the wider spacing, for rocky or gravelly soil. Silt
            and fine sand need them closer together:
          </p>
          <table className="route">
            <thead>
              <tr>
                <th scope="col">Steep part</th>
                <th scope="col">Length</th>
                <th scope="col">Steepest</th>
                <th scope="col">First one just above</th>
                <th scope="col">Then downhill every</th>
              </tr>
            </thead>
            <tbody>
              {route.steep_stretches.map((stretch, index) => (
                <tr key={index}>
                  <th scope="row">
                    <button
                      type="button"
                      onClick={() => {
                        const { start_m, length_m } = stretch;
                        zoomTo(
                          between(route.points, start_m, start_m + length_m),
                        );
                      }}
                    >
                      From {at(stretch.start_m)}
                    </button>
                  </th>
                  <td>{meters(stretch.length_m, 0)}</td>
                  <td>{percent(stretch.max_grade)}</td>
                  <td>{at(stretch.top_m)}</td>
                  <td className="advice">
                    {meters(stretch.spacing_m)} on silt or fine sand, up to{" "}
                    {meters(stretch.firm_spacing_m)} on rock or gravel
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <details>
            <summary>How to build a water bar</summary>
            <ul>
              <li>
                Dig 20 to 30 cm into firm ground, across the whole road. Pack
                the earth into a mound about 30 cm high along the downhill side.
              </li>
              <li>
                Angle it about 30° downhill from straight across, so that water
                runs along it instead of pooling.
              </li>
              <li>
                Join the uphill end to the bank, so that water can’t go around.
                Leave the other end open, and run it past the road’s edge.
              </li>
              <li>
                Let the water out onto rock or thick plants. Keep it off loose
                fill, out of streams, and away from road farther down.
              </li>
              <li>
                Move each one to suit the ground. Also put one above each
                junction and stream crossing, but never in a low spot, where
                water can’t get out.
              </li>
              <li>
                Make the trench and mound long and gentle enough for your
                vehicle. Start at the bottom of the hill, so that you don’t
                drive over new ones.
              </li>
              <li>Clear them out after big storms, and rebuild worn mounds.</li>
            </ul>
            <p>
              Water bars suit roads with little traffic. A road in regular use
              needs broad dips where it is not too steep, or pipes under it with
              rock-lined ditches, and gravel on top.
            </p>
          </details>
        </>
      )}

      {route.crossings.length > 0 && (
        <>
          <h3>Water crossings</h3>
          <table className="route">
            <thead>
              <tr>
                <th scope="col">Crossing</th>
                <th scope="col">At</th>
                <th scope="col">Land draining in</th>
                <th scope="col">What to do</th>
              </tr>
            </thead>
            <tbody>
              {route.crossings.map((crossing, index) => (
                <tr key={index}>
                  <th scope="row">
                    <button
                      type="button"
                      onClick={() => {
                        show(crossing);
                      }}
                    >
                      Crossing {index + 1}
                    </button>
                  </th>
                  <td>{at(crossing.distance_m)}</td>
                  <td>
                    {crossing.catchment_is_partial && "Over "}
                    {area(crossing.catchment_m2)}
                  </td>
                  <td className="advice">{crossingAdvice(crossing)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      <p className="notice">
        <small>
          A first plan from the shape of the ground and from maps, which can put
          a road or trail tens of meters from where it is. It doesn’t know
          property lines, permits, soil, rock, or whether vehicles are allowed
          on a trail. Walk the route, and have an engineer check steep parts and
          crossings.
        </small>
      </p>
    </>
  );
}
