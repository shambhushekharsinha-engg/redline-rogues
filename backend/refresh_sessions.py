"""Stage 3C Refresh-token lifecycle store (issuance, rotation, retry grace, reuse detection, revocation)."""
import hashlib
import hmac
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

from auth import _secret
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


def _derive_stream(nonce: bytes, length: int) -> bytes:
    key = _secret()
    out = bytearray()
    counter = 0
    while len(out) < length:
        out.extend(hmac.new(key, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest())
        counter += 1
    return bytes(out[:length])


def _encrypt_retry_token(raw_token: str) -> Tuple[bytes, bytes]:
    nonce = os.urandom(16)
    pt = raw_token.encode("utf-8")
    stream = _derive_stream(nonce, len(pt))
    ct = bytes(a ^ b for a, b in zip(pt, stream))
    return ct, nonce


def _decrypt_retry_token(ct: bytes, nonce: bytes) -> str:
    ct_b = bytes(ct)
    nonce_b = bytes(nonce)
    stream = _derive_stream(nonce_b, len(ct_b))
    return bytes(a ^ b for a, b in zip(ct_b, stream)).decode("utf-8")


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
            row = conn.execute(
                "SELECT * FROM auth_refresh_sessions WHERE refresh_token_hash=?",
                (token_hash,),
            ).fetchone()
            if not row:
                raise RefreshSessionError("INVALID_REFRESH_TOKEN", "Refresh token not recognized.")
            if row["revoked_at"] is not None:
                raise RefreshSessionError("REFRESH_TOKEN_REVOKED", "Refresh session has been revoked.")

            idle_exp = _parse_iso(row["idle_expires_at"])
            abs_exp = _parse_iso(row["absolute_expires_at"])
            if now > idle_exp or now > abs_exp:
                conn.execute(
                    "UPDATE auth_refresh_sessions SET revoked_at=? WHERE session_id=? AND revoked_at IS NULL",
                    (_iso(now), row["session_id"]),
                )
                conn.commit()
                raise RefreshSessionError("REFRESH_TOKEN_EXPIRED", "Refresh session expired.")

            if row["rotated_at"] is not None:
                retry_exp_str = row["retry_expires_at"]
                if retry_exp_str and row["retry_ciphertext"] is not None and row["retry_nonce"] is not None:
                    if now <= _parse_iso(retry_exp_str):
                        replayed_token = _decrypt_retry_token(row["retry_ciphertext"], row["retry_nonce"])
                        conn.commit()
                        return {
                            "user_id": row["user_id"],
                            "session_kind": row["session_kind"],
                            "refresh_token": replayed_token,
                            "session_id": row["replaced_by_session_id"],
                            "token_family_id": row["token_family_id"],
                            "retry_grace": True,
                        }
                # Reuse/replay outside grace window -> revoke entire token family.
                conn.execute(
                    "UPDATE auth_refresh_sessions SET revoked_at=? WHERE token_family_id=? AND revoked_at IS NULL",
                    (_iso(now), row["token_family_id"]),
                )
                conn.commit()
                raise RefreshSessionError("REFRESH_TOKEN_REUSED", "Refresh token reuse detected; session family revoked.")

            next_token = secrets.token_urlsafe(48)
            next_hash = _hash_token(next_token)
            next_session_id = str(uuid.uuid4())
            next_gen = row["token_generation"] + 1
            next_idle = min(now + IDLE_TTL, abs_exp)
            ct, nonce = _encrypt_retry_token(next_token)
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
                       retry_ciphertext=?, retry_nonce=?, retry_key_id='v1', retry_expires_at=?
                   WHERE session_id=? AND rotated_at IS NULL AND revoked_at IS NULL""",
                (_iso(now), _iso(now), next_session_id, ct, nonce, _iso(retry_exp), row["session_id"]),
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
