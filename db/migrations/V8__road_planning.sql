-- The land that roads are planned on, kept until a day after its last use. Plans in the same area
-- share its terrain and maps.
CREATE TABLE road_areas (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    used_at timestamptz NOT NULL DEFAULT now(),
    -- A POLYGON in WGS 84 degrees.
    wkt text NOT NULL,
    -- A compressed NumPy archive.
    terrain bytea NOT NULL,
    preview bytea NOT NULL,
    -- Existing roads and trails, water, and barriers, as lists of hexadecimal WKB.
    features jsonb NOT NULL,
    -- The tracks of each map before they are joined, to compare with what the model found.
    mapped_tracks jsonb NOT NULL,
    -- NULL until someone asks for a search.
    found_status text CHECK (found_status IN ('searching', 'done', 'no_lidar', 'failed')),
    searched_at timestamptz,
    -- The maps' tracks, moved to where the model sees them, and those that no map shows.
    found jsonb
);

-- Both files are compressed already.
ALTER TABLE road_areas ALTER COLUMN terrain SET STORAGE EXTERNAL;
ALTER TABLE road_areas ALTER COLUMN preview SET STORAGE EXTERNAL;

-- Plans for roads and trails, which the worker makes. They are deleted with their area.
CREATE TABLE road_plans (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    area_id uuid NOT NULL REFERENCES road_areas ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    status text NOT NULL DEFAULT 'planning' CHECK (status IN ('planning', 'done', 'failed')),
    criteria jsonb NOT NULL,
    -- Longitudes and latitudes.
    waypoints jsonb NOT NULL,
    -- Existing tracks that the user drew, because maps don't show them.
    tracks jsonb NOT NULL,
    use_found_tracks boolean NOT NULL DEFAULT false,
    route jsonb,
    -- Why there is no route.
    problem jsonb
);

CREATE INDEX road_plans_area_id ON road_plans (area_id);

-- Parts of online maps of roads and water. A row here means all of the tile's features are loaded.
CREATE TABLE map_tiles (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source text NOT NULL,
    -- Counted from 0° east and north, in tiles of 0.1°.
    tile_x integer NOT NULL,
    tile_y integer NOT NULL,
    -- Maps change, so old tiles are loaded again.
    loaded_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source, tile_x, tile_y)
);

-- Whole features, so one that crosses several tiles is in each of them.
CREATE TABLE map_features (
    tile_id integer NOT NULL REFERENCES map_tiles ON DELETE CASCADE,
    kind text NOT NULL,
    shape geometry(Geometry, 4326) NOT NULL
);

CREATE INDEX map_features_shape ON map_features USING gist (shape);
CREATE INDEX map_features_tile_id ON map_features (tile_id);

-- Roads and trails that a model found in 1 m lidar. They are kept, so an area is only searched once.
-- A row here means the whole area was searched and all of its tracks are stored.
CREATE TABLE track_scans (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now(),
    -- Scans by an older model aren't used.
    model text NOT NULL,
    outline geometry(Polygon, 4326) NOT NULL,
    -- The lidar files it read.
    item_ids text[] NOT NULL,
    -- How much of the land had lidar, from 0 to 1.
    coverage double precision NOT NULL
);

CREATE INDEX track_scans_outline ON track_scans USING gist (outline);

-- Everything the model found, including what maps show.
CREATE TABLE found_tracks (
    scan_id integer NOT NULL REFERENCES track_scans ON DELETE CASCADE,
    line geometry(LineString, 4326) NOT NULL
);

CREATE INDEX found_tracks_line ON found_tracks USING gist (line);
CREATE INDEX found_tracks_scan_id ON found_tracks (scan_id);
