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


def _run_policy_check(
    *,
    env_var: str,
    bad_val: str,
    expected_substr: str,
    label: str,
    error_code: str,
    backup_path: Path,
    manifest_path: Path,
    dst_url: str,
    backup_id: str,
) -> bool:
    orig = os.environ.get(env_var)
    os.environ[env_var] = bad_val
    try:
        restore_postgres(
            backup_path,
            manifest_path,
            dst_url,
            authorization_token=issue_restore_authorization(backup_id, dst_url),
        )
        print(f"FAIL [{error_code}]: {label} was not rejected")
        return False
    except RuntimeError as exc:
        if expected_substr in str(exc):
            print(f"PASS: {label} rejected")
            return True
        print(f"FAIL [{error_code}]: {label} raised unexpected RuntimeError")
        return False
    except Exception as exc:
        print(f"FAIL [{error_code}]: {label} raised unexpected {type(exc).__name__}")
        return False
    finally:
        if orig is None:
            os.environ.pop(env_var, None)
        else:
            os.environ[env_var] = orig


def _run_validation() -> int:
    src_url = os.getenv("STAGING_PG_SOURCE_URL", "").strip()
    dst_url = os.getenv("STAGING_PG_RESTORE_URL", "").strip()
    if not src_url or not dst_url:
        print("PENDING: STAGING_PG_SOURCE_URL / STAGING_PG_RESTORE_URL not set; external restore validation pending.")
        return 0

    with tempfile.TemporaryDirectory() as tmp:
        bdir = Path(tmp) / "staging_backups"
        try:
            bk = backup_postgres(src_url, bdir)
            bid = bk["manifest"]["backup_id"]
            bpath = Path(bk["backup_path"])
            mpath = Path(bk["manifest_path"])
        except Exception as exc:
            print(f"FAIL [BACKUP_FAILED]: backup_postgres failed ({type(exc).__name__})")
            return 1
        print("PASS: backup_postgres + manifest/checksum")

        # Invalid authorization must fail closed
        try:
            restore_postgres(bpath, mpath, dst_url, authorization_token="invalid")
            print("FAIL [INVALID_AUTH_REJECTION_UNEXPECTED]: invalid authorization was not rejected")
            return 1
        except RuntimeError as exc:
            if "authorization_token" in str(exc):
                print("PASS: invalid authorization rejected")
            else:
                print("FAIL [INVALID_AUTH_REJECTION_UNEXPECTED]: invalid authorization raised unexpected RuntimeError")
                return 1
        except Exception as exc:
            print(f"FAIL [INVALID_AUTH_REJECTION_UNEXPECTED]: invalid authorization raised unexpected {type(exc).__name__}")
            return 1

        # Wrong RESTORE_ALLOWED_OWNER must fail with owner policy error
        if not _run_policy_check(
            env_var="RESTORE_ALLOWED_OWNER",
            bad_val="invalid_staging_owner",
            expected_substr="Destination database owner does not satisfy dedicated restore policy.",
            label="wrong RESTORE_ALLOWED_OWNER",
            error_code="OWNER_POLICY_CHECK_FAILED",
            backup_path=bpath,
            manifest_path=mpath,
            dst_url=dst_url,
            backup_id=bid,
        ):
            return 1

        # Wrong RESTORE_ALLOWED_DB must fail with DB allowlist policy error
        if not _run_policy_check(
            env_var="RESTORE_ALLOWED_DB",
            bad_val="invalid_staging_db",
            expected_substr="Destination database does not match RESTORE_ALLOWED_DB.",
            label="wrong RESTORE_ALLOWED_DB",
            error_code="DATABASE_POLICY_CHECK_FAILED",
            backup_path=bpath,
            manifest_path=mpath,
            dst_url=dst_url,
            backup_id=bid,
        ):
            return 1

        # Authorized restore into dedicated empty staging DB
        try:
            tok = issue_restore_authorization(bid, dst_url)
            rs = restore_postgres(bpath, mpath, dst_url, authorization_token=tok)
        except Exception as exc:
            print(f"FAIL [AUTHORIZED_RESTORE_FAILED]: authorized restore failed ({type(exc).__name__})")
            return 1
        if not rs.get("ok"):
            print("FAIL [AUTHORIZED_RESTORE_FAILED]: authorized restore did not return ok=True")
            return 1
        print("PASS: authorized isolated restore + ACL & integrity verification")

        # Replay of consumed token must fail closed
        try:
            restore_postgres(bpath, mpath, dst_url, authorization_token=tok)
            print("FAIL [NONCE_REPLAY_CHECK_FAILED]: replay token was not rejected")
            return 1
        except RuntimeError as exc:
            if "already been consumed" in str(exc) or "replay" in str(exc):
                print("PASS: replay/duplicate nonce rejected")
            else:
                print("FAIL [NONCE_REPLAY_CHECK_FAILED]: replay check raised unexpected RuntimeError")
                return 1
        except Exception as exc:
            print(f"FAIL [NONCE_REPLAY_CHECK_FAILED]: replay check raised unexpected {type(exc).__name__}")
            return 1

        print("PENDING: worker-restart nonce persistence (requires live staging container restart)")
        print("PENDING: multi-worker shared RESTORE_AUTH_DB (requires live multi-worker staging host)")

    return 0


def main() -> int:
    try:
        return _run_validation()
    except Exception as exc:
        print(f"FAIL [UNEXPECTED_HARNESS_ERROR]: unhandled {type(exc).__name__}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
