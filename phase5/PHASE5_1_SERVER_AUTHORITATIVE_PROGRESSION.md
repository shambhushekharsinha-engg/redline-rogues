# Phase 5.1 — Server-Authoritative Campaign Progression

**Branch:** `feature/v15-foundation`  
**Protected Baseline (`main`):** `7b357c4ed8acff1866f7e4273e49d77ec3838608`

## 1. Architecture & Threat Model

Previously, `/api/run/start` only checked chapter-level gates (`min_garage_power` / `min_rep`), and `/api/campaign/part/complete` only enforced `run_token` on `WEB_3D` parts without verifying chapter, stage, or part prerequisites. A client could jump directly to locked stages/parts or submit non-3D completions without a server-issued run token.

Phase 5.1 makes campaign progression, mission completion, rewards, and chapter/stage/part unlocks **server-authoritative**.

## 2. Centralized Progression Eligibility (`backend/progression.py`)

`check_mission_eligibility(db, campaign, bundle, chapter_id, stage_id, part_id)` is shared by both `/api/run/start` and `/api/campaign/part/complete`:

1. Validates chapter, stage, and part existence against `campaign` catalog definitions.
2. Enforces chapter unlock gates (`min_garage_power` or `min_rep`) for `chapter_id > 1`.
3. Queries canonical server-side `stage_progress` (never browser-submitted `completedParts` or `browser_game_saves`).
4. Permits legitimate replay of already-completed parts.
5. Enforces stage unlock prerequisites (`stage_id - 1` fully completed) and part unlock prerequisites (`part_id - 1` completed).

## 3. Run-Token Lifecycle Hardening (`backend/anti_bot.py`, `backend/main.py`)

- `verify_run_token()` validates HMAC-SHA256 signature, user binding, `stage_id`/`part_id` binding, `expected_web_mode` binding, future-timestamp bounds (`age >= -30s`), and expiry (`age <= 900s`).
- `/api/campaign/part/complete` requires a valid single-use `run_token` for **all** mission completions (3D and non-3D alike), ignoring client-controlled `completed_via` for auth bypass.
- `audit_run_telemetry()` (for `WEB_3D`) runs **before** `db.consume_run_nonce()`, preventing premature nonce consumption on telemetry/CAPTCHA rejection.

## 4. Cloud-Save Trust Boundary

`browser_game_saves` remains strictly isolated from canonical `stage_progress`, wallet balances, reputation, and garage ownership. Browser snapshots cannot unlock canonical missions or grant currency/reputation.

## 5. Verification

- `tests/test_phase5_1_progression.py`: verifies chapter/stage/part unlock enforcement, non-3D & 3D run-token enforcement, user/expiry/replay rejection, and cloud-save isolation.
- Existing `tests/test_v7_security.py` and `tests/test_cloud_save_api.py` continue to pass.
