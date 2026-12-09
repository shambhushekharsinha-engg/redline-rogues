#!/usr/bin/env python3
"""Repeatable staging smoke-test runner for Redline Rogues.

Requires explicit STAGING_BASE_URL (never defaults to production).
Uses isolated test accounts and sanitized output.
"""
import os
import sys
import uuid
import urllib.request
import json


def _req(base: str, method: str, path: str, body=None, token: str = ""):
    url = f"{base.rstrip('/')}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def main() -> int:
    base = os.getenv("STAGING_BASE_URL", "").strip()
    if not base:
        print("STAGING_BASE_URL is not set; skipping live staging smoke test.")
        return 0

    st, health = _req(base, "GET", "/api/health")
    assert st == 200 and health.get("status") == "ok", "Liveness check failed"

    st, ready = _req(base, "GET", "/api/ready")
    assert st == 200 and ready.get("status") == "ready", "Readiness check failed"

    # Guest auth + profile + initialize
    st, guest = _req(base, "POST", "/api/auth/guest")
    assert st == 200 and "access_token" in guest, "Guest auth failed"
    token = guest["access_token"]

    st, prof = _req(base, "GET", "/api/v15/profile", token=token)
    assert st == 200 and prof.get("browser_save") is None, "Profile should start without browser_save"

    st, init_res = _req(base, "POST", "/api/v15/profile/initialize", {"request_id": str(uuid.uuid4())}, token=token)
    assert st == 200 and init_res["browser_save"]["version"] == 1, "Initialize failed"

    print("PASS: Staging smoke checks succeeded.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
