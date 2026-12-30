import { useId } from "react";

interface Props {
  label: string;
  unit: string;
  /** Kept as text, so that people can clear it while typing. */
  value: string;
  onChange: (value: string) => void;
  min: number;
  max: number;
  hint?: string;
}

export function NumberField({
  label,
  unit,
  value,
  onChange,
  min,
  max,
  hint,
}: Props) {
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
