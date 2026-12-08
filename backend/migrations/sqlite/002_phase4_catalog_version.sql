ALTER TABLE browser_game_saves
    ADD COLUMN catalog_version INTEGER NOT NULL DEFAULT 1 CHECK (catalog_version >= 1);
