/** The colors of a map layer, from its lowest value to its highest. */
export function Ramp({ colors }: { colors: string[] }) {
  return (
    <span
      className="ramp"
      style={{ background: `linear-gradient(to right, ${colors.join(", ")})` }}
    />
  );
}
