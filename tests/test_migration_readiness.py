import json
import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from urllib.parse import urlparse

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from cloud_save_sqlite import DEFAULT_SAVE, SQLiteCloudSaveStore  # noqa: E402
from database import Database  # noqa: E402
from migration_integrity import collect_integrity_report, compare_integrity_reports  # noqa: E402
from refresh_sessions import RefreshSessionStore  # noqa: E402


class TestSQLiteMigrationReadinessStage4C2(unittest.TestCase):
    def test_fresh_sqlite_migration_idempotency_and_integrity_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "fresh_4c2.db"
            target = f"sqlite:///{db_path.as_posix()}"
            db = Database(target)
            # Re-initializing is idempotent
            db2 = Database(target)
            self.assertEqual(db.dialect, "sqlite")
            self.assertEqual(db2.dialect, "sqlite")

            with db.connect() as conn:
                conn.execute(
                    "INSERT INTO users(user_id, runner_name, coins, rep_points, created_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?)",
                    ("u-4c2-1", "Runner4C2", 100, 50, "2026-12-09T00:00:00Z", "2026-12-09T00:00:00Z"),
                )
            store = SQLiteCloudSaveStore(target)
            snap = store.initialize("u-4c2-1", str(uuid.uuid4()))
            self.assertIsInstance(snap, dict)

            with patch_refresh_env():
                rs = RefreshSessionStore(target)
                issued = rs.issue("u-4c2-1", "guest")
                rs.rotate(issued["refresh_token"])

            report = collect_integrity_report(target)
            self.assertTrue(report["ok"])
            self.assertEqual(report["dialect"], "sqlite")
            self.assertEqual(report["counts"]["users"], 1)
            self.assertEqual(report["counts"]["browser_game_saves"], 1)
            self.assertEqual(report["counts"]["auth_refresh_sessions"], 2)
            self.assertEqual(report["applied_migrations"], [1, 2])
            self.assertNotIn("u-4c2-1", json.dumps(report))

            cmp_res = compare_integrity_reports(report, report)
            self.assertTrue(cmp_res["ok"])
            self.assertEqual(cmp_res["mismatches"], [])


class patch_refresh_env:
    def __enter__(self):
        self._old_env = os.environ.get("RR_ENV")
        os.environ["RR_ENV"] = "development"
        return self

    def __exit__(self, exc_type, exc, tb):
        if self._old_env is None:
            os.environ.pop("RR_ENV", None)
        else:
            os.environ["RR_ENV"] = self._old_env


class TestPostgresMigrationReadinessStage4C2(unittest.TestCase):
    def setUp(self):
        self.pg_url = os.getenv("TEST_POSTGRES_URL", "").strip()
        if not self.pg_url:
            self.skipTest("TEST_POSTGRES_URL not set; skipping live PostgreSQL migration readiness tests")
        parsed = urlparse(self.pg_url)
        if parsed.hostname not in ("localhost", "127.0.0.1") or not parsed.path.endswith("_test"):
            self.skipTest("TEST_POSTGRES_URL must target a local *_test database")

    def test_postgres_migration_idempotency_rollback_and_integrity(self):
        db = Database(self.pg_url)
        # Idempotent re-init
        Database(self.pg_url)

        uid = f"pg-4c2-{uuid.uuid4().hex[:8]}"
        with db.connect() as conn:
            conn.execute(
                "INSERT INTO users(user_id, runner_name, coins, rep_points, created_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?)",
                (uid, "PgRunner", 200, 75, "2026-12-09T00:00:00Z", "2026-12-09T00:00:00Z"),
            )

        store = SQLiteCloudSaveStore(self.pg_url)
        store.initialize(uid, str(uuid.uuid4()))

        # Verify transaction rollback on error preserves state
        try:
            with db.connect() as conn:
                conn.execute("UPDATE users SET coins = 999999 WHERE user_id=?", (uid,))
                raise RuntimeError("simulated migration/transaction failure")
        except RuntimeError:
            pass

        with db.connect() as conn:
            row = conn.execute("SELECT coins FROM users WHERE user_id=?", (uid,)).fetchone()
            self.assertEqual(row["coins"], 200)

        report = collect_integrity_report(self.pg_url)
        self.assertTrue(report["ok"])
        self.assertEqual(report["dialect"], "postgres")
        self.assertEqual(report["applied_migrations"], [1, 2])
