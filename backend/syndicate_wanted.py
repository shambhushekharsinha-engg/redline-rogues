"""Phase 5.2 — Server-Authoritative Syndicate, Wanted & Bounty Services."""

import heapq
import json
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger("redline.phase52")

WANTED_THRESHOLDS = [
    (0, 0, 0, "clean"),
    (1, 20, 250, "noticed"),
    (2, 50, 750, "wanted"),
    (3, 100, 1800, "dangerous"),
    (4, 180, 3500, "high_priority"),
    (5, 300, 6500, "most_wanted"),
]

# Only event types with genuine server-authoritative producers may be enabled here.
INCIDENT_RULES: Dict[str, Dict[str, int]] = {}

SYNDICATE_LEVEL_STEP = 500

MAX_WANTED_HEAT = 500
WANTED_DECAY_INTERVAL_SEC = 3600
WANTED_DECAY_AMOUNT = 10

TRUSTED_CONTRIBUTION_RULES = {
    "campaign_clear": 50,
}


class CombatEvidenceVerifier:
    """Trusted server-side PvP combat evidence verification interface."""

    def verify(self, evidence_ref: Optional[str], hunter_user_id: str, target_user_id: str, contract_id: str) -> bool:
        raise NotImplementedError


class DisabledCombatEvidenceVerifier(CombatEvidenceVerifier):
    """Fail-closed default verifier when no live PvP combat emitter is integrated."""

    def verify(self, evidence_ref: Optional[str], hunter_user_id: str, target_user_id: str, contract_id: str) -> bool:
        return False


class TrustedEventVerifier:
    """Verifies that a gameplay event_id was genuinely emitted for user_id."""

    def verify_event(self, conn: Any, user_id: str, event_type: str, event_id: str) -> bool:
        raise NotImplementedError


class TypedGameplayEventVerifier(TrustedEventVerifier):
    """Verifies event_id against typed gameplay_events owned by user_id."""

    def verify_event(self, conn: Any, user_id: str, event_type: str, event_id: str) -> bool:
        row = conn.execute(
            "SELECT 1 FROM gameplay_events WHERE event_id = ? AND user_id = ? AND event_type = ?",
            (event_id, user_id, event_type),
        ).fetchone()
        return row is not None


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_iso(dt: Optional[datetime] = None) -> str:
    return (dt or _utc_now()).isoformat()


def _parse_iso(raw: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    dt = datetime.fromisoformat(raw)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _compute_wanted_state(heat: int) -> tuple[int, int, str]:
    lvl, base_bounty, label = 0, 0, "clean"
    for w_lvl, min_heat, bounty, status_lbl in WANTED_THRESHOLDS:
        if heat >= min_heat:
            lvl, base_bounty, label = w_lvl, bounty, status_lbl
    return lvl, (base_bounty + heat * 10 if lvl > 0 else 0), label


class SyndicateService:
    def __init__(self, db: Any, event_verifier: Optional[TrustedEventVerifier] = None):
        self.db = db
        self.event_verifier = event_verifier or TypedGameplayEventVerifier()

    def create_syndicate(self, user_id: str, name: str, description: str = "") -> Dict[str, Any]:
        clean_name = " ".join(name.strip().split())
        if len(clean_name) < 3 or len(clean_name) > 32:
            raise ValueError("Syndicate name must be 3..32 characters.")
        name_norm = clean_name.lower()
        clean_desc = description.strip()[:240]
        now = _utc_iso()
        syn_id = f"syn_{secrets.token_hex(8)}"

        with self.db.connect() as conn:
            existing_mem = conn.execute(
                "SELECT syndicate_id FROM syndicate_members WHERE user_id = ? AND status = 'active'",
                (user_id,),
            ).fetchone()
            if existing_mem:
                raise ValueError("Already an active member of a syndicate.")
            if conn.execute("SELECT 1 FROM syndicates WHERE name_norm = ?", (name_norm,)).fetchone():
                raise ValueError("Syndicate name already exists.")
            conn.execute(
                """INSERT INTO syndicates (syndicate_id, name, name_norm, description, leader_id, status, level, reputation, member_capacity, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, 'active', 1, 0, 20, ?, ?)""",
                (syn_id, clean_name, name_norm, clean_desc, user_id, now, now),
            )
            conn.execute(
                """INSERT INTO syndicate_members (syndicate_id, user_id, role, status, contribution_rep, joined_at, updated_at)
                   VALUES (?, ?, 'leader', 'active', 0, ?, ?)""",
                (syn_id, user_id, now, now),
            )
            conn.execute(
                """INSERT INTO syndicate_activity (activity_id, syndicate_id, actor_user_id, activity_type, rep_delta, details, idempotency_key, created_at)
                   VALUES (?, ?, ?, 'created', 0, ?, ?, ?)""",
                (f"act_{secrets.token_hex(8)}", syn_id, user_id, clean_name, f"create_{syn_id}", now),
            )
        logger.info("syndicate_created syndicate_id=%s leader=%s", syn_id, user_id)
        return self.get_syndicate(syn_id)

    def get_syndicate(self, syndicate_id: str) -> Dict[str, Any]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM syndicates WHERE syndicate_id = ?", (syndicate_id,)).fetchone()
            if not row:
                raise LookupError("Syndicate not found.")
            cnt = conn.execute(
                "SELECT COUNT(*) AS c FROM syndicate_members WHERE syndicate_id = ? AND status = 'active'",
                (syndicate_id,),
            ).fetchone()["c"]
        out = dict(row)
        out["member_count"] = int(cnt)
        return out

    def list_members(self, syndicate_id: str, actor_user_id: str, limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
        with self.db.connect() as conn:
            actor = conn.execute(
                "SELECT status FROM syndicate_members WHERE syndicate_id = ? AND user_id = ?",
                (syndicate_id, actor_user_id),
            ).fetchone()
            if not actor or actor["status"] != "active":
                raise PermissionError("Only active syndicate members can view the member list.")
            rows = conn.execute(
                """SELECT syndicate_id, user_id, role, status, contribution_rep, joined_at, updated_at
                   FROM syndicate_members WHERE syndicate_id = ? AND status = 'active'
                   ORDER BY CASE role WHEN 'leader' THEN 0 WHEN 'officer' THEN 1 ELSE 2 END, joined_at ASC
                   LIMIT ? OFFSET ?""",
                (syndicate_id, max(1, min(100, limit)), max(0, offset)),
            ).fetchall()
        return [dict(r) for r in rows]

    def invite_member(self, syndicate_id: str, actor_user_id: str, target_user_id: str, ttl_hours: int = 48) -> Dict[str, Any]:
        if actor_user_id == target_user_id:
            raise ValueError("Cannot invite yourself.")
        now_dt = _utc_now()
        now = _utc_iso(now_dt)
        exp = _utc_iso(now_dt + timedelta(hours=max(1, min(168, ttl_hours))))
        inv_id = f"inv_{secrets.token_hex(8)}"
        with self.db.connect() as conn:
            actor = conn.execute(
                "SELECT role, status FROM syndicate_members WHERE syndicate_id = ? AND user_id = ?",
                (syndicate_id, actor_user_id),
            ).fetchone()
            if not actor or actor["status"] != "active" or actor["role"] not in ("leader", "officer"):
                raise PermissionError("Only active leaders or officers can invite members.")
            if not conn.execute("SELECT 1 FROM users WHERE user_id = ?", (target_user_id,)).fetchone():
                raise LookupError("Target user not found.")
            if conn.execute(
                "SELECT 1 FROM syndicate_members WHERE user_id = ? AND status = 'active'",
                (target_user_id,),
            ).fetchone():
                raise ValueError("Target user is already in an active syndicate.")
            if conn.execute(
                "SELECT 1 FROM syndicate_invites WHERE syndicate_id = ? AND target_user_id = ? AND status = 'pending'",
                (syndicate_id, target_user_id),
            ).fetchone():
                raise ValueError("Pending invitation already exists.")
            conn.execute(
                """INSERT INTO syndicate_invites (invite_id, syndicate_id, target_user_id, invited_by, status, expires_at, created_at)
                   VALUES (?, ?, ?, ?, 'pending', ?, ?)""",
                (inv_id, syndicate_id, target_user_id, actor_user_id, exp, now),
            )
        logger.info("syndicate_invite_created invite_id=%s syndicate_id=%s", inv_id, syndicate_id)
        return {"invite_id": inv_id, "syndicate_id": syndicate_id, "target_user_id": target_user_id, "status": "pending", "expires_at": exp}

    def accept_invite(self, invite_id: str, user_id: str) -> Dict[str, Any]:
        now_dt = _utc_now()
        now = _utc_iso(now_dt)
        with self.db.connect() as conn:
            inv = conn.execute("SELECT * FROM syndicate_invites WHERE invite_id = ?", (invite_id,)).fetchone()
            if not inv:
                raise LookupError("Invitation not found.")
            if inv["target_user_id"] != user_id:
                raise PermissionError("Invitation belongs to another player.")
            if inv["status"] != "pending":
                raise ValueError(f"Invitation is already {inv['status']}.")
            exp_dt = _parse_iso(inv["expires_at"])
            if exp_dt and now_dt > exp_dt:
                expired = True
            else:
                expired = False
        if expired:
            with self.db.connect() as conn:
                conn.execute("UPDATE syndicate_invites SET status = 'expired', responded_at = ? WHERE invite_id = ? AND status = 'pending'", (now, invite_id))
            raise ValueError("Invitation has expired.")
        with self.db.connect() as conn:
            inv = conn.execute("SELECT * FROM syndicate_invites WHERE invite_id = ?", (invite_id,)).fetchone()
            if inv["status"] != "pending":
                raise ValueError(f"Invitation is already {inv['status']}.")
            if conn.execute("SELECT 1 FROM syndicate_members WHERE user_id = ? AND status = 'active'", (user_id,)).fetchone():
                raise ValueError("Already an active member of a syndicate.")
            syn = conn.execute("SELECT member_capacity, status FROM syndicates WHERE syndicate_id = ?", (inv["syndicate_id"],)).fetchone()
            if not syn or syn["status"] != "active":
                raise ValueError("Syndicate is not active.")
            conn.execute("UPDATE syndicates SET updated_at = ? WHERE syndicate_id = ?", (now, inv["syndicate_id"]))
            cnt = conn.execute(
                "SELECT COUNT(*) AS c FROM syndicate_members WHERE syndicate_id = ? AND status = 'active'",
                (inv["syndicate_id"],),
            ).fetchone()["c"]
            if int(cnt) >= int(syn["member_capacity"]):
                raise ValueError("Syndicate is at full capacity.")
            conn.execute("UPDATE syndicate_invites SET status = 'accepted', responded_at = ? WHERE invite_id = ?", (now, invite_id))
            conn.execute(
                """INSERT INTO syndicate_members (syndicate_id, user_id, role, status, contribution_rep, joined_at, updated_at)
                   VALUES (?, ?, 'member', 'active', 0, ?, ?)
                   ON CONFLICT (syndicate_id, user_id) DO UPDATE SET role='member', status='active', updated_at=excluded.updated_at""",
                (inv["syndicate_id"], user_id, now, now),
            )
        logger.info("syndicate_invite_accepted invite_id=%s user_id=%s", invite_id, user_id)
        return {"invite_id": invite_id, "syndicate_id": inv["syndicate_id"], "status": "accepted"}

    def reject_invite(self, invite_id: str, user_id: str) -> Dict[str, Any]:
        now = _utc_iso()
        with self.db.connect() as conn:
            inv = conn.execute("SELECT * FROM syndicate_invites WHERE invite_id = ?", (invite_id,)).fetchone()
            if not inv:
                raise LookupError("Invitation not found.")
            if inv["target_user_id"] != user_id:
                raise PermissionError("Invitation belongs to another player.")
            if inv["status"] != "pending":
                raise ValueError(f"Invitation is already {inv['status']}.")
            conn.execute("UPDATE syndicate_invites SET status = 'rejected', responded_at = ? WHERE invite_id = ?", (now, invite_id))
        return {"invite_id": invite_id, "status": "rejected"}

    def cancel_invite(self, invite_id: str, actor_user_id: str) -> Dict[str, Any]:
        now = _utc_iso()
        with self.db.connect() as conn:
            inv = conn.execute("SELECT * FROM syndicate_invites WHERE invite_id = ?", (invite_id,)).fetchone()
            if not inv:
                raise LookupError("Invitation not found.")
            actor = conn.execute(
                "SELECT role, status FROM syndicate_members WHERE syndicate_id = ? AND user_id = ?",
                (inv["syndicate_id"], actor_user_id),
            ).fetchone()
            if not actor or actor["status"] != "active" or actor["role"] not in ("leader", "officer"):
                raise PermissionError("Only active leaders or officers can cancel invitations.")
            if inv["status"] != "pending":
                raise ValueError(f"Invitation is already {inv['status']}.")
            conn.execute("UPDATE syndicate_invites SET status = 'cancelled', responded_at = ? WHERE invite_id = ?", (now, invite_id))
        return {"invite_id": invite_id, "status": "cancelled"}

    def leave_syndicate(self, syndicate_id: str, user_id: str) -> Dict[str, Any]:
        now = _utc_iso()
        with self.db.connect() as conn:
            mem = conn.execute(
                "SELECT role, status FROM syndicate_members WHERE syndicate_id = ? AND user_id = ?",
                (syndicate_id, user_id),
            ).fetchone()
            if not mem or mem["status"] != "active":
                raise LookupError("Active membership not found.")
            if mem["role"] == "leader":
                raise ValueError("Leader cannot leave without transferring leadership first.")
            conn.execute(
                "UPDATE syndicate_members SET status = 'left', updated_at = ? WHERE syndicate_id = ? AND user_id = ?",
                (now, syndicate_id, user_id),
            )
        return {"syndicate_id": syndicate_id, "status": "left"}

    def kick_member(self, syndicate_id: str, actor_user_id: str, target_user_id: str) -> Dict[str, Any]:
        if actor_user_id == target_user_id:
            raise ValueError("Cannot kick yourself.")
        now = _utc_iso()
        with self.db.connect() as conn:
            actor = conn.execute(
                "SELECT role, status FROM syndicate_members WHERE syndicate_id = ? AND user_id = ?",
                (syndicate_id, actor_user_id),
            ).fetchone()
            if not actor or actor["status"] != "active" or actor["role"] not in ("leader", "officer"):
                raise PermissionError("Only active leaders or officers can kick members.")
            target = conn.execute(
                "SELECT role, status FROM syndicate_members WHERE syndicate_id = ? AND user_id = ?",
                (syndicate_id, target_user_id),
            ).fetchone()
            if not target or target["status"] != "active":
                raise LookupError("Target active member not found.")
            if target["role"] == "leader":
                raise PermissionError("Cannot kick the syndicate leader.")
            if actor["role"] == "officer" and target["role"] == "officer":
                raise PermissionError("Officers cannot kick other officers.")
            conn.execute(
                "UPDATE syndicate_members SET status = 'kicked', updated_at = ? WHERE syndicate_id = ? AND user_id = ?",
                (now, syndicate_id, target_user_id),
            )
        logger.info("syndicate_member_kicked syndicate_id=%s target=%s", syndicate_id, target_user_id)
        return {"syndicate_id": syndicate_id, "target_user_id": target_user_id, "status": "kicked"}

    def transfer_leadership(self, syndicate_id: str, actor_user_id: str, new_leader_id: str) -> Dict[str, Any]:
        if actor_user_id == new_leader_id:
            raise ValueError("Target is already the leader.")
        now = _utc_iso()
        with self.db.connect() as conn:
            syn = conn.execute("SELECT leader_id, status FROM syndicates WHERE syndicate_id = ?", (syndicate_id,)).fetchone()
            if not syn or syn["status"] != "active":
                raise LookupError("Active syndicate not found.")
            if syn["leader_id"] != actor_user_id:
                raise PermissionError("Only the current leader can transfer leadership.")
            target = conn.execute(
                "SELECT status FROM syndicate_members WHERE syndicate_id = ? AND user_id = ?",
                (syndicate_id, new_leader_id),
            ).fetchone()
            if not target or target["status"] != "active":
                raise ValueError("New leader must be an active syndicate member.")
            cur = conn.execute(
                "UPDATE syndicates SET leader_id = ?, updated_at = ? WHERE syndicate_id = ? AND leader_id = ?",
                (new_leader_id, now, syndicate_id, actor_user_id),
            )
            if cur.rowcount != 1:
                raise PermissionError("Leadership transfer lost race or caller is no longer leader.")
            conn.execute(
                "UPDATE syndicate_members SET role = 'officer', updated_at = ? WHERE syndicate_id = ? AND user_id = ?",
                (now, syndicate_id, actor_user_id),
            )
            conn.execute(
                "UPDATE syndicate_members SET role = 'leader', updated_at = ? WHERE syndicate_id = ? AND user_id = ?",
                (now, syndicate_id, new_leader_id),
            )
            conn.execute(
                """INSERT INTO syndicate_activity (activity_id, syndicate_id, actor_user_id, activity_type, rep_delta, details, idempotency_key, created_at)
                   VALUES (?, ?, ?, 'leadership_transferred', 0, ?, ?, ?)""",
                (f"act_{secrets.token_hex(8)}", syndicate_id, actor_user_id, new_leader_id, f"lead_{syndicate_id}_{secrets.token_hex(6)}", now),
            )
        logger.info("syndicate_leadership_transferred syndicate_id=%s new_leader=%s", syndicate_id, new_leader_id)
        return {"syndicate_id": syndicate_id, "leader_id": new_leader_id}

    def record_trusted_contribution(self, user_id: str, event_type: str, event_id: str) -> Optional[Dict[str, Any]]:
        rep_delta = TRUSTED_CONTRIBUTION_RULES.get(event_type)
        if rep_delta is None or rep_delta <= 0:
            raise ValueError("Unsupported trusted contribution event type.")
        if not event_id or not event_id.strip():
            raise ValueError("Trusted gameplay event_id is required.")
        now = _utc_iso()
        with self.db.connect() as conn:
            if conn.execute("SELECT 1 FROM syndicate_activity WHERE idempotency_key = ?", (event_id,)).fetchone():
                return None
            mem = conn.execute(
                "SELECT syndicate_id FROM syndicate_members WHERE user_id = ? AND status = 'active'",
                (user_id,),
            ).fetchone()
            if not mem:
                return None
            cur = conn.execute(
                """UPDATE gameplay_events
                   SET consumed_for_syndicate = 1
                   WHERE event_id = ? AND user_id = ? AND event_type = ? AND consumed_for_syndicate = 0""",
                (event_id, user_id, event_type),
            )
            if cur.rowcount != 1:
                raise PermissionError("Unverified or already-consumed gameplay event.")
            syn_id = mem["syndicate_id"]
            syn = conn.execute("SELECT reputation FROM syndicates WHERE syndicate_id = ?", (syn_id,)).fetchone()
            new_rep = int(syn["reputation"]) + int(rep_delta)
            new_lvl = 1 + (new_rep // SYNDICATE_LEVEL_STEP)
            conn.execute(
                "UPDATE syndicates SET reputation = ?, level = ?, updated_at = ? WHERE syndicate_id = ?",
                (new_rep, new_lvl, now, syn_id),
            )
            conn.execute(
                "UPDATE syndicate_members SET contribution_rep = contribution_rep + ?, updated_at = ? WHERE syndicate_id = ? AND user_id = ?",
                (int(rep_delta), now, syn_id, user_id),
            )
            conn.execute(
                """INSERT INTO syndicate_activity (activity_id, syndicate_id, actor_user_id, activity_type, rep_delta, details, idempotency_key, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (f"act_{secrets.token_hex(8)}", syn_id, user_id, event_type, int(rep_delta), "", event_id, now),
            )
        return {"syndicate_id": syn_id, "reputation": new_rep, "level": new_lvl}

    def verify_leadership_invariant(self, syndicate_id: str) -> bool:
        with self.db.connect() as conn:
            syn = conn.execute("SELECT leader_id, status FROM syndicates WHERE syndicate_id = ?", (syndicate_id,)).fetchone()
            if not syn or syn["status"] != "active":
                return False
            leaders = conn.execute(
                "SELECT user_id FROM syndicate_members WHERE syndicate_id = ? AND role = 'leader' AND status = 'active'",
                (syndicate_id,),
            ).fetchall()
            return len(leaders) == 1 and leaders[0]["user_id"] == syn["leader_id"]

    def list_activity(self, syndicate_id: str, actor_user_id: str, limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
        with self.db.connect() as conn:
            actor = conn.execute(
                "SELECT status FROM syndicate_members WHERE syndicate_id = ? AND user_id = ?",
                (syndicate_id, actor_user_id),
            ).fetchone()
            if not actor or actor["status"] != "active":
                raise PermissionError("Only active syndicate members can view syndicate activity.")
            rows = conn.execute(
                """SELECT activity_id, syndicate_id, actor_user_id, activity_type, rep_delta, details, created_at
                   FROM syndicate_activity WHERE syndicate_id = ? ORDER BY created_at DESC LIMIT ? OFFSET ?""",
                (syndicate_id, max(1, min(100, limit)), max(0, offset)),
            ).fetchall()
        return [dict(r) for r in rows]


class WantedService:
    def __init__(self, db: Any, event_verifier: Optional[TrustedEventVerifier] = None):
        self.db = db
        self.event_verifier = event_verifier or TypedGameplayEventVerifier()

    def record_incident(self, user_id: str, incident_type: str, ref_id: str) -> Dict[str, Any]:
        rule = INCIDENT_RULES.get(incident_type)
        if not rule:
            raise ValueError("Unsupported crime incident type.")
        now_dt = _utc_now()
        now = _utc_iso(now_dt)
        exp = _utc_iso(now_dt + timedelta(hours=24))
        with self.db.connect() as conn:
            if conn.execute("SELECT 1 FROM crime_incidents WHERE ref_id = ?", (ref_id,)).fetchone():
                return self.get_wanted_status(user_id)
            cur = conn.execute(
                """UPDATE gameplay_events
                   SET consumed_for_wanted = 1
                   WHERE event_id = ? AND user_id = ? AND event_type = ? AND consumed_for_wanted = 0""",
                (ref_id, user_id, incident_type),
            )
            if cur.rowcount != 1:
                raise PermissionError("Unverified or already-consumed gameplay event.")
            conn.execute(
                """INSERT INTO crime_incidents (incident_id, user_id, incident_type, severity, bounty_delta, ref_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (f"inc_{secrets.token_hex(8)}", user_id, incident_type, rule["severity"], rule["bounty_delta"], ref_id, now),
            )
            cur = conn.execute("SELECT heat_points FROM wanted_records WHERE user_id = ?", (user_id,)).fetchone()
            new_heat = min(MAX_WANTED_HEAT, (int(cur["heat_points"]) if cur else 0) + rule["severity"])
            lvl, bounty, status_lbl = _compute_wanted_state(new_heat)
            conn.execute(
                """INSERT INTO wanted_records (user_id, wanted_level, heat_points, bounty_amount, status, expires_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT (user_id) DO UPDATE SET
                     wanted_level=excluded.wanted_level,
                     heat_points=excluded.heat_points,
                     bounty_amount=excluded.bounty_amount,
                     status=excluded.status,
                     expires_at=excluded.expires_at,
                     updated_at=excluded.updated_at""",
                (user_id, lvl, new_heat, bounty, status_lbl, exp, now),
            )
        logger.info("wanted_incident_recorded user_id=%s type=%s level=%s", user_id, incident_type, lvl)
        return {"user_id": user_id, "wanted_level": lvl, "heat_points": new_heat, "bounty_amount": bounty, "status": status_lbl, "expires_at": exp}

    def _compute_decayed_row(self, row: Any, now_dt: datetime) -> tuple[Dict[str, Any], bool, str]:
        heat = int(row["heat_points"])
        malformed = False
        try:
            updated_dt = _parse_iso(row["updated_at"]) or now_dt
        except ValueError:
            logger.warning("wanted_malformed_timestamp user_id=%s", row["user_id"])
            updated_dt = now_dt
            malformed = True
        elapsed_sec = max(0.0, (now_dt - updated_dt).total_seconds())
        intervals = int(elapsed_sec // WANTED_DECAY_INTERVAL_SEC)
        if (intervals > 0 and heat > 0) or malformed:
            new_heat = max(0, heat - intervals * WANTED_DECAY_AMOUNT) if not malformed else heat
            lvl, bounty, status_lbl = _compute_wanted_state(new_heat)
            new_updated = _utc_iso(now_dt if malformed else updated_dt + timedelta(seconds=intervals * WANTED_DECAY_INTERVAL_SEC))
            return (
                {
                    "user_id": row["user_id"],
                    "wanted_level": lvl,
                    "heat_points": new_heat,
                    "bounty_amount": bounty,
                    "status": status_lbl,
                    "expires_at": row["expires_at"],
                },
                True,
                new_updated,
            )
        return dict(row), False, row["updated_at"]

    def get_wanted_status(self, user_id: str) -> Dict[str, Any]:
        now_dt = _utc_now()
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM wanted_records WHERE user_id = ?", (user_id,)).fetchone()
            if not row:
                return {"user_id": user_id, "wanted_level": 0, "heat_points": 0, "bounty_amount": 0, "status": "clean", "expires_at": None}
            decayed, changed, new_updated = self._compute_decayed_row(row, now_dt)
            if changed:
                cur = conn.execute(
                    """UPDATE wanted_records
                       SET wanted_level = ?, heat_points = ?, bounty_amount = ?, status = ?, updated_at = ?
                       WHERE user_id = ? AND updated_at = ?""",
                    (decayed["wanted_level"], decayed["heat_points"], decayed["bounty_amount"], decayed["status"], new_updated, user_id, row["updated_at"]),
                )
                if cur.rowcount == 1:
                    return decayed
                reread = conn.execute("SELECT * FROM wanted_records WHERE user_id = ?", (user_id,)).fetchone()
                return dict(reread) if reread else {"user_id": user_id, "wanted_level": 0, "heat_points": 0, "bounty_amount": 0, "status": "clean", "expires_at": None}
            return decayed

    def list_wanted(self, limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
        now_dt = _utc_now()
        off = max(0, offset)
        lim = max(1, min(100, limit))
        target_k = off + lim
        # Bounded-memory streaming scan: keeps only top (offset + limit) decayed records
        # Ranked by (-bounty_amount, -wanted_level, user_id) so ties break deterministically.
        top_entries: List[tuple[tuple[int, int, str], Dict[str, Any]]] = []
        last_uid = ""
        with self.db.connect() as conn:
            if getattr(self.db, "dialect", "sqlite") == "postgres":
                conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            elif not getattr(getattr(conn, "_conn", None), "in_transaction", False):
                conn.execute("BEGIN DEFERRED")
            while True:
                batch = conn.execute(
                    """SELECT user_id, wanted_level, heat_points, bounty_amount, status, expires_at, updated_at
                       FROM wanted_records WHERE wanted_level > 0 AND user_id > ?
                       ORDER BY user_id ASC LIMIT 200""",
                    (last_uid,),
                ).fetchall()
                if not batch:
                    break
                last_uid = str(batch[-1]["user_id"])
                for r in batch:
                    decayed, _, _ = self._compute_decayed_row(r, now_dt)
                    if int(decayed["wanted_level"]) <= 0:
                        continue
                    sort_key = (-int(decayed["bounty_amount"]), -int(decayed["wanted_level"]), str(decayed["user_id"]))
                    top_entries.append((sort_key, decayed))
                    if len(top_entries) > target_k * 2:
                        top_entries = heapq.nsmallest(target_k, top_entries, key=lambda item: item[0])
        top_entries = heapq.nsmallest(target_k, top_entries, key=lambda item: item[0])
        return [item[1] for item in top_entries[off : off + lim]]


class BountyService:
    def __init__(self, db: Any, wanted: WantedService, combat_verifier: Optional[CombatEvidenceVerifier] = None):
        self.db = db
        self.wanted = wanted
        self.combat_verifier = combat_verifier or DisabledCombatEvidenceVerifier()

    def accept_contract(self, hunter_user_id: str, target_user_id: str) -> Dict[str, Any]:
        if hunter_user_id == target_user_id:
            raise ValueError("Cannot accept a bounty contract on yourself.")
        target_status = self.wanted.get_wanted_status(target_user_id)
        if int(target_status["wanted_level"]) <= 0 or int(target_status["bounty_amount"]) <= 0:
            raise ValueError("Target is not currently wanted.")
        now_dt = _utc_now()
        now = _utc_iso(now_dt)
        exp = _utc_iso(now_dt + timedelta(hours=6))
        cid = f"bnt_{secrets.token_hex(8)}"
        with self.db.connect() as conn:
            if conn.execute(
                "SELECT 1 FROM bounty_contracts WHERE hunter_user_id = ? AND target_user_id = ? AND status = 'active' AND expires_at > ?",
                (hunter_user_id, target_user_id, now),
            ).fetchone():
                raise ValueError("Active contract for this target already exists.")
            conn.execute(
                """INSERT INTO bounty_contracts (contract_id, target_user_id, hunter_user_id, offered_bounty, status, created_at, expires_at)
                   VALUES (?, ?, ?, ?, 'active', ?, ?)""",
                (cid, target_user_id, hunter_user_id, int(target_status["bounty_amount"]), now, exp),
            )
        logger.info("bounty_contract_accepted contract_id=%s hunter=%s target=%s", cid, hunter_user_id, target_user_id)
        return {"contract_id": cid, "target_user_id": target_user_id, "hunter_user_id": hunter_user_id, "offered_bounty": int(target_status["bounty_amount"]), "status": "active", "expires_at": exp}

    def list_my_contracts(self, hunter_user_id: str, limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
        with self.db.connect() as conn:
            rows = conn.execute(
                """SELECT contract_id, target_user_id, hunter_user_id, offered_bounty, status, created_at, expires_at, claimed_at
                   FROM bounty_contracts WHERE hunter_user_id = ? ORDER BY created_at DESC LIMIT ? OFFSET ?""",
                (hunter_user_id, max(1, min(100, limit)), max(0, offset)),
            ).fetchall()
        return [dict(r) for r in rows]

    def claim_contract(self, contract_id: str, hunter_user_id: str, combat_evidence: Optional[str]) -> Dict[str, Any]:
        now_dt = _utc_now()
        now = _utc_iso(now_dt)
        with self.db.connect() as conn:
            rec = conn.execute("SELECT response_json FROM bounty_claim_receipts WHERE contract_id = ?", (contract_id,)).fetchone()
            if rec:
                stored = json.loads(rec["response_json"])
                if stored.get("hunter_user_id") != hunter_user_id:
                    raise PermissionError("Contract belongs to another hunter.")
                stored["idempotent_replay"] = True
                return stored
            c = conn.execute("SELECT * FROM bounty_contracts WHERE contract_id = ?", (contract_id,)).fetchone()
            if not c:
                raise LookupError("Bounty contract not found.")
            if c["hunter_user_id"] != hunter_user_id:
                raise PermissionError("Contract belongs to another hunter.")
            if c["target_user_id"] == hunter_user_id:
                raise ValueError("Cannot claim a bounty on yourself.")
            if c["status"] != "active":
                raise ValueError(f"Contract is {c['status']}.")
            exp_dt = _parse_iso(c["expires_at"])
            contract_expired = bool(exp_dt and now_dt > exp_dt)
        if contract_expired:
            with self.db.connect() as conn:
                conn.execute("UPDATE bounty_contracts SET status = 'expired' WHERE contract_id = ? AND status = 'active'", (contract_id,))
            raise ValueError("Bounty contract has expired.")
        with self.db.connect() as conn:
            c = conn.execute("SELECT * FROM bounty_contracts WHERE contract_id = ?", (contract_id,)).fetchone()
            if not self.combat_verifier.verify(combat_evidence, hunter_user_id, c["target_user_id"], contract_id):
                raise PermissionError("Bounty settlement disabled or combat evidence could not be verified.")
            if conn.execute("SELECT 1 FROM bounty_contracts WHERE evidence_ref = ?", (combat_evidence,)).fetchone():
                raise ValueError("Combat evidence has already been used.")
            payout = int(c["offered_bounty"])
            if payout <= 0:
                raise ValueError("Invalid bounty payout.")
            self.db._apply_rewards_in_tx(
                conn,
                hunter_user_id,
                {"coins": payout},
                reason="bounty_claim",
                ref_id=contract_id,
                rep_delta=50,
                now=now,
            )
            conn.execute(
                "UPDATE bounty_contracts SET status = 'claimed', evidence_ref = ?, claimed_at = ? WHERE contract_id = ?",
                (combat_evidence, now, contract_id),
            )
            conn.execute(
                "UPDATE wanted_records SET wanted_level = 0, heat_points = 0, bounty_amount = 0, status = 'clean', updated_at = ? WHERE user_id = ?",
                (now, c["target_user_id"]),
            )
            resp = {
                "contract_id": contract_id,
                "hunter_user_id": hunter_user_id,
                "target_user_id": c["target_user_id"],
                "payout_coins": payout,
                "status": "claimed",
                "idempotent_replay": False,
            }
            conn.execute(
                """INSERT INTO bounty_claim_receipts (contract_id, hunter_user_id, target_user_id, payout_coins, evidence_ref, response_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (contract_id, hunter_user_id, c["target_user_id"], payout, combat_evidence, json.dumps(resp, sort_keys=True), now),
            )
        logger.info("bounty_claimed contract_id=%s hunter=%s payout=%s", contract_id, hunter_user_id, payout)
        return resp


def validate_phase52_integrity(db: Any) -> Dict[str, Any]:
    """Read-only validator for Phase 5.2 relational & leadership invariants."""
    violations: List[str] = []
    with db.connect() as conn:
        bad_leaders = conn.execute(
            """SELECT s.syndicate_id FROM syndicates s
               WHERE s.status = 'active' AND (
                 (SELECT COUNT(*) FROM syndicate_members m
                  WHERE m.syndicate_id = s.syndicate_id AND m.role = 'leader' AND m.status = 'active') <> 1
                 OR
                 (SELECT COUNT(*) FROM syndicate_members m
                  WHERE m.syndicate_id = s.syndicate_id AND m.role = 'leader' AND m.status = 'active' AND m.user_id = s.leader_id) <> 1
               )"""
        ).fetchall()
        for r in bad_leaders:
            violations.append(f"inconsistent_leader:{r['syndicate_id']}")

        orphan_checks = [
            ("orphaned_members", "SELECT COUNT(*) AS c FROM syndicate_members m WHERE NOT EXISTS (SELECT 1 FROM syndicates s WHERE s.syndicate_id = m.syndicate_id) OR NOT EXISTS (SELECT 1 FROM users u WHERE u.user_id = m.user_id)"),
            ("orphaned_invites", "SELECT COUNT(*) AS c FROM syndicate_invites i WHERE NOT EXISTS (SELECT 1 FROM syndicates s WHERE s.syndicate_id = i.syndicate_id) OR NOT EXISTS (SELECT 1 FROM users u WHERE u.user_id = i.target_user_id) OR NOT EXISTS (SELECT 1 FROM users u WHERE u.user_id = i.invited_by)"),
            ("orphaned_activity", "SELECT COUNT(*) AS c FROM syndicate_activity a WHERE NOT EXISTS (SELECT 1 FROM syndicates s WHERE s.syndicate_id = a.syndicate_id) OR NOT EXISTS (SELECT 1 FROM users u WHERE u.user_id = a.actor_user_id)"),
            ("orphaned_wanted", "SELECT COUNT(*) AS c FROM wanted_records w WHERE NOT EXISTS (SELECT 1 FROM users u WHERE u.user_id = w.user_id)"),
            ("orphaned_incidents", "SELECT COUNT(*) AS c FROM crime_incidents c WHERE NOT EXISTS (SELECT 1 FROM users u WHERE u.user_id = c.user_id)"),
            ("orphaned_contracts", "SELECT COUNT(*) AS c FROM bounty_contracts b WHERE NOT EXISTS (SELECT 1 FROM users u WHERE u.user_id = b.target_user_id) OR NOT EXISTS (SELECT 1 FROM users u WHERE u.user_id = b.hunter_user_id)"),
            ("orphaned_receipts", "SELECT COUNT(*) AS c FROM bounty_claim_receipts r WHERE NOT EXISTS (SELECT 1 FROM bounty_contracts b WHERE b.contract_id = r.contract_id) OR NOT EXISTS (SELECT 1 FROM users u WHERE u.user_id = r.hunter_user_id) OR NOT EXISTS (SELECT 1 FROM users u WHERE u.user_id = r.target_user_id)"),
            ("orphaned_events", "SELECT COUNT(*) AS c FROM gameplay_events e WHERE NOT EXISTS (SELECT 1 FROM users u WHERE u.user_id = e.user_id)"),
        ]
        for label, sql in orphan_checks:
            cnt = int(conn.execute(sql).fetchone()["c"])
            if cnt > 0:
                violations.append(f"{label}:{cnt}")
    return {"ok": len(violations) == 0, "violations": violations}
