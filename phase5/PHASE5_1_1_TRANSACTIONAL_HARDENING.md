# Phase 5.1.1 — Transactional Completion and Progression Hardening

**Branch:** `feature/v15-foundation`  
**Protected Baseline (`main`):** `7b357c4ed8acff1866f7e4273e49d77ec3838608`

## 1. Previous Limitations

- `Database.record_part_completion()` previously executed `stage_progress`, `difficulty_clears`, and `apply_rewards()` across three separate transactions. A failure during `apply_rewards()` could leave `stage_progress` committed without rewards.
- `db.consume_run_nonce()` was previously called in its own transaction before `record_part_completion()`, permanently consuming a valid run token even if completion persistence failed.

## 2. New Transaction Architecture

- Extracted `_apply_rewards_in_tx(conn, ...)` in `backend/database.py`.
- `record_part_completion()` now accepts `nonce_info` and executes:
  1. `run_nonces` uniqueness check + insert,
  2. `stage_progress` insert/update,
  3. `user_flags` upsert,
  4. `referrals` verification update,
  5. `difficulty_clears` insert/update,
  6. `_apply_rewards_in_tx(...)` (wallet update, `wallet_ledger` entry, `rep_points` update)
  inside **one single atomic `with self.connect() as conn:` transaction**.
- On any failure, the entire transaction rolls back: no partial progression, no partial rewards, and `run_nonces` is not committed, allowing safe client retry with the same `run_token`.

## 3. Progression Catalog & Fail-Closed Guarantees

- `backend/progression.py` (`check_mission_eligibility`) fails closed if a prerequisite stage (`stage_id - 1`) is missing from the catalog rather than silently unlocking.
- Legitimate replays of already-completed parts remain permitted.

## 4. Verification

- `tests/test_phase5_1_progression.py` (5/5 passing): covers chapter/stage/part unlock gates, wrong `web_mode`, future timestamp (`> 30s`), user/expiry/replay rejection, transaction rollback + safe retry, and cloud-save isolation.
