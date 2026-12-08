# Phase 4 Stage 2 — SQLite Audit & Shared Service Boundary

## 1. Audit of SQLite-Specific Usage

### `backend/database.py`
- **Connection & `DATABASE_URL`:** Previously stripped `sqlite:///` (defaulting to `./redline_rogues.db`) and always called `sqlite3.connect(self.db_path)`.
- **PRAGMAs:** `PRAGMA journal_mode=WAL`, `PRAGMA foreign_keys=ON`, `PRAGMA busy_timeout=5000`, and `PRAGMA table_info(users | garage_upgrades)` for additive column checks.
- **SQLite-specific DML:**
  - `INSERT OR IGNORE INTO ...` (5 sites: `remote_config`, `referrals`, `stage_progress`)
  - `INSERT OR REPLACE INTO ...` (4 sites: `remote_config`, `user_flags`, `transfer_codes`, `antibot_challenges`)
- **Placeholders & Rows:** `?` positional placeholders and `sqlite3.Row` dict-like column access.

### `backend/cloud_save_sqlite.py` & `backend/migrations/sqlite/`
- **Connection & Locking:** `sqlite3.connect(..., isolation_level=None)` with `BEGIN IMMEDIATE` for writer serialization.
- **SQL Splitting:** `sqlite3.complete_statement(...)` for multi-statement migration scripts.
- **Exceptions:** `sqlite3.IntegrityError` handling for idempotency-race resolution.
- **DDL:** `json_valid(...)` CHECK constraints and `BLOB` columns (`retry_ciphertext`, `retry_nonce`).

### `backend/schema.sql`
- `INTEGER PRIMARY KEY AUTOINCREMENT` (e.g. `audit_log`, `monetag_events`, `referral_claims`).

### `bot/`
- No direct `sqlite3` or database imports; communicates with FastAPI over HTTP.

## 2. Shared Boundary Design (`backend/db_backend.py`)
- **Explicit Routing & Fail-Closed:** `parse_database_target()` routes `postgresql://` / `postgres://` to PostgreSQL and `sqlite://` / file paths to SQLite. Unknown schemes or unavailable/misconfigured PostgreSQL raise `RuntimeError`/`ValueError` immediately with **zero** silent fallback to SQLite.
- **Unified `CompatConnection`:** Translates `?` placeholders to `%s` for PostgreSQL, uses `psycopg2.extras.RealDictCursor` so `row["col"]` matches `sqlite3.Row`, and provides `begin_immediate()` (`BEGIN IMMEDIATE` on SQLite, `BEGIN` on PostgreSQL) and `is_integrity_error()`.
- **Portable DML:** `INSERT OR IGNORE` -> `INSERT ... ON CONFLICT DO NOTHING`; `INSERT OR REPLACE` -> `INSERT ... ON CONFLICT(...) DO UPDATE SET ...`.
