"""Stage 2 tests for the shared SQLite / PostgreSQL boundary.

Always tests fail-closed routing and SQL translation; runs live PostgreSQL
integration tests whenever TEST_POSTGRES_URL points to a disposable test DB.
"""
import os
import sys
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from cloud_save_sqlite import DEFAULT_SAVE, CloudSaveError, SQLiteCloudSaveStore, apply_sqlite_migrations  # noqa: E402
from database import Database  # noqa: E402
import db_backend  # noqa: E402


def _disposable_pg_url() -> str:
    url = os.getenv("TEST_POSTGRES_URL", "").strip()
    if not url:
        return ""
    parsed = urlparse(url)
    db_name = (parsed.path or "").lstrip("/")
    if parsed.hostname not in ("localhost", "127.0.0.1", "postgres") or not db_name.endswith("_test"):
        raise ValueError(f"TEST_POSTGRES_URL must target a local disposable *_test database, got host={parsed.hostname!r}, db={db_name!r}")
    return url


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
        with mock.patch.object(db_backend, "psycopg", None):
            with self.assertRaises(RuntimeError):
                db_backend.open_connection("postgresql://rr:pw@127.0.0.1:5432/rr")


@unittest.skipUnless(os.getenv("TEST_POSTGRES_URL"), "TEST_POSTGRES_URL not set; skipping live PostgreSQL integration tests")
class TestDisposablePostgresIntegration(unittest.TestCase):
    def setUp(self):
        self.pg_url = _disposable_pg_url()
        self.db = Database(self.pg_url)
        self.store = SQLiteCloudSaveStore(self.pg_url)
        self.user_id = f"pg_user_{uuid.uuid4().hex[:12]}"
        now = "2026-01-01T00:00:00Z"
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO users(user_id, runner_name, coins, rep_points, created_at, last_seen_at) VALUES(?,?,0,0,?,?) ON CONFLICT (user_id) DO NOTHING",
                (self.user_id, f"Runner-{self.user_id[:6]}", now, now),
            )

    def test_migrations_and_cloud_save_roundtrip_on_postgres(self):
        apply_sqlite_migrations(self.pg_url)
        with self.db.connect() as conn:
            versions = [r["version"] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
            self.assertEqual(versions, [1, 2, 3])

        init_rid = str(uuid.uuid4())
        init = self.store.initialize(self.user_id, init_rid)
        self.assertEqual(init["accepted_version"], 1)
        replay = self.store.initialize(self.user_id, init_rid)
        self.assertTrue(replay["idempotent_replay"])

        updated = dict(DEFAULT_SAVE)
        updated["cash"] = 9999
        snap = self.store.update_snapshot(self.user_id, str(uuid.uuid4()), 1, updated)
        self.assertEqual(snap["accepted_version"], 2)

        with self.assertRaises(CloudSaveError) as ctx:
            self.store.update_snapshot(self.user_id, str(uuid.uuid4()), 1, updated)
        self.assertEqual(ctx.exception.code, "STALE_VERSION")

    def test_concurrent_snapshot_updates_on_postgres_one_wins_one_stale(self):
        self.store.initialize(self.user_id, str(uuid.uuid4()))

        def write(idx: int):
            save = dict(DEFAULT_SAVE)
            save["cash"] = 12000 + idx
            try:
                return self.store.update_snapshot(self.user_id, str(uuid.uuid4()), 1, save)["accepted_version"]
            except CloudSaveError as exc:
                return exc.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(write, (1, 2)))
        self.assertEqual(results.count(2), 1)
        self.assertEqual(results.count("STALE_VERSION"), 1)


if __name__ == "__main__":
    unittest.main()
