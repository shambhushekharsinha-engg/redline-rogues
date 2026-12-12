#!/usr/bin/env python3
"""Repeatable staging smoke-test runner for Redline Rogues.

Requires explicit STAGING_BASE_URL (never defaults to production).
Pass --strict or set STAGING_STRICT=1 to fail non-zero when STAGING_BASE_URL is absent.
Note: Backup/restore against a real PostgreSQL staging database remains a separate
required validation until actually executed against an isolated staging host.
"""
import argparse
import http.cookiejar
import json
import os
import sys
import urllib.error
import urllib.request
import uuid


def _make_opener():
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def _req(opener, base: str, method: str, path: str, body=None, token: str = "", origin: str = ""):
    url = f"{base.rstrip('/')}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if origin:
        headers["Origin"] = origin
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with opener.open(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8") if err.fp else "{}"
        return err.code, json.loads(raw or "{}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Redline Rogues staging smoke test")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if STAGING_BASE_URL is not set")
    args = parser.parse_args()

    strict = args.strict or os.getenv("STAGING_STRICT", "").strip() in ("1", "true", "yes")
    base = os.getenv("STAGING_BASE_URL", "").strip()
    if not base:
        msg = "STAGING_BASE_URL is not set."
        if strict:
            print(f"FAIL: {msg}", file=sys.stderr)
            return 2
        print(f"SKIP: {msg}")
        return 0

    opener = _make_opener()
    origin = base.rstrip("/")

    st, health = _req(opener, base, "GET", "/api/health")
    assert st == 200 and health.get("status") == "ok", "Liveness check failed"

    st, ready = _req(opener, base, "GET", "/api/ready")
    assert st == 200 and ready.get("status") == "ready", "Readiness check failed"

    st, guest = _req(opener, base, "POST", "/api/auth/guest")
    assert st == 200 and "access_token" in guest, "Guest auth failed"
    token = guest["access_token"]

    st, prof = _req(opener, base, "GET", "/api/v15/profile", token=token)
    assert st == 200 and prof.get("browser_save") is None, "Profile should start without browser_save"

    st, init_res = _req(opener, base, "POST", "/api/v15/profile/initialize", {"request_id": str(uuid.uuid4())}, token=token)
    assert st == 200 and init_res["browser_save"]["version"] == 1, "Initialize failed"
    save_payload = dict(init_res["browser_save"]["save"])
    save_payload["cash"] = 250

    req_id = str(uuid.uuid4())
    update_body = {"request_id": req_id, "expected_version": 1, "save": save_payload}
    st, up1 = _req(opener, base, "PUT", "/api/v15/profile/browser-save", update_body, token=token)
    assert st == 200 and up1["browser_save"]["version"] == 2, "Cloud-save update failed"

    # Idempotent retry with same request_id + payload
    st, up_retry = _req(opener, base, "PUT", "/api/v15/profile/browser-save", update_body, token=token)
    assert st == 200 and up_retry["browser_save"]["version"] == 2, "Idempotent retry failed"

    # Verify persisted save/version via profile GET
    st, prof_after = _req(opener, base, "GET", "/api/v15/profile", token=token)
    assert st == 200 and prof_after["browser_save"]["version"] == 2, "Profile GET version mismatch"
    assert prof_after["browser_save"]["save"]["cash"] == 250, "Profile GET persisted cash mismatch"

    # Stale version conflict
    stale_body = {"request_id": str(uuid.uuid4()), "expected_version": 1, "save": save_payload}
    st, _ = _req(opener, base, "PUT", "/api/v15/profile/browser-save", stale_body, token=token)
    assert st == 409, f"Expected 409 stale-version conflict, got {st}"

    # Refresh & logout
    st, ref = _req(opener, base, "POST", "/api/auth/refresh", token=token, origin=origin)
    assert st == 200 and "access_token" in ref, "Refresh rotation failed"
    st, _ = _req(opener, base, "POST", "/api/auth/logout", token=ref["access_token"], origin=origin)
    assert st == 200, "Logout failed"

    print("PASS: Staging smoke checks succeeded.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
