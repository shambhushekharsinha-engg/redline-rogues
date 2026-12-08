ALTER TABLE browser_game_saves
    ADD COLUMN IF NOT EXISTS catalog_version INTEGER NOT NULL DEFAULT 1 CHECK (catalog_version >= 1);
