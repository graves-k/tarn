/**
 * Starting points for the form, which opens with the first one. They describe a pond's shape, never its
 * purpose. Rainfall isn't here, because it depends on the place. Numbers are text, like the form's.
 */
export const PRESETS = [
  {
    name: "General",
    mustDrain: false,
    values: {
      min_area_m2: "500",
      max_area_m2: "10000",
      min_depth_m: "1",
      max_depth_m: "4",
      depth_share_percent: "25",
      max_dam_height_m: "4",
      max_dam_length_m: "100",
      max_dig_depth_m: "1.5",
    },
  },
  {
    name: "Small and deep",
    mustDrain: false,
    values: {
      min_area_m2: "100",
      max_area_m2: "1000",
      min_depth_m: "1",
      max_depth_m: "3",
      depth_share_percent: "25",
      max_dam_height_m: "2.5",
      max_dam_length_m: "50",
      max_dig_depth_m: "2",
    },
  },
  {
    name: "Large and deep",
    mustDrain: false,
    values: {
      min_area_m2: "2000",
      max_area_m2: "20000",
      min_depth_m: "1.5",
      max_depth_m: "4",
      depth_share_percent: "30",
      max_dam_height_m: "4",
      max_dam_length_m: "150",
      max_dig_depth_m: "1.5",
    },
  },
  {
    name: "Shallow and drainable",
    mustDrain: true,
    values: {
      min_area_m2: "1000",
      max_area_m2: "20000",
      min_depth_m: "0.15",
      max_depth_m: "0.6",
      depth_share_percent: "60",
      max_dam_height_m: "1.2",
      max_dam_length_m: "300",
      max_dig_depth_m: "0.5",
    },
  },
] as const;
