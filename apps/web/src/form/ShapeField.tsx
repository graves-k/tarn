import { type ChangeEvent, useEffect } from "react";

import { useMap } from "../map/map-context";
import {
  parseLineString,
  parsePolygon,
  type Path,
  type ShapeKind,
  toLineString,
  toPolygon,
} from "../map/path";

const KINDS: Record<
  ShapeKind,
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

export function isShape(kind: ShapeKind, wkt: string): boolean {
  return KINDS[kind].parse(wkt) !== null;
}

interface Props {
  kind: ShapeKind;
  wkt: string;
  onChange: (wkt: string) => void;
  showError: boolean;
}

/** Draw a shape on the globe, or enter it as WKT. Valid shapes also appear on the globe. */
export function ShapeField({ kind, wkt, onChange, showError }: Props) {
  const { draft, setPath, zoomTo, startDrawing, cancelDrawing } = useMap();
  const { label, example, hint, error, parse, write } = KINDS[kind];

  // Take this page's shape off the globe when leaving.
  useEffect(
    () => () => {
      setPath(null);
      cancelDrawing();
    },
    [setPath, cancelDrawing],
  );

  function changeWkt(event: ChangeEvent<HTMLTextAreaElement>) {
    const text = event.target.value;
    const path = parse(text);
    onChange(text);
    setPath(path);
    const { nativeEvent } = event;
    if (
      path &&
      nativeEvent instanceof InputEvent &&
      nativeEvent.inputType === "insertFromPaste"
    )
      zoomTo(path);
  }

  function draw() {
    onChange(wkt); // Clears any error about the last shape.
    startDrawing(kind, (drawn) => {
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
