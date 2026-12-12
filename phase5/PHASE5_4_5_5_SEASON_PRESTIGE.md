# Phase 5.4 & 5.5 — Syndicate Prestige Milestones & Season Pass Integration

**Branch:** `feature/v15-foundation`  
**Protected Baseline (`main`):** `7b357c4ed8acff1866f7e4273e49d77ec3838608`

## 1. Phase 5.4 — Syndicate Prestige & Leaderboard
- `SeasonPrestigeService.get_syndicate_leaderboard()`: paginated active syndicate ranking by `(reputation DESC, level DESC, syndicate_id ASC)`.
- `SeasonPrestigeService.claim_syndicate_milestone()`: server-authoritative milestone coin payout for active members when `syndicates.level >= milestone_level`, persisted atomically in `syndicate_milestone_claims` with idempotent replay.

## 2. Phase 5.5 — Season Pass Progression
- `SeasonPassService.record_verified_season_xp()`: requires a genuine `gameplay_events` row (`campaign_clear`), awards server-derived Season XP (`100 XP`), computes `season_tier`, and prevents duplicate XP via `season_xp_ledger(event_id PRIMARY KEY)`.

## 3. Verification
- `python -m unittest discover -s tests -p "test_phase5_*.py" -v`
