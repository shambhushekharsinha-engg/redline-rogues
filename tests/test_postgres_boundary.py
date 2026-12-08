"""Stage 2 tests for the shared SQLite / PostgreSQL boundary.

Always tests fail-closed routing and SQL translation; runs live PostgreSQL
integration tests whenever TEST_POSTGRES_URL is set.
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from cloud_save_sqlite import DEFAULT_SAVE, CloudSaveError, SQLiteCloudSaveStore, apply_sqlite_migrations  # noqa: E402
from database import Database  # noqa: E402
import db_backend  # noqa: E402


class TestPostgresBoundaryFailClosed(unittest.TestCase):
    def test_parse_database_target_routes_explicitly(self):
        self.assertEqual(db_backend.parse_database_target("sqlite:///./a.db"), ("sqlite", "./a.db"))
        self.assertEqual(db_backend.parse_database_target("postgresql://u:p@localhost:5432/db"), ("postgres", "postgresql://u:p@localhost:5432/db"))
        self.assertEqual(db_backend.parse_database_target("postgres://u:p@localhost:5432/db"), ("postgres", "postgres://u:p@localhost:5432/db"))
        with self.assertRaises(ValueError):
            db_backend.parse_database_target("mysql://u:p@localhost/db")
        with self.assertRaises(ValueError):
            db_backend.parse_database_target("   ")

    def test_translate_sql_skips_quoted_question_marks(self):
        sql = "SELECT * FROM users WHERE user_id=? AND note='why?'"
        self.assertEqual(
            db_backend._translate_sql(sql, "postgres"),
            "SELECT * FROM users WHERE user_id=%s AND note='why?'",
        )

    def test_postgres_unreachable_fails_closed_without_sqlite_fallback(self):
        bad_pg = "postgresql://rr:bad@127.0.0.1:59999/nonexistent"
        with self.assertRaises(RuntimeError):
            Database(bad_pg)

    def test_postgres_missing_driver_fails_closed(self):
        with mock.patch.object(db_backend, "psycopg2", None):
            with self.assertRaises(RuntimeError):
                db_backend.open_connection("postgresql://rr:pw@127.0.0.1:5432/rr")


@unittest.skipUnless(os.getenv("TEST_POSTGRES_URL"), "TEST_POSTGRES_URL not set; skipping live PostgreSQL integration tests")
class TestDisposablePostgresIntegration(unittest.TestCase):
    def setUp(self):
        self.pg_url = os.environ["TEST_POSTGRES_URL"]
        self.db = Database(self.pg_url)
        self.store = SQLiteCloudSaveStore(self.pg_url)
        self.user_id = f"pg_user_{os.getpid()}"
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO users(user_id, username, cash, rep, created_at) VALUES(?,?,0,0,'2026-01-01T00:00:00Z') ON CONFLICT (user_id) DO NOTHING",
                (self.user_id, self.user_id),
            )

    def test_migrations_and_cloud_save_roundtrip_on_postgres(self):
        apply_sqlite_migrations(self.pg_url)
        init = self.store.initialize(self.user_id, "pg-init-1")
        self.assertEqual(init["accepted_version"], 1)
        replay = self.store.initialize(self.user_id, "pg-init-1")
        self.assertTrue(replay["idempotent_replay"])
        updated = dict(DEFAULT_SAVE)
        updated["cash"] = 9999
        snap = self.store.update_snapshot(self.user_id, "pg-snap-1", 1, updated)
        self.assertEqual(snap["accepted_version"], 2)
        with self.assertRaises(CloudSaveError) as ctx:
            self.store.update_snapshot(self.user_id, "pg-snap-stale", 1, updated)
        self.assertEqual(ctx.exception.code, "STALE_VERSION")


if __name__ == "__main__":
    unittest.main()
