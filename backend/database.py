import json
import os
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

CURRENCIES = ("coins", "scrap", "nitro_cores", "cipher_keys", "syndicate_chips", "blueprints")

# Partial-rights caps for ADMIN role (SUDO has unlimited rights)
ADMIN_GIFT_CAPS = {
    "coins": 1000,
    "scrap": 5,
    "nitro_cores": 3,
    "cipher_keys": 2,
    "syndicate_chips": 2,
    "blueprints": 1,
}

CRATE_TABLE = [
    {"id": "coins_pack", "label": "450 Gold Coins", "odds": 0.40, "rewards": {"coins": 450}},
    {"id": "scrap_pack", "label": "5 Alloy Scrap + 150 Coins", "odds": 0.25, "rewards": {"scrap": 5, "coins": 150}},
    {"id": "nitro_pack", "label": "2 Nitro Cores + 200 Coins", "odds": 0.18, "rewards": {"nitro_cores": 2, "coins": 200}},
    {"id": "chip_pack", "label": "2 Syndicate Chips", "odds": 0.12, "rewards": {"syndicate_chips": 2}},
    {"id": "blueprint_jackpot", "label": "1 Rare Blueprint + 500 Coins", "odds": 0.05, "rewards": {"blueprints": 1, "coins": 500}},
]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def utc_today_str() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _gen_referral_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "ROGUE-" + "".join(secrets.choice(alphabet) for _ in range(5))


from db_backend import get_table_columns, open_connection, parse_database_target


class Database:
    """Transactional SQLite / PostgreSQL repository."""

    def __init__(self, db_path: Optional[str] = None):
        target = db_path if db_path is not None else os.getenv("DATABASE_URL", "sqlite:///./redline_rogues.db")
        self.dialect, self.db_path = parse_database_target(target)
        self._target = target
        self.init_db()

    @contextmanager
    def connect(self):
        with open_connection(self._target) as conn:
            yield conn

    def init_db(self) -> None:
        schema_file = Path(__file__).parent / "schema.sql"
        schema_sql = schema_file.read_text(encoding="utf-8")
        if self.dialect == "postgres":
            schema_sql = schema_sql.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
        with self.connect() as conn:
            if self.dialect == "sqlite":
                conn._conn.executescript(schema_sql)
            else:
                statement = ""
                for line in schema_sql.splitlines(keepends=True):
                    statement += line
                    if sqlite3.complete_statement(statement):
                        if statement.strip():
                            conn.execute(statement)
                        statement = ""
                if statement.strip():
                    raise RuntimeError("Incomplete SQL statement in schema.sql.")
            # Forward migrations for older DBs
            user_cols = get_table_columns(conn, "users")
            for col_name, col_def in [
                ("equipped_weapon", "TEXT NOT NULL DEFAULT 'ghost_pistol'"),
                ("referral_code", "TEXT"),
                ("referred_by", "TEXT"),
                ("login_streak", "INT NOT NULL DEFAULT 0"),
                ("last_daily_claim", "TEXT"),
                ("role", "TEXT NOT NULL DEFAULT 'user'"),
                ("is_banned", "INT NOT NULL DEFAULT 0"),
                ("ban_reason", "TEXT"),
                ("is_shadowbanned", "INT NOT NULL DEFAULT 0"),
                ("muted_until", "TEXT"),
                ("warnings_count", "INT NOT NULL DEFAULT 0"),
                ("risk_score", "INT NOT NULL DEFAULT 0"),
                ("captcha_required", "INT NOT NULL DEFAULT 0"),
            ]:
                if col_name not in user_cols:
                    conn.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_def}")
            g_cols = get_table_columns(conn, "garage_upgrades")
            if "unlocked_weapons_json" not in g_cols:
                conn.execute('''ALTER TABLE garage_upgrades ADD COLUMN unlocked_weapons_json TEXT NOT NULL DEFAULT '["ghost_pistol"]' ''')

            now = utc_now_iso()
            defaults = {
                "ads_enabled": os.getenv("ADS_ENABLED", "false").lower() == "true",
                "shop_enabled": os.getenv("SHOP_ENABLED", "false").lower() == "true",
                "maintenance_mode": os.getenv("MAINTENANCE_MODE", "false").lower() == "true",
                "web_shop_methods": ["UPI", "PayPal"],
                "telegram_shop_methods": ["Telegram Stars (XTR)"],
                "play_shop_methods": ["Google Play Billing"],
                "min_dau_for_ads": 1000,
                "crate_odds": [{"label": c["label"], "odds_pct": int(round(c["odds"] * 100))} for c in CRATE_TABLE],
            }
            for k, v in defaults.items():
                conn.execute(
                    "INSERT INTO remote_config (key, value_json, updated_at) VALUES (?, ?, ?) ON CONFLICT (key) DO NOTHING",
                    (k, json.dumps(v), now),
                )
        # Ordered additive Phase 4 migration (SQLite or PostgreSQL).
        from cloud_save_sqlite import apply_sqlite_migrations
        apply_sqlite_migrations(self._target)

    def get_remote_config(self) -> Dict[str, Any]:
        with self.connect() as conn:
            rows = conn.execute("SELECT key, value_json FROM remote_config").fetchall()
            return {r["key"]: json.loads(r["value_json"]) for r in rows}

    def set_remote_config(self, key: str, value: Any) -> Dict[str, Any]:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO remote_config (key, value_json, updated_at) VALUES (?, ?, ?) ON CONFLICT (key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at",
                (key, json.dumps(value), utc_now_iso()),
            )
        return self.get_remote_config()

    # ---------------- Users & Identities ----------------
    def create_user(
        self,
        runner_name: str,
        provider: str,
        provider_user_id: str,
        password_hash: Optional[str] = None,
        home_city: str = "Mumbai, IN",
        country_code: str = "IN",
        referral_code_used: Optional[str] = None,
    ) -> Dict[str, Any]:
        user_id = str(uuid.uuid4())
        now = utc_now_iso()
        clean_name = (runner_name or "RogueRunner").strip()[:32] or "RogueRunner"
        my_ref = _gen_referral_code()
        with self.connect() as conn:
            referrer_id = None
            if referral_code_used:
                ref_row = conn.execute(
                    "SELECT user_id FROM users WHERE referral_code = ?",
                    (referral_code_used.strip().upper(),),
                ).fetchone()
                if ref_row:
                    referrer_id = ref_row["user_id"]

            conn.execute(
                """INSERT INTO users (
                    user_id, runner_name, home_city, country_code, referral_code, referred_by, created_at, last_seen_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (user_id, clean_name, home_city, country_code, my_ref, referrer_id, now, now),
            )
            conn.execute(
                """INSERT INTO auth_identities (
                    user_id, provider, provider_user_id, password_hash, linked_at
                ) VALUES (?, ?, ?, ?, ?)""",
                (user_id, provider, str(provider_user_id), password_hash, now),
            )
            conn.execute(
                "INSERT INTO garage_upgrades (user_id, updated_at) VALUES (?, ?)",
                (user_id, now),
            )
            conn.execute(
                """INSERT INTO wallet_ledger (user_id, currency, delta, balance_after, reason, ref_id, created_at)
                   VALUES (?, 'coins', 300, 300, 'starter_pack', 'init', ?)""",
                (user_id, now),
            )
            if referrer_id:
                conn.execute(
                    "INSERT INTO referrals (referrer_id, referred_id, is_verified_active, created_at) VALUES (?, ?, 0, ?) ON CONFLICT (referred_id) DO NOTHING",
                    (referrer_id, user_id, now),
                )
        return self.get_user_bundle(user_id)

    def find_identity(self, provider: str, provider_user_id: str) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM auth_identities WHERE provider = ? AND provider_user_id = ?",
                (provider, str(provider_user_id)),
            ).fetchone()
            return dict(row) if row else None

    def find_user_by_tg_or_query(self, query: str) -> Optional[Dict[str, Any]]:
        q = str(query).strip()
        ident = self.find_identity("telegram", q)
        if ident:
            return self.get_user_bundle(ident["user_id"])
        with self.connect() as conn:
            row = conn.execute(
                "SELECT user_id FROM users WHERE user_id = ? OR LOWER(runner_name) = LOWER(?) OR referral_code = UPPER(?)",
                (q, q, q),
            ).fetchone()
            if row:
                return self.get_user_bundle(row["user_id"])
        return None

    def link_identity(
        self, user_id: str, provider: str, provider_user_id: str, password_hash: Optional[str] = None
    ) -> bool:
        now = utc_now_iso()
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT user_id FROM auth_identities WHERE provider = ? AND provider_user_id = ?",
                (provider, str(provider_user_id)),
            ).fetchone()
            if existing:
                return existing["user_id"] == user_id
            conn.execute(
                """INSERT INTO auth_identities (user_id, provider, provider_user_id, password_hash, linked_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (user_id, provider, str(provider_user_id), password_hash, now),
            )
            return True

    def get_user_bundle(self, user_id: str) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            u = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
            if not u:
                return None
            u_dict = dict(u)
            if not u_dict.get("referral_code"):
                code = _gen_referral_code()
                conn.execute("UPDATE users SET referral_code = ? WHERE user_id = ?", (code, user_id))
                u_dict["referral_code"] = code

            g = conn.execute("SELECT * FROM garage_upgrades WHERE user_id = ?", (user_id,)).fetchone()
            prog = conn.execute(
                "SELECT chapter_id, stage_id, part_id, choice_id, score, completed_via, completed_at FROM stage_progress WHERE user_id = ? ORDER BY stage_id ASC, part_id ASC",
                (user_id,),
            ).fetchall()
            flags = conn.execute("SELECT flag_key, flag_value FROM user_flags WHERE user_id = ?", (user_id,)).fetchall()
            ids = conn.execute("SELECT provider, provider_user_id, linked_at FROM auth_identities WHERE user_id = ?", (user_id,)).fetchall()
            refs_total = conn.execute("SELECT COUNT(*) AS c FROM referrals WHERE referrer_id = ?", (user_id,)).fetchone()["c"]
            refs_verified = conn.execute("SELECT COUNT(*) AS c FROM referrals WHERE referrer_id = ? AND is_verified_active = 1", (user_id,)).fetchone()["c"]
            claimed_tiers = [r["tier"] for r in conn.execute("SELECT tier FROM referral_tier_claims WHERE user_id = ?", (user_id,)).fetchall()]
            recent_ledger = conn.execute(
                "SELECT currency, delta, balance_after, reason, created_at FROM wallet_ledger WHERE user_id = ? ORDER BY id DESC LIMIT 6",
                (user_id,),
            ).fetchall()

            conn.execute("UPDATE users SET last_seen_at = ? WHERE user_id = ?", (utc_now_iso(), user_id))
            garage_dict = dict(g) if g else {}
            if "unlocked_cars_json" in garage_dict:
                garage_dict["unlocked_cars"] = json.loads(garage_dict.pop("unlocked_cars_json"))
            if "unlocked_weapons_json" in garage_dict:
                garage_dict["unlocked_weapons"] = json.loads(garage_dict.pop("unlocked_weapons_json"))

            return {
                "user": u_dict,
                "garage": garage_dict,
                "completed_parts": [dict(r) for r in prog],
                "flags": {r["flag_key"]: r["flag_value"] for r in flags},
                "identities": [dict(r) for r in ids],
                "recent_ledger": [dict(r) for r in recent_ledger],
                "discoveries": [r["discovery_id"] for r in conn.execute("SELECT discovery_id FROM freeroam_discoveries WHERE user_id = ?", (user_id,)).fetchall()],
                "heist_clears": [dict(r) for r in conn.execute("SELECT heist_id, best_time_sec, clears_count FROM adventure_heist_clears WHERE user_id = ?", (user_id,)).fetchall()],
                "season_claims": [r["week"] for r in conn.execute("SELECT week FROM season_pass_claims WHERE user_id = ?", (user_id,)).fetchall()],
                "captured_districts": [r["district_id"] for r in conn.execute("SELECT district_id FROM district_captures WHERE user_id = ?", (user_id,)).fetchall()],
                "difficulty_clears": [dict(r) for r in conn.execute("SELECT chapter_id, stage_id, part_id, difficulty, best_score FROM difficulty_clears WHERE user_id = ?", (user_id,)).fetchall()],
                "endless_best": {
                    "endless_race": conn.execute("SELECT COALESCE(MAX(metric_value), 0) AS m FROM endless_runs WHERE user_id = ? AND mode_kind = 'endless_race'", (user_id,)).fetchone()["m"],
                    "endless_siege": conn.execute("SELECT COALESCE(MAX(metric_value), 0) AS m FROM endless_runs WHERE user_id = ? AND mode_kind = 'endless_siege'", (user_id,)).fetchone()["m"],
                },
                "referrals": {
                    "code": u_dict["referral_code"],
                    "total_invited": refs_total,
                    "verified_active": refs_verified,
                    "claimed_tiers": claimed_tiers,
                },
            }

    def update_profile(
        self,
        user_id: str,
        runner_name: Optional[str] = None,
        home_city: Optional[str] = None,
        car_color: Optional[str] = None,
    ) -> Dict[str, Any]:
        with self.connect() as conn:
            if runner_name:
                conn.execute("UPDATE users SET runner_name = ? WHERE user_id = ?", (runner_name.strip()[:32], user_id))
            if home_city:
                cc = home_city.split(",")[-1].strip()[:3].upper() if "," in home_city else "GLB"
                conn.execute("UPDATE users SET home_city = ?, country_code = ? WHERE user_id = ?", (home_city.strip()[:48], cc, user_id))
            if car_color and car_color.startswith("#") and len(car_color) == 7:
                conn.execute("UPDATE users SET car_color = ? WHERE user_id = ?", (car_color, user_id))
        return self.get_user_bundle(user_id)

    # ---------------- RBAC (Sudo / Admin / User) & Moderation ----------------
    def resolve_role(self, tg_id: str, env_sudo_ids: Set[str]) -> str:
        tg_s = str(tg_id)
        if tg_s in env_sudo_ids:
            return "sudo"
        ident = self.find_identity("telegram", tg_s)
        if not ident:
            return "user"
        with self.connect() as conn:
            row = conn.execute("SELECT role FROM users WHERE user_id = ?", (ident["user_id"],)).fetchone()
            return row["role"] if row and row["role"] in ("sudo", "admin", "user") else "user"

    def set_role_by_tg_id(self, target_tg_id: str, new_role: str, actor_tg_id: str) -> Dict[str, Any]:
        if new_role not in ("sudo", "admin", "user"):
            raise ValueError("Role must be sudo, admin, or user")
        ident = self.find_identity("telegram", str(target_tg_id))
        if not ident:
            raise ValueError(f"Telegram user {target_tg_id} has not started the bot yet.")
        with self.connect() as conn:
            conn.execute("UPDATE users SET role = ? WHERE user_id = ?", (new_role, ident["user_id"]))
        self.log_audit(actor_tg_id, "sudo", "set_role", str(target_tg_id), {"new_role": new_role})
        return self.get_user_bundle(ident["user_id"])

    def list_staff(self, env_sudo_ids: Set[str]) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """SELECT u.runner_name, u.role, a.provider_user_id AS tg_id
                   FROM users u
                   JOIN auth_identities a ON a.user_id = u.user_id AND a.provider = 'telegram'
                   WHERE u.role IN ('sudo', 'admin')"""
            ).fetchall()
            staff = [dict(r) for r in rows]
        seen = {s["tg_id"] for s in staff}
        for sid in sorted(env_sudo_ids):
            if sid and sid not in seen:
                staff.append({"runner_name": "ENV Owner", "role": "sudo", "tg_id": sid})
        return staff

    def ban_user(self, target_query: str, banned: bool, reason: str, actor_tg_id: str, actor_role: str) -> Dict[str, Any]:
        bundle = self.find_user_by_tg_or_query(target_query)
        if not bundle:
            raise ValueError("Target user not found.")
        if bundle["user"]["role"] == "sudo":
            raise ValueError("Cannot ban a Sudo owner.")
        uid = bundle["user"]["user_id"]
        with self.connect() as conn:
            conn.execute("UPDATE users SET is_banned = ?, ban_reason = ? WHERE user_id = ?", (1 if banned else 0, reason if banned else None, uid))
        self.log_audit(actor_tg_id, actor_role, "ban" if banned else "unban", target_query, {"reason": reason})
        return self.get_user_bundle(uid)

    def shadowban_user(self, target_query: str, shadow: bool, actor_tg_id: str) -> Dict[str, Any]:
        bundle = self.find_user_by_tg_or_query(target_query)
        if not bundle:
            raise ValueError("Target user not found.")
        uid = bundle["user"]["user_id"]
        with self.connect() as conn:
            conn.execute("UPDATE users SET is_shadowbanned = ? WHERE user_id = ?", (1 if shadow else 0, uid))
        self.log_audit(actor_tg_id, "sudo", "shadowban" if shadow else "unshadowban", target_query, {})
        return self.get_user_bundle(uid)

    def mute_user(self, target_query: str, hours: int, actor_tg_id: str, actor_role: str) -> Dict[str, Any]:
        bundle = self.find_user_by_tg_or_query(target_query)
        if not bundle:
            raise ValueError("Target user not found.")
        if bundle["user"]["role"] == "sudo":
            raise ValueError("Cannot mute a Sudo owner.")
        uid = bundle["user"]["user_id"]
        until = (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat() if hours > 0 else None
        with self.connect() as conn:
            conn.execute("UPDATE users SET muted_until = ? WHERE user_id = ?", (until, uid))
        self.log_audit(actor_tg_id, actor_role, "mute" if hours > 0 else "unmute", target_query, {"hours": hours})
        return self.get_user_bundle(uid)

    def warn_user(self, target_query: str, reason: str, actor_tg_id: str, actor_role: str) -> Dict[str, Any]:
        bundle = self.find_user_by_tg_or_query(target_query)
        if not bundle:
            raise ValueError("Target user not found.")
        uid = bundle["user"]["user_id"]
        with self.connect() as conn:
            conn.execute("UPDATE users SET warnings_count = warnings_count + 1 WHERE user_id = ?", (uid,))
        self.log_audit(actor_tg_id, actor_role, "warn", target_query, {"reason": reason})
        return self.get_user_bundle(uid)

    def staff_adjust_currency(
        self, target_query: str, currency: str, delta: int, actor_tg_id: str, actor_role: str, reason: str = "staff_grant"
    ) -> Dict[str, Any]:
        cur = currency.strip().lower()
        if cur not in CURRENCIES:
            raise ValueError(f"Invalid currency. Choose one of: {', '.join(CURRENCIES)}")
        if actor_role == "admin":
            if delta <= 0:
                raise ValueError("Admins have partial rights and cannot deduct currencies (Sudo only).")
            cap = ADMIN_GIFT_CAPS.get(cur, 1)
            if delta > cap:
                raise ValueError(f"Admin gift cap for {cur} is {cap} per command (Sudo has unlimited rights).")
        elif actor_role != "sudo":
            raise ValueError("Unauthorized role.")

        bundle = self.find_user_by_tg_or_query(target_query)
        if not bundle:
            raise ValueError("Target user not found.")
        uid = bundle["user"]["user_id"]
        applied = self.apply_rewards(uid, {cur: delta}, reason=reason, ref_id=f"by_{actor_tg_id}")
        self.log_audit(actor_tg_id, actor_role, "adjust_currency", target_query, {"currency": cur, "delta": delta, "reason": reason})
        return {"applied": applied, "bundle": self.get_user_bundle(uid)}

    def sudo_set_stage_progress(self, target_query: str, stage_id: int, up_to_part: int, actor_tg_id: str) -> Dict[str, Any]:
        bundle = self.find_user_by_tg_or_query(target_query)
        if not bundle:
            raise ValueError("Target user not found.")
        uid = bundle["user"]["user_id"]
        now = utc_now_iso()
        with self.connect() as conn:
            # Mark all parts in prior stages and up_to_part in current stage complete
            stage_totals = {1: 60, 2: 65, 3: 60, 4: 60, 5: 60}
            for prev_st in range(1, stage_id):
                for p in range(1, stage_totals.get(prev_st, 60) + 1):
                    conn.execute(
                        "INSERT INTO stage_progress (user_id, chapter_id, stage_id, part_id, choice_id, score, completed_via, completed_at) VALUES (?, 1, ?, ?, 'a', 100, 'sudo', ?) ON CONFLICT (user_id, chapter_id, stage_id, part_id) DO NOTHING",
                        (uid, prev_st, p, now),
                    )
            for p in range(1, up_to_part + 1):
                conn.execute(
                    "INSERT INTO stage_progress (user_id, chapter_id, stage_id, part_id, choice_id, score, completed_via, completed_at) VALUES (?, 1, ?, ?, 'a', 100, 'sudo', ?) ON CONFLICT (user_id, chapter_id, stage_id, part_id) DO NOTHING",
                    (uid, stage_id, p, now),
                )
        self.log_audit(actor_tg_id, "sudo", "set_stage_progress", target_query, {"stage_id": stage_id, "up_to_part": up_to_part})
        return self.get_user_bundle(uid)

    def log_audit(self, actor_tg_id: str, actor_role: str, action: str, target_info: str, details: Dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO admin_audit_log (actor_tg_id, actor_role, action, target_info, details_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (str(actor_tg_id), actor_role, action, target_info, json.dumps(details), utc_now_iso()),
            )

    def get_audit_logs(self, limit: int = 12) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM admin_audit_log ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def list_all_telegram_ids(self) -> List[int]:
        with self.connect() as conn:
            rows = conn.execute(
                """SELECT a.provider_user_id
                   FROM auth_identities a
                   JOIN users u ON u.user_id = a.user_id
                   WHERE a.provider = 'telegram' AND u.is_banned = 0"""
            ).fetchall()
            out = []
            for r in rows:
                try:
                    out.append(int(r["provider_user_id"]))
                except ValueError:
                    pass
            return out

    def get_global_stats(self) -> Dict[str, Any]:
        cutoff_24h = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        with self.connect() as conn:
            total_users = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
            dau_24h = conn.execute("SELECT COUNT(*) AS c FROM users WHERE last_seen_at >= ?", (cutoff_24h,)).fetchone()["c"]
            banned = conn.execute("SELECT COUNT(*) AS c FROM users WHERE is_banned = 1").fetchone()["c"]
            parts_done = conn.execute("SELECT COUNT(*) AS c FROM stage_progress").fetchone()["c"]
            econ = conn.execute(
                "SELECT COALESCE(SUM(coins),0) AS coins, COALESCE(SUM(blueprints),0) AS blueprints, COALESCE(SUM(syndicate_chips),0) AS chips FROM users"
            ).fetchone()
            cfg = self.get_remote_config()
            return {
                "total_users": total_users,
                "dau_24h": dau_24h,
                "banned_users": banned,
                "total_parts_cleared": parts_done,
                "total_coins": int(econ["coins"]),
                "total_blueprints": int(econ["blueprints"]),
                "total_chips": int(econ["chips"]),
                "ads_enabled": cfg.get("ads_enabled", False),
                "shop_enabled": cfg.get("shop_enabled", False),
                "maintenance_mode": cfg.get("maintenance_mode", False),
            }

    # ---------------- Double-Entry Wallet ----------------
    def _apply_rewards_in_tx(
        self,
        conn: Any,
        user_id: str,
        deltas: Dict[str, int],
        reason: str,
        ref_id: str = "",
        rep_delta: int = 0,
        now: Optional[str] = None,
    ) -> Dict[str, int]:
        ts = now or utc_now_iso()
        applied: Dict[str, int] = {}
        u = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if not u:
            raise ValueError("User not found")
        for cur, amount in deltas.items():
            if cur not in CURRENCIES or not amount:
                continue
            if int(u[cur]) + int(amount) < 0:
                raise ValueError(f"Insufficient {cur}")
        for cur, amount in deltas.items():
            if cur not in CURRENCIES or not amount:
                continue
            new_val = int(u[cur]) + int(amount)
            conn.execute(f"UPDATE users SET {cur} = ? WHERE user_id = ?", (new_val, user_id))
            conn.execute(
                """INSERT INTO wallet_ledger (user_id, currency, delta, balance_after, reason, ref_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (user_id, cur, int(amount), new_val, reason, ref_id, ts),
            )
            applied[cur] = int(amount)
        if rep_delta:
            conn.execute("UPDATE users SET rep_points = rep_points + ? WHERE user_id = ?", (int(rep_delta), user_id))
        return applied

    def apply_rewards(
        self,
        user_id: str,
        deltas: Dict[str, int],
        reason: str,
        ref_id: str = "",
        rep_delta: int = 0,
    ) -> Dict[str, int]:
        with self.connect() as conn:
            return self._apply_rewards_in_tx(conn, user_id, deltas, reason, ref_id, rep_delta)

    # ---------------- Campaign Progress & Referral Verification ----------------
    def get_completion_receipt(self, nonce: str, user_id: str, stage_id: int, part_id: int) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            rec = conn.execute(
                "SELECT response_json FROM completion_receipts WHERE nonce = ? AND user_id = ? AND stage_id = ? AND part_id = ?",
                (nonce, user_id, stage_id, part_id),
            ).fetchone()
        if not rec:
            return None
        stored = json.loads(rec["response_json"])
        stored["idempotent_replay"] = True
        stored.setdefault("choice_id", None)
        stored.setdefault("outcome", None)
        stored.setdefault("flag_set", None)
        stored["bundle"] = self.get_user_bundle(user_id)
        return stored

    def record_part_completion(
        self,
        user_id: str,
        chapter_id: int,
        stage_id: int,
        part_id: int,
        rewards: Dict[str, int],
        choice_id: Optional[str] = None,
        flag_key: Optional[str] = None,
        score: int = 0,
        completed_via: str = "web",
        rep_multiplier: float = 1.0,
        difficulty: str = "standard",
        reward_multiplier: float = 1.0,
        nonce_info: Optional[Dict[str, Any]] = None,
        outcome: Optional[str] = None,
    ) -> Dict[str, Any]:
        now = utc_now_iso()
        diff_clean = difficulty if difficulty in ("standard", "blacklist", "sovereign") else "standard"
        with self.connect() as conn:
            if nonce_info is not None:
                nonce = str(nonce_info["nonce"])
                if conn.execute("SELECT 1 FROM run_nonces WHERE nonce = ?", (nonce,)).fetchone():
                    rec = conn.execute(
                        "SELECT response_json FROM completion_receipts WHERE nonce = ? AND user_id = ? AND stage_id = ? AND part_id = ?",
                        (nonce, user_id, int(nonce_info["stage_id"]), int(nonce_info["part_id"])),
                    ).fetchone()
                    if rec:
                        stored = json.loads(rec["response_json"])
                        stored["idempotent_replay"] = True
                        stored.setdefault("choice_id", None)
                        stored.setdefault("outcome", None)
                        stored.setdefault("flag_set", None)
                        stored["bundle"] = self.get_user_bundle(user_id)
                        return stored
                    raise ValueError("RUN_NONCE_ALREADY_USED")
                conn.execute(
                    "INSERT INTO run_nonces (nonce, user_id, stage_id, part_id, used_at) VALUES (?, ?, ?, ?, ?)",
                    (nonce, user_id, int(nonce_info["stage_id"]), int(nonce_info["part_id"]), now),
                )

            existing = conn.execute(
                "SELECT 1 FROM stage_progress WHERE user_id = ? AND chapter_id = ? AND stage_id = ? AND part_id = ?",
                (user_id, chapter_id, stage_id, part_id),
            ).fetchone()
            first_clear = existing is None
            if first_clear:
                conn.execute(
                    """INSERT INTO stage_progress (user_id, chapter_id, stage_id, part_id, choice_id, score, completed_via, completed_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (user_id, chapter_id, stage_id, part_id, choice_id, score, completed_via, now),
                )
            else:
                conn.execute(
                    """UPDATE stage_progress SET score = MAX(score, ?), completed_at = ?
                       WHERE user_id = ? AND chapter_id = ? AND stage_id = ? AND part_id = ?""",
                    (score, now, user_id, chapter_id, stage_id, part_id),
                )
            if flag_key:
                conn.execute(
                    "INSERT INTO user_flags (user_id, flag_key, flag_value, created_at) VALUES (?, ?, '1', ?) ON CONFLICT (user_id, flag_key) DO UPDATE SET flag_value=excluded.flag_value, created_at=excluded.created_at",
                    (user_id, flag_key, now),
                )
            total_done = conn.execute("SELECT COUNT(*) AS c FROM stage_progress WHERE user_id = ?", (user_id,)).fetchone()["c"]
            if total_done >= 3:
                conn.execute(
                    "UPDATE referrals SET is_verified_active = 1, verified_at = COALESCE(verified_at, ?) WHERE referred_id = ? AND is_verified_active = 0",
                    (now, user_id),
                )

            diff_ex = conn.execute(
                "SELECT 1 FROM difficulty_clears WHERE user_id = ? AND chapter_id = ? AND stage_id = ? AND part_id = ? AND difficulty = ?",
                (user_id, chapter_id, stage_id, part_id, diff_clean),
            ).fetchone()
            first_diff_clear = diff_ex is None
            if first_diff_clear:
                conn.execute(
                    "INSERT INTO difficulty_clears (user_id, chapter_id, stage_id, part_id, difficulty, best_score, completed_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (user_id, chapter_id, stage_id, part_id, diff_clean, score, now),
                )
            else:
                conn.execute(
                    "UPDATE difficulty_clears SET best_score = MAX(best_score, ?), completed_at = ? WHERE user_id = ? AND chapter_id = ? AND stage_id = ? AND part_id = ? AND difficulty = ?",
                    (score, now, user_id, chapter_id, stage_id, part_id, diff_clean),
                )

            if first_clear or first_diff_clear:
                payout = {k: max(1, int(round(v * reward_multiplier))) for k, v in rewards.items() if v}
            else:
                payout = {"coins": max(35, int(rewards.get("coins", 100) * 0.25 * reward_multiplier))}
            base_rep = 120 if ((first_clear or first_diff_clear) and stage_id == 2) else (100 if (first_clear or first_diff_clear) else 15)
            rep_gain = int(round(base_rep * rep_multiplier))
            applied = self._apply_rewards_in_tx(
                conn,
                user_id,
                payout,
                reason="stage_part_first_clear" if first_clear else "stage_part_replay",
                ref_id=f"ch{chapter_id}_st{stage_id}_p{part_id}",
                rep_delta=rep_gain,
                now=now,
            )
            receipt_payload = {
                "first_clear": first_clear,
                "awarded": applied,
                "rep_gained": rep_gain,
                "choice_id": choice_id,
                "outcome": outcome,
                "flag_set": flag_key,
            }
            if nonce_info is not None:
                conn.execute(
                    """INSERT INTO completion_receipts (nonce, user_id, stage_id, part_id, response_json, created_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (
                        str(nonce_info["nonce"]),
                        user_id,
                        int(nonce_info["stage_id"]),
                        int(nonce_info["part_id"]),
                        json.dumps(receipt_payload, sort_keys=True),
                        now,
                    ),
                )
                conn.execute(
                    """INSERT INTO gameplay_events (event_id, user_id, event_type, source_ref, created_at)
                       VALUES (?, ?, 'campaign_clear', ?, ?)""",
                    (str(nonce_info["nonce"]), user_id, f"ch{chapter_id}_st{stage_id}_p{part_id}", now),
                )
        receipt_payload["bundle"] = self.get_user_bundle(user_id)
        return receipt_payload

    # ---------------- Garage, Cars, Weapons ----------------
    def upgrade_garage_stat(self, user_id: str, stat: str) -> Dict[str, Any]:
        valid = {
            "engine": ("engine_lv", "nitro_cores"),
            "nitro": ("nitro_lv", "nitro_cores"),
            "armor": ("armor_lv", "scrap"),
            "tires": ("tires_lv", "scrap"),
            "scope": ("scope_lv", "cipher_keys"),
        }
        if stat not in valid:
            raise ValueError("Invalid upgrade stat")
        col, rare_cur = valid[stat]
        with self.connect() as conn:
            g = conn.execute("SELECT * FROM garage_upgrades WHERE user_id = ?", (user_id,)).fetchone()
            u = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
            if not g or not u:
                raise ValueError("User not found")
            cur_lv = int(g[col])
            if cur_lv >= 50:
                raise ValueError("Stat already at max level 50")
            coin_cost = (200 * cur_lv * cur_lv) if cur_lv <= 10 else (20000 + (cur_lv - 10) * 4200)
            rare_cost = (cur_lv if cur_lv >= 2 else 1) if cur_lv <= 10 else (10 + (cur_lv - 10) // 2)
            if int(u["coins"]) < coin_cost:
                raise ValueError(f"Need {coin_cost} Coins")
            if int(u[rare_cur]) < rare_cost:
                raise ValueError(f"Need {rare_cost} {rare_cur}")
            now = utc_now_iso()
            new_coins = int(u["coins"]) - coin_cost
            new_rare = int(u[rare_cur]) - rare_cost
            if rare_cur not in CURRENCIES or not str(col).isidentifier():
                raise ValueError("Invalid upgrade column")
            conn.execute(f"UPDATE users SET coins = ?, {rare_cur} = ? WHERE user_id = ?", (new_coins, new_rare, user_id))
            conn.execute(f"UPDATE garage_upgrades SET {col} = ?, updated_at = ? WHERE user_id = ?", (cur_lv + 1, now, user_id))
            conn.execute(
                "INSERT INTO wallet_ledger (user_id, currency, delta, balance_after, reason, ref_id, created_at) VALUES (?, 'coins', ?, ?, 'garage_upgrade', ?, ?)",
                (user_id, -coin_cost, new_coins, f"{stat}_lv{cur_lv+1}", now),
            )
            conn.execute(
                "INSERT INTO wallet_ledger (user_id, currency, delta, balance_after, reason, ref_id, created_at) VALUES (?, ?, ?, ?, 'garage_upgrade', ?, ?)",
                (user_id, rare_cur, -rare_cost, new_rare, f"{stat}_lv{cur_lv+1}", now),
            )
        return {"stat": stat, "new_level": cur_lv + 1, "bundle": self.get_user_bundle(user_id)}

    def unlock_or_equip_car(self, user_id: str, car_spec: Dict[str, Any], action: str = "unlock") -> Dict[str, Any]:
        car_id = car_spec["car_id"]
        bundle = self.get_user_bundle(user_id)
        if not bundle:
            raise ValueError("User not found")
        unlocked = list(bundle["garage"].get("unlocked_cars", ["kestrel_gt"]))
        if action == "equip":
            if car_id not in unlocked:
                raise ValueError("Car not unlocked yet")
            with self.connect() as conn:
                conn.execute("UPDATE users SET equipped_car = ?, car_color = ? WHERE user_id = ?", (car_id, car_spec["default_color"], user_id))
            return {"equipped_car": car_id, "bundle": self.get_user_bundle(user_id)}
        if car_id in unlocked:
            return self.unlock_or_equip_car(user_id, car_spec, action="equip")
        deltas = {k: -int(v) for k, v in car_spec.get("cost", {}).items() if v}
        self.apply_rewards(user_id, deltas, reason="unlock_car", ref_id=car_id)
        unlocked.append(car_id)
        with self.connect() as conn:
            conn.execute("UPDATE garage_upgrades SET unlocked_cars_json = ?, updated_at = ? WHERE user_id = ?", (json.dumps(unlocked), utc_now_iso(), user_id))
            conn.execute("UPDATE users SET equipped_car = ?, car_color = ? WHERE user_id = ?", (car_id, car_spec["default_color"], user_id))
        return {"unlocked_car": car_id, "equipped_car": car_id, "bundle": self.get_user_bundle(user_id)}

    def unlock_or_equip_weapon(self, user_id: str, weapon_spec: Dict[str, Any], action: str = "unlock") -> Dict[str, Any]:
        wid = weapon_spec["weapon_id"]
        bundle = self.get_user_bundle(user_id)
        if not bundle:
            raise ValueError("User not found")
        unlocked = list(bundle["garage"].get("unlocked_weapons", ["ghost_pistol"]))
        if action == "equip":
            if wid not in unlocked:
                raise ValueError("Weapon not unlocked yet")
            with self.connect() as conn:
                conn.execute("UPDATE users SET equipped_weapon = ? WHERE user_id = ?", (wid, user_id))
            return {"equipped_weapon": wid, "bundle": self.get_user_bundle(user_id)}
        if wid in unlocked:
            return self.unlock_or_equip_weapon(user_id, weapon_spec, action="equip")
        deltas = {k: -int(v) for k, v in weapon_spec.get("cost", {}).items() if v}
        self.apply_rewards(user_id, deltas, reason="unlock_weapon", ref_id=wid)
        unlocked.append(wid)
        with self.connect() as conn:
            conn.execute("UPDATE garage_upgrades SET unlocked_weapons_json = ?, updated_at = ? WHERE user_id = ?", (json.dumps(unlocked), utc_now_iso(), user_id))
            conn.execute("UPDATE users SET equipped_weapon = ? WHERE user_id = ?", (wid, user_id))
        return {"unlocked_weapon": wid, "equipped_weapon": wid, "bundle": self.get_user_bundle(user_id)}

    # ---------------- Daily Check-In, Referrals, Jugaad, Crates ----------------
    def claim_daily_streak(self, user_id: str, streak_table: List[Dict[str, Any]], today_override: Optional[str] = None) -> Dict[str, Any]:
        today = today_override or utc_today_str()
        today_dt = datetime.fromisoformat(today).date()
        yesterday = (today_dt - timedelta(days=1)).isoformat()
        with self.connect() as conn:
            u = conn.execute("SELECT login_streak, last_daily_claim FROM users WHERE user_id = ?", (user_id,)).fetchone()
            if not u:
                raise ValueError("User not found")
            if u["last_daily_claim"] == today:
                raise ValueError("Daily check-in already claimed today! Come back tomorrow.")
            new_streak = (int(u["login_streak"]) + 1) if u["last_daily_claim"] == yesterday else 1
            if new_streak > len(streak_table):
                new_streak = 1
            conn.execute("UPDATE users SET login_streak = ?, last_daily_claim = ? WHERE user_id = ?", (new_streak, today, user_id))
        reward_entry = streak_table[new_streak - 1]
        applied = self.apply_rewards(user_id, reward_entry["rewards"], reason="daily_checkin", ref_id=f"day_{new_streak}", rep_delta=75)
        return {"day": new_streak, "label": reward_entry["label"], "awarded": applied, "bundle": self.get_user_bundle(user_id)}

    def bind_referral_code(self, user_id: str, ref_code: str) -> Dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            u = conn.execute("SELECT referred_by, referral_code FROM users WHERE user_id = ?", (user_id,)).fetchone()
            if not u:
                raise ValueError("User not found")
            if u["referred_by"]:
                raise ValueError("You have already linked a crew invite code.")
            if u["referral_code"] == ref_code.strip().upper():
                raise ValueError("Cannot use your own referral code.")
            ref = conn.execute("SELECT user_id, runner_name FROM users WHERE referral_code = ?", (ref_code.strip().upper(),)).fetchone()
            if not ref:
                raise ValueError("Unknown crew invite code.")
            conn.execute("UPDATE users SET referred_by = ? WHERE user_id = ?", (ref["user_id"], user_id))
            total_done = conn.execute("SELECT COUNT(*) AS c FROM stage_progress WHERE user_id = ?", (user_id,)).fetchone()["c"]
            verified = 1 if total_done >= 3 else 0
            conn.execute(
                "INSERT INTO referrals (referrer_id, referred_id, is_verified_active, created_at, verified_at) VALUES (?, ?, ?, ?, ?) ON CONFLICT (referred_id) DO NOTHING",
                (ref["user_id"], user_id, verified, now, now if verified else None),
            )
        applied = self.apply_rewards(user_id, {"coins": 200, "scrap": 2}, reason="referral_welcome", ref_id=ref_code)
        return {"linked_to": ref["runner_name"], "awarded": applied, "bundle": self.get_user_bundle(user_id)}

    def claim_referral_tier(self, user_id: str, tier_spec: Dict[str, Any]) -> Dict[str, Any]:
        tier = int(tier_spec["tier"])
        needed = int(tier_spec["friends_required"])
        with self.connect() as conn:
            verified = conn.execute("SELECT COUNT(*) AS c FROM referrals WHERE referrer_id = ? AND is_verified_active = 1", (user_id,)).fetchone()["c"]
            if verified < needed:
                raise ValueError(f"Need {needed} verified active friends (have {verified}; friends verify after clearing 3 parts).")
            already = conn.execute("SELECT 1 FROM referral_tier_claims WHERE user_id = ? AND tier = ?", (user_id, tier)).fetchone()
            if already:
                raise ValueError(f"Tier {tier} already claimed.")
            conn.execute("INSERT INTO referral_tier_claims (user_id, tier, claimed_at) VALUES (?, ?, ?)", (user_id, tier, utc_now_iso()))
        applied = self.apply_rewards(user_id, tier_spec["rewards"], reason="referral_tier", ref_id=f"tier_{tier}", rep_delta=250)
        return {"tier": tier, "awarded": applied, "bundle": self.get_user_bundle(user_id)}

    def buy_jugaad_boost(self, user_id: str) -> Dict[str, Any]:
        applied = self.apply_rewards(user_id, {"coins": -100}, reason="jugaad_plan_b_boost", ref_id="1run")
        return {"boost_active": True, "cost": applied, "bundle": self.get_user_bundle(user_id)}

    def open_contraband_crate(self, user_id: str, rng_roll: float) -> Dict[str, Any]:
        self.apply_rewards(user_id, {"cipher_keys": -1}, reason="open_contraband_crate", ref_id="crate")
        acc = 0.0
        chosen = CRATE_TABLE[-1]
        for entry in CRATE_TABLE:
            acc += entry["odds"]
            if rng_roll <= acc:
                chosen = entry
                break
        applied = self.apply_rewards(user_id, chosen["rewards"], reason="crate_reward", ref_id=chosen["id"])
        return {
            "reward_id": chosen["id"], "reward_label": chosen["label"],
            "awarded": applied, "odds_pct": int(round(chosen["odds"] * 100)),
            "bundle": self.get_user_bundle(user_id),
        }

    def save_transfer_code(self, user_id: str, code: str, expires_at: str) -> None:
        with self.connect() as conn:
            conn.execute("INSERT INTO transfer_codes (code, user_id, expires_at, used_at) VALUES (?, ?, ?, NULL) ON CONFLICT (code) DO UPDATE SET user_id=excluded.user_id, expires_at=excluded.expires_at, used_at=NULL", (code, user_id, expires_at))

    def redeem_transfer_code(self, code: str) -> Optional[str]:
        now = utc_now_iso()
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM transfer_codes WHERE code = ?", (code.upper().strip(),)).fetchone()
            if not row or row["used_at"] is not None or row["expires_at"] < now:
                return None
            conn.execute("UPDATE transfer_codes SET used_at = ? WHERE code = ?", (now, row["code"]))
            return row["user_id"]

    def record_monetag_reward(self, ymid: str, user_id: str, placement: str, reward_event_type: str, event_type: str, zone_id: str) -> Dict[str, Any]:
        if reward_event_type != "valued":
            return {"credited": False, "reason": "non_valued_event"}
        now = utc_now_iso()
        with self.connect() as conn:
            if conn.execute("SELECT 1 FROM ad_reward_logs WHERE ymid = ?", (ymid,)).fetchone():
                return {"credited": False, "reason": "duplicate_ymid"}
            conn.execute(
                "INSERT INTO ad_reward_logs (ymid, user_id, provider, placement, reward_event_type, event_type, zone_id, granted, created_at) VALUES (?, ?, 'monetag', ?, ?, ?, ?, 1, ?)",
                (ymid, user_id, placement, reward_event_type, event_type, zone_id, now),
            )
        payout = {"coins": 250, "nitro_cores": 1} if placement == "bonus_crate" else {"coins": 200}
        self.apply_rewards(user_id, payout, reason="monetag_rewarded_ad", ref_id=ymid)
        return {"credited": True, "awarded": payout}

    def get_leaderboard(self, limit: int = 20) -> Dict[str, List[Dict[str, Any]]]:
        with self.connect() as conn:
            players = conn.execute(
                """SELECT runner_name, home_city, country_code, rep_points, equipped_car
                   FROM users
                   WHERE is_banned = 0 AND is_shadowbanned = 0
                   ORDER BY rep_points DESC LIMIT ?""",
                (limit,),
            ).fetchall()
            cities = conn.execute(
                """SELECT home_city, country_code, COUNT(*) AS active_runners,
                          SUM(rep_points) AS total_rep,
                          CAST(ROUND(AVG(rep_points)) AS INT) AS avg_rep
                   FROM users
                   WHERE is_banned = 0 AND is_shadowbanned = 0
                   GROUP BY home_city, country_code
                   ORDER BY avg_rep DESC, total_rep DESC
                   LIMIT 12"""
            ).fetchall()
            return {"players": [dict(r) for r in players], "cities": [dict(r) for r in cities]}

    # ---------------- Anti-Autoscript / Visual CAPTCHA State ----------------
    def consume_run_nonce(self, nonce: str, user_id: str, stage_id: int, part_id: int) -> bool:
        with self.connect() as conn:
            if conn.execute("SELECT 1 FROM run_nonces WHERE nonce = ?", (nonce,)).fetchone():
                return False
            conn.execute(
                "INSERT INTO run_nonces (nonce, user_id, stage_id, part_id, used_at) VALUES (?, ?, ?, ?, ?)",
                (nonce, user_id, stage_id, part_id, utc_now_iso()),
            )
            return True

    def record_antibot_event(self, user_id: str, event_type: str, risk_delta: int, details: str = "") -> Dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO antibot_events (user_id, event_type, risk_delta, details, created_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, event_type, int(risk_delta), details[:240], now),
            )
            conn.execute(
                "UPDATE users SET risk_score = MAX(0, risk_score + ?) WHERE user_id = ?",
                (int(risk_delta), user_id),
            )
            row = conn.execute("SELECT risk_score, captcha_required FROM users WHERE user_id = ?", (user_id,)).fetchone()
            req = 1 if (row and row["risk_score"] >= 30) else (row["captcha_required"] if row else 0)
            if req:
                conn.execute("UPDATE users SET captcha_required = 1 WHERE user_id = ?", (user_id,))
            return {"risk_score": row["risk_score"] if row else 0, "captcha_required": bool(req)}

    def set_captcha_required(self, target_query: str, required: bool, actor_tg_id: str = "system") -> Dict[str, Any]:
        b = self.find_user_by_tg_or_query(target_query)
        if not b:
            raise ValueError("Target user not found.")
        uid = b["user"]["user_id"]
        with self.connect() as conn:
            conn.execute("UPDATE users SET captcha_required = ? WHERE user_id = ?", (1 if required else 0, uid))
        if actor_tg_id != "system":
            self.log_audit(actor_tg_id, "sudo", "force_captcha", target_query, {"required": required})
        return self.get_user_bundle(uid)

    def save_captcha_challenge(self, user_id: str, challenge_id: str, answer: str, options: List[str], ttl_sec: int = 90) -> None:
        now = utc_now_iso()
        exp = (datetime.now(timezone.utc) + timedelta(seconds=ttl_sec)).isoformat()
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO antibot_challenges (challenge_id, user_id, answer, options_json, attempts, solved, expires_at, created_at) VALUES (?, ?, ?, ?, 0, 0, ?, ?) ON CONFLICT (challenge_id) DO UPDATE SET user_id=excluded.user_id, answer=excluded.answer, options_json=excluded.options_json, attempts=0, solved=0, expires_at=excluded.expires_at, created_at=excluded.created_at",
                (challenge_id, user_id, answer.upper(), json.dumps(options), exp, now),
            )

    def verify_captcha_challenge(self, user_id: str, challenge_id: str, guess: str) -> Dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM antibot_challenges WHERE challenge_id = ? AND user_id = ?",
                (challenge_id, user_id),
            ).fetchone()
            if not row:
                return {"verified": False, "reason": "Challenge not found."}
            if row["solved"]:
                return {"verified": True, "reason": "Already verified."}
            if row["expires_at"] < now:
                return {"verified": False, "reason": "Challenge expired (90s limit). Request a fresh plate."}
            if row["attempts"] >= 2:
                return {"verified": False, "reason": "Max attempts reached. Request a fresh plate."}
            clean_guess = guess.strip().upper()
            if clean_guess == row["answer"]:
                conn.execute("UPDATE antibot_challenges SET solved = 1, attempts = attempts + 1 WHERE challenge_id = ?", (challenge_id,))
                conn.execute("UPDATE users SET captcha_required = 0, risk_score = MAX(0, risk_score - 35) WHERE user_id = ?", (user_id,))
                conn.execute(
                    "INSERT INTO antibot_events (user_id, event_type, risk_delta, details, created_at) VALUES (?, 'captcha_passed', -35, ?, ?)",
                    (user_id, challenge_id, now),
                )
                return {"verified": True, "reason": "Human verified! Security lock cleared."}
            else:
                conn.execute("UPDATE antibot_challenges SET attempts = attempts + 1 WHERE challenge_id = ?", (challenge_id,))
                conn.execute("UPDATE users SET risk_score = risk_score + 15, captcha_required = 1 WHERE user_id = ?", (user_id,))
                conn.execute(
                    "INSERT INTO antibot_events (user_id, event_type, risk_delta, details, created_at) VALUES (?, 'captcha_failed', 15, ?, ?)",
                    (user_id, f"guessed={clean_guess}", now),
                )
                rem = 2 - (row["attempts"] + 1)
                return {"verified": False, "reason": f"Wrong code ({rem} attempt(s) left)."}

    def get_antibot_logs(self, limit: int = 15) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """SELECT e.*, u.runner_name
                   FROM antibot_events e
                   LEFT JOIN users u ON u.user_id = e.user_id
                   ORDER BY e.id DESC LIMIT ?""",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ---------------- Open-City Free-Roam Discoveries (Stashes & Stunts) ----------------
    def record_freeroam_discovery(self, user_id: str, discovery_id: str, kind: str, rewards: Dict[str, int]) -> Dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT 1 FROM freeroam_discoveries WHERE user_id = ? AND discovery_id = ?",
                (user_id, discovery_id),
            ).fetchone()
            if existing:
                return {"first_time": False, "awarded": {}, "bundle": self.get_user_bundle(user_id)}
            conn.execute(
                "INSERT INTO freeroam_discoveries (user_id, discovery_id, kind, discovered_at) VALUES (?, ?, ?, ?)",
                (user_id, discovery_id, kind, now),
            )
        applied = self.apply_rewards(user_id, rewards, reason=f"freeroam_{kind}", ref_id=discovery_id, rep_delta=125)
        return {"first_time": True, "awarded": applied, "bundle": self.get_user_bundle(user_id)}

    def record_heist_completion(
        self, user_id: str, heist_id: str, elapsed_sec: int, rewards: Dict[str, int], rep_multiplier: float = 1.0
    ) -> Dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT best_time_sec, clears_count FROM adventure_heist_clears WHERE user_id = ? AND heist_id = ?",
                (user_id, heist_id),
            ).fetchone()
            first_clear = existing is None
            if first_clear:
                conn.execute(
                    "INSERT INTO adventure_heist_clears (user_id, heist_id, best_time_sec, clears_count, last_cleared_at) VALUES (?, ?, ?, 1, ?)",
                    (user_id, heist_id, int(elapsed_sec), now),
                )
            else:
                best = min(int(existing["best_time_sec"]), int(elapsed_sec)) if existing["best_time_sec"] > 0 else int(elapsed_sec)
                conn.execute(
                    "UPDATE adventure_heist_clears SET best_time_sec = ?, clears_count = clears_count + 1, last_cleared_at = ? WHERE user_id = ? AND heist_id = ?",
                    (best, now, user_id, heist_id),
                )
        # First clear gives 100% grand heist vault; replays give 40% Coins + 1 Scrap
        payout = rewards if first_clear else {"coins": max(300, int(rewards.get("coins", 1000) * 0.4)), "scrap": 2}
        rep_gain = int(round((500 if first_clear else 150) * rep_multiplier))
        applied = self.apply_rewards(user_id, payout, reason="adventure_heist_first" if first_clear else "adventure_heist_replay", ref_id=heist_id, rep_delta=rep_gain)
        return {"first_clear": first_clear, "awarded": applied, "rep_gained": rep_gain, "bundle": self.get_user_bundle(user_id)}

    # ---------------- v7.0: 52-Week Season Pass, Territory Control & Live World Events ----------------
    def claim_season_pass_week(self, user_id: str, week_spec: Dict[str, Any]) -> Dict[str, Any]:
        wk = int(week_spec["week"])
        req_rep = int(week_spec["rep_required"])
        with self.connect() as conn:
            u = conn.execute("SELECT rep_points FROM users WHERE user_id = ?", (user_id,)).fetchone()
            if not u:
                raise ValueError("User not found")
            if int(u["rep_points"]) < req_rep:
                raise ValueError(f"Need {req_rep} Rep to unlock Week {wk} ({week_spec['title']}).")
            if conn.execute("SELECT 1 FROM season_pass_claims WHERE user_id = ? AND week = ?", (user_id, wk)).fetchone():
                raise ValueError(f"Week {wk} Season Pass reward already claimed.")
            conn.execute("INSERT INTO season_pass_claims (user_id, week, claimed_at) VALUES (?, ?, ?)", (user_id, wk, utc_now_iso()))
        applied = self.apply_rewards(user_id, week_spec["rewards"], reason="season_pass_52w", ref_id=f"week_{wk}")
        return {"week": wk, "title": week_spec["title"], "awarded": applied, "bundle": self.get_user_bundle(user_id)}

    def capture_district(self, user_id: str, district_id: str) -> bool:
        with self.connect() as conn:
            exists = conn.execute("SELECT 1 FROM district_captures WHERE user_id = ? AND district_id = ?", (user_id, district_id)).fetchone()
            if exists:
                return False
            conn.execute("INSERT INTO district_captures (user_id, district_id, captured_at) VALUES (?, ?, ?)", (user_id, district_id, utc_now_iso()))
            return True

    def claim_turf_tribute(self, user_id: str, today_override: Optional[str] = None) -> Dict[str, Any]:
        today = today_override or utc_today_str()
        with self.connect() as conn:
            rows = conn.execute("SELECT district_id, last_tribute_date FROM district_captures WHERE user_id = ?", (user_id,)).fetchall()
            if not rows:
                raise ValueError("Capture at least 1 City District (by closing an Aether Rift or clearing a Heist) to collect daily Turf Tribute!")
            claimable = [r["district_id"] for r in rows if r["last_tribute_date"] != today]
            if not claimable:
                raise ValueError("Today's Territory Tribute has already been collected! Come back tomorrow.")
            for did in claimable:
                conn.execute("UPDATE district_captures SET last_tribute_date = ? WHERE user_id = ? AND district_id = ?", (today, user_id, did))
        cnt = len(claimable)
        rewards = {"coins": cnt * 220, "scrap": cnt * 2, "nitro_cores": max(1, cnt // 2)}
        applied = self.apply_rewards(user_id, rewards, reason="turf_tribute", ref_id=f"{today}_{cnt}d", rep_delta=cnt * 50)
        return {"districts_paid": cnt, "awarded": applied, "bundle": self.get_user_bundle(user_id)}

    def seconds_since_last_live_event(self, user_id: str, event_kind: str):
        with self.connect() as conn:
            row = conn.execute(
                "SELECT completed_at FROM world_live_events WHERE user_id = ? AND event_kind = ? ORDER BY completed_at DESC LIMIT 1",
                (user_id, event_kind),
            ).fetchone()
        if not row:
            return None
        try:
            ts = datetime.fromisoformat(str(row["completed_at"]).replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            return (datetime.now(timezone.utc) - ts).total_seconds()
        except ValueError:
            return None

    def record_live_world_event(self, user_id: str, event_kind: str, district_id: str = "") -> Dict[str, Any]:
        payouts = {
            "rift_surge": {"coins": 600, "nitro_cores": 2, "blueprints": 1},
            "vault_convoy": {"coins": 800, "syndicate_chips": 2, "scrap": 5},
            "street_drag": {"coins": 500, "cipher_keys": 1, "nitro_cores": 1},
        }
        rew = payouts.get(event_kind)
        if not rew:
            raise ValueError("Unknown live world event kind")
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO world_live_events (user_id, event_kind, district_id, completed_at) VALUES (?, ?, ?, ?)",
                (user_id, event_kind, district_id, utc_now_iso()),
            )
        newly_captured = False
        if district_id and event_kind == "rift_surge":
            newly_captured = self.capture_district(user_id, district_id)
        applied = self.apply_rewards(user_id, rew, reason=f"live_event_{event_kind}", ref_id=district_id or event_kind, rep_delta=220)
        return {"event_kind": event_kind, "newly_captured": newly_captured, "awarded": applied, "bundle": self.get_user_bundle(user_id)}

    def get_garage_power(self, bundle: Dict[str, Any]) -> int:
        g = bundle.get("garage") or {}
        return sum(int(g.get(k, 1)) for k in ("engine_lv", "nitro_lv", "armor_lv", "tires_lv", "scope_lv"))

    def seconds_since_last_op(self, user_id: str, op_id: str):
        with self.connect() as conn:
            row = conn.execute(
                "SELECT completed_at FROM syndicate_op_runs WHERE user_id = ? AND op_id = ? ORDER BY completed_at DESC LIMIT 1",
                (user_id, op_id),
            ).fetchone()
        if not row:
            return None
        try:
            ts = datetime.fromisoformat(str(row["completed_at"]).replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            return (datetime.now(timezone.utc) - ts).total_seconds()
        except ValueError:
            return None

    def record_syndicate_op_completion(
        self, user_id: str, op_id: str, rewards: Dict[str, int], score: int = 0, rep_delta: int = 150
    ) -> Dict[str, Any]:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO syndicate_op_runs (user_id, op_id, score, completed_at) VALUES (?, ?, ?, ?)",
                (user_id, op_id, int(score), utc_now_iso()),
            )
        applied = self.apply_rewards(user_id, rewards, reason="syndicate_op", ref_id=op_id, rep_delta=rep_delta)
        return {"awarded": applied, "rep_gained": rep_delta, "bundle": self.get_user_bundle(user_id)}

    # ---------------- v9.0: Daily Operations Board & Endless Survival Leaderboards ----------------
    def get_daily_ops_status(self, user_id: str, ops_spec: List[Dict[str, Any]], today_override: Optional[str] = None) -> Dict[str, Any]:
        today = today_override or utc_today_str()
        prefix = today + "%"
        with self.connect() as conn:
            parts_today = conn.execute(
                "SELECT COUNT(*) AS c FROM stage_progress WHERE user_id = ? AND completed_at LIKE ?", (user_id, prefix)
            ).fetchone()["c"]
            hard_today = conn.execute(
                "SELECT COUNT(*) AS c FROM difficulty_clears WHERE user_id = ? AND difficulty IN ('blacklist', 'sovereign') AND completed_at LIKE ?", (user_id, prefix)
            ).fetchone()["c"]
            endless_today = conn.execute(
                "SELECT COUNT(*) AS c FROM endless_runs WHERE user_id = ? AND completed_at LIKE ?", (user_id, prefix)
            ).fetchone()["c"]
            heists_today = conn.execute(
                "SELECT COUNT(*) AS c FROM adventure_heist_clears WHERE user_id = ? AND last_cleared_at LIKE ?", (user_id, prefix)
            ).fetchone()["c"]
            upgrades_today = conn.execute(
                "SELECT COUNT(*) AS c FROM wallet_ledger WHERE user_id = ? AND reason = 'garage_upgrade' AND currency = 'coins' AND created_at LIKE ?", (user_id, prefix)
            ).fetchone()["c"]
            claimed = {r["op_key"] for r in conn.execute("SELECT op_key FROM daily_op_claims WHERE user_id = ? AND op_date = ?", (user_id, today)).fetchall()}

        metrics = {
            "parts_today": int(parts_today),
            "hard_clears_today": int(hard_today),
            "endless_today": int(endless_today),
            "heists_today": int(heists_today),
            "upgrades_today": int(upgrades_today),
        }
        items = []
        for op in ops_spec:
            cur = metrics.get(op["metric"], 0)
            items.append({
                **op,
                "progress": cur,
                "ready": cur >= int(op["target"]) and op["op_key"] not in claimed,
                "claimed": op["op_key"] in claimed,
            })
        return {"date": today, "operations": items}

    def claim_daily_op(self, user_id: str, op_spec: Dict[str, Any], ops_all: List[Dict[str, Any]], today_override: Optional[str] = None) -> Dict[str, Any]:
        today = today_override or utc_today_str()
        status = self.get_daily_ops_status(user_id, ops_all, today_override=today)
        match = next((x for x in status["operations"] if x["op_key"] == op_spec["op_key"]), None)
        if not match:
            raise ValueError("Unknown Daily Operation")
        if match["claimed"]:
            raise ValueError("Daily Operation already claimed today!")
        if not match["ready"]:
            raise ValueError(f"Progress {match['progress']}/{match['target']} — complete objective first!")
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO daily_op_claims (user_id, op_date, op_key, claimed_at) VALUES (?, ?, ?, ?)",
                (user_id, today, op_spec["op_key"], utc_now_iso()),
            )
        applied = self.apply_rewards(user_id, op_spec["rewards"], reason="daily_op", ref_id=f"{today}_{op_spec['op_key']}", rep_delta=200)
        return {"op_key": op_spec["op_key"], "awarded": applied, "rep_gained": 200, "bundle": self.get_user_bundle(user_id)}

    def record_endless_run(self, user_id: str, mode_kind: str, metric_value: int, score: int) -> Dict[str, Any]:
        if mode_kind not in ("endless_race", "endless_siege"):
            raise ValueError("Invalid endless mode")
        m_val = max(0, int(metric_value))
        sc = max(0, int(score))
        with self.connect() as conn:
            prev_best = conn.execute(
                "SELECT COALESCE(MAX(metric_value), 0) AS m FROM endless_runs WHERE user_id = ? AND mode_kind = ?",
                (user_id, mode_kind),
            ).fetchone()["m"]
            conn.execute(
                "INSERT INTO endless_runs (user_id, mode_kind, metric_value, score, completed_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, mode_kind, m_val, sc, utc_now_iso()),
            )
        # Scale fair rewards based on distance (km) or waves survived (capped per run to prevent exploit)
        if mode_kind == "endless_race":
            tiers = min(15, m_val // 1000)
            rew = {"coins": 250 + tiers * 180, "scrap": 2 + tiers, "nitro_cores": max(1, tiers // 2)}
            if tiers >= 6:
                rew["blueprints"] = 1
        else:
            tiers = min(20, m_val)
            rew = {"coins": 250 + tiers * 160, "scrap": 2 + tiers, "cipher_keys": max(1, tiers // 3)}
            if tiers >= 5:
                rew["syndicate_chips"] = max(1, tiers // 4)
            if tiers >= 8:
                rew["blueprints"] = 1
        rep_gain = 100 + tiers * 45
        applied = self.apply_rewards(user_id, rew, reason=mode_kind, ref_id=f"{m_val}", rep_delta=rep_gain)
        return {
            "mode_kind": mode_kind, "metric_value": m_val, "new_record": m_val > prev_best,
            "awarded": applied, "rep_gained": rep_gain, "bundle": self.get_user_bundle(user_id),
        }

    def get_endless_leaderboard(self, limit: int = 15) -> Dict[str, List[Dict[str, Any]]]:
        with self.connect() as conn:
            race_top = conn.execute(
                '''SELECT u.runner_name, u.home_city, MAX(e.metric_value) AS best_meters, MAX(e.score) AS best_score
                   FROM endless_runs e JOIN users u ON u.user_id = e.user_id
                   WHERE e.mode_kind = 'endless_race' AND u.is_banned = 0 AND u.is_shadowbanned = 0
                   GROUP BY e.user_id ORDER BY best_meters DESC LIMIT ?''',
                (limit,),
            ).fetchall()
            siege_top = conn.execute(
                '''SELECT u.runner_name, u.home_city, MAX(e.metric_value) AS best_waves, MAX(e.score) AS best_score
                   FROM endless_runs e JOIN users u ON u.user_id = e.user_id
                   WHERE e.mode_kind = 'endless_siege' AND u.is_banned = 0 AND u.is_shadowbanned = 0
                   GROUP BY e.user_id ORDER BY best_waves DESC LIMIT ?''',
                (limit,),
            ).fetchall()
            return {"endless_race": [dict(r) for r in race_top], "endless_siege": [dict(r) for r in siege_top]}

