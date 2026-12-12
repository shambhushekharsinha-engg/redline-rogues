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

from cloud_save_sqlite import SQLiteCloudSaveStore  # noqa: E402
from database import Database  # noqa: E402
from db_backend import open_connection  # noqa: E402
from migration_integrity import collect_integrity_report, compare_integrity_reports  # noqa: E402
from refresh_sessions import RefreshSessionStore  # noqa: E402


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


class TestSQLiteMigrationReadinessStage4C2(unittest.TestCase):
    def test_fresh_sqlite_migration_idempotency_and_independent_report_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "fresh_4c2.db"
            target = f"sqlite:///{db_path.as_posix()}"
            db = Database(target)
            Database(target)  # Idempotent re-init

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

            r1 = collect_integrity_report(target)
            r2 = collect_integrity_report(target)
            self.assertTrue(r1["ok"])
            self.assertEqual(r1["applied_migrations"], [1, 2, 3])
            self.assertNotIn("u-4c2-1", json.dumps(r1))
            self.assertTrue(compare_integrity_reports(r1, r2)["ok"])

    def test_read_only_report_does_not_migrate_older_schema_and_detects_missing_or_extra_migrations(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "older_4c2.db"
            target = f"sqlite:///{db_path.as_posix()}"
            Database(target)

            # Simulate an older schema with only migration 1 recorded
            conn = open_connection(target)
            try:
                conn.execute("DELETE FROM schema_migrations WHERE version IN (2, 3)")
                conn.commit()
            finally:
                conn.close()

            rep_missing = collect_integrity_report(target)
            self.assertFalse(rep_missing["ok"])
            self.assertFalse(rep_missing["integrity"]["migrations_ok"])
            self.assertEqual(rep_missing["applied_migrations"], [1])

            # Verify collect_integrity_report did NOT re-apply migration 2
            conn = open_connection(target)
            try:
                versions = [r["version"] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
                self.assertEqual(versions, [1])
                # Add unexpected migration version 99
                conn.execute("INSERT INTO schema_migrations(version, name, applied_at) VALUES (2, 'catalog', '2026-12-09')")
                conn.execute("INSERT INTO schema_migrations(version, name, applied_at) VALUES (99, 'unexpected', '2026-12-09')")
                conn.commit()
            finally:
                conn.close()

            rep_extra = collect_integrity_report(target)
            self.assertFalse(rep_extra["ok"])
            self.assertFalse(rep_extra["integrity"]["migrations_ok"])
            self.assertEqual(rep_extra["applied_migrations"], [1, 2, 99])

    def test_compare_integrity_reports_rejects_failed_malformed_and_mismatched_reports(self):
        good = {
            "ok": True,
            "counts": {"users": 2, "browser_game_saves": 1, "cloud_save_requests": 1, "auth_refresh_sessions": 2},
            "integrity": {
                "orphan_saves": 0,
                "orphan_requests": 0,
                "orphan_sessions": 0,
                "broken_session_replacements": 0,
                "invalid_save_versions": 0,
                "migrations_ok": True,
            },
            "applied_migrations": [1, 2, 3],
        }
        self.assertTrue(compare_integrity_reports(good, good)["ok"])

        failed = {**good, "ok": False}
        mismatched = {
            **good,
            "counts": {"users": 3, "browser_game_saves": 1, "cloud_save_requests": 1, "auth_refresh_sessions": 2},
        }
        ok_but_mig_false = {**good, "integrity": {**good["integrity"], "migrations_ok": False}}
        ok_but_nonzero_orphan = {**good, "integrity": {**good["integrity"], "orphan_saves": 1}}
        missing_integrity_field = {**good, "integrity": {"orphan_saves": 0}}
        negative_count = {**good, "counts": {**good["counts"], "users": -1}}
        bool_count = {**good, "counts": {**good["counts"], "users": True}}

        for bad in (
            failed,
            mismatched,
            "not-a-dict",
            ok_but_mig_false,
            ok_but_nonzero_orphan,
            missing_integrity_field,
            negative_count,
            bool_count,
            {**good, "applied_migrations": [True, 2, 3]},
            {**good, "applied_migrations": [1.0, 2, 3]},
            {**good, "applied_migrations": [1]},
            {**good, "applied_migrations": [1, 2]},
            {**good, "applied_migrations": [1, 3]},
            {**good, "applied_migrations": [1, 2, 3, 99]},
            {**good, "applied_migrations": [2, 1, 3]},
        ):
            self.assertFalse(compare_integrity_reports(bad, good)["ok"])
            self.assertFalse(compare_integrity_reports(good, bad)["ok"])

    def test_sqlite_failed_migration_rolls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "rollback_4c2.db"
            target = f"sqlite:///{db_path.as_posix()}"
            db = Database(target)
            with self.assertRaises(Exception):
                with db.connect() as conn:
                    conn.execute("INSERT INTO schema_migrations(version, name, applied_at) VALUES (98, 'bad', '2026-12-09')")
                    conn.execute("CREATE TABLE bad_tbl (id INT); INVALID SQL SYNTAX")
            rep = collect_integrity_report(target)
            self.assertTrue(rep["ok"])
            self.assertEqual(rep["applied_migrations"], [1, 2, 3])


class TestPostgresMigrationReadinessStage4C2(unittest.TestCase):
    def setUp(self):
        self.pg_url = os.getenv("TEST_POSTGRES_URL", "").strip()
        if not self.pg_url:
            self.skipTest("TEST_POSTGRES_URL not set; skipping live PostgreSQL migration readiness tests")
        parsed = urlparse(self.pg_url)
        if parsed.hostname not in ("localhost", "127.0.0.1") or not parsed.path.endswith("_test"):
            self.skipTest("TEST_POSTGRES_URL must target a local *_test database")

    def test_postgres_migration_idempotency_failing_migration_rollback_and_integrity(self):
        db = Database(self.pg_url)
        Database(self.pg_url)  # Idempotent re-init

        uid = f"pg-4c2-{uuid.uuid4().hex[:8]}"
        with db.connect() as conn:
            conn.execute(
                "INSERT INTO users(user_id, runner_name, coins, rep_points, created_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?)",
                (uid, "PgRunner", 200, 75, "2026-12-09T00:00:00Z", "2026-12-09T00:00:00Z"),
            )

        store = SQLiteCloudSaveStore(self.pg_url)
        store.initialize(uid, str(uuid.uuid4()))

        # Deliberately failing migration transaction must roll back DDL + schema_migrations
        with self.assertRaises(Exception):
            with db.connect() as conn:
                conn.execute("INSERT INTO schema_migrations(version, name, applied_at) VALUES (98, 'bad_pg', '2026-12-09')")
                conn.execute("CREATE TABLE bad_pg_tbl (id INT)")
                conn.execute("SELECT * FROM non_existent_table_for_rollback_test")

        report = collect_integrity_report(self.pg_url)
        self.assertTrue(report["ok"])
        self.assertEqual(report["dialect"], "postgres")
        self.assertEqual(report["applied_migrations"], [1, 2, 3])
