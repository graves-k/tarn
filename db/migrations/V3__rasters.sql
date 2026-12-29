-- Source rasters copied from the STAC catalog. A row here means all its tiles are loaded.
CREATE TABLE rasters (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dataset text NOT NULL,
    item_id text NOT NULL,
    acquired_at timestamptz NOT NULL,
    -- A box in degrees that contains the whole raster.
    bounds geometry(Polygon, 4326) NOT NULL,
    srid integer NOT NULL,
    -- Column and row to coordinates, in the order a, b, c, d, e, f.
    transform double precision[] NOT NULL CHECK (cardinality(transform) = 6),
    width integer NOT NULL,
    height integer NOT NULL,
    UNIQUE (dataset, item_id)
);

CREATE INDEX rasters_bounds ON rasters USING gist (bounds);

-- Tiles without any data are left out.
CREATE TABLE raster_tiles (
    raster_id integer NOT NULL REFERENCES rasters ON DELETE CASCADE,
    tile_row integer NOT NULL,
    tile_column integer NOT NULL,
    rast raster NOT NULL,
    PRIMARY KEY (raster_id, tile_row, tile_column)
);
