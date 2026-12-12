import json
import os
import shutil
import subprocess
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND_JS = os.path.join(REPO_ROOT, "frontend", "js")
NODE_BIN = shutil.which("node")


def run_node(script: str) -> dict:
    if not NODE_BIN:
        raise unittest.SkipTest("Node.js not available")
    proc = subprocess.run(
        [NODE_BIN, "-e", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=15,
    )
    if proc.returncode != 0:
        raise AssertionError(f"Node script failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    return json.loads(proc.stdout.strip())


class TestPhase8Integration(unittest.TestCase):
    def test_all_three_contracts_lifecycle_and_payout_protection(self):
        script = f"""
        const fs = require('fs');
        const vm = require('vm');
        const dataCode = fs.readFileSync({json.dumps(os.path.join(FRONTEND_JS, "data.js"))}, 'utf8');
        const missionsCode = fs.readFileSync({json.dumps(os.path.join(FRONTEND_JS, "missions.js"))}, 'utf8');
        const store = {{}};
        const sandbox = {{
          window: {{}},
          document: {{ getElementById: () => null }},
          localStorage: {{
            getItem: k => store[k] || null,
            setItem: (k, v) => {{ store[k] = v; }},
            removeItem: k => {{ delete store[k]; }}
          }}
        }};
        sandbox.window.window = sandbox.window;
        sandbox.window.document = sandbox.document;
        sandbox.window.localStorage = sandbox.localStorage;
        vm.runInNewContext(dataCode, sandbox);
        vm.runInNewContext(missionsCode, sandbox);

        const MD = sandbox.window.MissionDirector;
        const game = {{
          player: {{ x: 0, z: 0, wanted: 0 }},
          vehicles: [],
          npcs: [],
          save: {{ cash: 0, completedContracts: [] }},
          spawned: 0,
          results: [],
          spawnNPC() {{ this.spawned++; }},
          toast() {{}},
          setObjective() {{}},
          setMissionBanner() {{}},
          clearWaypoint() {{}},
          persistSave() {{}},
          showContractResult(r) {{ this.results.push(r); }}
        }};

        // Invalid contract ID rejected
        const invalidOk = MD.startContract(game, 'contract_does_not_exist');

        // 1. Harbor Purge (6 kills, 2+ headshots -> 1800 + 650 = 2450)
        const c1 = MD.startContract(game, 'contract_harbor_purge');
        for (let i = 0; i < 8; i++) MD.onContractKill(game, i < 2, false); // extra kills ignored
        const cashAfterC1 = game.save.cash;

        // 2. Canyon Ambush (8 kills, no_death -> 2400 + 850 = 3250)
        const c2 = MD.startContract(game, 'contract_canyon_ambush');
        for (let i = 0; i < 8; i++) MD.onContractKill(game, false, false);
        const cashAfterC2 = game.save.cash;

        // 3. Citadel Blackout (10 kills, 4+ silenced -> 3200 + 1100 = 4300)
        const c3 = MD.startContract(game, 'contract_citadel_blackout');
        for (let i = 0; i < 10; i++) MD.onContractKill(game, false, i < 4);
        const cashAfterC3 = game.save.cash;

        // 4. Failure on death awards 0
        MD.startContract(game, 'contract_harbor_purge');
        MD.onPlayerDeath(game);
        const cashAfterDeath = game.save.cash;

        // 5. Checkpoint restore
        MD.startContract(game, 'contract_canyon_ambush');
        game.player.x = 0; game.player.z = 0;
        const restored = MD.restoreCheckpoint(game);

        console.log(JSON.stringify({{
          invalidOk, c1, c2, c3,
          cashAfterC1, cashAfterC2, cashAfterC3, cashAfterDeath,
          completedCount: game.save.completedContracts.length,
          resultsCount: game.results.length,
          restored,
          restoredX: game.player.x,
          restoredZ: game.player.z
        }}));
        """
        res = run_node(script)
        self.assertFalse(res["invalidOk"])
        self.assertTrue(res["c1"])
        self.assertTrue(res["c2"])
        self.assertTrue(res["c3"])
        self.assertEqual(res["cashAfterC1"], 2450)
        self.assertEqual(res["cashAfterC2"], 2450 + 3250)
        self.assertEqual(res["cashAfterC3"], 2450 + 3250 + 4300)
        self.assertEqual(res["cashAfterDeath"], res["cashAfterC3"])
        self.assertEqual(res["completedCount"], 3)
        self.assertEqual(res["resultsCount"], 4)
        self.assertTrue(res["restored"])
        self.assertEqual(res["restoredX"], -1600)
        self.assertEqual(res["restoredZ"], -1300)

    def test_gamepad_connect_disconnect_reconnect(self):
        script = f"""
        const fs = require('fs');
        const vm = require('vm');
        const code = fs.readFileSync({json.dumps(os.path.join(FRONTEND_JS, "controls.js"))}, 'utf8');
        let connected = true;
        const sandbox = {{
          window: {{ addEventListener() {{}}, localStorage: {{ getItem: () => null, setItem() {{}}, removeItem() {{}} }} }},
          document: {{ getElementById: () => null }},
          navigator: {{
            maxTouchPoints: 0,
            getGamepads: () => connected ? [{{
              connected: true,
              axes: [0.05, 0.05, 0, 0], // within deadzone
              buttons: [{{"pressed": false}}, {{"pressed": false}}, {{"pressed": false}}, {{"pressed": false}}, {{"pressed": false}}, {{"pressed": false}}, {{"pressed": false}}, {{"pressed": false}}]
            }}] : []
          }}
        }};
        sandbox.window.window = sandbox.window;
        sandbox.window.document = sandbox.document;
        sandbox.window.navigator = sandbox.navigator;
        vm.runInNewContext(code, sandbox);
        const Input = sandbox.window.Input;
        Input.pollGamepad(0.016, {{}});
        const s1 = {{ gp: Input.gpConnected, joyX: Input.joyX }};
        connected = false;
        Input.pollGamepad(0.016, {{}});
        const s2 = {{ gp: Input.gpConnected }};
        connected = true;
        Input.pollGamepad(0.016, {{}});
        const s3 = {{ gp: Input.gpConnected }};
        console.log(JSON.stringify({{ s1, s2, s3 }}));
        """
        res = run_node(script)
        self.assertTrue(res["s1"]["gp"])
        self.assertEqual(res["s1"]["joyX"], 0)
        self.assertFalse(res["s2"]["gp"])
        self.assertTrue(res["s3"]["gp"])


if __name__ == "__main__":
    unittest.main()
