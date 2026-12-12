import json
import os
import sqlite3
import sys
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from cloud_save_sqlite import (  # noqa: E402
    CloudSaveError,
    DEFAULT_SAVE,
    MIGRATION_NAME,
    SQLiteCloudSaveStore,
    apply_sqlite_migrations,
)
from database import Database  # noqa: E402


def rid(label):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "redline-phase4:" + label))


class TestSQLiteCloudSaveStage1(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.db = Database(db_path=self.path)
        self.user = self.db.create_user("Phase4 Fixture", "guest", "guest-phase4-fixture")
        self.user_id = self.user["user"]["user_id"]
        self.store = SQLiteCloudSaveStore(self.path)

    def tearDown(self):
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.path + suffix)
            except FileNotFoundError:
                pass

    def _new_schema_state(self):
        conn = sqlite3.connect(self.path)
        try:
            conn.execute("DROP TABLE cloud_save_requests")
            conn.execute("DROP TABLE auth_refresh_sessions")
            conn.execute("DROP TABLE browser_game_saves")
            conn.execute("DROP TABLE schema_migrations")
            conn.commit()
        finally:
            conn.close()

    def test_ordered_migration_is_idempotent_and_preserves_existing_rows(self):
        before = self.db.get_user_bundle(self.user_id)
        self._new_schema_state()
        apply_sqlite_migrations(self.path)
        apply_sqlite_migrations(self.path)
        after = self.db.get_user_bundle(self.user_id)
        self.assertEqual(before["user"]["coins"], after["user"]["coins"])
        self.assertEqual(before["user"]["rep_points"], after["user"]["rep_points"])
        self.assertEqual(before["garage"], after["garage"])
        self.assertEqual(before["completed_parts"], after["completed_parts"])
        conn = sqlite3.connect(self.path)
        try:
            self.assertEqual(conn.execute("SELECT name FROM schema_migrations WHERE version=1").fetchone()[0], MIGRATION_NAME)
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        finally:
            conn.close()

    def test_failed_migration_rolls_back_ddl_and_version_record(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            conn = sqlite3.connect(path)
            conn.execute("CREATE TABLE users(user_id TEXT PRIMARY KEY)")
            conn.execute("CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY,name TEXT NOT NULL,applied_at TEXT NOT NULL)")
            conn.execute("CREATE TRIGGER reject_migration BEFORE INSERT ON schema_migrations BEGIN SELECT RAISE(ABORT,'stop'); END")
            conn.commit()
            conn.close()
            with self.assertRaises(sqlite3.IntegrityError):
                apply_sqlite_migrations(path)
            conn = sqlite3.connect(path)
            try:
                names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                self.assertNotIn("browser_game_saves", names)
                self.assertNotIn("cloud_save_requests", names)
                self.assertNotIn("auth_refresh_sessions", names)
                self.assertIn("schema_migrations", names)
                self.assertEqual(conn.execute("SELECT COUNT(1) FROM schema_migrations").fetchone()[0], 0)
            finally:
                conn.close()
        finally:
            for suffix in ("", "-wal", "-shm"):
                try:
                    os.unlink(path + suffix)
                except FileNotFoundError:
                    pass

    def test_foreign_keys_checks_and_refresh_session_structure(self):
        conn = sqlite3.connect(self.path)
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """INSERT INTO browser_game_saves
                    (user_id,cash,rep,paint_id,upgrades_json,completed_parts_json,daily_progress_json,daily_claimed_json,pass_xp,endless_best,updated_at)
                    VALUES('missing',0,0,'crimson','{}','{}','{}','{}',0,0,'now')"""
                )
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """INSERT INTO browser_game_saves
                    (user_id,cash,rep,paint_id,upgrades_json,completed_parts_json,daily_progress_json,daily_claimed_json,pass_xp,endless_best,updated_at)
                    VALUES(?, -1, 0, 'crimson','{}','{}','{}','{}',0,0,'now')""",
                    (self.user_id,),
                )
            cols = {r[1] for r in conn.execute("PRAGMA table_info(auth_refresh_sessions)")}
            self.assertTrue({"user_id", "session_kind", "token_family_id", "token_generation", "refresh_token_hash",
                             "idle_expires_at", "absolute_expires_at", "retry_ciphertext", "retry_nonce", "retry_key_id",
                             "retry_expires_at"}.issubset(cols))
        finally:
            conn.close()

    def test_initialize_and_import_share_user_scoped_idempotency(self):
        first = self.store.initialize(self.user_id, rid("init-key"))
        retry = self.store.initialize(self.user_id, rid("init-key"))
        self.assertEqual(first["accepted_version"], retry["accepted_version"])
        self.assertTrue(retry["idempotent_replay"])
        with self.assertRaises(CloudSaveError) as conflict:
            self.store.import_legacy(self.user_id, rid("init-key"), DEFAULT_SAVE)
        self.assertEqual(conflict.exception.code, "IDEMPOTENCY_KEY_REUSED")
        with self.assertRaises(CloudSaveError) as initialized:
            self.store.import_legacy(self.user_id, rid("other-key"), DEFAULT_SAVE)
        self.assertEqual(initialized.exception.code, "CLOUD_SAVE_ALREADY_INITIALIZED")

    def test_import_and_snapshot_payload_hash_conflicts(self):
        save = dict(DEFAULT_SAVE)
        save["cash"] = 4200
        imported = self.store.import_legacy(self.user_id, rid("import-key"), save)
        replay = self.store.import_legacy(self.user_id, rid("import-key"), save)
        self.assertTrue(replay["idempotent_replay"])
        self.assertEqual(replay["browser_save"]["cash"], 4200)
        changed = dict(save)
        changed["cash"] = 4300
        with self.assertRaises(CloudSaveError) as conflict:
            self.store.import_legacy(self.user_id, rid("import-key"), changed)
        self.assertEqual(conflict.exception.code, "IDEMPOTENCY_KEY_REUSED")

        update = dict(save)
        update["rep"] = 12
        accepted = self.store.update_snapshot(self.user_id, rid("update-key"), imported["accepted_version"], update)
        latest = dict(update)
        latest["rep"] = 99
        self.store.update_snapshot(self.user_id, rid("newer-key"), accepted["accepted_version"], latest)
        old_retry = self.store.update_snapshot(self.user_id, rid("update-key"), imported["accepted_version"], update)
        self.assertEqual(old_retry["accepted_version"], accepted["accepted_version"])
        self.assertGreater(old_retry["current_server_version"], old_retry["accepted_version"])
        self.assertEqual(old_retry["browser_save"]["rep"], 99)
        with self.assertRaises(CloudSaveError) as changed_op:
            self.store.update_snapshot(self.user_id, rid("update-key"), imported["accepted_version"], latest)
        self.assertEqual(changed_op.exception.code, "IDEMPOTENCY_KEY_REUSED")

    def test_validation_and_stale_requests_do_not_reserve_idempotency_key(self):
        self.store.initialize(self.user_id, rid("init"))
        bad = dict(DEFAULT_SAVE)
        bad["paintId"] = "not-in-catalog"
        with self.assertRaises(CloudSaveError):
            self.store.update_snapshot(self.user_id, rid("retryable"), 1, bad)
        valid = dict(DEFAULT_SAVE)
        valid["cash"] = 7000
        with self.assertRaises(CloudSaveError) as stale:
            self.store.update_snapshot(self.user_id, rid("retryable"), 8, valid)
        self.assertEqual(stale.exception.code, "STALE_VERSION")
        accepted = self.store.update_snapshot(self.user_id, rid("retryable"), 1, valid)
        self.assertEqual(accepted["accepted_version"], 2)

    def test_failed_transaction_rolls_back_save_and_request_record(self):
        conn = sqlite3.connect(self.path)
        try:
            conn.execute("""CREATE TRIGGER fail_cloud_request BEFORE INSERT ON cloud_save_requests
                BEGIN SELECT RAISE(ABORT, 'injected failure'); END""")
            conn.commit()
        finally:
            conn.close()
        with self.assertRaises(CloudSaveError) as failure:
            self.store.initialize(self.user_id, rid("rollback-key"))
        self.assertEqual(failure.exception.code, "CLOUD_SAVE_CONFLICT")
        conn = sqlite3.connect(self.path)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(1) FROM browser_game_saves WHERE user_id=?", (self.user_id,)).fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(1) FROM cloud_save_requests WHERE user_id=?", (self.user_id,)).fetchone()[0], 0)
            conn.execute("DROP TRIGGER fail_cloud_request")
            conn.commit()
        finally:
            conn.close()

    def test_concurrent_duplicate_request_id_returns_idempotent_result(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.store.initialize(self.user_id, rid("same-init")), range(8)))
        self.assertEqual(sum(not r["idempotent_replay"] for r in results), 1)
        self.assertEqual(len({r["accepted_version"] for r in results}), 1)
        conn = sqlite3.connect(self.path)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(1) FROM browser_game_saves WHERE user_id=?", (self.user_id,)).fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(1) FROM cloud_save_requests WHERE user_id=? AND request_id=?", (self.user_id, rid("same-init"))).fetchone()[0], 1)
        finally:
            conn.close()

    def test_concurrent_initialize_and_import_have_one_winner(self):
        save = dict(DEFAULT_SAVE)
        save["cash"] = 12345
        def do_initialize():
            try:
                return ("initialize", self.store.initialize(self.user_id, rid("race-init")))
            except CloudSaveError as exc:
                return ("initialize-error", exc.code)
        def do_import():
            try:
                return ("import", self.store.import_legacy(self.user_id, rid("race-import"), save))
            except CloudSaveError as exc:
                return ("import-error", exc.code)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda f: f(), (do_initialize, do_import)))
        successes = [r for r in results if r[0] in ("initialize", "import")]
        errors = [r for r in results if r[0].endswith("-error")]
        self.assertEqual(len(successes), 1)
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0][1], "CLOUD_SAVE_ALREADY_INITIALIZED")
        conn = sqlite3.connect(self.path)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(1) FROM browser_game_saves WHERE user_id=?", (self.user_id,)).fetchone()[0], 1)
        finally:
            conn.close()

    def test_concurrent_cross_operation_request_id_returns_conflict(self):
        save = dict(DEFAULT_SAVE)
        def do_initialize():
            try:
                return self.store.initialize(self.user_id, rid("cross-op-race"))
            except CloudSaveError as exc:
                return exc.code
        def do_import():
            try:
                return self.store.import_legacy(self.user_id, rid("cross-op-race"), save)
            except CloudSaveError as exc:
                return exc.code
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda f: f(), (do_initialize, do_import)))
        self.assertEqual(sum(isinstance(r, dict) for r in results), 1)
        self.assertEqual(sum(r == "IDEMPOTENCY_KEY_REUSED" for r in results), 1)

    def test_concurrent_snapshot_writes_serialize_and_stale_writer_is_rejected(self):
        self.store.initialize(self.user_id, rid("init"))
        def write(index):
            save = dict(DEFAULT_SAVE)
            save["cash"] = 10000 + index
            try:
                return self.store.update_snapshot(self.user_id, rid(f"writer-{index}"), 1, save)["accepted_version"]
            except CloudSaveError as exc:
                return exc.code
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(write, (1, 2)))
        self.assertEqual(results.count(2), 1)
        self.assertEqual(results.count("STALE_VERSION"), 1)

    def test_fresh_database_init_runs_phase4_migration_and_repeat_is_harmless(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            fresh_path = Path(td) / "fresh_app.db"
            Database(str(fresh_path))
            Database(str(fresh_path))
            conn = sqlite3.connect(fresh_path)
            try:
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                for expected in ("browser_game_saves", "cloud_save_requests", "auth_refresh_sessions", "schema_migrations"):
                    self.assertIn(expected, tables)
                versions = [r[0] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
                self.assertEqual(versions, [1, 2, 3])
            finally:
                conn.close()

    def test_catalog_version_is_persisted_separately_from_schema_version(self):
        out = self.store.initialize(self.user_id, rid("init-cat"))
        save = out["browser_save"]
        self.assertEqual(save["schemaVersion"], 1)
        self.assertEqual(save["catalogVersion"], 1)

    def test_import_exact_legacy_frontend_save_without_catalog_version(self):
        legacy_payload = {
            "schemaVersion": 1,
            "cash": 4200,
            "rep": 150,
            "paintId": "cobalt",
            "upgrades": {"engine": 2, "nitro": 1, "handling": 1, "armor": 1, "weapons": 1},
            "completedParts": {"1_1": 3},
            "dailyProgress": {"d_drift": 2},
            "dailyClaimed": {},
            "passXP": 50,
            "endlessBest": 3,
        }
        out = self.store.import_legacy(self.user_id, rid("legacy-fe-import"), legacy_payload)
        self.assertEqual(out["browser_save"]["cash"], 4200)
        self.assertEqual(out["browser_save"]["catalogVersion"], 1)

    def test_migration_001_to_002_upgrades_existing_db_with_catalog_version(self):
        import tempfile
        from cloud_save_sqlite import MIGRATION_FILE, apply_sqlite_migrations
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "v001_only.db"
            conn = sqlite3.connect(db_path)
            try:
                conn.executescript((Path(__file__).resolve().parent.parent / "backend" / "schema.sql").read_text(encoding="utf-8"))
                conn.executescript(MIGRATION_FILE.read_text(encoding="utf-8"))
                conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)")
                conn.execute("INSERT INTO schema_migrations(version,name,applied_at) VALUES(1,'001_phase4_cloud_save','2026-01-01T00:00:00Z')")
                conn.commit()
                cols_before = {r[1] for r in conn.execute("PRAGMA table_info(browser_game_saves)")}
                self.assertNotIn("catalog_version", cols_before)
            finally:
                conn.close()

            apply_sqlite_migrations(str(db_path))
            conn = sqlite3.connect(db_path)
            try:
                cols_after = {r[1] for r in conn.execute("PRAGMA table_info(browser_game_saves)")}
                self.assertIn("catalog_version", cols_after)
                versions = [r[0] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
                self.assertEqual(versions, [1, 2, 3])
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
