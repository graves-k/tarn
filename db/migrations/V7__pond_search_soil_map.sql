-- A picture of how well the soil holds water. Null unless the search used soil maps.
ALTER TABLE pond_searches ADD COLUMN soil_preview bytea;

-- Compressed already.
ALTER TABLE pond_searches ALTER COLUMN soil_preview SET STORAGE EXTERNAL;
