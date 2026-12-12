# Phase 4 Stage 4C.4B — External Staging Validation Runbook

**Status:** `PENDING` (Preparation only; awaiting explicit operator authorization)  
**Target Branch:** `feature/v15-foundation`  
**Protected Baseline (`main`):** `7b357c4ed8acff1866f7e4273e49d77ec3838608`

> **IMPORTANT:** GitHub Actions CI success (using disposable CI containers) is **not** external staging evidence. Do not mark Stage 4C.4B complete until an authorized operator executes this runbook against a real isolated staging environment and records sanitized evidence below.

---

## 1. Preconditions

Before running any validation command, verify all of the following:

- **Exact Feature Commit SHA:** `<RECORD_EXACT_FEATURE_SHA>` (must match `feature/v15-foundation` HEAD).
- **Required PostgreSQL Version:** PostgreSQL 17.x (`pg_dump --version` and `pg_restore --version` must match server major version).
- **Dedicated Empty Restore Database:** Newly created, empty database reserved exclusively for restore validation (never the staging application database).
- **Dedicated Non-Superuser Restore Owner:** Dedicated role owning the restore database; must **not** be a PostgreSQL `SUPERUSER` or `BYPASSRLS` role.
- **Explicit `RESTORE_ALLOWED_OWNER`:** Set to the exact dedicated non-superuser restore owner.
- **Explicit `RESTORE_ALLOWED_DB`:** Set to the exact dedicated empty restore database name.
- **Production-Mode Authorization Key:** `RESTORE_AUTHORIZATION_KEY` set to a valid 64-character hex string (32 bytes) with `RR_ENV=production`.
- **Secure & Persistent `RESTORE_AUTH_DB`:** Path on a persistent, same-host shared volume accessible by all worker processes, with `0700` directory / `0600` file permissions.
- **Backup Source & Restore Destination Configuration:** `STAGING_PG_SOURCE_URL` points to staging source; `STAGING_PG_RESTORE_URL` points to the dedicated empty staging restore database.
- **CLI Availability:** `pg_dump` and `pg_restore` installed and on `PATH`.

---

## 2. Staging-Only Operator Execution Sequence

1. **Preflight Confirmation (Mandatory):**
   - Explicitly confirm `STAGING_PG_SOURCE_URL` and `STAGING_PG_RESTORE_URL` are **staging** resources (never production).
   - Confirm `STAGING_PG_RESTORE_URL` != `DATABASE_URL` (application database).
   - Confirm destination database is empty and owned by the non-superuser `RESTORE_ALLOWED_OWNER`.
2. **Health & Readiness Check:**
   - Run `scripts/staging_smoke_test.py` against the staging API (`/health`, `/ready`, auth, cloud-save).
3. **Backup, Policy Rejection, Restore & Replay Harness:**
   - Execute `python scripts/staging_restore_validation.py`.
   - Verify `PASS` for:
     - `backup_postgres + manifest/checksum`
     - `invalid authorization rejected`
     - `wrong RESTORE_ALLOWED_OWNER rejected`
     - `wrong RESTORE_ALLOWED_DB rejected`
     - `authorized isolated restore + ACL & integrity verification`
     - `replay/duplicate nonce rejected`
4. **Worker Restart Nonce Persistence:**
   - Issue and consume a restore authorization token, restart the staging worker/container, and attempt to replay the same token.
   - Verify replay is rejected (`PASS`).
5. **Multi-Worker Shared `RESTORE_AUTH_DB`:**
   - With >= 2 worker processes sharing `RESTORE_AUTH_DB`, issue one token and submit concurrent restore requests.
   - Verify exactly one worker consumes the nonce and the concurrent duplicate is rejected (`PASS`).
6. **Recovery-Required Stop Procedure Verification:**
   - Confirm operators understand that any `RestoreRecoveryRequiredError` or ACL cleanup failure requires immediate isolation of the destination database, prohibition of application traffic, manual ACL inspection, and explicit operator recovery before reuse.

---

## 3. Stop Conditions

Abort immediately and record `FAIL` if any of the following occur:
- Source or destination identity cannot be confirmed as staging.
- Destination database is non-empty or owned by a superuser.
- Any unexpected exception, identity mismatch, or policy bypass occurs.
- Any `RestoreRecoveryRequiredError` occurs (isolate destination, block traffic, inspect ACLs manually; never auto-retry).

---

## 4. External Validation Checklist

| # | Check | Status | Timestamp | Env ID | Commit SHA | PG Version | Sanitized Evidence Ref | Operator Notes |
|---|---|---|---|---|---|---|---|---|
| 1 | Staging health & readiness | `PENDING` | | | | | | |
| 2 | Backup creation (`pg_dump`) | `PENDING` | | | | | | |
| 3 | Backup manifest & checksum verification | `PENDING` | | | | | | |
| 4 | Invalid authorization rejection | `PENDING` | | | | | | |
| 5 | Wrong `RESTORE_ALLOWED_OWNER` rejection | `PENDING` | | | | | | |
| 6 | Wrong `RESTORE_ALLOWED_DB` rejection | `PENDING` | | | | | | |
| 7 | Authorized isolated restore | `PENDING` | | | | | | |
| 8 | Post-restore integrity verification | `PENDING` | | | | | | |
| 9 | Post-restore ACL state verification | `PENDING` | | | | | | |
| 10 | Single-use nonce replay rejection | `PENDING` | | | | | | |
| 11 | Worker restart nonce persistence | `PENDING` | | | | | | |
| 12 | Multi-worker shared `RESTORE_AUTH_DB` | `PENDING` | | | | | | |
| 13 | Recovery-required isolation procedure | `PENDING` | | | | | | |
| 14 | Operator approval | `PENDING` | | | | | | |

---

## 5. Operational Safety Rules

- External staging validation requires explicit operator authorization.
- Production is strictly out of scope.
- Never point the restore harness at the application database.
- Never record secrets, passwords, tokens, or complete database connection URLs in logs or this checklist.
- Never automatically retry a failed restore without inspecting destination state.
- Do not mark external validation complete based on GitHub CI alone.
