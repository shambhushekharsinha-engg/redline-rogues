"""Unittest wrapper for Stage 4A frontend cloud-sync Node.js tests."""
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TestFrontendCloudSyncStage4A(unittest.TestCase):
    def test_frontend_cloud_sync_js_suite(self):
        res = subprocess.run(
            ["node", str(ROOT / "tests" / "test_frontend_cloud_sync.js")],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, res.stdout + "\n" + res.stderr)


if __name__ == "__main__":
    unittest.main()
