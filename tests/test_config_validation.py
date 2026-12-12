import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from config_validation import resolve_cors_origins, validate_production_config  # noqa: E402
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

    def test_compose_does_not_override_env_file_database_url_and_sqlite_remains_default(self):
        repo_root = Path(__file__).resolve().parent.parent
        compose_txt = (repo_root / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn("backend/.env", compose_txt)
        self.assertNotIn("DATABASE_URL=sqlite://", compose_txt)
        self.assertNotIn("DATABASE_URL=${DATABASE_URL", compose_txt)

        with patch.dict(os.environ, {}, clear=True):
            kind, _ = parse_database_target(os.getenv("DATABASE_URL"))
            self.assertEqual(kind, "sqlite")

    def test_cors_consistency_and_invalid_origins_fail_closed(self):
        env = {
            "RR_ENV": "production",
            "ALLOWED_ORIGINS": "https://app.redline.net",
            "CORS_ORIGINS": "https://admin.redline.net,https://app.redline.net",
            "FRONTEND_URL": "https://app.redline.net/",
        }
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(
                resolve_cors_origins(),
                ["https://app.redline.net", "https://admin.redline.net"],
            )

        for bad in (
            "https://app.redline.net/path",
            "https://app.redline.net?a=1",
            "https://app.redline.net#frag",
            "https://user:pass@app.redline.net",
            "*",
        ):
            with patch.dict(os.environ, {"RR_ENV": "production", "ALLOWED_ORIGINS": bad}, clear=True):
                with self.assertRaises(RuntimeError):
                    resolve_cors_origins()

    def test_deploy_docs_have_no_obsolete_jwt_secret(self):
        repo_root = Path(__file__).resolve().parent.parent
        deploy_md = (repo_root / "deploy" / "AWS_GITHUB_DEPLOY.md").read_text(encoding="utf-8")
        self.assertNotIn("JWT_SECRET", deploy_md)
        self.assertIn("APP_SECRET", deploy_md)
