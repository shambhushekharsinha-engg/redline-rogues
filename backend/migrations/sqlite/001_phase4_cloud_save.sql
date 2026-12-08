CREATE TABLE IF NOT EXISTS browser_game_saves (
    user_id TEXT PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
    schema_version INTEGER NOT NULL DEFAULT 1 CHECK (schema_version = 1),
    catalog_version INTEGER NOT NULL DEFAULT 1 CHECK (catalog_version >= 1),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    cash INTEGER NOT NULL CHECK (cash BETWEEN 0 AND 999999999),
    rep INTEGER NOT NULL CHECK (rep BETWEEN 0 AND 999999999),
    paint_id TEXT NOT NULL,
    upgrades_json TEXT NOT NULL CHECK (json_valid(upgrades_json)),
    completed_parts_json TEXT NOT NULL CHECK (json_valid(completed_parts_json)),
    daily_period_kind TEXT NOT NULL DEFAULT 'legacy_lifetime' CHECK (daily_period_kind = 'legacy_lifetime'),
    daily_period_key TEXT NOT NULL DEFAULT 'legacy-v1',
    daily_progress_json TEXT NOT NULL CHECK (json_valid(daily_progress_json)),
    daily_claimed_json TEXT NOT NULL CHECK (json_valid(daily_claimed_json)),
    pass_xp INTEGER NOT NULL CHECK (pass_xp BETWEEN 0 AND 999999999),
    endless_best INTEGER NOT NULL CHECK (endless_best BETWEEN 0 AND 9999),
    trust_status TEXT NOT NULL DEFAULT 'unverified_browser' CHECK (trust_status = 'unverified_browser'),
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cloud_save_requests (
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    request_id TEXT NOT NULL,
    operation_type TEXT NOT NULL CHECK (operation_type IN ('initialize', 'import', 'snapshot_update')),
    payload_hash TEXT NOT NULL CHECK (length(payload_hash) = 64),
    accepted_version INTEGER NOT NULL CHECK (accepted_version >= 1),
    result_metadata_json TEXT NOT NULL CHECK (json_valid(result_metadata_json)),
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, request_id)
);
CREATE INDEX IF NOT EXISTS idx_cloud_save_requests_created_at
    ON cloud_save_requests(created_at);

CREATE TABLE IF NOT EXISTS auth_refresh_sessions (
    session_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    session_kind TEXT NOT NULL CHECK (session_kind IN ('guest', 'email', 'telegram')),
    token_family_id TEXT NOT NULL,
    token_generation INTEGER NOT NULL DEFAULT 0 CHECK (token_generation >= 0),
    refresh_token_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    last_used_at TEXT NOT NULL,
    idle_expires_at TEXT NOT NULL,
    absolute_expires_at TEXT NOT NULL,
    rotated_at TEXT,
    revoked_at TEXT,
    replaced_by_session_id TEXT REFERENCES auth_refresh_sessions(session_id),
    retry_ciphertext BLOB,
    retry_nonce BLOB,
    retry_key_id TEXT,
    retry_expires_at TEXT,
    CHECK ((retry_ciphertext IS NULL AND retry_nonce IS NULL AND retry_key_id IS NULL AND retry_expires_at IS NULL)
        OR (retry_ciphertext IS NOT NULL AND retry_nonce IS NOT NULL AND retry_key_id IS NOT NULL AND retry_expires_at IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS idx_auth_refresh_sessions_user_id
    ON auth_refresh_sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_auth_refresh_sessions_family
    ON auth_refresh_sessions(token_family_id);
CREATE INDEX IF NOT EXISTS idx_auth_refresh_sessions_expiry
    ON auth_refresh_sessions(absolute_expires_at, idle_expires_at);
