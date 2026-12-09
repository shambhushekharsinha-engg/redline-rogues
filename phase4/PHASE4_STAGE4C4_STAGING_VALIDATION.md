# Phase 4 Stage 4C.4 — Staging Deployment Readiness & Validation

**Branch:** `feature/v15-foundation`  
**Status:** PASS (automated staging readiness & health/readiness checks verified; live external staging host deployment pending)

## 1. Staging Configuration & Health Checks
- `backend/.env.staging.example`: Provides staging-safe placeholders (`RR_ENV=production`, `DATABASE_URL`, `APP_SECRET`, `REFRESH_ENCRYPTION_KEY_ID`, `REFRESH_ENCRYPTION_KEYS`, `ALLOWED_ORIGINS`, `CORS_ORIGINS`, `FRONTEND_URL`, `DOMAIN`).
- `GET /api/health`: Liveness endpoint independent of database availability.
- `GET /api/ready`: Readiness endpoint validating `validate_production_config()`, read-only database connectivity, and `schema_migrations == [1, 2]` without triggering migrations or leaking secrets/errors (`503` on outage).

## 2. Staging Runbook Summary
1. Copy `backend/.env.staging.example` to `backend/.env` on the staging host and populate unique staging secrets.
2. Provision isolated PostgreSQL database and run pre-start initialization.
3. Start stack via `docker compose -f docker-compose.prod.yml up -d --build`.
4. Verify `GET /api/health` (`200`) and `GET /api/ready` (`200`).
5. Run smoke tests (registration, login, refresh rotation, reuse detection, logout-all, cloud-save init/update/conflict/idempotency).
6. Run `backup_postgres()` and `restore_postgres()` into an isolated verification database.
