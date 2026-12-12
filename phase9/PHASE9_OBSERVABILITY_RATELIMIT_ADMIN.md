# Phase 9 — Production Observability, Rate Limiting & Admin Operations Console

**Branch:** `feature/v15-foundation`  
**Protected Baseline (`main`):** `7b357c4ed8acff1866f7e4273e49d77ec3838608`

## 1. Scope & Architecture
- **Observability (`ObservabilityService` / `GET /api/ops/health`):** Reports `healthy`, `degraded`, `unavailable`, or `disabled` status for `database`, `pvp_outcome_provider`, and `wanted_incidents` without exposing secrets or internal configuration.
- **Rate Limiting (`RateLimiterService` / `rate_limit_buckets`):** Atomic, identity-aware fixed-window rate limiting on `syndicate_invite`, `bounty_claim`, `pvp_duel_create`, and `season_xp_claim` returning HTTP `429` with `Retry-After`.
- **Read-Only Admin Console (`AdminOpsService`):** `GET /api/admin/integrity` (wraps `validate_phase52_integrity()`) and `GET /api/admin/audit` (paginated, sanitized `syndicate_activity`), gated by `ADMIN_USER_IDS`.

## 2. Verification
- `python -m unittest discover -s tests -p "test_phase9_ops_ratelimit.py" -v`
- `python -m unittest discover -s tests -p "test_phase5_*.py" -v`
