import os
from typing import List
from urllib.parse import urlparse

from db_backend import parse_database_target
from refresh_sessions import _load_keyring


_PLACEHOLDER_MARKERS = (
    "replace-with",
    "change-this",
    "your-domain",
    "your-secret",
    "example.com",
)


def _is_placeholder(val: str) -> bool:
    low = val.strip().lower()
    return any(m in low for m in _PLACEHOLDER_MARKERS)


def _valid_origin(origin: str) -> bool:
    parsed = urlparse(origin.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    if parsed.path not in ("", "/") or parsed.params or parsed.query or parsed.fragment:
        return False
    if parsed.username is not None or parsed.password is not None:
        return False
    return not _is_placeholder(origin)


def resolve_cors_origins() -> List[str]:
    """Return deduplicated, validated origins from ALLOWED_ORIGINS, CORS_ORIGINS, and FRONTEND_URL."""
    raw: List[str] = []
    for var in ("ALLOWED_ORIGINS", "CORS_ORIGINS"):
        val = os.getenv(var, "").strip()
        if val:
            raw.extend(o.strip().rstrip("/") for o in val.split(",") if o.strip())
    front = os.getenv("FRONTEND_URL", "").strip().rstrip("/")
    if front:
        raw.append(front)

    is_prod = os.getenv("RR_ENV", "development").strip().lower() == "production"
    if not raw:
        return [] if is_prod else ["*"]

    if "*" in raw:
        if is_prod:
            raise RuntimeError("Wildcard '*' origin is not allowed in production.")
        return ["*"]

    deduped: List[str] = []
    for o in raw:
        if not _valid_origin(o):
            if is_prod:
                raise RuntimeError("Malformed or placeholder origin configured in production.")
            continue
        if o not in deduped:
            deduped.append(o)
    return deduped


def validate_production_config() -> None:
    """Fail closed at startup if required production configuration is missing or malformed.

    Never includes secret values in exception messages.
    """
    if os.getenv("RR_ENV", "development").strip().lower() != "production":
        return

    db_url = os.getenv("DATABASE_URL", "").strip()
    if not db_url:
        raise RuntimeError("DATABASE_URL must be explicitly set in production.")
    parse_database_target(db_url)

    app_secret = os.getenv("APP_SECRET", "").strip()
    if not app_secret or len(app_secret) < 32 or _is_placeholder(app_secret):
        raise RuntimeError("APP_SECRET must be configured with at least 32 characters in production.")

    # Validates REFRESH_ENCRYPTION_KEYS / REFRESH_ENCRYPTION_KEY and REFRESH_ENCRYPTION_KEY_ID.
    _load_keyring()

    origins = resolve_cors_origins()
    if not origins:
        raise RuntimeError("At least one valid ALLOWED_ORIGINS, CORS_ORIGINS, or FRONTEND_URL origin is required in production.")

    domain = os.getenv("DOMAIN", "").strip()
    if domain and (_is_placeholder(domain) or domain == ":80"):
        raise RuntimeError("DOMAIN must be a valid hostname (not ':80' or a placeholder) when set in production.")
