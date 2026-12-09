# Phase 4 Stage 4C.3 — Backup & Restore System

**Branch:** `feature/v15-foundation`  
**Status:** PASS (SQLite online backup/restore & manifest/retention verified; PostgreSQL `pg_dump`/`pg_restore` command flow tested with mocks)

## 1. Architecture
- `backend/backup/manifest.py`: Generates and validates atomic JSON manifests (UTC timestamp, backend, `applied_migrations`, format, size, SHA-256 checksum, `status: "completed"`). Never stores credentials or connection strings.
- `backend/backup/backup_manager.py`:
  - `backup_sqlite()`: Uses `sqlite3.Connection.backup()` (handles WAL mode cleanly), runs `PRAGMA integrity_check` and `collect_integrity_report()`, atomically renames, and writes manifest.
  - `backup_postgres()`: Uses `pg_dump --format=custom --no-owner --no-acl` without shell interpolation, verifies non-empty output, and writes manifest.
  - `apply_retention()`: Enforces `confirm_delete=True`, path-traversal/symlink protection, and never deletes the only remaining valid backup.
- `backend/backup/restore_manager.py`:
  - `restore_sqlite()`: Validates manifest + SHA-256, refuses to overwrite existing files, restores to an isolated destination, and verifies `PRAGMA integrity_check` + `collect_integrity_report()`.
  - `restore_postgres()`: Validates manifest + SHA-256, verifies the target PostgreSQL database has zero user schemas/objects (`pg_namespace` / `pg_class`) before invoking `pg_restore --no-owner --no-acl` (never `--clean` or `--if-exists`), and verifies `collect_integrity_report()`.
  - Note: Automated SQLite backup/restore and mocked PostgreSQL `pg_dump`/`pg_restore` command-flow tests passed; live `pg_dump`/`pg_restore` against an external staging PostgreSQL host remains pending.

## 2. Authentication & Refresh-Session Recovery Security
- Restoring `auth_refresh_sessions` from a backup restores previously valid refresh-session state.
- Post-restore recommendation: if restoring after a security incident or key compromise, rotate `REFRESH_ENCRYPTION_KEYS` / `APP_SECRET` and revoke active refresh families rather than automatically re-issuing access tokens.
- `RESTORE_AUTH_DB` uses SQLite `BEGIN IMMEDIATE` for atomic single-use nonce consumption across threads/processes on the same host (requires a shared volume if multiple worker processes run restores).
- **Operational Warning:** A destination database with incomplete ACL recovery must remain isolated from normal application traffic until its original ACL state has been verified or manually restored.
- **Isolation & Superuser Boundary:** `RESTORE_ALLOWED_OWNER` and `RESTORE_ALLOWED_DB` constrain the destination, and `CONNECT` revocation blocks ordinary roles, but PostgreSQL superusers can bypass `CONNECT` revocations. Production/staging restores require a dedicated isolated restore database and non-superuser application roles.
