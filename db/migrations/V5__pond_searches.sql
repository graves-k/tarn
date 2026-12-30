-- Searches for pond sites, kept for about a day. The API reads the terrain, and the worker
-- searches it.
CREATE TABLE pond_searches (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT now(),
    status text NOT NULL DEFAULT 'searching' CHECK (status IN ('searching', 'done', 'failed')),
    criteria jsonb NOT NULL,
    -- A compressed NumPy archive. Removed once the search is over.
    terrain bytea,
    preview bytea NOT NULL,
    ponds jsonb NOT NULL DEFAULT '[]'
);

-- Both files are compressed already.
ALTER TABLE pond_searches ALTER COLUMN terrain SET STORAGE EXTERNAL;
ALTER TABLE pond_searches ALTER COLUMN preview SET STORAGE EXTERNAL;
