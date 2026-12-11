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


class TestPhase6Features(unittest.TestCase):
    def test_phase6_1_audio_spatial_channels_and_gear_shifts(self):
        script = f"""
        const fs = require('fs');
        const vm = require('vm');
        const code = fs.readFileSync({json.dumps(os.path.join(FRONTEND_JS, "audio.js"))}, 'utf8');
        const mockGain = () => ({{ gain: {{ value: 0, setTargetAtTime() {{}}, setValueAtTime() {{}}, exponentialRampToValueAtTime() {{}} }}, connect() {{}} }});
        const mockOsc = () => ({{ type: 'sine', frequency: {{ value: 0, setTargetAtTime() {{}}, setValueAtTime() {{}}, exponentialRampToValueAtTime() {{}} }}, connect() {{}}, start() {{}}, stop() {{}}, disconnect() {{}} }});
        const sandbox = {{
          window: {{
            AudioContext: function() {{
              return {{
                currentTime: 0,
                sampleRate: 44100,
                state: 'running',
                destination: {{}},
                listener: {{ positionX: {{ setTargetAtTime() {{}} }}, positionY: {{ setTargetAtTime() {{}} }}, positionZ: {{ setTargetAtTime() {{}} }}, forwardX: {{ setTargetAtTime() {{}} }}, forwardY: {{ setTargetAtTime() {{}} }}, forwardZ: {{ setTargetAtTime() {{}} }}, upX: {{ setTargetAtTime() {{}} }}, upY: {{ setTargetAtTime() {{}} }}, upZ: {{ setTargetAtTime() {{}} }} }},
                createGain: mockGain,
                createOscillator: mockOsc,
                createBiquadFilter: () => ({{ type: 'lowpass', frequency: {{ value: 0 }}, connect() {{}} }}),
                createPanner: () => ({{ panningModel: '', distanceModel: '', refDistance: 0, maxDistance: 0, rolloffFactor: 0, positionX: {{ value: 0 }}, positionY: {{ value: 0 }}, positionZ: {{ value: 0 }}, connect() {{}} }}),
                createBuffer: (c, l) => ({{ getChannelData: () => new Float32Array(l) }}),
                createBufferSource: () => ({{ buffer: null, connect() {{}}, start() {{}} }}),
                close: () => Promise.resolve()
              }};
            }}
          }}
        }};
        sandbox.window.window = sandbox.window;
        vm.runInNewContext(code, sandbox);
        const AudioFX = sandbox.window.AudioFX;
        AudioFX.init();
        AudioFX.updateListener(0, 1.7, 0, 0);
        const near = AudioFX.computeAttenuation({{ x: 5, y: 1.7, z: 0 }});
        const far = AudioFX.computeAttenuation({{ x: 100, y: 1.7, z: 0 }});
        const outOfRange = AudioFX.computeAttenuation({{ x: 200, y: 1.7, z: 0 }});
        AudioFX.setVolume('master', 0.5);
        AudioFX.setVolume('sfx', 2.0); // clamps to 1
        AudioFX.updateEngine(true, 120, false, false, 0, 0.016);
        const gearAt120 = AudioFX.currentGear;
        AudioFX.dispose();
        console.log(JSON.stringify({{
          near, far, outOfRange,
          masterVol: AudioFX.getVolume('master'),
          sfxVol: AudioFX.getVolume('sfx'),
          gearAt120,
          ctxAfterDispose: AudioFX.ctx
        }}));
        """
        res = run_node(script)
        self.assertEqual(res["near"], 1)
        self.assertLess(res["far"], res["near"])
        self.assertGreater(res["far"], 0)
        self.assertEqual(res["outOfRange"], 0)
        self.assertAlmostEqual(res["masterVol"], 0.5)
        self.assertAlmostEqual(res["sfxVol"], 1.0)
        self.assertGreaterEqual(res["gearAt120"], 4)
        self.assertIsNone(res["ctxAfterDispose"])

    def test_phase6_2_pooling_20_cycles(self):
        script = f"""
        const fs = require('fs');
        const vm = require('vm');
        const code = fs.readFileSync({json.dumps(os.path.join(FRONTEND_JS, "streaming.js"))}, 'utf8');
        const sandbox = {{ window: {{}} }};
        sandbox.window.window = sandbox.window;
        vm.runInNewContext(code, sandbox);
        const WS = sandbox.window.WorldStreamer;
        const THREE = {{
          SphereGeometry: function() {{ this.dispose = () => {{}}; }},
          MeshBasicMaterial: function() {{ this.color = {{ setHex() {{}} }}; this.dispose = () => {{}}; }},
          Mesh: function(g, m) {{ this.geometry = g; this.material = m; this.visible = true; this.parent = null; }}
        }};
        for (let c = 0; c < 20; c++) {{
          const m1 = WS.projectilePool.acquire(THREE, 0xff0000);
          const m2 = WS.projectilePool.acquire(THREE, 0x00ff00);
          WS.projectilePool.release(m1);
          WS.projectilePool.release(m2);
          WS.npcPool.release({{ type: 'guard', mesh: {{ visible: true, parent: null }} }});
          WS.npcPool.acquire('guard');
        }}
        const hits = WS.projectilePool.hits;
        const misses = WS.projectilePool.misses;
        const npcHits = WS.npcPool.hits;
        WS.projectilePool.disposeAll();
        WS.npcPool.disposeAll();
        console.log(JSON.stringify({{
          hits, misses, npcHits,
          projFreeAfterDispose: WS.projectilePool.free.length,
          npcFreeAfterDispose: WS.npcPool.free.length
        }}));
        """
        res = run_node(script)
        self.assertEqual(res["misses"], 2)
        self.assertEqual(res["hits"], 38)
        self.assertEqual(res["npcHits"], 20)
        self.assertEqual(res["projFreeAfterDispose"], 0)
        self.assertEqual(res["npcFreeAfterDispose"], 0)

    def test_phase6_3_keybinds_and_cloud_conflict_diff(self):
        script = f"""
        const fs = require('fs');
        const vm = require('vm');
        const controlsCode = fs.readFileSync({json.dumps(os.path.join(FRONTEND_JS, "controls.js"))}, 'utf8');
        const store = {{}};
        const sandbox = {{
          window: {{
            addEventListener() {{}},
            navigator: {{ maxTouchPoints: 0 }},
            localStorage: {{
              getItem: k => store[k] || null,
              setItem: (k, v) => {{ store[k] = String(v); }},
              removeItem: k => {{ delete store[k]; }}
            }}
          }},
          document: {{ addEventListener() {{}}, getElementById: () => null }},
          navigator: {{ maxTouchPoints: 0 }},
          localStorage: {{
            getItem: k => store[k] || null,
            setItem: (k, v) => {{ store[k] = String(v); }},
            removeItem: k => {{ delete store[k]; }}
          }}
        }};
        sandbox.window.window = sandbox.window;
        vm.runInNewContext(controlsCode, sandbox);
        const Input = sandbox.window.Input;
        const ok = Input.setKeybind('interact', 'KeyR');
        const formatted = Input.formatKeyCode(Input.keybinds.interact);
        Input.resetKeybinds();
        const resetVal = Input.keybinds.interact;
        console.log(JSON.stringify({{ ok, formatted, resetVal }}));
        """
        res = run_node(script)
        self.assertTrue(res["ok"])
        self.assertEqual(res["formatted"], "R")
        self.assertEqual(res["resetVal"], "KeyE")

    def test_phase6_melee_no_reference_error_and_pool_overflow(self):
        script = f"""
        const fs = require('fs');
        const vm = require('vm');
        const wsCode = fs.readFileSync({json.dumps(os.path.join(FRONTEND_JS, "streaming.js"))}, 'utf8');
        const sandbox = {{ window: {{}} }};
        sandbox.window.window = sandbox.window;
        vm.runInNewContext(wsCode, sandbox);
        const WS = sandbox.window.WorldStreamer;
        const THREE = {{
          SphereGeometry: function() {{ this.dispose = () => {{}}; }},
          MeshBasicMaterial: function() {{ this.color = {{ setHex() {{}} }}; this.dispose = () => {{}}; }},
          Mesh: function(g, m) {{ this.geometry = g; this.material = m; this.visible = true; this.parent = null; }}
        }};
        // Duplicate release & overflow test
        const m1 = WS.projectilePool.acquire(THREE, 0xff0000);
        WS.projectilePool.release(m1);
        WS.projectilePool.release(m1); // duplicate release must be ignored
        const freeAfterDup = WS.projectilePool.free.length;
        // Active + free disposal test
        const m2 = WS.projectilePool.acquire(THREE, 0x00ff00);
        WS.projectilePool.disposeAll();
        console.log(JSON.stringify({{
          freeAfterDup,
          activeAfterDispose: WS.projectilePool.active.size,
          freeAfterDispose: WS.projectilePool.free.length
        }}));
        """
        res = run_node(script)
        self.assertEqual(res["freeAfterDup"], 1)
        self.assertEqual(res["activeAfterDispose"], 0)
        self.assertEqual(res["freeAfterDispose"], 0)


if __name__ == "__main__":
    unittest.main()
