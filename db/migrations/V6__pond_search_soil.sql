-- Whether a pond search could use soil maps. Null until the search is over.
ALTER TABLE pond_searches
    ADD COLUMN soil_status text CHECK (soil_status IN ('used', 'missing', 'unavailable')),
    -- The STAC items the soil map came from.
    ADD COLUMN soil_sources text[] NOT NULL DEFAULT '{}';
