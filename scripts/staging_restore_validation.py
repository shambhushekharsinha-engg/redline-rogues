#!/usr/bin/env python3
"""External staging PostgreSQL backup/restore validation harness.

Outputs explicit PASS / FAIL / PENDING outcomes without exposing secrets.
"""
import os
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from backup.backup_manager import backup_postgres  # noqa: E402
from backup.restore_manager import issue_restore_authorization, restore_postgres  # noqa: E402


def main() -> int:
    src_url = os.getenv("STAGING_PG_SOURCE_URL", "").strip()
    dst_url = os.getenv("STAGING_PG_RESTORE_URL", "").strip()
    if not src_url or not dst_url:
        print("PENDING: STAGING_PG_SOURCE_URL / STAGING_PG_RESTORE_URL not set; external restore validation pending.")
        return 0

    with tempfile.TemporaryDirectory() as tmp:
        bdir = Path(tmp) / "staging_backups"
        bk = backup_postgres(src_url, bdir)
        bid = bk["manifest"]["backup_id"]
        print("PASS: backup_postgres + manifest/checksum")

        # Invalid authorization must fail closed
        try:
            restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), dst_url, authorization_token="invalid")
            print("FAIL: invalid authorization was not rejected")
            return 1
        except RuntimeError:
            print("PASS: invalid authorization rejected")

        # Wrong owner / wrong DB must fail closed
        orig_owner = os.environ.get("RESTORE_ALLOWED_OWNER", "")
        os.environ["RESTORE_ALLOWED_OWNER"] = "invalid_staging_owner"
        try:
            restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), dst_url, authorization_token=issue_restore_authorization(bid, dst_url))
            print("FAIL: wrong RESTORE_ALLOWED_OWNER was not rejected")
            return 1
        except RuntimeError:
            print("PASS: wrong RESTORE_ALLOWED_OWNER rejected")
        finally:
            os.environ["RESTORE_ALLOWED_OWNER"] = orig_owner

        # Authorized restore into dedicated empty staging DB
        tok = issue_restore_authorization(bid, dst_url)
        rs = restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), dst_url, authorization_token=tok)
        assert rs["ok"] is True
        print("PASS: authorized isolated restore + ACL & integrity verification")

        # Replay of consumed token must fail closed
        try:
            restore_postgres(Path(bk["backup_path"]), Path(bk["manifest_path"]), dst_url, authorization_token=tok)
            print("FAIL: replay token was not rejected")
            return 1
        except RuntimeError:
            print("PASS: replay/duplicate nonce rejected")

        print("PENDING: worker-restart nonce persistence (requires live staging container restart)")
        print("PENDING: multi-worker shared RESTORE_AUTH_DB (requires live multi-worker staging host)")

    return 0


if __name__ == "__main__":
    sys.exit(main())
