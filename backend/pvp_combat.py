"""Phase 5.3 — Server-Authoritative PvP Duel & Combat Evidence System."""

import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from syndicate_wanted import CombatEvidenceVerifier

logger = logging.getLogger("redline.phase53")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_iso(dt: Optional[datetime] = None) -> str:
    return (dt or _utc_now()).isoformat()


def _parse_iso(raw: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    dt = datetime.fromisoformat(raw)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class ServerPvpCombatEvidenceVerifier(CombatEvidenceVerifier):
    """Verifies bounty claim combat evidence against completed server-authoritative pvp_duels."""

    def __init__(self, db: Any):
        self.db = db

    def verify(self, evidence_ref: Optional[str], hunter_user_id: str, target_user_id: str, contract_id: str) -> bool:
        if not evidence_ref:
            return False
        with self.db.connect() as conn:
            row = conn.execute(
                """SELECT 1 FROM pvp_duels
                   WHERE evidence_ref = ? AND status = 'completed'
                     AND winner_id = ? AND loser_id = ?""",
                (evidence_ref, hunter_user_id, target_user_id),
            ).fetchone()
        return row is not None


class PvpCombatOutcomeProvider:
    """Trusted server-side PvP match outcome provider interface."""

    def get_verified_winner(self, duel_id: str, challenger_id: str, defender_id: str) -> Optional[str]:
        raise NotImplementedError


class DisabledPvpOutcomeProvider(PvpCombatOutcomeProvider):
    """Fail-closed default when no live authoritative PvP match engine is integrated."""

    def get_verified_winner(self, duel_id: str, challenger_id: str, defender_id: str) -> Optional[str]:
        return None


class PvpCombatService:
    def __init__(self, db: Any, outcome_provider: Optional[PvpCombatOutcomeProvider] = None):
        self.db = db
        self.outcome_provider = outcome_provider or DisabledPvpOutcomeProvider()

    def create_duel(self, challenger_id: str, defender_id: str, ttl_minutes: int = 15) -> Dict[str, Any]:
        if challenger_id == defender_id:
            raise ValueError("Cannot challenge yourself to a PvP duel.")
        now_dt = _utc_now()
        now = _utc_iso(now_dt)
        exp = _utc_iso(now_dt + timedelta(minutes=max(1, min(60, ttl_minutes))))
        duel_id = f"duel_{secrets.token_hex(8)}"
        with self.db.connect() as conn:
            if not conn.execute("SELECT 1 FROM users WHERE user_id = ?", (defender_id,)).fetchone():
                raise LookupError("Defender user not found.")
            conn.execute(
                """INSERT INTO pvp_duels (duel_id, challenger_id, defender_id, status, created_at, expires_at)
                   VALUES (?, ?, ?, 'pending', ?, ?)""",
                (duel_id, challenger_id, defender_id, now, exp),
            )
        logger.info("pvp_duel_created duel_id=%s challenger=%s defender=%s", duel_id, challenger_id, defender_id)
        return {"duel_id": duel_id, "challenger_id": challenger_id, "defender_id": defender_id, "status": "pending", "expires_at": exp}

    def accept_duel(self, duel_id: str, actor_id: str) -> Dict[str, Any]:
        now_dt = _utc_now()
        with self.db.connect() as conn:
            d = conn.execute("SELECT * FROM pvp_duels WHERE duel_id = ?", (duel_id,)).fetchone()
            if not d:
                raise LookupError("PvP duel not found.")
            if d["defender_id"] != actor_id:
                raise PermissionError("Only the challenged defender can accept this duel.")
            if d["status"] != "pending":
                raise ValueError(f"Duel is already {d['status']}.")
            exp_dt = _parse_iso(d["expires_at"])
            expired = bool(exp_dt and now_dt > exp_dt)
        if expired:
            with self.db.connect() as conn:
                conn.execute("UPDATE pvp_duels SET status = 'expired' WHERE duel_id = ? AND status = 'pending'", (duel_id,))
            raise ValueError("PvP duel has expired.")
        with self.db.connect() as conn:
            cur = conn.execute("UPDATE pvp_duels SET status = 'accepted' WHERE duel_id = ? AND status = 'pending'", (duel_id,))
            if cur.rowcount != 1:
                raise ValueError("Duel is no longer pending.")
        return {"duel_id": duel_id, "status": "accepted"}

    def resolve_duel(self, duel_id: str, actor_id: str) -> Dict[str, Any]:
        now_dt = _utc_now()
        now = _utc_iso(now_dt)
        evidence_ref = f"pvp_ev_{secrets.token_hex(12)}"
        with self.db.connect() as conn:
            d = conn.execute("SELECT * FROM pvp_duels WHERE duel_id = ?", (duel_id,)).fetchone()
            if not d:
                raise LookupError("PvP duel not found.")
            if actor_id not in (d["challenger_id"], d["defender_id"]):
                raise PermissionError("Only duel participants can resolve this duel.")
            if d["status"] != "accepted":
                raise ValueError(f"Duel must be accepted before resolution (status={d['status']}).")
            exp_dt = _parse_iso(d["expires_at"])
            expired = bool(exp_dt and now_dt > exp_dt)
        if expired:
            with self.db.connect() as conn:
                conn.execute("UPDATE pvp_duels SET status = 'expired' WHERE duel_id = ? AND status = 'accepted'", (duel_id,))
            raise ValueError("PvP duel has expired.")

        winner_id = self.outcome_provider.get_verified_winner(duel_id, d["challenger_id"], d["defender_id"])
        if winner_id not in (d["challenger_id"], d["defender_id"]):
            raise PermissionError("PvP resolution disabled: no trusted server-side combat outcome available.")
        loser_id = d["defender_id"] if winner_id == d["challenger_id"] else d["challenger_id"]

        now_finish_dt = _utc_now()
        now_finish = _utc_iso(now_finish_dt)
        expired_during_provider = False
        with self.db.connect() as conn:
            cur = conn.execute(
                """UPDATE pvp_duels
                   SET status = 'completed', winner_id = ?, loser_id = ?, evidence_ref = ?, completed_at = ?
                   WHERE duel_id = ? AND status = 'accepted' AND expires_at > ?""",
                (winner_id, loser_id, evidence_ref, now_finish, duel_id, now_finish),
            )
            if cur.rowcount != 1:
                row = conn.execute("SELECT status, expires_at FROM pvp_duels WHERE duel_id = ?", (duel_id,)).fetchone()
                exp_dt2 = _parse_iso(row["expires_at"]) if row else None
                if row and row["status"] == "accepted" and exp_dt2 and now_finish_dt >= exp_dt2:
                    expired_during_provider = True
                else:
                    raise ValueError("Duel was already resolved.")
            else:
                conn.execute(
                    """INSERT INTO gameplay_events (event_id, user_id, event_type, source_ref, created_at)
                       VALUES (?, ?, 'pvp_takedown', ?, ?)""",
                    (evidence_ref, winner_id, duel_id, now_finish),
                )
        if expired_during_provider:
            with self.db.connect() as conn:
                conn.execute("UPDATE pvp_duels SET status = 'expired' WHERE duel_id = ? AND status = 'accepted'", (duel_id,))
            raise ValueError("PvP duel has expired.")
        logger.info("pvp_duel_completed duel_id=%s winner=%s", duel_id, winner_id)
        return {"duel_id": duel_id, "status": "completed", "winner_id": winner_id, "loser_id": loser_id, "evidence_ref": evidence_ref}

    def get_duel(self, duel_id: str, actor_id: str) -> Dict[str, Any]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM pvp_duels WHERE duel_id = ?", (duel_id,)).fetchone()
            if not row:
                raise LookupError("PvP duel not found.")
            if actor_id not in (row["challenger_id"], row["defender_id"]):
                raise PermissionError("Only duel participants can view duel details.")
        return dict(row)
