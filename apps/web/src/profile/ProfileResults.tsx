import type { Profile } from "@tarn/api-client";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { datasetsQuery } from "../api";
import { useMap } from "../map/map-context";
import { SourceFiles } from "../SourceFiles";
import { ProfileChart } from "./ProfileChart";
import { distanceScale, format, heightScale, type Units } from "./units";

interface Props {
  profile: Profile;
  /** Whether a newer profile is on its way. */
  isStale: boolean;
}

/** A finished profile: its statistics, chart, and data table. */
export function ProfileResults({ profile, isStale }: Props) {
  const { setMarker, zoomTo } = useMap();
  const datasets = useQuery(datasetsQuery);
  const [units, setUnits] = useState<Units>("metric");
  // The table can have a thousand rows or more, so build it only while it is open.
  const [showTable, setShowTable] = useState(false);

  const { statistics: stats, points } = profile;

  // Zoom once the results are on the page, since they take space from the globe.
  useEffect(() => {
    zoomTo(points);
  }, [zoomTo, points]);

  // Take the chart's marker off the globe when leaving.
  useEffect(
    () => () => {
      setMarker(null);
    },
    [setMarker],
  );

  const title = datasets.data?.find(({ id }) => id === profile.dataset)?.title;
  const height = heightScale(units);
  const distance = distanceScale(units, stats.length_m);
  /** Where along the path something is. */
  const at = (distance_m: number) => `at ${format(distance_m, distance, 2)}`;
  const percent = (value: number) =>
    `${value.toLocaleString(undefined, { maximumFractionDigits: 1 })}%`;

  // The figures above the chart, in the order they appear.
  const tiles: { label: string; value: string; note?: string }[] = [
    { label: "Length", value: format(stats.length_m, distance, 2) },
    {
      label: "Highest",
      value: format(stats.max_elevation_m, height),
      note: at(stats.max_elevation_distance_m),
    },
    {
      label: "Lowest",
      value: format(stats.min_elevation_m, height),
      note: at(stats.min_elevation_distance_m),
    },
    {
      label: "Average elevation",
      value: format(stats.mean_elevation_m, height),
    },
    { label: "Net change", value: format(stats.net_change_m, height) },
    { label: "Total ascent", value: format(stats.ascent_m, height) },
    { label: "Total descent", value: format(stats.descent_m, height) },
    {
      label: "Steepest climb",
      value: percent(stats.steepest_climb_percent),
    },
    {
      label: "Steepest descent",
      value: percent(stats.steepest_descent_percent),
    },
  ];

  return (
    <section
      className={isStale ? "results stale" : "results"}
      aria-label="Profile results"
      aria-busy={isStale}
    >
      <div className="results-heading">
        <h2>Elevation</h2>
        <small>
          {title ?? profile.dataset} · {profile.vertical_datum} heights ·
          sampled every {format(profile.spacing_m, heightScale(units))}
        </small>
        <label>
          Units{" "}
          <select
            value={units}
            onChange={(event) => {
              setUnits(event.target.value === "metric" ? "metric" : "imperial");
            }}
          >
            <option value="metric">Metric</option>
            <option value="imperial">Imperial</option>
          </select>
        </label>
      </div>

      {stats.coverage_percent < 100 && (
        <p className="notice">
          ⚠ {percent(100 - stats.coverage_percent)} of the path has no data.
          Gaps are left blank, and the statistics cover only the rest.
        </p>
      )}

      <dl className="stats">
        {tiles.map(({ label, value, note }) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>
              {value}
              {note && <small>{note}</small>}
            </dd>
          </div>
        ))}
      </dl>

      <ProfileChart
        points={points}
        distance={distance}
        height={height}
        // Marks the point under the crosshair on the globe.
        onHighlight={setMarker}
      />

      <details
        onToggle={(event) => {
          setShowTable(event.currentTarget.open);
        }}
      >
        <summary>Data table</summary>
        {showTable && (
          <table>
            <thead>
              <tr>
                <th scope="col">Distance ({distance.symbol})</th>
                <th scope="col">Elevation ({height.symbol})</th>
                <th scope="col">Longitude</th>
                <th scope="col">Latitude</th>
              </tr>
            </thead>
            <tbody>
              {points.map((point) => (
                <tr key={point.distance_m}>
                  <td>{(point.distance_m / distance.meters).toFixed(3)}</td>
                  <td>
                    {point.elevation_m === null
                      ? "No data"
                      : (point.elevation_m / height.meters).toFixed(1)}
                  </td>
                  <td>{point.longitude.toFixed(6)}</td>
                  <td>{point.latitude.toFixed(6)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </details>
      <SourceFiles sources={profile.sources} />
    </section>
  );
}
