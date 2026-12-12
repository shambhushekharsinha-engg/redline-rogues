"""Phase 5.4 & 5.5 — Syndicate Prestige Milestones & Season Pass Progression."""

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List

logger = logging.getLogger("redline.phase5455")

SYNDICATE_MILESTONE_REWARDS = {
    2: 500,
    3: 1000,
    5: 2500,
    10: 6000,
}

SEASON_XP_RULES = {
    "campaign_clear": 100,
}

SEASON_XP_PER_TIER = 250


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class SeasonPrestigeService:
    def __init__(self, db: Any):
        self.db = db

    def get_syndicate_leaderboard(self, limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
        lim = max(1, min(100, limit))
        off = max(0, offset)
        with self.db.connect() as conn:
            rows = conn.execute(
                """SELECT syndicate_id, name, level, reputation, member_capacity, created_at
                   FROM syndicates WHERE status = 'active'
                   ORDER BY reputation DESC, level DESC, syndicate_id ASC
                   LIMIT ? OFFSET ?""",
                (lim, off),
            ).fetchall()
        return [dict(r) for r in rows]

    def claim_syndicate_milestone(self, syndicate_id: str, user_id: str, milestone_level: int) -> Dict[str, Any]:
        payout = SYNDICATE_MILESTONE_REWARDS.get(milestone_level)
        if payout is None:
            raise ValueError("Unsupported syndicate milestone level.")
        now = _utc_iso()
        with self.db.connect() as conn:
            mem = conn.execute(
                "SELECT status FROM syndicate_members WHERE syndicate_id = ? AND user_id = ?",
                (syndicate_id, user_id),
            ).fetchone()
            if not mem or mem["status"] != "active":
                raise PermissionError("Only active syndicate members can claim milestones.")
            syn = conn.execute("SELECT level, status FROM syndicates WHERE syndicate_id = ?", (syndicate_id,)).fetchone()
            if not syn or syn["status"] != "active":
                raise LookupError("Active syndicate not found.")
            if int(syn["level"]) < milestone_level:
                raise ValueError(f"Syndicate level {milestone_level} required (current: {syn['level']}).")
            existing = conn.execute(
                "SELECT payout_coins, claimed_at FROM syndicate_milestone_claims WHERE syndicate_id = ? AND user_id = ? AND milestone_level = ?",
                (syndicate_id, user_id, milestone_level),
            ).fetchone()
            if existing:
                return {
                    "syndicate_id": syndicate_id,
                    "milestone_level": milestone_level,
                    "payout_coins": int(existing["payout_coins"]),
                    "idempotent_replay": True,
                }
            conn.execute(
                """INSERT INTO syndicate_milestone_claims (syndicate_id, user_id, milestone_level, payout_coins, claimed_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (syndicate_id, user_id, milestone_level, payout, now),
            )
            self.db._apply_rewards_in_tx(
                conn,
                user_id,
                {"coins": payout},
                reason="syndicate_milestone",
                ref_id=f"{syndicate_id}_lvl{milestone_level}",
                rep_delta=0,
                now=now,
            )
        logger.info("syndicate_milestone_claimed syndicate_id=%s user_id=%s level=%s", syndicate_id, user_id, milestone_level)
        return {"syndicate_id": syndicate_id, "milestone_level": milestone_level, "payout_coins": payout, "idempotent_replay": False}


class SeasonPassService:
    def __init__(self, db: Any):
        self.db = db

    def get_progress(self, user_id: str) -> Dict[str, Any]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT user_id, season_xp, season_tier, updated_at FROM season_progress WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            return {"user_id": user_id, "season_xp": 0, "season_tier": 1, "updated_at": None}
        return dict(row)

    def record_verified_season_xp(self, user_id: str, event_type: str, event_id: str) -> Dict[str, Any]:
        xp_delta = SEASON_XP_RULES.get(event_type)
        if xp_delta is None:
            raise ValueError("Unsupported season XP event type.")
        if not event_id or not event_id.strip():
            raise ValueError("event_id is required.")
        now = _utc_iso()
        with self.db.connect() as conn:
            if not conn.execute(
                "SELECT 1 FROM gameplay_events WHERE event_id = ? AND user_id = ? AND event_type = ?",
                (event_id, user_id, event_type),
            ).fetchone():
                raise PermissionError("Unverified or unknown gameplay event.")
            if conn.execute("SELECT 1 FROM season_xp_ledger WHERE event_id = ?", (event_id,)).fetchone():
                prog = self.get_progress(user_id)
                prog["idempotent_replay"] = True
                return prog
            conn.execute(
                "INSERT INTO season_xp_ledger (event_id, user_id, event_type, xp_delta, created_at) VALUES (?, ?, ?, ?, ?)",
                (event_id, user_id, event_type, xp_delta, now),
            )
            cur = conn.execute("SELECT season_xp FROM season_progress WHERE user_id = ?", (user_id,)).fetchone()
            new_xp = (int(cur["season_xp"]) if cur else 0) + xp_delta
            new_tier = 1 + (new_xp // SEASON_XP_PER_TIER)
            conn.execute(
                """INSERT INTO season_progress (user_id, season_xp, season_tier, updated_at)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT (user_id) DO UPDATE SET
                     season_xp=excluded.season_xp,
                     season_tier=excluded.season_tier,
                     updated_at=excluded.updated_at""",
                (user_id, new_xp, new_tier, now),
            )
        logger.info("season_xp_recorded user_id=%s event_id=%s xp=%s tier=%s", user_id, event_id, new_xp, new_tier)
        return {"user_id": user_id, "season_xp": new_xp, "season_tier": new_tier, "updated_at": now, "idempotent_replay": False}
