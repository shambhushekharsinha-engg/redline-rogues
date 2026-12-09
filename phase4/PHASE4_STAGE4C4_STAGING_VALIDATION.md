# Phase 4 Stage 4C.4 — External Staging Readiness & Validation Runbook

**Branch:** `feature/v15-foundation`  
**Status:** `STAGING READINESS PREPARED — EXTERNAL VALIDATION PENDING`

## 1. Guarantee Classification
- **Code-Enforced:** `RestoreRecoveryRequiredError` on incomplete ACL recovery, `RESTORE_ALLOWED_OWNER` + `RESTORE_ALLOWED_DB` + `DATABASE_URL` rejection, HMAC-SHA256 single-use expiring nonce authorization, `pg_has_role(..., 'SET')` preflight, exact `aclexplode(datacl)` reconciliation, strict `pg_restore` `rc == 0`.
- **CI-Verified (PostgreSQL 17):** Real `pg_dump`/`pg_restore` CLI integration, `datacl IS NULL` & explicit ACL round-trips, `SET FALSE` denial, ambiguous commit reconciliation, cleanup `GRANT`/commit/connection failures, and special role identifiers.
- **Infrastructure-Dependent:** Superuser exclusion, dedicated restore DB provisioning, network/role isolation, and `RESTORE_AUTH_DB` shared-volume placement across multi-worker hosts.

## 2. Operator Runbook
1. Provision a dedicated empty restore database (`RESTORE_ALLOWED_DB`) owned by a non-superuser role (`RESTORE_ALLOWED_OWNER`).
2. Populate `backend/.env` from `backend/.env.staging.example` with unique staging secrets (`APP_SECRET`, `REFRESH_ENCRYPTION_KEYS`, `RESTORE_AUTHORIZATION_KEY`).
3. Start stack via `docker compose -f docker-compose.prod.yml up -d --build`.
4. Verify `GET /api/health` (`200`) and `GET /api/ready` (`200`).
5. Run `python scripts/staging_smoke_test.py --strict` with `STAGING_BASE_URL` set.
6. **Handling `RestoreRecoveryRequiredError`:** Keep the destination database isolated from normal application traffic until its `pg_database.datacl` state is manually verified or restored.

## 3. External Staging Evidence Template
- **Git Commit SHA:** `PENDING`
- **Environment Identifier:** `PENDING`
- **PostgreSQL Server Version:** `PENDING`
- **Smoke Test (`staging_smoke_test.py --strict`):** `PENDING`
- **Real `pg_dump` / `pg_restore` Round-Trip:** `PENDING`
- **ACL & Recovery Verification:** `PENDING`
- **Worker Restart & Nonce Persistence:** `PENDING`
- **Operator Approval:** `PENDING`
