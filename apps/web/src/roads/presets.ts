/**
 * Starting points for the form, which opens with the first one. Numbers are text, like the form's.
 * Keep the first one in step with the API's defaults.
 */
export const PRESETS = [
  {
    name: "Truck or tractor",
    values: {
      width_m: "4",
      max_grade_percent: "12",
      max_side_slope_percent: "60",
      min_turn_radius_m: "12",
    },
  },
  {
    name: "ATV or UTV",
    values: {
      width_m: "2",
      max_grade_percent: "18",
      max_side_slope_percent: "60",
      min_turn_radius_m: "5",
    },
  },
] as const;
