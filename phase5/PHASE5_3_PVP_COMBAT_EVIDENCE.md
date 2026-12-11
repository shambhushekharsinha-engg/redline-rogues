# Phase 5.3 — Server-Authoritative PvP Duels & Combat Evidence

**Branch:** `feature/v15-foundation`  
**Protected Baseline (`main`):** `7b357c4ed8acff1866f7e4273e49d77ec3838608`

## 1. Summary
Implemented the server-authoritative PvP Duel & Combat Evidence system, connecting live PvP duel outcomes to Phase 5.2 bounty settlement:
- **Database (`backend/schema.sql`):** Added `pvp_duels` with `FOREIGN KEY`s to `users(user_id)`, `CHECK (challenger_id <> defender_id)`, status constraints, and unique `evidence_ref`.
- **Service (`backend/pvp_combat.py`):** Implemented `PvpCombatService` (`create_duel`, `accept_duel`, `resolve_duel`, `get_duel`) and `ServerPvpCombatEvidenceVerifier`, which verifies `evidence_ref` against completed `pvp_duels` matching `(winner_id == hunter, loser_id == target)`.
- **API (`backend/main.py`):** Added `/api/pvp/duels`, `/api/pvp/duels/{duel_id}/accept`, `/api/pvp/duels/{duel_id}/resolve`, and `/api/pvp/duels/{duel_id}`, and wired `ServerPvpCombatEvidenceVerifier(db)` into `bounty_service`.

## 2. Verification
- `python -m unittest discover -s tests -p "test_phase5_3_pvp_combat.py" -v`
