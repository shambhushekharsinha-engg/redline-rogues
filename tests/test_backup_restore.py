import json
import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from backup.backup_manager import apply_retention, backup_postgres, backup_sqlite, resolve_safe_backup_path  # noqa: E402
from backup.manifest import validate_manifest  # noqa: E402
from backup.restore_manager import RestoreRecoveryRequiredError, _canonical_pg_identity, _consume_nonce_durably, issue_restore_authorization, restore_postgres, restore_sqlite  # noqa: E402
from cloud_save_sqlite import SQLiteCloudSaveStore  # noqa: E402
from database import Database  # noqa: E402


class TestBackupAndRestoreStage4C3(unittest.TestCase):
    def _seed_sqlite(self, db_target: str) -> None:
        db = Database(db_target)
        with db.connect() as conn:
            conn.execute(
                "INSERT INTO users(user_id, runner_name, coins, rep_points, created_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?)",
                ("u-bk-1", "BackupRunner", 500, 120, "2026-12-09T00:00:00Z", "2026-12-09T00:00:00Z"),
            )
        SQLiteCloudSaveStore(db_target).initialize("u-bk-1", str(uuid.uuid4()))

    def test_sqlite_backup_manifest_checksum_and_isolated_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src_target = f"sqlite:///{(tmp_path / 'src.db').as_posix()}"
            self._seed_sqlite(src_target)
            bdir = tmp_path / "backups"

            res = backup_sqlite(src_target, bdir, backup_id="bk-test-1")
            bpath = Path(res["backup_path"])
            mpath = Path(res["manifest_path"])
            self.assertTrue(bpath.exists())
            self.assertTrue(mpath.exists())
            self.assertEqual(res["manifest"]["status"], "completed")
            self.assertEqual(res["manifest"]["applied_migrations"], [1, 2, 3])
            self.assertNotIn("sqlite://", json.dumps(res["manifest"]))

            existing_dest = tmp_path / "existing.db"
            existing_dest.write_text("do-not-overwrite", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                restore_sqlite(bpath, mpath, f"sqlite:///{existing_dest.as_posix()}")

            dest_target = f"sqlite:///{(tmp_path / 'restored.db').as_posix()}"
            restored = restore_sqlite(bpath, mpath, dest_target)
            self.assertTrue(restored["ok"])
            self.assertEqual(restored["integrity_report"]["counts"]["users"], 1)
            self.assertEqual(restored["integrity_report"]["counts"]["browser_game_saves"], 1)
            self.assertEqual(restored["integrity_report"]["applied_migrations"], [1, 2, 3])

    def test_strict_manifest_validation_rejects_malformed_and_bool_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src_target = f"sqlite:///{(tmp_path / 'src.db').as_posix()}"
            self._seed_sqlite(src_target)
            bdir = tmp_path / "backups"
            res = backup_sqlite(src_target, bdir, backup_id="bk-strict")
            bpath = Path(res["backup_path"])
            mpath = Path(res["manifest_path"])
            orig = json.loads(mpath.read_text(encoding="utf-8"))

            with self.assertRaises(ValueError):
                resolve_safe_backup_path(bdir, "../evil.sqlite3")

            bad_cases = [
                {**orig, "backup_id": ""},
                {**orig, "created_at_utc": "2026-12-09T00:00:00"},  # naive
                {**orig, "created_at_utc": "2026-12-09T00:00:00+05:30"},  # non-UTC offset
                {**orig, "backend": "postgres"},  # backend/format mismatch
                {**orig, "schema_version": True},  # bool != int
                {**orig, "applied_migrations": [True, 2]},
                {**orig, "file_size": True},
                {**orig, "sha256": "not-hex"},
                {**orig, "tool_version": ""},
                {**orig, "status": "in_progress"},
            ]
            for bad in bad_cases:
                mpath.write_text(json.dumps(bad), encoding="utf-8")
                with self.assertRaises(ValueError):
                    validate_manifest(mpath, bpath)

            # Corrupted backup rejected
            mpath.write_text(json.dumps(orig), encoding="utf-8")
            bpath.write_bytes(bpath.read_bytes()[:-4] + b"XXXX")
            with self.assertRaises(ValueError):
                validate_manifest(mpath, bpath)

            mpath.unlink()
            with self.assertRaises(FileNotFoundError):
                validate_manifest(mpath, bpath)

    def test_retention_validates_pairs_and_never_deletes_only_valid_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src_target = f"sqlite:///{(tmp_path / 'src.db').as_posix()}"
            self._seed_sqlite(src_target)
            bdir = tmp_path / "backups"

            bk1 = backup_sqlite(src_target, bdir, backup_id="bk-1")
            with self.assertRaises(PermissionError):
                apply_retention(bdir, max_count=1, confirm_delete=False)

            # Add a corrupted second backup; only 1 valid backup exists so retention must keep bk-1
            bk2 = backup_sqlite(src_target, bdir, backup_id="bk-2")
            Path(bk2["backup_path"]).write_bytes(b"corrupted")
            r_one = apply_retention(bdir, max_count=1, max_age_days=0, confirm_delete=True)
            self.assertEqual(r_one["deleted"], [])
            self.assertEqual(r_one["kept"], [Path(bk1["manifest_path"]).name])
            self.assertEqual(len(r_one["invalid"]), 1)

            # If all backups are invalid, retention fails closed
            Path(bk1["backup_path"]).write_bytes(b"corrupted")
            with self.assertRaises(RuntimeError):
                apply_retention(bdir, max_count=1, confirm_delete=True)

    def test_postgres_backup_restore_safety_and_pgpassfile_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            bdir = Path(tmp) / "pg_backups"
            good_report = {
                "dialect": "postgres",
                "ok": True,
                "counts": {"users": 1, "browser_game_saves": 1, "cloud_save_requests": 0, "auth_refresh_sessions": 0},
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
            seen_cmds = []
            seen_pgpass = []

            def fake_run(cmd, **kwargs):
                seen_cmds.append(cmd)
                if "env" in kwargs and "PGPASSFILE" in kwargs["env"]:
                    p = Path(kwargs["env"]["PGPASSFILE"])
                    seen_pgpass.append((p, p.exists(), p.read_text(encoding="utf-8")))
                if cmd[0] == "pg_dump" and "--version" not in cmd:
                    out_arg = [a for a in cmd if a.startswith("--file=")][0]
                    Path(out_arg.split("=", 1)[1]).write_bytes(b"PGDMP_SYNTHETIC_BACKUP")
                return MagicMock(returncode=0, stdout="pg_dump (PostgreSQL) 16.0")

            secret_pw = "SuperSecretPgPass123"
            pg_url = f"postgresql://rr_user:{secret_pw}@localhost:5432/redline_test?sslmode=require&connect_timeout=5"

            empty_conn = MagicMock()
            empty_conn.execute.return_value.fetchone.side_effect = [{"owner": "rr_user", "cur_user": "rr_user", "datacl": None}, {"c": 0}, {"c": 0}, {"c": 0}, {"c": 0}, {"c": 0}, {"c": 0}]
            concurrent_conn = MagicMock()
            concurrent_conn.execute.return_value.fetchone.side_effect = [{"owner": "rr_user", "cur_user": "rr_user", "datacl": None}, {"c": 1}]
            nonempty_schema_conn = MagicMock()
            nonempty_schema_conn.execute.return_value.fetchone.side_effect = [{"owner": "rr_user", "cur_user": "rr_user", "datacl": None}, {"c": 0}, {"c": 1}, {"c": 0}, {"c": 0}, {"c": 0}, {"c": 0}]
            nonempty_obj_conn = MagicMock()
            nonempty_obj_conn.execute.return_value.fetchone.side_effect = [{"owner": "rr_user", "cur_user": "rr_user", "datacl": None}, {"c": 0}, {"c": 0}, {"c": 1}, {"c": 0}, {"c": 0}, {"c": 0}]
            nonempty_proc_conn = MagicMock()
            nonempty_proc_conn.execute.return_value.fetchone.side_effect = [{"owner": "rr_user", "cur_user": "rr_user", "datacl": None}, {"c": 0}, {"c": 0}, {"c": 0}, {"c": 1}, {"c": 0}, {"c": 0}]
            nonempty_type_conn = MagicMock()
            nonempty_type_conn.execute.return_value.fetchone.side_effect = [{"owner": "rr_user", "cur_user": "rr_user", "datacl": None}, {"c": 0}, {"c": 0}, {"c": 0}, {"c": 0}, {"c": 1}, {"c": 0}]
            nonempty_ext_conn = MagicMock()
            nonempty_ext_conn.execute.return_value.fetchone.side_effect = [{"owner": "rr_user", "cur_user": "rr_user", "datacl": None}, {"c": 0}, {"c": 0}, {"c": 0}, {"c": 0}, {"c": 0}, {"c": 1}]
            inspect_fail_conn = MagicMock()
            inspect_fail_conn.execute.side_effect = RuntimeError("inspection failed")

            seen_envs = []

            def fake_run_env(cmd, **kwargs):
                if "env" in kwargs:
                    seen_envs.append(dict(kwargs["env"]))
                return fake_run(cmd, **kwargs)

            dst_url = f"postgresql://rr_user:{secret_pw}@localhost:5432/redline_restore_test?sslmode=require"
            nonce_db = Path(tmp) / "restore_nonces.db"
            with patch.dict(os.environ, {"RESTORE_AUTHORIZATION_KEY": "test-restore-hmac-key-32bytes-min!", "RESTORE_AUTH_DB": str(nonce_db), "RESTORE_ALLOWED_OWNER": "rr_user", "RESTORE_ALLOWED_DB": "redline_restore_test"}):
                with patch("backup.backup_manager.collect_integrity_report", return_value=good_report), \
                     patch("backup.restore_manager.collect_integrity_report", return_value=good_report), \
                     patch("backup.backup_manager.subprocess.run", side_effect=fake_run_env), \
                     patch("backup.restore_manager.subprocess.run", side_effect=fake_run_env), \
                     patch("backup.restore_manager.open_connection", return_value=empty_conn):
                    bk = backup_postgres(pg_url, bdir, backup_id="pg-1")
                    auth_tok = issue_restore_authorization("pg-1", dst_url)
                    rs = restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), dst_url, authorization_token=auth_tok)
                    self.assertTrue(rs["ok"])

                self.assertTrue(any(e.get("PGSSLMODE") == "require" for e in seen_envs))

                for cmd in seen_cmds:
                    self.assertNotIn(secret_pw, " ".join(cmd))
                    self.assertNotIn("--clean", cmd)
                    self.assertNotIn("--if-exists", cmd)
                self.assertTrue(len(seen_pgpass) >= 2)
                for p, existed_during_call, _ in seen_pgpass:
                    self.assertTrue(existed_during_call)
                    self.assertFalse(p.exists())

                # Replay of the already-consumed single-use token must be rejected
                with patch("backup.restore_manager.subprocess.run") as mock_sub:
                    with self.assertRaises(RuntimeError):
                        restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), dst_url, authorization_token=auth_tok)
                    mock_sub.assert_not_called()

                # Expired token must be rejected
                with patch("backup.restore_manager.time.time", return_value=1000):
                    exp_tok = issue_restore_authorization("pg-1", dst_url, ttl_seconds=10)
                with patch("backup.restore_manager.subprocess.run") as mock_sub:
                    with self.assertRaises(RuntimeError):
                        restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), dst_url, authorization_token=exp_tok)
                    mock_sub.assert_not_called()

                # Missing, forged, or wrong-backup authorization_token must be rejected
                for bad_tok in ("", "forged-token", issue_restore_authorization("other-backup", dst_url)):
                    with patch("backup.restore_manager.subprocess.run") as mock_sub:
                        with self.assertRaises(RuntimeError):
                            restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), dst_url, authorization_token=bad_tok)
                        mock_sub.assert_not_called()

                # Concurrent, non-empty schema/object/proc/type/ext, and inspection failure must be rejected
                for bad_conn in (concurrent_conn, nonempty_schema_conn, nonempty_obj_conn, nonempty_proc_conn, nonempty_type_conn, nonempty_ext_conn, inspect_fail_conn):
                    fresh_tok = issue_restore_authorization("pg-1", dst_url)
                    with patch("backup.restore_manager.open_connection", return_value=bad_conn), \
                         patch("backup.restore_manager.subprocess.run") as mock_sub:
                        with self.assertRaises(RuntimeError):
                            restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), dst_url, authorization_token=fresh_tok)
                        mock_sub.assert_not_called()

                # Configured application DATABASE_URL (even via 127.0.0.1 alias) must be rejected
                alias_app_url = f"postgresql://rr_user:{secret_pw}@127.0.0.1:5432/redline_restore_test"
                with patch.dict(os.environ, {"DATABASE_URL": alias_app_url}), \
                     patch("backup.restore_manager.subprocess.run") as mock_sub:
                    with self.assertRaises(RuntimeError):
                        restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), dst_url, authorization_token=issue_restore_authorization("pg-1", dst_url))
                    mock_sub.assert_not_called()

                # Strict pg_restore exit-code handling: only rc=0 is accepted; rc=1 and rc=2 are rejected
                for bad_rc in (1, 2):
                    empty_conn_rc = MagicMock()
                    empty_conn_rc.execute.return_value.fetchone.side_effect = [{"owner": "rr_user", "cur_user": "rr_user", "datacl": None}, {"c": 0}, {"c": 0}, {"c": 0}, {"c": 0}, {"c": 0}, {"c": 0}]
                    with patch("backup.restore_manager.open_connection", return_value=empty_conn_rc), \
                         patch("backup.restore_manager.collect_integrity_report", return_value=good_report), \
                         patch("backup.restore_manager.subprocess.run", return_value=MagicMock(returncode=bad_rc, stderr="err")):
                        with self.assertRaises(RuntimeError):
                            restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), dst_url, authorization_token=issue_restore_authorization("pg-1", dst_url))


class TestPostgresBackupRestoreCLIStage4C3(unittest.TestCase):
    def setUp(self):
        self.pg_url = os.getenv("TEST_POSTGRES_URL", "").strip()
        if not self.pg_url:
            self.skipTest("TEST_POSTGRES_URL not set; skipping real PostgreSQL CLI backup/restore test")

    def test_real_pg_dump_and_pg_restore_into_isolated_empty_db(self):
        import psycopg
        from urllib.parse import urlparse, urlunparse

        parsed = urlparse(self.pg_url)
        suffix = uuid.uuid4().hex[:8]
        src_db = f"rr_bk_src_{suffix}"
        dst_db = f"rr_bk_dst_{suffix}"
        src_url = urlunparse(parsed._replace(path=f"/{src_db}"))
        dst_url = urlunparse(parsed._replace(path=f"/{dst_db}"))

        with psycopg.connect(self.pg_url, autocommit=True) as admin_conn:
            admin_conn.execute(f'CREATE DATABASE "{src_db}"')
            admin_conn.execute(f'CREATE DATABASE "{dst_db}"')

        try:
            db = Database(src_url)
            uid = f"pg-cli-{suffix}"
            with db.connect() as conn:
                conn.execute(
                    "INSERT INTO users(user_id, runner_name, coins, rep_points, created_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (uid, "PgCliRunner", 300, 90, "2026-12-09T00:00:00Z", "2026-12-09T00:00:00Z"),
                )
            SQLiteCloudSaveStore(src_url).initialize(uid, str(uuid.uuid4()))

            with tempfile.TemporaryDirectory() as tmp:
                bdir = Path(tmp) / "pg_cli_backups"
                bid = f"pg-cli-{suffix}"
                bk = backup_postgres(src_url, bdir, backup_id=bid)
                self.assertEqual(bk["manifest"]["format"], "pg_custom")
                with patch.dict(os.environ, {"RESTORE_AUTHORIZATION_KEY": "ci-pg17-restore-auth-key", "RESTORE_AUTH_DB": str(Path(tmp) / "cli_nonces.db"), "RESTORE_ALLOWED_OWNER": "rr", "RESTORE_ALLOWED_DB": dst_db}):
                    with self.assertRaises(RuntimeError):
                        restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), dst_url, authorization_token="bad-token")
                    tok = issue_restore_authorization(bid, dst_url)
                    rs = restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), dst_url, authorization_token=tok)
                self.assertTrue(rs["ok"])
                self.assertEqual(rs["integrity_report"]["counts"]["users"], 1)
                self.assertEqual(rs["integrity_report"]["counts"]["browser_game_saves"], 1)
                self.assertEqual(rs["integrity_report"]["applied_migrations"], [1, 2, 3])
                # A. NULL ACL round-trip: datacl must remain NULL after successful restore
                with psycopg.connect(dst_url) as chk_conn:
                    self.assertIsNone(chk_conn.execute("SELECT datacl FROM pg_database WHERE datname = current_database()").fetchone()[0])

                # B. Explicit PUBLIC + named-role (with & without GRANT OPTION) + multiple grantors round-trip
                acl_db = f"rr_acl_dst_{suffix}"
                acl_role = f"rr_acl_role_{suffix}"
                acl_role_noopt = f"rr_acl_noopt_{suffix}"
                grantor2 = f"rr_grantor2_{suffix}"
                acl_url = urlunparse(parsed._replace(path=f"/{acl_db}"))
                with psycopg.connect(self.pg_url, autocommit=True) as admin_conn:
                    admin_conn.execute(f'CREATE ROLE "{acl_role}" NOLOGIN')
                    admin_conn.execute(f'CREATE ROLE "{acl_role_noopt}" NOLOGIN')
                    admin_conn.execute(f'CREATE ROLE "{grantor2}" NOLOGIN')
                    admin_conn.execute(f'GRANT "{grantor2}" TO rr WITH SET TRUE')
                    admin_conn.execute(f'CREATE DATABASE "{acl_db}"')
                    admin_conn.execute(f'GRANT ALL ON DATABASE "{acl_db}" TO "{grantor2}" WITH GRANT OPTION')
                    admin_conn.execute(f'GRANT CONNECT ON DATABASE "{acl_db}" TO PUBLIC')
                    admin_conn.execute(f'GRANT CONNECT ON DATABASE "{acl_db}" TO "{acl_role}" WITH GRANT OPTION')
                    admin_conn.execute(f'GRANT CONNECT ON DATABASE "{acl_db}" TO "{acl_role_noopt}"')
                    admin_conn.execute(f'SET ROLE "{grantor2}"')
                    admin_conn.execute(f'GRANT CONNECT ON DATABASE "{acl_db}" TO "{acl_role_noopt}"')
                    admin_conn.execute("RESET ROLE")
                    orig_acl = sorted(admin_conn.execute(
                        "SELECT (aclexplode(datacl)).grantor::regrole::text, (aclexplode(datacl)).grantee::regrole::text, "
                        "(aclexplode(datacl)).privilege_type, (aclexplode(datacl)).is_grantable "
                        "FROM pg_database WHERE datname = %s", (acl_db,)
                    ).fetchall())
                try:
                    with patch.dict(os.environ, {"RESTORE_AUTHORIZATION_KEY": "ci-pg17-restore-auth-key", "RESTORE_AUTH_DB": str(Path(tmp) / "cli_nonces.db"), "RESTORE_ALLOWED_OWNER": "rr", "RESTORE_ALLOWED_DB": acl_db}):
                        acl_tok = issue_restore_authorization(bid, acl_url)
                        rs_acl = restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), acl_url, authorization_token=acl_tok)
                        self.assertTrue(rs_acl["ok"])
                    with psycopg.connect(self.pg_url, autocommit=True) as admin_conn:
                        post_acl = sorted(admin_conn.execute(
                            "SELECT (aclexplode(datacl)).grantor::regrole::text, (aclexplode(datacl)).grantee::regrole::text, "
                            "(aclexplode(datacl)).privilege_type, (aclexplode(datacl)).is_grantable "
                            "FROM pg_database WHERE datname = %s", (acl_db,)
                        ).fetchall())
                        self.assertEqual(post_acl, orig_acl)

                    # C. Integrity verification failure after pg_restore still restores exact ACL
                    with patch.dict(os.environ, {"RESTORE_AUTHORIZATION_KEY": "ci-pg17-restore-auth-key", "RESTORE_AUTH_DB": str(Path(tmp) / "cli_nonces.db"), "RESTORE_ALLOWED_OWNER": "rr", "RESTORE_ALLOWED_DB": acl_db}):
                        with patch("backup.restore_manager.collect_integrity_report", return_value={"ok": False}):
                            with self.assertRaises(RuntimeError):
                                restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), acl_url, authorization_token=issue_restore_authorization(bid, acl_url))
                    with psycopg.connect(self.pg_url, autocommit=True) as admin_conn:
                        post_fail_acl = sorted(admin_conn.execute(
                            "SELECT (aclexplode(datacl)).grantor::regrole::text, (aclexplode(datacl)).grantee::regrole::text, "
                            "(aclexplode(datacl)).privilege_type, (aclexplode(datacl)).is_grantable "
                            "FROM pg_database WHERE datname = %s", (acl_db,)
                        ).fetchall())
                        self.assertEqual(post_fail_acl, orig_acl)

                    # D. pg_restore rc=2 failure still restores exact ACL
                    with patch.dict(os.environ, {"RESTORE_AUTHORIZATION_KEY": "ci-pg17-restore-auth-key", "RESTORE_AUTH_DB": str(Path(tmp) / "cli_nonces.db"), "RESTORE_ALLOWED_OWNER": "rr", "RESTORE_ALLOWED_DB": acl_db}):
                        with patch("backup.restore_manager.subprocess.run", return_value=MagicMock(returncode=2, stderr="fatal")):
                            with self.assertRaises(RuntimeError):
                                restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), acl_url, authorization_token=issue_restore_authorization(bid, acl_url))
                    with psycopg.connect(self.pg_url, autocommit=True) as admin_conn:
                        post_rc2_acl = sorted(admin_conn.execute(
                            "SELECT (aclexplode(datacl)).grantor::regrole::text, (aclexplode(datacl)).grantee::regrole::text, "
                            "(aclexplode(datacl)).privilege_type, (aclexplode(datacl)).is_grantable "
                            "FROM pg_database WHERE datname = %s", (acl_db,)
                        ).fetchall())
                        self.assertEqual(post_rc2_acl, orig_acl)

                    # E. Ambiguous commit (server committed, client raised) & (server rolled back, client raised)
                    from db_backend import open_connection as real_open_conn
                    class _AmbiguousCommitConn:
                        def __init__(self, inner, do_commit: bool):
                            self._inner = inner
                            self._do_commit = do_commit
                        def execute(self, *a, **kw):
                            return self._inner.execute(*a, **kw)
                        def commit(self):
                            if self._do_commit:
                                self._inner.commit()
                            else:
                                self._inner.rollback()
                            raise RuntimeError("ambiguous commit error")
                        def close(self):
                            self._inner.close()

                    for do_commit in (True, False):
                        amb_n = {"n": 0}
                        def amb_open(url, _dc=do_commit):
                            amb_n["n"] += 1
                            c = real_open_conn(url)
                            return _AmbiguousCommitConn(c, _dc) if amb_n["n"] == 1 else c
                        with patch.dict(os.environ, {"RESTORE_AUTHORIZATION_KEY": "ci-pg17-restore-auth-key", "RESTORE_AUTH_DB": str(Path(tmp) / "cli_nonces.db"), "RESTORE_ALLOWED_OWNER": "rr", "RESTORE_ALLOWED_DB": acl_db}):
                            with patch("backup.restore_manager.open_connection", side_effect=amb_open):
                                with self.assertRaises(RuntimeError) as amb_ctx:
                                    restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), acl_url, authorization_token=issue_restore_authorization(bid, acl_url))
                                self.assertIn("ambiguous commit error", str(amb_ctx.exception))
                        with psycopg.connect(self.pg_url, autocommit=True) as admin_conn:
                            post_amb_acl = sorted(admin_conn.execute(
                                "SELECT (aclexplode(datacl)).grantor::regrole::text, (aclexplode(datacl)).grantee::regrole::text, "
                                "(aclexplode(datacl)).privilege_type, (aclexplode(datacl)).is_grantable "
                                "FROM pg_database WHERE datname = %s", (acl_db,)
                            ).fetchall())
                            self.assertEqual(post_amb_acl, orig_acl)

                    # F. Cleanup failure on fresh empty DB preserves both pg_restore failed (rc=2) and cleanup errors
                    cf_db = f"rr_cf_dst_{suffix}"
                    cf_url = urlunparse(parsed._replace(path=f"/{cf_db}"))
                    with psycopg.connect(self.pg_url, autocommit=True) as admin_conn:
                        admin_conn.execute(f'CREATE DATABASE "{cf_db}"')
                        admin_conn.execute(f'GRANT CONNECT ON DATABASE "{cf_db}" TO PUBLIC')
                    try:
                        call_n = {"n": 0}
                        def flaky_open(url):
                            call_n["n"] += 1
                            if call_n["n"] >= 2:
                                raise RuntimeError("cleanup conn down")
                            return real_open_conn(url)
                        with patch.dict(os.environ, {"RESTORE_AUTHORIZATION_KEY": "ci-pg17-restore-auth-key", "RESTORE_AUTH_DB": str(Path(tmp) / "cli_nonces.db"), "RESTORE_ALLOWED_OWNER": "rr", "RESTORE_ALLOWED_DB": cf_db}):
                            with patch("backup.restore_manager.open_connection", side_effect=flaky_open), \
                                 patch("backup.restore_manager.subprocess.run", return_value=MagicMock(returncode=2, stderr="fatal")):
                                with self.assertRaises(RestoreRecoveryRequiredError) as ctx:
                                    restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), cf_url, authorization_token=issue_restore_authorization(bid, cf_url))
                                self.assertTrue(ctx.exception.recovery_required)
                                self.assertEqual(ctx.exception.database_name, cf_db)
                                self.assertIn("cleanup conn down", str(ctx.exception))
                                self.assertIn("pg_restore failed (rc=2)", str(ctx.exception))
                    finally:
                        with psycopg.connect(self.pg_url, autocommit=True) as admin_conn:
                            admin_conn.execute(f'DROP DATABASE IF EXISTS "{cf_db}" WITH (FORCE)')

                    # F2. Cleanup GRANT failure & cleanup commit ambiguous outcomes (server commit vs rollback)
                    for mode in ("grant_fail", "commit_ok_err", "commit_rb_err"):
                        m_db = f"rr_c_{mode}_{suffix}"
                        m_url = urlunparse(parsed._replace(path=f"/{m_db}"))
                        with psycopg.connect(self.pg_url, autocommit=True) as admin_conn:
                            admin_conn.execute(f'CREATE DATABASE "{m_db}"')
                            admin_conn.execute(f'GRANT CONNECT ON DATABASE "{m_db}" TO PUBLIC')
                            m_orig = sorted(admin_conn.execute(
                                "SELECT rg.rolname, CASE WHEN a.grantee = 0 THEN '-' ELSE re.rolname END, a.privilege_type, a.is_grantable "
                                "FROM pg_database d, LATERAL aclexplode(d.datacl) a "
                                "JOIN pg_roles rg ON rg.oid = a.grantor LEFT JOIN pg_roles re ON re.oid = a.grantee "
                                "WHERE d.datname = %s", (m_db,)
                            ).fetchall())
                        try:
                            class _CleanupFaultConn:
                                def __init__(self, inner, fault_mode: str):
                                    self._inner = inner
                                    self._mode = fault_mode
                                def execute(self, sql, *a, **kw):
                                    if self._mode == "grant_fail" and "GRANT CONNECT" in sql:
                                        raise RuntimeError("cleanup grant failed")
                                    return self._inner.execute(sql, *a, **kw)
                                def commit(self):
                                    if self._mode == "commit_ok_err":
                                        self._inner.commit()
                                        raise RuntimeError("cleanup commit lost")
                                    if self._mode == "commit_rb_err":
                                        self._inner.rollback()
                                        raise RuntimeError("cleanup commit lost")
                                    return self._inner.commit()
                                def close(self):
                                    self._inner.close()

                            m_n = {"n": 0}
                            def m_open(url, _fm=mode):
                                m_n["n"] += 1
                                c = real_open_conn(url)
                                return _CleanupFaultConn(c, _fm) if m_n["n"] == 2 else c

                            with patch.dict(os.environ, {"RESTORE_AUTHORIZATION_KEY": "ci-pg17-restore-auth-key", "RESTORE_AUTH_DB": str(Path(tmp) / "cli_nonces.db"), "RESTORE_ALLOWED_OWNER": "rr", "RESTORE_ALLOWED_DB": m_db}):
                                with patch("backup.restore_manager.open_connection", side_effect=m_open):
                                    with self.assertRaises(RestoreRecoveryRequiredError) as m_ctx:
                                        restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), m_url, authorization_token=issue_restore_authorization(bid, m_url))
                                    self.assertTrue(m_ctx.exception.recovery_required)
                                    self.assertEqual(m_ctx.exception.database_name, m_db)
                                    expected_msg = "cleanup grant failed" if mode == "grant_fail" else "cleanup commit lost"
                                    self.assertIn(expected_msg, str(m_ctx.exception))

                            with psycopg.connect(self.pg_url, autocommit=True) as admin_conn:
                                m_post = sorted(admin_conn.execute(
                                    "SELECT rg.rolname, CASE WHEN a.grantee = 0 THEN '-' ELSE re.rolname END, a.privilege_type, a.is_grantable "
                                    "FROM pg_database d, LATERAL aclexplode(d.datacl) a "
                                    "JOIN pg_roles rg ON rg.oid = a.grantor LEFT JOIN pg_roles re ON re.oid = a.grantee "
                                    "WHERE d.datname = %s", (m_db,)
                                ).fetchall())
                            if mode == "commit_ok_err":
                                self.assertEqual(m_post, m_orig)
                            else:
                                # grant_fail and commit_rb_err did not commit cleanup:
                                # verify exact post-revocation ACL state (unrelated privileges intact, CONNECT revoked)
                                expected_revoked = [e for e in m_orig if e[2] != "CONNECT"]
                                self.assertEqual(m_post, expected_revoked)
                        finally:
                            with psycopg.connect(self.pg_url, autocommit=True) as admin_conn:
                                admin_conn.execute(f'DROP DATABASE IF EXISTS "{m_db}" WITH (FORCE)')

                    # G. Special PostgreSQL role identifier with spaces & embedded quotes
                    sp_db = f"rr_sp_dst_{suffix}"
                    sp_url = urlunparse(parsed._replace(path=f"/{sp_db}"))
                    sp_role = f'rr role "sp" {suffix}'
                    sp_esc = sp_role.replace('"', '""')
                    with psycopg.connect(self.pg_url, autocommit=True) as admin_conn:
                        admin_conn.execute(f'CREATE DATABASE "{sp_db}"')
                        admin_conn.execute(f'CREATE ROLE "{sp_esc}" NOLOGIN')
                        admin_conn.execute(f'GRANT "{sp_esc}" TO rr WITH SET TRUE')
                        admin_conn.execute(f'GRANT ALL ON DATABASE "{sp_db}" TO "{sp_esc}" WITH GRANT OPTION')
                        admin_conn.execute(f'GRANT CONNECT ON DATABASE "{sp_db}" TO "{sp_esc}"')
                        admin_conn.execute(f'SET ROLE "{sp_esc}"')
                        admin_conn.execute(f'GRANT CONNECT ON DATABASE "{sp_db}" TO PUBLIC')
                        admin_conn.execute("RESET ROLE")
                        sp_orig = sorted(admin_conn.execute(
                            "SELECT rg.rolname, CASE WHEN a.grantee = 0 THEN '-' ELSE re.rolname END, a.privilege_type, a.is_grantable "
                            "FROM pg_database d, LATERAL aclexplode(d.datacl) a "
                            "JOIN pg_roles rg ON rg.oid = a.grantor LEFT JOIN pg_roles re ON re.oid = a.grantee "
                            "WHERE d.datname = %s", (sp_db,)
                        ).fetchall())
                    try:
                        with patch.dict(os.environ, {"RESTORE_AUTHORIZATION_KEY": "ci-pg17-restore-auth-key", "RESTORE_AUTH_DB": str(Path(tmp) / "cli_nonces.db"), "RESTORE_ALLOWED_OWNER": "rr", "RESTORE_ALLOWED_DB": sp_db}):
                            rs_sp = restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), sp_url, authorization_token=issue_restore_authorization(bid, sp_url))
                            self.assertTrue(rs_sp["ok"])
                        with psycopg.connect(self.pg_url, autocommit=True) as admin_conn:
                            sp_post = sorted(admin_conn.execute(
                                "SELECT rg.rolname, CASE WHEN a.grantee = 0 THEN '-' ELSE re.rolname END, a.privilege_type, a.is_grantable "
                                "FROM pg_database d, LATERAL aclexplode(d.datacl) a "
                                "JOIN pg_roles rg ON rg.oid = a.grantor LEFT JOIN pg_roles re ON re.oid = a.grantee "
                                "WHERE d.datname = %s", (sp_db,)
                            ).fetchall())
                            self.assertEqual(sp_post, sp_orig)
                    finally:
                        with psycopg.connect(self.pg_url, autocommit=True) as admin_conn:
                            admin_conn.execute(f'DROP DATABASE IF EXISTS "{sp_db}" WITH (FORCE)')
                            admin_conn.execute(f'REVOKE "{sp_esc}" FROM rr')
                            admin_conn.execute(f'DROP ROLE IF EXISTS "{sp_esc}"')
                finally:
                    with psycopg.connect(self.pg_url, autocommit=True) as admin_conn:
                        admin_conn.execute(f'DROP DATABASE IF EXISTS "{acl_db}" WITH (FORCE)')
                        admin_conn.execute(f'REVOKE "{grantor2}" FROM rr')
                        admin_conn.execute(f'DROP ROLE IF EXISTS "{grantor2}"')
                        admin_conn.execute(f'DROP ROLE IF EXISTS "{acl_role_noopt}"')
                        admin_conn.execute(f'DROP ROLE IF EXISTS "{acl_role}"')
                # Missing/wrong RESTORE_ALLOWED_OWNER or RESTORE_ALLOWED_DB must fail closed
                for bad_env in (
                    {"RESTORE_AUTHORIZATION_KEY": "ci-pg17-restore-auth-key", "RESTORE_AUTH_DB": str(Path(tmp) / "cli_nonces.db"), "RESTORE_ALLOWED_OWNER": "", "RESTORE_ALLOWED_DB": dst_db},
                    {"RESTORE_AUTHORIZATION_KEY": "ci-pg17-restore-auth-key", "RESTORE_AUTH_DB": str(Path(tmp) / "cli_nonces.db"), "RESTORE_ALLOWED_OWNER": "wrong_owner", "RESTORE_ALLOWED_DB": dst_db},
                    {"RESTORE_AUTHORIZATION_KEY": "ci-pg17-restore-auth-key", "RESTORE_AUTH_DB": str(Path(tmp) / "cli_nonces.db"), "RESTORE_ALLOWED_OWNER": "rr", "RESTORE_ALLOWED_DB": "wrong_db"},
                ):
                    with patch.dict(os.environ, bad_env):
                        with self.assertRaises(RuntimeError):
                            restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), dst_url, authorization_token=issue_restore_authorization(bid, dst_url))

                # Verify real restore-path SET FALSE denial using a non-superuser restore role
                restore_role = f"rr_restore_{suffix}"
                grantor_role = f"rr_grantor_{suffix}"
                grantee_role = f"rr_grantee_{suffix}"
                setfalse_db = f"rr_sf_dst_{suffix}"
                sf_url = urlunparse(parsed._replace(netloc=f"{restore_role}:sf_pw@{parsed.hostname}:{parsed.port or 5432}", path=f"/{setfalse_db}"))
                with psycopg.connect(self.pg_url, autocommit=True) as admin_conn:
                    admin_conn.execute(f'CREATE ROLE "{restore_role}" LOGIN PASSWORD \'sf_pw\'')
                    admin_conn.execute(f'CREATE ROLE "{grantor_role}" NOLOGIN')
                    admin_conn.execute(f'CREATE ROLE "{grantee_role}" NOLOGIN')
                    admin_conn.execute(f'CREATE DATABASE "{setfalse_db}" OWNER "{restore_role}"')
                    admin_conn.execute(f'GRANT "{grantor_role}" TO "{restore_role}" WITH SET FALSE')
                    admin_conn.execute(f'GRANT ALL ON DATABASE "{setfalse_db}" TO "{grantor_role}" WITH GRANT OPTION')
                    admin_conn.execute(f'SET ROLE "{grantor_role}"')
                    admin_conn.execute(f'GRANT CONNECT ON DATABASE "{setfalse_db}" TO "{grantee_role}"')
                    admin_conn.execute("RESET ROLE")
                    orig_datacl = admin_conn.execute("SELECT datacl::text FROM pg_database WHERE datname = %s", (setfalse_db,)).fetchone()[0]
                try:
                    with patch.dict(os.environ, {"RESTORE_AUTHORIZATION_KEY": "ci-pg17-restore-auth-key", "RESTORE_AUTH_DB": str(Path(tmp) / "cli_nonces.db"), "RESTORE_ALLOWED_OWNER": restore_role, "RESTORE_ALLOWED_DB": setfalse_db}):
                        sf_tok = issue_restore_authorization(bid, sf_url)
                        with patch("backup.restore_manager.subprocess.run") as mock_sub:
                            with self.assertRaises(RuntimeError):
                                restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), sf_url, authorization_token=sf_tok)
                            mock_sub.assert_not_called()
                    with psycopg.connect(self.pg_url, autocommit=True) as admin_conn:
                        after_datacl = admin_conn.execute("SELECT datacl::text FROM pg_database WHERE datname = %s", (setfalse_db,)).fetchone()[0]
                        self.assertEqual(after_datacl, orig_datacl)
                finally:
                    with psycopg.connect(self.pg_url, autocommit=True) as admin_conn:
                        admin_conn.execute(f'DROP DATABASE IF EXISTS "{setfalse_db}" WITH (FORCE)')
                        admin_conn.execute(f'REVOKE "{grantor_role}" FROM "{restore_role}"')
                        admin_conn.execute(f'DROP ROLE IF EXISTS "{grantee_role}"')
                        admin_conn.execute(f'DROP ROLE IF EXISTS "{grantor_role}"')
                        admin_conn.execute(f'DROP ROLE IF EXISTS "{restore_role}"')
        finally:
            with psycopg.connect(self.pg_url, autocommit=True) as admin_conn:
                admin_conn.execute(f'DROP DATABASE IF EXISTS "{src_db}" WITH (FORCE)')
                admin_conn.execute(f'DROP DATABASE IF EXISTS "{dst_db}" WITH (FORCE)')


class TestDurableNonceAndCanonicalIdentityStage4C3(unittest.TestCase):
    def test_cross_process_nonce_durability_and_atomic_race(self):
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            nonce_db = Path(tmp) / "shared_nonces.db"
            env = os.environ.copy()
            env["RESTORE_AUTH_DB"] = str(nonce_db)
            env["PYTHONPATH"] = str(BACKEND_DIR)

            script = (
                "import sys; "
                "from backup.restore_manager import _consume_nonce_durably; "
                "_consume_nonce_durably(sys.argv[1], 'bk-1', 9999999999)"
            )
            # First process consumes nonce
            r1 = subprocess.run([sys.executable, "-c", script, "nonce-abc"], env=env, capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0)

            # Separate fresh Python process must reject replay
            r2 = subprocess.run([sys.executable, "-c", script, "nonce-abc"], env=env, capture_output=True, text=True)
            self.assertNotEqual(r2.returncode, 0)

            # Two independent processes racing on the same nonce: exactly one succeeds
            p1 = subprocess.Popen([sys.executable, "-c", script, "nonce-race"], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            p2 = subprocess.Popen([sys.executable, "-c", script, "nonce-race"], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            rc1 = p1.wait()
            rc2 = p2.wait()
            p1.stdout.close(); p1.stderr.close()
            p2.stdout.close(); p2.stderr.close()
            self.assertEqual(sorted([rc1, rc2]).count(0), 1)

            # Unwritable / non-directory parent nonce store must fail closed
            not_a_dir = Path(tmp) / "not_a_dir"
            not_a_dir.write_text("file", encoding="utf-8")
            bad_env = {**env, "RESTORE_AUTH_DB": str(not_a_dir / "nonces.db")}
            r_bad = subprocess.run([sys.executable, "-c", script, "nonce-bad"], env=bad_env, capture_output=True, text=True)
            self.assertNotEqual(r_bad.returncode, 0)

    def test_canonical_pg_identity_normalization_and_conflicts(self):
        base = _canonical_pg_identity("postgresql://u:p@localhost:5432/my%20db")
        self.assertEqual(base, ("localhost", 5432, "my db"))
        self.assertEqual(_canonical_pg_identity("postgresql://u:p@127.0.0.1/my%20db"), base)
        self.assertEqual(_canonical_pg_identity("postgresql://u:p@[::1]:5432/my%20db"), base)
        self.assertEqual(_canonical_pg_identity("postgresql://u:p@localhost:5432?dbname=my%20db"), base)

        for bad in (
            "postgresql://u:p@localhost:5432/db1?host=h1&host=h2",
            "postgresql://u:p@hostA:5432/db1?host=hostB",
            "postgresql://u:p@localhost:5432/db1?dbname=db2",
        ):
            with self.assertRaises(ValueError):
                _canonical_pg_identity(bad)

    def test_production_restore_auth_key_requires_64_hex_chars(self):
        dst = "postgresql://u:p@localhost:5432/restore_db"
        with patch.dict(os.environ, {"RR_ENV": "production", "RESTORE_AUTHORIZATION_KEY": "a" * 64}):
            tok = issue_restore_authorization("bk-1", dst)
            self.assertEqual(len(tok.split(":")), 3)
        for bad_key in ("", "too-short", "g" * 64):
            with patch.dict(os.environ, {"RR_ENV": "production", "RESTORE_AUTHORIZATION_KEY": bad_key}):
                with self.assertRaises(RuntimeError):
                    issue_restore_authorization("bk-1", dst)
