import type { PondSite } from "@tarn/api-client";

import {
  area,
  meters,
  soilGrade,
  soilLimits,
  volume,
  warnings,
} from "./describe";

/** Everything known about the selected pond, with warnings about what to check. */
export function PondDetails({ pond }: { pond: PondSite }) {
  const hasDam = pond.dam_length_m > 0;
  return (
    <>
      <dl className="stats">
        <div>
          <dt>Average depth</dt>
          <dd>{meters(pond.mean_depth_m)}</dd>
        </div>
        <div>
          <dt>At wanted depth</dt>
          <dd>{(pond.share_in_depth_range * 100).toFixed(0)}%</dd>
        </div>
        <div>
          <dt>Water level</dt>
          <dd>{meters(pond.water_level_m)}</dd>
        </div>
        <div>
          <dt>Dam</dt>
          <dd>
            {hasDam ? meters(pond.dam_height_m) : "None"}
            {hasDam && (
              <small>
                {meters(pond.dam_length_m, 0)} long, {volume(pond.fill_m3)}
              </small>
            )}
          </dd>
        </div>
        <div>
          <dt>Digging</dt>
          <dd>{pond.cut_m3 >= 1 ? volume(pond.cut_m3) : "None"}</dd>
        </div>
        <div>
          <dt>Drains by itself</dt>
          <dd>{pond.drains ? "Yes" : "No"}</dd>
        </div>
        <div>
          <dt>Land draining in</dt>
          <dd>
            {/* More land may drain in from beyond the terrain that was searched. */}
            {pond.catchment_is_partial && "Over "}
            {area(pond.catchment_m2)}
            <small>
              Fills it {pond.fills_per_year.toFixed(1)} times a year
            </small>
          </dd>
        </div>
        {pond.soil && (
          <div>
            <dt>Soil for holding water</dt>
            <dd>
              {soilGrade(pond.soil.holding)}
              <small>{soilLimits(pond.soil.holding)}</small>
            </dd>
          </div>
        )}
        {pond.soil && hasDam && (
          <div>
            <dt>Soil for the dam</dt>
            <dd>
              {soilGrade(pond.soil.dam)}
              <small>{soilLimits(pond.soil.dam)}</small>
            </dd>
          </div>
        )}
      </dl>
      {pond.soil && pond.soil.names.length > 0 && (
        <p>
          <small>Mapped soil: {pond.soil.names.join("; ")}</small>
        </p>
      )}
      {warnings(pond).map((warning) => (
        <p key={warning} className="notice">
          ⚠ {warning}
        </p>
      ))}
    </>
  );
}
