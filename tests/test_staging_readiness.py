import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import main  # noqa: E402


class TestStagingReadinessStage4C4(unittest.TestCase):
    def test_liveness_and_readiness_endpoints(self):
        client = TestClient(main.app)
        h = client.get("/api/health")
        self.assertEqual(h.status_code, 200)
        self.assertEqual(h.json()["status"], "ok")

        r = client.get("/api/ready")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "ready")
        self.assertEqual(r.json()["migrations"], [1, 2, 3])

    def test_readiness_returns_503_on_db_outage_without_leaking_details(self):
        client = TestClient(main.app)
        with patch("db_backend.open_connection", side_effect=RuntimeError("secret_db_password_leak")):
            r = client.get("/api/ready")
        self.assertEqual(r.status_code, 503)
        body = r.json()
        self.assertEqual(body["status"], "not_ready")
        self.assertNotIn("secret_db_password_leak", str(body))
        # Liveness remains independent of DB outage
        self.assertEqual(client.get("/api/health").status_code, 200)
