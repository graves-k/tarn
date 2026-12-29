-- Finished exports, kept for about a day so they can be downloaded.
CREATE TABLE exports (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT now(),
    tiff bytea NOT NULL,
    preview bytea NOT NULL
);

-- Both files are compressed already.
ALTER TABLE exports ALTER COLUMN tiff SET STORAGE EXTERNAL;
ALTER TABLE exports ALTER COLUMN preview SET STORAGE EXTERNAL;
