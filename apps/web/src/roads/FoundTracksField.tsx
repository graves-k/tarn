interface Props {
  checked: boolean;
  onChange: (checked: boolean) => void;
}

/** Chooses whether to look for roads and trails that maps don't show. */
export function FoundTracksField({ checked, onChange }: Props) {
  return (
    <div className="field">
      <label className="check">
        <input
          type="checkbox"
          checked={checked}
          onChange={(event) => {
            onChange(event.target.checked);
          }}
          aria-describedby="found-tracks-hint"
        />
        Use AI to find unmapped trails
      </label>
      <small id="found-tracks-hint">
        An AI model looks in lidar for roads and trails that maps don’t show. It
        misses some and makes mistakes, so check them on the ground.
      </small>
    </div>
  );
}
