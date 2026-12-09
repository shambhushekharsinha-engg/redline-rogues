# Phase 4 Stage 4C.4B — External Staging Validation Runbook

**Branch:** `feature/v15-foundation`  
**Status:** `READY FOR EXPLICIT AUTHORIZATION` (no external staging or production execution performed)

## 1. Preconditions
- **PostgreSQL:** Version 16/17 with `pg_dump` and `pg_restore` matching server major version.
- **Dedicated Empty Restore DB:** Provisioned separately from `DATABASE_URL` (`RESTORE_ALLOWED_DB`).
- **Dedicated Non-Superuser Owner:** `RESTORE_ALLOWED_OWNER` (must not be a PostgreSQL superuser).
- **Secrets:** `RR_ENV=production`, 64-hex `RESTORE_AUTHORIZATION_KEY`, persistent `RESTORE_AUTH_DB` (shared volume for multi-worker).

## 2. External Validation Checklist
| # | Check | Status |
|---|---|---|
| 1 | Staging health and readiness (`/api/health`, `/api/ready`) | `PENDING` |
| 2 | Backup creation (`backup_postgres`) | `PENDING` |
| 3 | Backup manifest and SHA-256 verification | `PENDING` |
| 4 | Invalid authorization rejection | `PENDING` |
| 5 | Wrong `RESTORE_ALLOWED_OWNER` rejection | `PENDING` |
| 6 | Wrong `RESTORE_ALLOWED_DB` rejection | `PENDING` |
| 7 | Authorized restore into dedicated empty DB | `PENDING` |
| 8 | Post-restore integrity verification | `PENDING` |
| 9 | Exact ACL state verification (`aclexplode(datacl)`) | `PENDING` |
| 10 | Single-use nonce replay rejection | `PENDING` |
| 11 | Worker restart and nonce persistence | `PENDING` |
| 12 | Multi-worker shared `RESTORE_AUTH_DB` | `PENDING` |
| 13 | `RestoreRecoveryRequiredError` isolation procedure | `PENDING` |
| 14 | Operator approval | `PENDING` |

## 3. Operational Safety
- Never point `staging_restore_validation.py` at `DATABASE_URL` or production.
- If `RestoreRecoveryRequiredError` occurs, keep the destination isolated from normal traffic until `pg_database.datacl` is inspected and manually restored.
- Never mark external validation complete based on GitHub CI alone.
