import type {
  DatasetId,
  ExistingTrack,
  RoadAreaDetails,
  RoadPlanRequest,
  RoadPlanStart,
} from "@tarn/api-client";
import { useMutation } from "@tanstack/react-query";
import { type SubmitEvent, useEffect, useMemo, useState } from "react";

import { api, unwrap } from "../api";
import { NumberField } from "../form/NumberField";
import { isShape, ShapeField } from "../form/ShapeField";
import { SubmitButton } from "../form/SubmitButton";
import { useMap } from "../map/map-context";
import { corners, parsePolygon, type Path, toLineString } from "../map/path";
import { AreaForm } from "./AreaForm";
import {
  DRAWN_COLOR,
  toExistingLines,
  toLines,
  WATER_BAR_COLOR,
  waterBars,
} from "./describe";
import { FoundTracksField } from "./FoundTracksField";
import { PRESETS } from "./presets";
import { RoadResults } from "./RoadResults";
import { TracksField } from "./TracksField";
import { useFoundTracks } from "./useFoundTracks";
import { useRoadPlan } from "./useRoadPlan";

/** From the .env file. Vite puts them in the code when it builds or starts. */
const DEFAULT_AREA =
  (import.meta.env.VITE_DEFAULT_ROAD_AREA as string | undefined) ?? "";
const DEFAULT_WAYPOINTS =
  (import.meta.env.VITE_DEFAULT_ROAD_WAYPOINTS as string | undefined) ?? "";

/** The number fields. Kept as text, so that people can clear a field while typing. */
type Values = Record<
  keyof (typeof PRESETS)[number]["values"] | "max_detour",
  string
>;

type FieldName = keyof Values;

const DEFAULTS: Values = { ...PRESETS[0].values, max_detour: "10" };

/** Always the same array, so that the lines are only drawn again when they change. */
const NONE: readonly ExistingTrack[] = [];

/** The outline of the loaded area. */
const OUTLINE = { color: "#338ced", width: 3 };

/**
 * Plans roads in an area. Loading the area gets its terrain and existing roads, which every plan in
 * it uses. A worker then finds the route between the waypoints while the page asks for it.
 */
export function RoadPage() {
  const {
    cancelDrawing,
    setDots,
    setLines,
    setPathJoined,
    setOverlay,
    zoomTo,
  } = useMap();
  const [areaWkt, setAreaWkt] = useState(DEFAULT_AREA);
  // Null while the user chooses an area. The rest stays when they change it.
  const [area, setArea] = useState<RoadAreaDetails | null>(null);
  const [wkt, setWkt] = useState(DEFAULT_WAYPOINTS);
  const [showWaypointError, setShowWaypointError] = useState(false);
  const [tracks, setTracks] = useState<readonly Path[]>([]);
  const [datasetId, setDatasetId] = useState<DatasetId>("3dep-1m");
  const [useFound, setUseFound] = useState(true);
  // Kept here, so that it stays the same for the next plan.
  const [showWaterBars, setShowWaterBars] = useState(false);
  const found = useFoundTracks(useFound ? area?.id : undefined);
  const [values, setValues] = useState(DEFAULTS);
  // Kept apart from the request, so the last plan stays up while the next one starts.
  const [plan, setPlan] = useState<RoadPlanStart | null>(null);
  const request = useMutation({
    mutationFn: (body: RoadPlanRequest) =>
      unwrap(api.POST("/api/road-plans", { body })),
    onSuccess: setPlan,
    onError: () => {
      setPlan(null);
    },
  });

  const results = useRoadPlan(plan?.id);
  // True through both steps. Not after an error, so that people can try again.
  const isPlanning =
    request.isPending ||
    (plan !== null &&
      (results.isPending ||
        (results.isSuccess && results.data.status === "planning")));

  // Lay the area's terrain over the globe. This runs after the waypoints zoom to themselves, and
  // once the results are on the page, since they take space from the globe.
  useEffect(() => {
    if (!area) return;
    setOverlay(area.preview);
    zoomTo(corners(area.preview));
    return () => {
      setOverlay(null);
    };
  }, [setOverlay, zoomTo, area]);

  // Draw the existing roads and the user's tracks, and the route over them. The route takes the
  // place of the straight line between the waypoints.
  const route = results.data?.route ?? null;
  const existing =
    (found.data?.status === "done" ? found.data.tracks : area?.tracks) ?? NONE;
  const lines = useMemo(
    () =>
      area
        ? [
            { path: parsePolygon(areaWkt) ?? [], ...OUTLINE },
            ...toExistingLines(existing),
            ...tracks.map((path) => ({ path, color: DRAWN_COLOR })),
            ...(route ? toLines(route) : []),
          ]
        : [],
    [area, areaWkt, existing, tracks, route],
  );
  useEffect(() => {
    setLines(lines);
    setPathJoined(route === null);
    return () => {
      setLines([]);
      setPathJoined(true);
    };
  }, [setLines, setPathJoined, lines, route]);

  useEffect(() => {
    if (!route || !showWaterBars) return;
    setDots({ positions: waterBars(route), color: WATER_BAR_COLOR });
    return () => {
      setDots(null);
    };
  }, [setDots, route, showWaterBars]);

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!area) return;
    if (!isShape("waypoints", wkt)) {
      setShowWaypointError(true);
      // It may be scrolled out of view.
      document.getElementById("wkt")?.focus();
      return;
    }
    // Drop a half-drawn shape, since the plan uses the finished ones.
    cancelDrawing();
    request.mutate({
      area_id: area.id,
      wkt,
      width_m: Number(values.width_m),
      max_grade_percent: Number(values.max_grade_percent),
      max_side_slope_percent: Number(values.max_side_slope_percent),
      min_turn_radius_m: Number(values.min_turn_radius_m),
      max_detour: Number(values.max_detour),
      tracks: tracks.map(toLineString),
      use_found_tracks: useFound,
    });
  }

  /** The value and change handler for one number field. */
  const field = (name: FieldName) => ({
    value: values[name],
    onChange: (value: string) => {
      setValues((current) => ({ ...current, [name]: value }));
    },
  });

  if (!area)
    return (
      <main className="panel">
        <h2>Plan a road or trail</h2>
        <AreaForm
          wkt={areaWkt}
          onChange={setAreaWkt}
          datasetId={datasetId}
          onDatasetChange={setDatasetId}
          useFound={useFound}
          onUseFoundChange={setUseFound}
          onLoad={(loaded, loadedWkt) => {
            setAreaWkt(loadedWkt);
            setArea(loaded);
          }}
        />
      </main>
    );

  return (
    <>
      <main className="panel">
        <h2>Plan a road or trail</h2>
        <form className="form" onSubmit={submit}>
          <button
            type="button"
            // A plan that is starting would end up in the next area.
            disabled={request.isPending}
            onClick={() => {
              request.reset();
              setPlan(null);
              setArea(null);
            }}
          >
            Change area
          </button>
          <ShapeField
            kind="waypoints"
            wkt={wkt}
            onChange={(text) => {
              setWkt(text);
              setShowWaypointError(false);
              // The route no longer matches, so show the waypoints on their own again.
              setPlan(null);
            }}
            showError={showWaypointError}
          />
          <FoundTracksField checked={useFound} onChange={setUseFound} />
          <TracksField tracks={tracks} onChange={setTracks} />

          <div className="field" role="group" aria-labelledby="presets-label">
            <strong id="presets-label">Build for</strong>
            <div className="presets">
              {PRESETS.map((preset) => (
                <button
                  key={preset.name}
                  type="button"
                  // Pressed while the form still matches the preset.
                  aria-pressed={Object.entries(preset.values).every(
                    ([name, value]) => values[name as FieldName] === value,
                  )}
                  onClick={() => {
                    setValues((current) => ({ ...current, ...preset.values }));
                  }}
                >
                  {preset.name}
                </button>
              ))}
            </div>
            <small>Fills in the limits below.</small>
          </div>

          <fieldset>
            <legend>Limits</legend>
            <div className="field-pair">
              <NumberField
                label="Road width"
                unit="m"
                min={1}
                max={12}
                {...field("width_m")}
              />
              <NumberField
                label="Turn radius"
                unit="m"
                min={3}
                max={50}
                {...field("min_turn_radius_m")}
              />
              <NumberField
                label="Grade"
                unit="%"
                min={3}
                max={35}
                {...field("max_grade_percent")}
              />
              <NumberField
                label="Hillside"
                unit="%"
                min={10}
                max={85}
                {...field("max_side_slope_percent")}
              />
            </div>
            <small>
              The tightest turn, the steepest climb, and the steepest hillside
              to build across.
            </small>
          </fieldset>

          <NumberField
            label="Detour for existing roads"
            unit="times as far"
            min={1}
            max={50}
            hint="Follow up to this many meters of existing road rather than build one. Use more to build less."
            {...field("max_detour")}
          />

          <SubmitButton
            label="Plan road"
            progress={isPlanning ? "Planning…" : null}
            error={request.error?.message}
          />
        </form>
      </main>
      <RoadResults
        area={area}
        existing={existing}
        found={useFound ? found : null}
        planId={plan?.id}
        showWaterBars={showWaterBars}
        onShowWaterBarsChange={setShowWaterBars}
        results={results}
        isStale={request.isPending}
      />
    </>
  );
}
