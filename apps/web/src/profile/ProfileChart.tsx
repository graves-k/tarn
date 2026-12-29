import type { ProfilePoint } from "@tarn/api-client";
import {
  type KeyboardEvent,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import { format, ticks, type UnitScale } from "./units";

const HEIGHT = 200;
const MARGIN = { top: 18, right: 20, bottom: 36, left: 60 };
/** Keeps flat ground from looking mountainous. */
const MIN_RANGE_M = 10;

type KnownPoint = ProfilePoint & { elevation_m: number };

interface Props {
  points: ProfilePoint[];
  distance: UnitScale;
  height: UnitScale;
  /** Called with the point under the crosshair, or null when it goes away. */
  onHighlight: (point: ProfilePoint | null) => void;
}

/** Split at missing elevations, so the line never crosses a gap. */
function runsOf(points: ProfilePoint[]): KnownPoint[][] {
  const runs: KnownPoint[][] = [];
  let run: KnownPoint[] = [];
  for (const point of points) {
    const { elevation_m } = point;
    if (elevation_m === null) {
      run = [];
      continue;
    }
    if (run.length === 0) runs.push(run);
    run.push({ ...point, elevation_m });
  }
  return runs;
}

export function ProfileChart({ points, distance, height, onHighlight }: Props) {
  const frame = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(800);
  const [active, setActive] = useState<number | null>(null);

  useEffect(() => {
    if (!frame.current) return;
    const observer = new ResizeObserver(([entry]) => {
      if (entry) setWidth(Math.max(280, entry.contentRect.width));
    });
    observer.observe(frame.current);
    return () => {
      observer.disconnect();
    };
  }, []);

  const runs = useMemo(() => runsOf(points), [points]);
  const { low, high } = useMemo(() => {
    let low = Infinity;
    let high = -Infinity;
    for (const { elevation_m } of runs.flat()) {
      low = Math.min(low, elevation_m);
      high = Math.max(high, elevation_m);
    }
    const padding = Math.max(
      (high - low) * 0.08,
      (MIN_RANGE_M - high + low) / 2,
    );
    return { low: low - padding, high: high + padding };
  }, [runs]);

  const length = points.at(-1)?.distance_m ?? 1;
  const right = width - MARGIN.right;
  const bottom = HEIGHT - MARGIN.bottom;
  const x = (distance_m: number) =>
    MARGIN.left + (distance_m / length) * (right - MARGIN.left);
  const y = (elevation_m: number) =>
    bottom - ((elevation_m - low) / (high - low)) * (bottom - MARGIN.top);

  function highlight(index: number | null) {
    // The profile may have changed since the last highlight.
    const point = index === null ? undefined : points[index];
    setActive(point ? index : null);
    onHighlight(point ?? null);
  }

  function onKeyDown(event: KeyboardEvent) {
    const last = points.length - 1;
    const current = active ?? 0;
    const stride = event.shiftKey ? Math.max(1, Math.round(last / 20)) : 1;
    const target = {
      ArrowLeft: Math.max(0, current - stride),
      ArrowRight: Math.min(last, current + stride),
      Home: 0,
      End: last,
    }[event.key];
    if (target === undefined) return;
    event.preventDefault();
    highlight(target);
  }

  const activePoint = active === null ? undefined : points[active];
  const describe = (point: ProfilePoint) =>
    `${point.elevation_m === null ? "No data" : format(point.elevation_m, height, 1)} at ${format(point.distance_m, distance, 2)}`;
  const described = activePoint ?? points[0];
  const line = (run: KnownPoint[]) =>
    run
      .map(
        ({ distance_m, elevation_m }) =>
          `${x(distance_m).toFixed(1)},${y(elevation_m).toFixed(1)}`,
      )
      .join("L");

  return (
    <div className="chart" ref={frame}>
      <svg
        width={width}
        height={HEIGHT}
        tabIndex={0}
        role="slider"
        aria-label="Elevation profile. Use the arrow keys to read values"
        aria-valuemin={0}
        aria-valuemax={points.length - 1}
        aria-valuenow={active ?? 0}
        aria-valuetext={described && describe(described)}
        onKeyDown={onKeyDown}
        onFocus={(event) => {
          if (event.currentTarget.matches(":focus-visible"))
            highlight(active ?? 0);
        }}
        onBlur={() => {
          highlight(null);
        }}
        onPointerMove={(event) => {
          const left = event.currentTarget.getBoundingClientRect().left;
          const share =
            (event.clientX - left - MARGIN.left) / (right - MARGIN.left);
          const index = Math.round(share * (points.length - 1));
          highlight(Math.min(points.length - 1, Math.max(0, index)));
        }}
        onPointerLeave={() => {
          highlight(null);
        }}
      >
        {ticks(low / height.meters, high / height.meters, 6).map((tick) => (
          <g
            key={tick}
            transform={`translate(0 ${String(y(tick * height.meters))})`}
          >
            <line className="grid" x1={MARGIN.left} x2={right} />
            <text x={MARGIN.left - 8} dy="0.32em" textAnchor="end">
              {tick.toLocaleString()}
            </text>
          </g>
        ))}
        {ticks(0, length / distance.meters, Math.floor(width / 110)).map(
          (tick) => (
            <text
              key={tick}
              x={x(tick * distance.meters)}
              y={bottom + 16}
              textAnchor="middle"
            >
              {tick.toLocaleString()}
            </text>
          ),
        )}
        <text x={MARGIN.left - 8} y={10} textAnchor="end">
          {height.symbol}
        </text>
        <text x={(MARGIN.left + right) / 2} y={HEIGHT - 4} textAnchor="middle">
          Distance ({distance.symbol})
        </text>

        {runs.map((run) => {
          const [first] = run;
          const last = run.at(-1);
          if (!first || !last) return null;
          return (
            <g key={first.distance_m}>
              <path
                className="area"
                d={`M${x(first.distance_m).toFixed(1)},${String(bottom)}L${line(run)}L${x(last.distance_m).toFixed(1)},${String(bottom)}Z`}
              />
              {/* A run of one point still shows, as a dot, thanks to the round caps. */}
              <path
                className="line"
                d={`M${line(run)}${run.length === 1 ? "h0" : ""}`}
              />
            </g>
          );
        })}

        {activePoint && (
          <g transform={`translate(${String(x(activePoint.distance_m))} 0)`}>
            <line className="crosshair" y1={MARGIN.top} y2={bottom} />
            {activePoint.elevation_m !== null && (
              <circle cy={y(activePoint.elevation_m)} r={5} />
            )}
          </g>
        )}
      </svg>
      {activePoint && (
        <div
          className="tooltip"
          style={{
            left: x(activePoint.distance_m),
            translate:
              x(activePoint.distance_m) > width / 2
                ? "calc(-100% - 10px)"
                : "10px",
          }}
        >
          <strong>
            {activePoint.elevation_m === null
              ? "No data"
              : format(activePoint.elevation_m, height, 1)}
          </strong>
          <span>{format(activePoint.distance_m, distance, 2)} from start</span>
        </div>
      )}
    </div>
  );
}
