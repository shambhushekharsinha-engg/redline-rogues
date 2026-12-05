import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
from urllib.parse import parse_qsl


def _secret() -> bytes:
    return os.getenv("APP_SECRET", "dev-redline-rogues-secret-change-me").encode("utf-8")


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    pad = "=" * ((4 - len(data) % 4) % 4)
    return base64.urlsafe_b64decode(data + pad)


# ---------------- Password Hashing (Stdlib PBKDF2-SHA256) ----------------
def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256$120000${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, iters_s, salt, hex_dk = stored_hash.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), int(iters_s))
        return hmac.compare_digest(dk.hex(), hex_dk)
    except Exception:
        return False


# ---------------- Zero-Dependency Signed JWT ----------------
def create_token(payload: Dict[str, Any], ttl_seconds: int = 86400) -> str:
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body_obj = dict(payload)
    body_obj["exp"] = int(time.time()) + ttl_seconds
    body = _b64url_encode(json.dumps(body_obj, separators=(",", ":")).encode())
    sig = hmac.new(_secret(), f"{header}.{body}".encode("ascii"), hashlib.sha256).digest()
    return f"{header}.{body}.{_b64url_encode(sig)}"


def verify_token(token: str) -> Optional[Dict[str, Any]]:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        header, body, sig_b64 = parts
        expected = hmac.new(_secret(), f"{header}.{body}".encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _b64url_decode(sig_b64)):
            return None
        payload = json.loads(_b64url_decode(body).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def create_magic_link_token(user_id: str, target_part: int = 1, target_stage: int = 1) -> str:
    """Short-lived 5-minute token for 1-tap Telegram Bot -> Full Browser handoff."""
    return create_token({"sub": user_id, "kind": "magic_link", "stage": target_stage, "part": target_part}, ttl_seconds=300)


def generate_transfer_code() -> tuple[str, str]:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    raw = "".join(secrets.choice(alphabet) for _ in range(8))
    code = f"{raw[:4]}-{raw[4:]}"
    expires = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat()
    return code, expires


# ---------------- Telegram Mini App initData HMAC-SHA256 ----------------
def verify_telegram_init_data(init_data: str, bot_token: str, max_age_seconds: int = 3600) -> Optional[Dict[str, Any]]:
    if not init_data or not bot_token:
        return None
    parsed = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = parsed.pop("hash", None)
    if not received_hash:
        return None
    auth_date = int(parsed.get("auth_date", "0") or 0)
    if auth_date and abs(int(time.time()) - auth_date) > max_age_seconds:
        return None
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    calc_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calc_hash, received_hash):
        return None
    user_raw = parsed.get("user")
    if user_raw:
        parsed["user"] = json.loads(user_raw)
    return parsed
