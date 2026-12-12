import functools
import http.server
import os
import socketserver
import threading
import unittest

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND_DIR = os.path.join(REPO_ROOT, "frontend")


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class TestPhase6BrowserPlaywright(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            raise unittest.SkipTest("Playwright not installed")
        handler = functools.partial(QuietHandler, directory=FRONTEND_DIR)
        cls.httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "httpd"):
            cls.httpd.shutdown()
            cls.httpd.server_close()

    def test_viewports_and_settings_modal(self):
        viewports = [
            (1920, 1080),
            (1366, 768),
            (1024, 768),
            (390, 844),
        ]
        url = f"http://127.0.0.1:{self.port}/index.html"
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(headless=True)
            except Exception as exc:
                self.skipTest(f"Chromium unavailable: {exc}")
            try:
                for width, height in viewports:
                    with self.subTest(viewport=f"{width}x{height}"):
                        page = browser.new_page(viewport={"width": width, "height": height})
                        page_errors = []
                        page.on("pageerror", lambda err: page_errors.append(str(err)))
                        page.goto(url, wait_until="domcontentloaded", timeout=15000)

                        # Open settings modal directly via Game.toggleSettingsModal()
                        has_modal = page.evaluate("() => !!document.getElementById('settingsModal')")
                        self.assertTrue(has_modal)
                        page.evaluate("() => { if (window.Game && Game.toggleSettingsModal) Game.toggleSettingsModal(); }")
                        modal_hidden = page.evaluate("() => document.getElementById('settingsModal').classList.contains('hidden')")
                        self.assertFalse(modal_hidden)

                        # Verify sliders and keybind grid exist
                        sliders = page.evaluate("() => ['volMaster','volSfx','volEngine','volAmbient'].every(id => !!document.getElementById(id))")
                        self.assertTrue(sliders)

                        # Close modal
                        page.evaluate("() => { if (window.Game && Game.toggleSettingsModal) Game.toggleSettingsModal(); }")
                        self.assertEqual(page_errors, [])
                        page.close()

                # Controlled Cloud Conflict preview, XSS safety, and resolution state checks
                page = browser.new_page(viewport={"width": 1366, "height": 768})
                page_errors = []
                page.on("pageerror", lambda err: page_errors.append(str(err)))
                page.goto(url, wait_until="domcontentloaded", timeout=15000)
                xss_and_diff = page.evaluate("""() => {
                  window.__xss = false;
                  if (!window.Game) return { skipped: true };
                  let activeSave = { cash: 1200, level: 3, theme: 'neon' };
                  let status = 'Conflict';
                  Game.cloud = {
                    getState: () => ({ status, accessToken: 'tok', profile: { runner_name: 'Tester' } }),
                    getConflictDiffPreview: () => ({
                      local: { cash: activeSave.cash, level: activeSave.level, completedParts: 5, garageLevel: 2, updatedAt: '<img src=x onerror="window.__xss=true">' },
                      cloud: { cash: 9500, level: 7, completedParts: 14, garageLevel: 4, updatedAt: '2026-12-11T10:00:00Z' }
                    }),
                    resolveConflictUseCloud: () => {
                      activeSave = { cash: 9500, level: 7, theme: activeSave.theme };
                      status = 'Cloud Synced';
                      return true;
                    },
                    resolveConflictUploadLocal: () => {
                      status = 'Cloud Synced';
                      return Promise.resolve(true);
                    }
                  };
                  Game.renderCloudSyncUI(Game.cloud.getState());
                  const bar = document.getElementById('cloudConflictBar');
                  const diff = document.getElementById('cloudConflictDiff');
                  const imgCount = diff.querySelectorAll('img').length;
                  const diffText = diff.textContent;
                  const barHiddenBefore = bar.classList.contains('hidden');
                  Game.cloudUseCloud();
                  Game.renderCloudSyncUI(Game.cloud.getState());
                  const barHiddenAfterCloud = bar.classList.contains('hidden');
                  const cashAfterCloud = activeSave.cash;
                  const themePreserved = activeSave.theme === 'neon';
                  return {
                    barHiddenBefore,
                    barHiddenAfterCloud,
                    cashAfterCloud,
                    themePreserved,
                    diffText,
                    imgCount
                  };
                }""")
                page.wait_for_timeout(50)
                xss_triggered = page.evaluate("() => !!window.__xss")
                self.assertFalse(xss_and_diff.get("barHiddenBefore"))
                self.assertTrue(xss_and_diff.get("barHiddenAfterCloud"))
                self.assertEqual(xss_and_diff.get("cashAfterCloud"), 9500)
                self.assertTrue(xss_and_diff.get("themePreserved"))
                self.assertEqual(xss_and_diff.get("imgCount"), 0)
                self.assertIn("1,200", xss_and_diff.get("diffText", ""))
                self.assertIn("9,500", xss_and_diff.get("diffText", ""))
                self.assertFalse(xss_triggered)
                self.assertEqual(page_errors, [])
                page.close()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
