import contextlib
import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import staging_restore_validation as harness  # noqa: E402


class StagingRestoreValidationTests(unittest.TestCase):
    def _run_main_captured(self) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = harness.main()
        return code, buf.getvalue()

    def test_missing_config_returns_pending_exit_zero(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            code, out = self._run_main_captured()
        self.assertEqual(code, 0)
        self.assertIn("PENDING:", out)

    def test_owner_and_db_policy_checks_pass_and_restore_env_absent_and_populated(self):
        secret_src = "postgresql://user:SuperSecretPass@staging-host:5432/app_db"
        secret_dst = "postgresql://user:SuperSecretPass@staging-host:5432/restore_db"
        env = {
            "STAGING_PG_SOURCE_URL": secret_src,
            "STAGING_PG_RESTORE_URL": secret_dst,
            "RESTORE_ALLOWED_OWNER": "orig_owner",
            # RESTORE_ALLOWED_DB intentionally absent initially
        }

        def fake_backup(src_url, bdir):
            bdir.mkdir(parents=True, exist_ok=True)
            bp = bdir / "bk.dump"
            mp = bdir / "bk.json"
            bp.write_text("dump", encoding="utf-8")
            mp.write_text("{}", encoding="utf-8")
            return {"manifest": {"backup_id": "bk-1"}, "backup_path": str(bp), "manifest_path": str(mp)}

        call_state = {"authorized_done": False}

        def fake_restore(bpath, mpath, dst_url, authorization_token=None):
            if authorization_token == "invalid":
                raise RuntimeError("Invalid authorization_token")
            if os.environ.get("RESTORE_ALLOWED_OWNER") == "invalid_staging_owner":
                raise RuntimeError("Destination database owner does not satisfy dedicated restore policy.")
            if os.environ.get("RESTORE_ALLOWED_DB") == "invalid_staging_db":
                raise RuntimeError("Destination database does not match RESTORE_ALLOWED_DB.")
            if not call_state["authorized_done"]:
                call_state["authorized_done"] = True
                return {"ok": True}
            raise RuntimeError("authorization_token nonce has already been consumed")

        with (
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.object(harness, "backup_postgres", side_effect=fake_backup),
            mock.patch.object(harness, "issue_restore_authorization", return_value="tok-secret-123"),
            mock.patch.object(harness, "restore_postgres", side_effect=fake_restore),
        ):
            code, out = self._run_main_captured()
            self.assertEqual(os.environ.get("RESTORE_ALLOWED_OWNER"), "orig_owner")
            self.assertNotIn("RESTORE_ALLOWED_DB", os.environ)

        self.assertEqual(code, 0)
        self.assertIn("PASS: wrong RESTORE_ALLOWED_OWNER rejected", out)
        self.assertIn("PASS: wrong RESTORE_ALLOWED_DB rejected", out)
        self.assertIn("PASS: authorized isolated restore + ACL & integrity verification", out)
        self.assertIn("PENDING: worker-restart nonce persistence", out)
        self.assertIn("PENDING: multi-worker shared RESTORE_AUTH_DB", out)
        self.assertNotIn("SuperSecretPass", out)
        self.assertNotIn("tok-secret-123", out)

    def test_unrelated_runtime_error_not_treated_as_pass_and_no_secret_leak(self):
        env = {
            "STAGING_PG_SOURCE_URL": "postgresql://u:SecretPass1@h:5432/src",
            "STAGING_PG_RESTORE_URL": "postgresql://u:SecretPass2@h:5432/dst",
        }

        def fake_backup(src_url, bdir):
            bdir.mkdir(parents=True, exist_ok=True)
            bp = bdir / "bk.dump"
            mp = bdir / "bk.json"
            bp.write_text("dump", encoding="utf-8")
            mp.write_text("{}", encoding="utf-8")
            return {"manifest": {"backup_id": "bk-1"}, "backup_path": str(bp), "manifest_path": str(mp)}

        def fake_restore(bpath, mpath, dst_url, authorization_token=None):
            if authorization_token == "invalid":
                raise RuntimeError("Invalid authorization_token")
            raise RuntimeError("connection failed: postgresql://u:SecretPass2@h:5432/dst token=SecretTok99")

        with (
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.object(harness, "backup_postgres", side_effect=fake_backup),
            mock.patch.object(harness, "issue_restore_authorization", return_value="SecretTok99"),
            mock.patch.object(harness, "restore_postgres", side_effect=fake_restore),
        ):
            code, out = self._run_main_captured()

        self.assertEqual(code, 1)
        self.assertIn("FAIL [OWNER_POLICY_CHECK_FAILED]:", out)
        self.assertNotIn("SecretPass1", out)
        self.assertNotIn("SecretPass2", out)
        self.assertNotIn("SecretTok99", out)

    def test_top_level_unexpected_exception_is_sanitized(self):
        with mock.patch.object(harness, "_run_validation", side_effect=ValueError("raw secret=TopSecretValue")):
            code, out = self._run_main_captured()
        self.assertEqual(code, 1)
        self.assertIn("FAIL [UNEXPECTED_HARNESS_ERROR]: unhandled ValueError", out)
        self.assertNotIn("TopSecretValue", out)
        self.assertNotIn("Traceback", out)


if __name__ == "__main__":
    unittest.main()
