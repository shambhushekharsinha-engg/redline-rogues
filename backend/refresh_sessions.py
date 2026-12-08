"""Stage 3C Refresh-token lifecycle store (AES-256-GCM retry grace, rotation, reuse detection, revocation)."""
import base64
import hashlib
import json
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from db_backend import open_connection


IDLE_TTL = timedelta(days=7)
ABSOLUTE_TTL = timedelta(days=30)
RETRY_GRACE = timedelta(seconds=15)


class RefreshSessionError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 401):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def _now_dt() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _parse_iso(val: str) -> datetime:
    return datetime.fromisoformat(val)


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _decode_key(raw: str) -> bytes:
    s = raw.strip()
    try:
        b = bytes.fromhex(s)
        if len(b) == 32:
            return b
    except ValueError:
        pass
    try:
        b = base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
        if len(b) == 32:
            return b
    except Exception:
        pass
    raise RuntimeError("Refresh encryption key must be 32 bytes (64 hex chars or base64).")


def _load_keyring() -> Tuple[str, Dict[str, bytes]]:
    keys_env = os.getenv("REFRESH_ENCRYPTION_KEYS", "").strip()
    active_id = os.getenv("REFRESH_ENCRYPTION_KEY_ID", "k1").strip() or "k1"
    ring: Dict[str, bytes] = {}
    if keys_env:
        if keys_env.startswith("{"):
            parsed = json.loads(keys_env)
            for k, v in parsed.items():
                ring[str(k)] = _decode_key(str(v))
        else:
            for item in keys_env.split(","):
                if ":" in item:
                    k, v = item.split(":", 1)
                    ring[k.strip()] = _decode_key(v)
        if active_id not in ring:
            raise RuntimeError(f"Active REFRESH_ENCRYPTION_KEY_ID '{active_id}' not found in REFRESH_ENCRYPTION_KEYS.")
        return active_id, ring

    single = os.getenv("REFRESH_ENCRYPTION_KEY", "").strip()
    if single:
        ring[active_id] = _decode_key(single)
        return active_id, ring

    if os.getenv("RR_ENV", "development").lower() == "production":
        raise RuntimeError("REFRESH_ENCRYPTION_KEY(S) must be configured in production.")

    data_dir = Path(os.getenv("DATA_DIR", str(Path(__file__).resolve().parent)))
    data_dir.mkdir(parents=True, exist_ok=True)
    key_file = data_dir / ".refresh_key"
    if key_file.exists():
        ring[active_id] = _decode_key(key_file.read_text(encoding="utf-8"))
    else:
        raw = secrets.token_bytes(32)
        key_file.write_text(raw.hex(), encoding="utf-8")
        try:
            os.chmod(key_file, 0o600)
        except OSError:
            pass
        ring[active_id] = raw
    return active_id, ring


def _aad(session_id: str, family_id: str, key_id: str) -> bytes:
    return f"{session_id}:{family_id}:{key_id}".encode("utf-8")


def _encrypt_retry_token(raw_token: str, session_id: str, family_id: str) -> Tuple[bytes, bytes, str]:
    key_id, ring = _load_keyring()
    nonce = os.urandom(12)
    ct = AESGCM(ring[key_id]).encrypt(nonce, raw_token.encode("utf-8"), _aad(session_id, family_id, key_id))
    return ct, nonce, key_id


def _decrypt_retry_token(ct: bytes, nonce: bytes, key_id: str, session_id: str, family_id: str) -> str:
    _, ring = _load_keyring()
    if key_id not in ring:
        raise RefreshSessionError("REFRESH_RETRY_KEY_MISSING", "Retry encryption key unavailable.")
    try:
        pt = AESGCM(ring[key_id]).decrypt(bytes(nonce), bytes(ct), _aad(session_id, family_id, key_id))
        return pt.decode("utf-8")
    except InvalidTag as exc:
        raise RefreshSessionError("REFRESH_RETRY_INVALID", "Encrypted retry token failed authentication.") from exc


class RefreshSessionStore:
    def __init__(self, target: str):
        self.target = target

    def issue(self, user_id: str, session_kind: str) -> Dict[str, Any]:
        raw_token = secrets.token_urlsafe(48)
        token_hash = _hash_token(raw_token)
        session_id = str(uuid.uuid4())
        family_id = str(uuid.uuid4())
        now = _now_dt()
        idle_exp = now + IDLE_TTL
        abs_exp = now + ABSOLUTE_TTL

        conn = open_connection(self.target, autocommit_sqlite=True)
        try:
            conn.begin_immediate()
            conn.execute(
                """INSERT INTO auth_refresh_sessions
                   (session_id, user_id, session_kind, token_family_id, token_generation, refresh_token_hash,
                    created_at, last_used_at, idle_expires_at, absolute_expires_at)
                   VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?, ?)""",
                (session_id, user_id, session_kind, family_id, token_hash, _iso(now), _iso(now), _iso(idle_exp), _iso(abs_exp)),
            )
            conn.commit()
            return {"refresh_token": raw_token, "session_id": session_id, "token_family_id": family_id}
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def rotate(self, raw_token: str, *, now_override: Optional[datetime] = None) -> Dict[str, Any]:
        if not raw_token or len(raw_token) < 16:
            raise RefreshSessionError("INVALID_REFRESH_TOKEN", "Invalid refresh token.")
        token_hash = _hash_token(raw_token)
        now = now_override or _now_dt()

        conn = open_connection(self.target, autocommit_sqlite=True)
        try:
            conn.begin_immediate()
            sql = "SELECT * FROM auth_refresh_sessions WHERE refresh_token_hash=?"
            if conn.dialect == "postgres":
                sql += " FOR UPDATE"
            row = conn.execute(sql, (token_hash,)).fetchone()
            if not row:
                raise RefreshSessionError("INVALID_REFRESH_TOKEN", "Refresh token not recognized.")
            if row["revoked_at"] is not None:
                raise RefreshSessionError("REFRESH_TOKEN_REVOKED", "Refresh session has been revoked.")

            # Check rotation/reuse BEFORE expiry so replaying an expired rotated token still revokes its family.
            if row["rotated_at"] is not None:
                retry_exp_str = row["retry_expires_at"]
                if (
                    retry_exp_str
                    and row["retry_ciphertext"] is not None
                    and row["retry_nonce"] is not None
                    and row["retry_key_id"] is not None
                    and now <= _parse_iso(retry_exp_str)
                ):
                    replayed_token = _decrypt_retry_token(
                        row["retry_ciphertext"],
                        row["retry_nonce"],
                        row["retry_key_id"],
                        row["session_id"],
                        row["token_family_id"],
                    )
                    conn.commit()
                    return {
                        "user_id": row["user_id"],
                        "session_kind": row["session_kind"],
                        "refresh_token": replayed_token,
                        "session_id": row["replaced_by_session_id"],
                        "token_family_id": row["token_family_id"],
                        "retry_grace": True,
                    }
                conn.execute(
                    "UPDATE auth_refresh_sessions SET revoked_at=? WHERE token_family_id=? AND revoked_at IS NULL",
                    (_iso(now), row["token_family_id"]),
                )
                conn.commit()
                raise RefreshSessionError("REFRESH_TOKEN_REUSED", "Refresh token reuse detected; session family revoked.")

            idle_exp = _parse_iso(row["idle_expires_at"])
            abs_exp = _parse_iso(row["absolute_expires_at"])
            if now > idle_exp or now > abs_exp:
                conn.execute(
                    "UPDATE auth_refresh_sessions SET revoked_at=? WHERE session_id=? AND revoked_at IS NULL",
                    (_iso(now), row["session_id"]),
                )
                conn.commit()
                raise RefreshSessionError("REFRESH_TOKEN_EXPIRED", "Refresh session expired.")

            next_token = secrets.token_urlsafe(48)
            next_hash = _hash_token(next_token)
            next_session_id = str(uuid.uuid4())
            next_gen = row["token_generation"] + 1
            next_idle = min(now + IDLE_TTL, abs_exp)
            ct, nonce, key_id = _encrypt_retry_token(next_token, row["session_id"], row["token_family_id"])
            retry_exp = now + RETRY_GRACE

            conn.execute(
                """INSERT INTO auth_refresh_sessions
                   (session_id, user_id, session_kind, token_family_id, token_generation, refresh_token_hash,
                    created_at, last_used_at, idle_expires_at, absolute_expires_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (next_session_id, row["user_id"], row["session_kind"], row["token_family_id"], next_gen,
                 next_hash, _iso(now), _iso(now), _iso(next_idle), row["absolute_expires_at"]),
            )
            cur = conn.execute(
                """UPDATE auth_refresh_sessions
                   SET rotated_at=?, last_used_at=?, replaced_by_session_id=?,
                       retry_ciphertext=?, retry_nonce=?, retry_key_id=?, retry_expires_at=?
                   WHERE session_id=? AND rotated_at IS NULL AND revoked_at IS NULL""",
                (_iso(now), _iso(now), next_session_id, ct, nonce, key_id, _iso(retry_exp), row["session_id"]),
            )
            if cur.rowcount == 0:
                raise RefreshSessionError("REFRESH_TOKEN_CONFLICT", "Concurrent refresh detected.")
            conn.commit()
            return {
                "user_id": row["user_id"],
                "session_kind": row["session_kind"],
                "refresh_token": next_token,
                "session_id": next_session_id,
                "token_family_id": row["token_family_id"],
                "retry_grace": False,
            }
        except RefreshSessionError:
            raise
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def revoke(self, raw_token: Optional[str]) -> bool:
        if not raw_token:
            return False
        token_hash = _hash_token(raw_token)
        now = _iso(_now_dt())
        conn = open_connection(self.target, autocommit_sqlite=True)
        try:
            conn.begin_immediate()
            row = conn.execute(
                "SELECT token_family_id FROM auth_refresh_sessions WHERE refresh_token_hash=?",
                (token_hash,),
            ).fetchone()
            if not row:
                conn.commit()
                return False
            conn.execute(
                "UPDATE auth_refresh_sessions SET revoked_at=? WHERE token_family_id=? AND revoked_at IS NULL",
                (now, row["token_family_id"]),
            )
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def revoke_all_for_user(self, user_id: str) -> int:
        now = _iso(_now_dt())
        conn = open_connection(self.target, autocommit_sqlite=True)
        try:
            conn.begin_immediate()
            cur = conn.execute(
                "UPDATE auth_refresh_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                (now, user_id),
            )
            conn.commit()
            return cur.rowcount
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
