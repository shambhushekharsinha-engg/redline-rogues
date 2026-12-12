# Phase 5.2 — Syndicate & Wanted System Implementation

**Branch:** `feature/v15-foundation`  
**Protected Baseline (`main`):** `7b357c4ed8acff1866f7e4273e49d77ec3838608`

## 1. Summary
Implemented the server-authoritative Syndicate, Wanted, and Bounty Contract systems:
- **Database Schema (`backend/schema.sql`):** Added `syndicates`, `syndicate_members`, `syndicate_invites`, `syndicate_activity`, `wanted_records`, `crime_incidents`, `bounty_contracts`, and `bounty_claim_receipts`.
- **Domain Services (`backend/syndicate_wanted.py`):** Implemented `SyndicateService`, `WantedService`, and `BountyService` with atomic transactions, role/permission checks, deterministic UTC decay, and idempotent bounty claim receipts.
- **API Integration (`backend/main.py`):** Exposed `/api/syndicates/*`, `/api/wanted/*`, and `/api/bounties/*` endpoints with Pydantic validation and `get_current_user_id` authentication.
- **Reward Settlement Gating:** `BountyService.claim_contract()` requires server-verifiable `pvp_verified_*` combat evidence; settlements without live PvP combat evidence are gated (HTTP 400).

## 2. Verification
- `python -m unittest discover -s tests -p "test_phase5_2_syndicate_wanted.py" -v`
