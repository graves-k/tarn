import { useId } from "react";

interface Props {
  label: string;
  unit: string;
  /** Kept as text, so that people can clear it while typing. */
  value: string;
  onChange: (value: string) => void;
  /** The browser won't submit the form with a value outside these. Keep them in step with the API. */
  min: number;
  max: number;
  /** Extra help, shown below the field. */
  hint?: string;
}

/** A required number with its unit, limits, and an optional hint. */
export function NumberField({
  label,
  unit,
  value,
  onChange,
  min,
  max,
  hint,
}: Props) {
  // Ties the label and hint to the input. A page has many of these, so ids must differ.
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>
        {label} <small>({unit})</small>
      </label>
      <input
        id={id}
        type="number"
        required
        // Allows decimals. Browsers only accept whole numbers otherwise.
        step="any"
        min={min}
        max={max}
        value={value}
        aria-describedby={hint && `${id}-hint`}
        onChange={(event) => {
          onChange(event.target.value);
        }}
      />
      {hint && <small id={`${id}-hint`}>{hint}</small>}
    </div>
  );
}
