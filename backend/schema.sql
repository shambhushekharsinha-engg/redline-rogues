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

CREATE TABLE IF NOT EXISTS completion_receipts (
    nonce TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    stage_id INTEGER NOT NULL,
    part_id INTEGER NOT NULL,
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- ---------------- Phase 5.2: Syndicate & Wanted System ----------------

CREATE TABLE IF NOT EXISTS syndicates (
    syndicate_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    name_norm TEXT UNIQUE NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    leader_id TEXT NOT NULL REFERENCES users(user_id),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disbanded')),
    level INTEGER NOT NULL DEFAULT 1 CHECK (level >= 1),
    reputation INTEGER NOT NULL DEFAULT 0 CHECK (reputation >= 0),
    member_capacity INTEGER NOT NULL DEFAULT 20 CHECK (member_capacity >= 1),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS syndicate_members (
    syndicate_id TEXT NOT NULL REFERENCES syndicates(syndicate_id),
    user_id TEXT NOT NULL REFERENCES users(user_id),
    role TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('leader', 'officer', 'member')),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'left', 'kicked')),
    contribution_rep INTEGER NOT NULL DEFAULT 0 CHECK (contribution_rep >= 0),
    joined_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (syndicate_id, user_id)
);

CREATE INDEX IF NOT EXISTS idx_syndicate_members_user_status ON syndicate_members(user_id, status);

CREATE TABLE IF NOT EXISTS syndicate_invites (
    invite_id TEXT PRIMARY KEY,
    syndicate_id TEXT NOT NULL,
    target_user_id TEXT NOT NULL,
    invited_by TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    responded_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_syndicate_invites_target ON syndicate_invites(target_user_id, status);

CREATE TABLE IF NOT EXISTS syndicate_activity (
    activity_id TEXT PRIMARY KEY,
    syndicate_id TEXT NOT NULL,
    actor_user_id TEXT NOT NULL,
    activity_type TEXT NOT NULL,
    rep_delta INTEGER NOT NULL DEFAULT 0,
    details TEXT NOT NULL DEFAULT '',
    idempotency_key TEXT UNIQUE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS wanted_records (
    user_id TEXT PRIMARY KEY REFERENCES users(user_id),
    wanted_level INTEGER NOT NULL DEFAULT 0 CHECK (wanted_level BETWEEN 0 AND 5),
    heat_points INTEGER NOT NULL DEFAULT 0 CHECK (heat_points BETWEEN 0 AND 500),
    bounty_amount INTEGER NOT NULL DEFAULT 0 CHECK (bounty_amount >= 0),
    status TEXT NOT NULL DEFAULT 'clean',
    expires_at TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS crime_incidents (
    incident_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    incident_type TEXT NOT NULL,
    severity INTEGER NOT NULL,
    bounty_delta INTEGER NOT NULL,
    ref_id TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bounty_contracts (
    contract_id TEXT PRIMARY KEY,
    target_user_id TEXT NOT NULL REFERENCES users(user_id),
    hunter_user_id TEXT NOT NULL REFERENCES users(user_id),
    offered_bounty INTEGER NOT NULL CHECK (offered_bounty > 0),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'claimed', 'expired', 'cancelled')),
    evidence_ref TEXT UNIQUE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    claimed_at TEXT,
    CHECK (hunter_user_id <> target_user_id)
);

CREATE INDEX IF NOT EXISTS idx_bounty_contracts_hunter ON bounty_contracts(hunter_user_id, target_user_id, status);

CREATE TABLE IF NOT EXISTS bounty_claim_receipts (
    contract_id TEXT PRIMARY KEY,
    hunter_user_id TEXT NOT NULL,
    target_user_id TEXT NOT NULL,
    payout_coins INTEGER NOT NULL,
    evidence_ref TEXT NOT NULL,
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- Phase 5.2.1: Database-enforced uniqueness invariants
CREATE UNIQUE INDEX IF NOT EXISTS uq_syndicate_members_one_active
    ON syndicate_members(user_id) WHERE status = 'active';

CREATE UNIQUE INDEX IF NOT EXISTS uq_syndicate_invites_pending
    ON syndicate_invites(syndicate_id, target_user_id) WHERE status = 'pending';

CREATE UNIQUE INDEX IF NOT EXISTS uq_bounty_contracts_active
    ON bounty_contracts(hunter_user_id, target_user_id) WHERE status = 'active';

-- Phase 5.2.2A: Durable typed gameplay event ledger
CREATE TABLE IF NOT EXISTS gameplay_events (
    event_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    consumed_for_syndicate INTEGER NOT NULL DEFAULT 0,
    consumed_for_wanted INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

-- Phase 5.2.3: Enforce at most one active leader per syndicate
CREATE UNIQUE INDEX IF NOT EXISTS uq_syndicate_members_one_leader
    ON syndicate_members(syndicate_id) WHERE role = 'leader' AND status = 'active';

-- Phase 5.3: Server-authoritative PvP duels & combat evidence
CREATE TABLE IF NOT EXISTS pvp_duels (
    duel_id TEXT PRIMARY KEY,
    challenger_id TEXT NOT NULL REFERENCES users(user_id),
    defender_id TEXT NOT NULL REFERENCES users(user_id),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'completed', 'cancelled', 'expired')),
    winner_id TEXT REFERENCES users(user_id),
    loser_id TEXT REFERENCES users(user_id),
    evidence_ref TEXT UNIQUE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    completed_at TEXT,
    CHECK (challenger_id <> defender_id)
);

-- Phase 5.4 & 5.5: Syndicate Milestones & Season Pass Progression
CREATE TABLE IF NOT EXISTS syndicate_milestone_claims (
    syndicate_id TEXT NOT NULL REFERENCES syndicates(syndicate_id),
    user_id TEXT NOT NULL REFERENCES users(user_id),
    milestone_level INTEGER NOT NULL CHECK (milestone_level >= 2),
    payout_coins INTEGER NOT NULL CHECK (payout_coins > 0),
    claimed_at TEXT NOT NULL,
    PRIMARY KEY (syndicate_id, user_id, milestone_level)
);

CREATE TABLE IF NOT EXISTS season_progress (
    user_id TEXT PRIMARY KEY REFERENCES users(user_id),
    season_xp INTEGER NOT NULL DEFAULT 0 CHECK (season_xp >= 0),
    season_tier INTEGER NOT NULL DEFAULT 1 CHECK (season_tier >= 1),
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS season_xp_ledger (
    event_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(user_id),
    event_type TEXT NOT NULL,
    xp_delta INTEGER NOT NULL CHECK (xp_delta > 0),
    created_at TEXT NOT NULL
);

-- Phase 9: Atomic identity-aware rate limiting
CREATE TABLE IF NOT EXISTS rate_limit_buckets (
    bucket_key TEXT PRIMARY KEY,
    window_start TEXT NOT NULL,
    hit_count INTEGER NOT NULL DEFAULT 0 CHECK (hit_count >= 0)
);
