import { type ChangeEvent, useEffect, useState } from "react";

import { useMap } from "../map/map-context";
import {
  parseLineString,
  parsePolygon,
  type Path,
  type ShapeKind,
  toLineString,
  toPolygon,
} from "../map/path";

/** What a form can ask for. Waypoints are drawn like a line. */
type FieldKind = ShapeKind | "waypoints";

/** The words, and the WKT reader and writer, for each kind of shape. */
const KINDS: Record<
  FieldKind,
  {
    label: string;
    example: string;
    hint: string;
    error: string;
    parse: (wkt: string) => Path | null;
    write: (path: Path) => string;
  }
> = {
  line: {
    label: "Path",
    example: "LINESTRING(-105.62 40.25, -105.58 40.25)",
    hint: "Or paste a WKT LINESTRING, longitude first.",
    error:
      "Draw a path, or paste a WKT LINESTRING with at least two points, longitude first.",
    parse: parseLineString,
    write: toLineString,
  },
  waypoints: {
    label: "Waypoints",
    example: "LINESTRING(-105.62 40.25, -105.6 40.26, -105.58 40.25)",
    hint: "The places to visit, in order. Or paste a WKT LINESTRING, longitude first.",
    error:
      "Draw at least two waypoints, or paste them as a WKT LINESTRING, longitude first.",
    parse: parseLineString,
    write: toLineString,
  },
  area: {
    label: "Area",
    example:
      "POLYGON((-105.65 40.23, -105.55 40.23, -105.6 40.3, -105.65 40.23))",
    hint: "Or paste a WKT POLYGON, longitude first.",
    error:
      "Draw an area, or paste a WKT POLYGON without holes, longitude first.",
    parse: parsePolygon,
    write: toPolygon,
  },
};

/** Whether the text is a shape of this kind. Forms check it before they send it. */
export function isShape(kind: FieldKind, wkt: string): boolean {
  return KINDS[kind].parse(wkt) !== null;
}

interface Props {
  kind: FieldKind;
  wkt: string;
  onChange: (wkt: string) => void;
  /** Set after a failed submit. Replaces the hint with what is wrong. */
  showError: boolean;
}

/** Draw a shape on the globe, or enter it as WKT. Valid shapes also appear on the globe. */
export function ShapeField({ kind, wkt, onChange, showError }: Props) {
  const { draft, setPath, zoomTo, startDrawing, cancelDrawing } = useMap();
  const { label, example, hint, error, parse, write } = KINDS[kind];

  // Show the shape a page starts with, which can come from the .env file. State keeps the first
  // value, so that later typing doesn't run this again.
  const [initialWkt] = useState(wkt);
  useEffect(() => {
    const path = parse(initialWkt);
    if (!path) return;
    setPath(path);
    zoomTo(path);
  }, [initialWkt, parse, setPath, zoomTo]);

  // Take this page's shape off the globe when leaving.
  useEffect(
    () => () => {
      setPath(null);
      cancelDrawing();
    },
    [setPath, cancelDrawing],
  );

  /** Keep the globe in step with the text. Text that isn't a shape yet clears it. */
  function changeWkt(event: ChangeEvent<HTMLTextAreaElement>) {
    const text = event.target.value;
    const path = parse(text);
    onChange(text);
    setPath(path);
    // Zoom only after a paste. Zooming on every keystroke would throw the map around.
    const { nativeEvent } = event;
    if (
      path &&
      nativeEvent instanceof InputEvent &&
      nativeEvent.inputType === "insertFromPaste"
    )
      zoomTo(path);
  }

  /** Let the user draw on the globe, then write the result as WKT. */
  function draw() {
    onChange(wkt); // Clears any error about the last shape.
    startDrawing(kind === "area" ? "area" : "line", (drawn) => {
      onChange(write(drawn));
      setPath(drawn);
    });
  }

  return (
    <div className="field">
      <label htmlFor="wkt">{label}</label>
      <button
        type="button"
        onClick={draft ? cancelDrawing : draw}
        aria-pressed={draft !== null}
      >
        {draft ? "Stop drawing" : "Draw on globe"}
      </button>
      <textarea
        id="wkt"
        rows={4}
        spellCheck={false}
        placeholder={example}
        value={wkt}
        onChange={changeWkt}
        aria-invalid={showError}
        aria-describedby="wkt-hint"
      />
      <small id="wkt-hint" role={showError ? "alert" : undefined}>
        {showError ? error : hint}
      </small>
    </div>
  );
}
