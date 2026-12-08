-- Redline Rogues v3.0 — PostgreSQL-Compatible Relational Schema with RBAC & Audit Logging

CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    runner_name TEXT NOT NULL,
    home_city TEXT NOT NULL DEFAULT 'Mumbai, IN',
    country_code TEXT NOT NULL DEFAULT 'IN',
    coins BIGINT NOT NULL DEFAULT 300 CHECK (coins >= 0),
    scrap INT NOT NULL DEFAULT 4 CHECK (scrap >= 0),
    nitro_cores INT NOT NULL DEFAULT 1 CHECK (nitro_cores >= 0),
    cipher_keys INT NOT NULL DEFAULT 1 CHECK (cipher_keys >= 0),
    syndicate_chips INT NOT NULL DEFAULT 0 CHECK (syndicate_chips >= 0),
    blueprints INT NOT NULL DEFAULT 0 CHECK (blueprints >= 0),
    rep_points BIGINT NOT NULL DEFAULT 0,
    equipped_car TEXT NOT NULL DEFAULT 'kestrel_gt',
    equipped_weapon TEXT NOT NULL DEFAULT 'ghost_pistol',
    car_color TEXT NOT NULL DEFAULT '#e11d48',
    referral_code TEXT UNIQUE,
    referred_by TEXT REFERENCES users(user_id),
    login_streak INT NOT NULL DEFAULT 0,
    last_daily_claim TEXT,
    role TEXT NOT NULL DEFAULT 'user',        -- 'sudo' | 'admin' | 'user'
    is_banned INT NOT NULL DEFAULT 0,
    ban_reason TEXT,
    is_shadowbanned INT NOT NULL DEFAULT 0,
    muted_until TEXT,
    warnings_count INT NOT NULL DEFAULT 0,
    risk_score INT NOT NULL DEFAULT 0,
    captcha_required INT NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS auth_identities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    provider TEXT NOT NULL,           -- 'telegram', 'email', 'google', 'guest'
    provider_user_id TEXT NOT NULL,
    password_hash TEXT,
    linked_at TEXT NOT NULL,
    UNIQUE(provider, provider_user_id)
);

CREATE TABLE IF NOT EXISTS garage_upgrades (
    user_id TEXT PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
    engine_lv INT NOT NULL DEFAULT 1,
    nitro_lv INT NOT NULL DEFAULT 1,
    armor_lv INT NOT NULL DEFAULT 1,
    tires_lv INT NOT NULL DEFAULT 1,
    scope_lv INT NOT NULL DEFAULT 1,
    unlocked_cars_json TEXT NOT NULL DEFAULT '["kestrel_gt"]',
    unlocked_weapons_json TEXT NOT NULL DEFAULT '["ghost_pistol"]',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stage_progress (
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    chapter_id INT NOT NULL,
    stage_id INT NOT NULL,
    part_id INT NOT NULL,
    choice_id TEXT,
    score INT DEFAULT 0,
    completed_via TEXT NOT NULL,      -- 'bot' or 'web'
    completed_at TEXT NOT NULL,
    PRIMARY KEY (user_id, chapter_id, stage_id, part_id)
);

CREATE TABLE IF NOT EXISTS user_flags (
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    flag_key TEXT NOT NULL,
    flag_value TEXT NOT NULL DEFAULT '1',
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, flag_key)
);

CREATE TABLE IF NOT EXISTS referrals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    referrer_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    referred_id TEXT UNIQUE NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    is_verified_active INT NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    verified_at TEXT
);

CREATE TABLE IF NOT EXISTS referral_tier_claims (
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    tier INT NOT NULL,
    claimed_at TEXT NOT NULL,
    PRIMARY KEY (user_id, tier)
);

CREATE TABLE IF NOT EXISTS wallet_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    currency TEXT NOT NULL,
    delta INT NOT NULL,
    balance_after INT NOT NULL,
    reason TEXT NOT NULL,
    ref_id TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transfer_codes (
    code TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL,
    used_at TEXT
);

CREATE TABLE IF NOT EXISTS ad_reward_logs (
    ymid TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    provider TEXT NOT NULL DEFAULT 'monetag',
    placement TEXT NOT NULL,
    reward_event_type TEXT NOT NULL,
    event_type TEXT NOT NULL,
    zone_id TEXT,
    granted INT NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS admin_audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_tg_id TEXT NOT NULL,
    actor_role TEXT NOT NULL,
    action TEXT NOT NULL,
    target_info TEXT,
    details_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS remote_config (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS run_nonces (
    nonce TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    stage_id INT NOT NULL,
    part_id INT NOT NULL,
    used_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS antibot_challenges (
    challenge_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    answer TEXT NOT NULL,
    options_json TEXT NOT NULL,
    attempts INT NOT NULL DEFAULT 0,
    solved INT NOT NULL DEFAULT 0,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS antibot_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    risk_delta INT NOT NULL DEFAULT 0,
    details TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS freeroam_discoveries (
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    discovery_id TEXT NOT NULL,
    kind TEXT NOT NULL,               -- 'stash' | 'ramp' | 'district'
    discovered_at TEXT NOT NULL,
    PRIMARY KEY (user_id, discovery_id)
);

CREATE TABLE IF NOT EXISTS adventure_heist_clears (
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    heist_id TEXT NOT NULL,
    best_time_sec INT NOT NULL DEFAULT 0,
    clears_count INT NOT NULL DEFAULT 1,
    last_cleared_at TEXT NOT NULL,
    PRIMARY KEY (user_id, heist_id)
);

CREATE TABLE IF NOT EXISTS season_pass_claims (
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    week INT NOT NULL,
    claimed_at TEXT NOT NULL,
    PRIMARY KEY (user_id, week)
);

CREATE TABLE IF NOT EXISTS district_captures (
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    district_id TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    last_tribute_date TEXT,
    PRIMARY KEY (user_id, district_id)
);

CREATE TABLE IF NOT EXISTS world_live_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    event_kind TEXT NOT NULL,       -- 'rift_surge' | 'vault_convoy' | 'street_drag'
    district_id TEXT,
    completed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS syndicate_op_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    op_id TEXT NOT NULL,
    score INT NOT NULL DEFAULT 0,
    completed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS difficulty_clears (
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    chapter_id INT NOT NULL,
    stage_id INT NOT NULL,
    part_id INT NOT NULL,
    difficulty TEXT NOT NULL DEFAULT 'standard', -- 'standard' | 'blacklist' | 'sovereign'
    best_score INT NOT NULL DEFAULT 0,
    completed_at TEXT NOT NULL,
    PRIMARY KEY (user_id, chapter_id, stage_id, part_id, difficulty)
);

CREATE TABLE IF NOT EXISTS daily_op_claims (
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    op_date TEXT NOT NULL,
    op_key TEXT NOT NULL,
    claimed_at TEXT NOT NULL,
    PRIMARY KEY (user_id, op_date, op_key)
);

CREATE TABLE IF NOT EXISTS endless_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    mode_kind TEXT NOT NULL,          -- 'endless_race' | 'endless_siege'
    metric_value INT NOT NULL DEFAULT 0, -- meters for race, waves for siege
    score INT NOT NULL DEFAULT 0,
    completed_at TEXT NOT NULL
);

-- Phase 4 additive browser-save tables. Existing backend progression/economy remains separate.
CREATE TABLE IF NOT EXISTS browser_game_saves (
    user_id TEXT PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
    schema_version INTEGER NOT NULL DEFAULT 1 CHECK (schema_version = 1),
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
