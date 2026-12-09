# Phase 4 Stage 4C.2 — Database Migration Readiness Report

**Branch:** `feature/v15-foundation`  
**Status:** Migration readiness verified (no production migration or cutover executed)

## 1. Current Schema and Migration Inventory
- **Core Schema (`backend/schema.sql`):** `users`, `auth_identities`, `transfer_codes`, `squads`, `squad_members`, `chapter_progress`, `daily_claims`, `monetag_events`, `audit_log`, and `schema_migrations`.
- **Ordered Phase 4 Migrations:**
  - `backend/migrations/sqlite/001_phase4_cloud_save.sql` & `backend/migrations/postgres/001_phase4_cloud_save.sql`: Creates `browser_game_saves`, `cloud_save_requests`, and `auth_refresh_sessions` with foreign keys (`ON DELETE CASCADE`), `CHECK` constraints, and indexes.
  - `backend/migrations/sqlite/002_phase4_catalog_version.sql` & `backend/migrations/postgres/002_phase4_catalog_version.sql`: Adds `catalog_version INTEGER NOT NULL DEFAULT 1 CHECK (catalog_version >= 1)` to `browser_game_saves`.

## 2. SQLite / PostgreSQL Compatibility Findings
- **Verified:** `backend/db_backend.py` (`parse_database_target`, `CompatConnection`, `_translate_sql`) routes `sqlite://` and `postgresql://` explicitly with zero silent fallback.
- **Verified:** `001_phase4_cloud_save.sql` uses `json_valid(...)` and `BLOB` in SQLite, and `::jsonb IS NOT NULL` and `BYTEA` in PostgreSQL.
- **Verified:** `002_phase4_catalog_version.sql` uses `ADD COLUMN` in SQLite and `ADD COLUMN IF NOT EXISTS` in PostgreSQL.

## 3. Changes Made and Reasons
- Added `backend/migration_integrity.py` (`collect_integrity_report`, `compare_integrity_reports`) to provide reusable pre-migration and post-migration aggregate counts and referential/constraint checks without exposing credentials, tokens, emails, or user IDs.
- Added `tests/test_migration_readiness.py` covering SQLite and PostgreSQL 16 migration idempotency, transaction rollback, and integrity reporting.

## 4. Data-Integrity Validation Strategy
- `collect_integrity_report(db_target)` verifies:
  - Aggregate row counts for `users`, `browser_game_saves`, `cloud_save_requests`, and `auth_refresh_sessions`.
  - Zero orphan rows in `browser_game_saves`, `cloud_save_requests`, and `auth_refresh_sessions` relative to `users`.
  - Zero broken `replaced_by_session_id` references in `auth_refresh_sessions`.
  - Zero invalid `version < 1` or `schema_version != 1` rows in `browser_game_saves`.
  - Ordered `schema_migrations` version tracking (`[1, 2]`).
- `compare_integrity_reports(pre, post)` asserts exact count preservation and zero integrity violations.

## 5. Test Scenarios and Results
- `TestSQLiteMigrationReadinessStage4C2.test_fresh_sqlite_migration_idempotency_and_integrity_report`: Verified locally and in CI.
- `TestPostgresMigrationReadinessStage4C2.test_postgres_migration_idempotency_rollback_and_integrity`: Executed against live PostgreSQL 16 in CI (`TEST_POSTGRES_URL`).

## 6. Known Limitations and Unresolved Risks
- Production SQLite-to-PostgreSQL data copy is not yet executed; `migration_integrity.py` validates schema and referential integrity on a target database, and will be used before/after any future cutover.
- Concurrent migration execution across multiple simultaneous app replicas is not lock-coordinated beyond database DDL/transaction semantics; run migrations as a single pre-start step during cutover.

## 7. Proposed Future Production Migration Procedure (Not Yet Executed)
1. Enable maintenance mode / stop write traffic to the API and bot.
2. Take a verified backup/snapshot of the production SQLite database.
3. Run `collect_integrity_report` on the production SQLite source.
4. Provision the target PostgreSQL database, initialize schema/migrations (`Database(pg_url)`), and transfer rows in dependency order (`users` -> child tables).
5. Run `collect_integrity_report` on PostgreSQL and `compare_integrity_reports(pre, post)`.
6. Switch `DATABASE_URL` in production `backend/.env` to PostgreSQL, restart services, and verify `/api/health`.

## 8. Rollback and Recovery Considerations
- Keep the pre-cutover SQLite file intact and unmodified during cutover.
- If post-cutover verification fails, revert `DATABASE_URL` to the SQLite path and restart services.

## 9. Prerequisites Before Production Cutover
- [ ] Approved maintenance window and verified SQLite backup.
- [ ] Production `DATABASE_URL`, `APP_SECRET`, `REFRESH_ENCRYPTION_KEYS`, `ALLOWED_ORIGINS`, `FRONTEND_URL`, and `DOMAIN` configured.
- [ ] Pre-cutover and post-cutover `compare_integrity_reports` passing with `ok: true`.
