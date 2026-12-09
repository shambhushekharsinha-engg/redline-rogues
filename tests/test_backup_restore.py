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
from backup.restore_manager import restore_postgres, restore_sqlite  # noqa: E402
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
            self.assertEqual(res["manifest"]["applied_migrations"], [1, 2])
            self.assertNotIn("sqlite://", json.dumps(res["manifest"]))

            # Existing destination rejected
            existing_dest = tmp_path / "existing.db"
            existing_dest.write_text("do-not-overwrite", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                restore_sqlite(bpath, mpath, f"sqlite:///{existing_dest.as_posix()}")

            # Isolated restore succeeds and preserves counts + migrations
            dest_target = f"sqlite:///{(tmp_path / 'restored.db').as_posix()}"
            restored = restore_sqlite(bpath, mpath, dest_target)
            self.assertTrue(restored["ok"])
            self.assertEqual(restored["integrity_report"]["counts"]["users"], 1)
            self.assertEqual(restored["integrity_report"]["counts"]["browser_game_saves"], 1)
            self.assertEqual(restored["integrity_report"]["applied_migrations"], [1, 2])

    def test_corrupted_backup_missing_manifest_unsupported_format_and_path_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src_target = f"sqlite:///{(tmp_path / 'src.db').as_posix()}"
            self._seed_sqlite(src_target)
            bdir = tmp_path / "backups"
            res = backup_sqlite(src_target, bdir, backup_id="bk-corrupt")
            bpath = Path(res["backup_path"])
            mpath = Path(res["manifest_path"])

            # Path traversal rejected
            with self.assertRaises(ValueError):
                resolve_safe_backup_path(bdir, "../evil.sqlite3")

            # Corrupted backup rejected
            bpath.write_bytes(bpath.read_bytes()[:-4] + b"XXXX")
            with self.assertRaises(ValueError):
                validate_manifest(mpath, bpath)

            # Unsupported format rejected
            manifest_data = json.loads(mpath.read_text(encoding="utf-8"))
            manifest_data["format"] = "unsupported_fmt"
            mpath.write_text(json.dumps(manifest_data), encoding="utf-8")
            with self.assertRaises(ValueError):
                validate_manifest(mpath, bpath)

            # Missing manifest rejected
            mpath.unlink()
            with self.assertRaises(FileNotFoundError):
                validate_manifest(mpath, bpath)

    def test_retention_requires_confirmation_and_never_deletes_only_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src_target = f"sqlite:///{(tmp_path / 'src.db').as_posix()}"
            self._seed_sqlite(src_target)
            bdir = tmp_path / "backups"

            backup_sqlite(src_target, bdir, backup_id="bk-1")
            with self.assertRaises(PermissionError):
                apply_retention(bdir, max_count=1, confirm_delete=False)

            # Never deletes the only backup
            r_one = apply_retention(bdir, max_count=1, max_age_days=0, confirm_delete=True)
            self.assertEqual(r_one["deleted"], [])
            self.assertEqual(len(r_one["kept"]), 1)

            backup_sqlite(src_target, bdir, backup_id="bk-2")
            r_two = apply_retention(bdir, max_count=1, confirm_delete=True)
            self.assertEqual(len(r_two["deleted"]), 1)
            self.assertEqual(len(r_two["kept"]), 1)

    def test_postgres_backup_and_restore_command_flow(self):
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
                "applied_migrations": [1, 2],
            }

            def fake_run(cmd, **kwargs):
                if cmd[0] == "pg_dump" and "--version" not in cmd:
                    out_arg = [a for a in cmd if a.startswith("--file=")][0]
                    Path(out_arg.split("=", 1)[1]).write_bytes(b"PGDMP_SYNTHETIC_BACKUP")
                return MagicMock(returncode=0, stdout="pg_dump (PostgreSQL) 16.0")

            with patch("backup.backup_manager.collect_integrity_report", return_value=good_report), \
                 patch("backup.restore_manager.collect_integrity_report", return_value=good_report), \
                 patch("backup.backup_manager.subprocess.run", side_effect=fake_run), \
                 patch("backup.restore_manager.subprocess.run", side_effect=fake_run):
                bk = backup_postgres("postgresql://u:p@localhost:5432/redline_test", bdir, backup_id="pg-1")
                self.assertEqual(bk["manifest"]["format"], "pg_custom")
                rs = restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), "postgresql://u:p@localhost:5432/redline_restore_test")
                self.assertTrue(rs["ok"])
