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


class TestPhase7Features(unittest.TestCase):
    def test_phase7_data_weapons_and_contracts(self):
        script = f"""
        const fs = require('fs');
        const vm = require('vm');
        const code = fs.readFileSync({json.dumps(os.path.join(FRONTEND_JS, "data.js"))}, 'utf8');
        const sandbox = {{ window: {{}} }};
        sandbox.window.window = sandbox.window;
        vm.runInNewContext(code, sandbox);
        const gd = sandbox.window.GameData;
        const weaponsOk = gd.WEAPONS.every(w => typeof w.reloadTime === 'number' && typeof w.soundRadius === 'number');
        const contractsOk = Array.isArray(gd.SYNDICATE_CONTRACTS) && gd.SYNDICATE_CONTRACTS.length >= 3
          && gd.SYNDICATE_CONTRACTS.every(c => c.id && c.secondary && c.checkpoint && c.reward > 0);
        console.log(JSON.stringify({{ weaponsOk, contractsOk, contractCount: gd.SYNDICATE_CONTRACTS.length }}));
        """
        res = run_node(script)
        self.assertTrue(res["weaponsOk"])
        self.assertTrue(res["contractsOk"])
        self.assertGreaterEqual(res["contractCount"], 3)

    def test_phase7_controls_reload_and_gamepad(self):
        script = f"""
        const fs = require('fs');
        const vm = require('vm');
        const code = fs.readFileSync({json.dumps(os.path.join(FRONTEND_JS, "controls.js"))}, 'utf8');
        let reloaded = false;
        let interacted = false;
        const store = {{}};
        const sandbox = {{
          window: {{
            addEventListener() {{}},
            localStorage: {{
              getItem: k => store[k] || null,
              setItem: (k, v) => {{ store[k] = v; }},
              removeItem: k => {{ delete store[k]; }}
            }}
          }},
          document: {{ getElementById: () => null }},
          navigator: {{
            maxTouchPoints: 0,
            getGamepads: () => [{{
              connected: true,
              axes: [0.8, -0.5, 0.5, 0.0],
              buttons: [
                {{ pressed: true }},  // A
                {{ pressed: false }}, // B
                {{ pressed: true }},  // X -> reload
                {{ pressed: true }},  // Y -> interact
                {{ pressed: false }},
                {{ pressed: false }},
                {{ pressed: false }},
                {{ pressed: true }}   // RT -> fire
              ]
            }}]
          }}
        }};
        sandbox.window.window = sandbox.window;
        sandbox.window.document = sandbox.document;
        sandbox.window.navigator = sandbox.navigator;
        vm.runInNewContext(code, sandbox);
        const Input = sandbox.window.Input;
        const cbs = {{ onReload: () => {{ reloaded = true; }}, onInteract: () => {{ interacted = true; }} }};
        Input.pollGamepad(0.016, cbs);
        console.log(JSON.stringify({{
          hasReloadKey: Input.keybinds.reload === 'KeyR',
          gpConnected: Input.gpConnected,
          joyX: Input.joyX,
          mouseDown: Input.mouseDown,
          reloaded,
          interacted
        }}));
        """
        res = run_node(script)
        self.assertTrue(res["hasReloadKey"])
        self.assertTrue(res["gpConnected"])
        self.assertAlmostEqual(res["joyX"], 0.8)
        self.assertTrue(res["mouseDown"])
        self.assertTrue(res["reloaded"])
        self.assertTrue(res["interacted"])

    def test_phase7_syndicate_contracts_and_checkpoints(self):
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
          save: {{ cash: 0 }},
          spawned: 0,
          spawnNPC() {{ this.spawned++; }},
          toast() {{}},
          setObjective() {{}},
          clearWaypoint() {{}},
          persistSave() {{}}
        }};
        const started = MD.startContract(game, 'contract_harbor_purge');
        const cp = MD.loadCheckpoint();
        for (let i = 0; i < 6; i++) {{
          MD.onContractKill(game, i < 2, false);
        }}
        // Corrupted checkpoint should return null
        store['rr_checkpoint_v1'] = '{{bad_json';
        const badCp = MD.loadCheckpoint();
        console.log(JSON.stringify({{
          started,
          spawned: game.spawned,
          cashAfter: game.save.cash,
          cpValid: !!(cp && cp.x === 68 && cp.z === -42),
          badCpIsNull: badCp === null
        }}));
        """
        res = run_node(script)
        self.assertTrue(res["started"])
        self.assertEqual(res["spawned"], 6)
        self.assertEqual(res["cashAfter"], 2450)  # 1800 + 650 headshot bonus
        self.assertTrue(res["cpValid"])
        self.assertTrue(res["badCpIsNull"])


if __name__ == "__main__":
    unittest.main()
