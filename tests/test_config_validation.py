import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from config_validation import validate_production_config  # noqa: E402
from db_backend import parse_database_target  # noqa: E402


class TestConfigValidationStage4C1(unittest.TestCase):
    def test_development_defaults_allow_sqlite_without_prod_secrets(self):
        with patch.dict(os.environ, {"RR_ENV": "development"}, clear=True):
            validate_production_config()
            target = parse_database_target("sqlite:///./data/redline_rogues.db")
            self.assertEqual(target[0], "sqlite")

    def test_postgres_selection_is_explicit_with_no_silent_fallback(self):
        target = parse_database_target("postgresql://user:pass@db.internal:5432/redline")
        self.assertEqual(target[0], "postgres")
        with self.assertRaises(ValueError):
            parse_database_target("mysql://user:pass@db.internal:3306/redline")

    def test_valid_production_config_passes(self):
        env = {
            "RR_ENV": "production",
            "DATABASE_URL": "postgresql://user:pass@db.internal:5432/redline",
            "APP_SECRET": "a" * 64,
            "REFRESH_ENCRYPTION_KEY_ID": "k1",
            "REFRESH_ENCRYPTION_KEYS": f"k1:{'b' * 64}",
            "ALLOWED_ORIGINS": "https://redline.example.net",
            "FRONTEND_URL": "https://redline.example.net",
            "DOMAIN": "redline.example.net",
        }
        with patch.dict(os.environ, env, clear=True):
            validate_production_config()

    def test_missing_or_malformed_production_secrets_fail_closed_without_leaking(self):
        base = {
            "RR_ENV": "production",
            "DATABASE_URL": "postgresql://user:pass@db.internal:5432/redline",
            "APP_SECRET": "a" * 64,
            "REFRESH_ENCRYPTION_KEY_ID": "k1",
            "REFRESH_ENCRYPTION_KEYS": f"k1:{'b' * 64}",
            "ALLOWED_ORIGINS": "https://redline.example.net",
        }

        # Missing DATABASE_URL
        bad_db = {**base, "DATABASE_URL": ""}
        with patch.dict(os.environ, bad_db, clear=True):
            with self.assertRaises(RuntimeError):
                validate_production_config()

        # Short APP_SECRET must fail without echoing the secret
        short_secret = "too-short-secret-value"
        with patch.dict(os.environ, {**base, "APP_SECRET": short_secret}, clear=True):
            with self.assertRaises(RuntimeError) as ctx:
                validate_production_config()
            self.assertNotIn(short_secret, str(ctx.exception))

        # Missing active key ID in REFRESH_ENCRYPTION_KEYS
        with patch.dict(os.environ, {**base, "REFRESH_ENCRYPTION_KEY_ID": "k2"}, clear=True):
            with self.assertRaises(RuntimeError):
                validate_production_config()

        # Wildcard origin rejected in production
        with patch.dict(os.environ, {**base, "ALLOWED_ORIGINS": "*"}, clear=True):
            with self.assertRaises(RuntimeError):
                validate_production_config()
