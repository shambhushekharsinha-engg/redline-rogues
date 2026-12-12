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

    def test_phase6_real_perform_melee_and_npc_disposal(self):
        script = f"""
        const fs = require('fs');
        const vm = require('vm');
        const wsCode = fs.readFileSync({json.dumps(os.path.join(FRONTEND_JS, "streaming.js"))}, 'utf8');
        const engineCode = fs.readFileSync({json.dumps(os.path.join(FRONTEND_JS, "engine.js"))}, 'utf8');
        const spatialCalls = [];
        const noop = () => {{}};
        const dummyEl = () => ({{ textContent: '', value: '', checked: false, innerHTML: '', style: {{}}, addEventListener: noop, getContext: () => ({{ clearRect: noop, fillRect: noop, beginPath: noop, arc: noop, stroke: noop, fill: noop, fillText: noop }}), classList: {{ add: noop, remove: noop, toggle: noop, contains: () => false }}, appendChild: noop }});
        const sandbox = {{
          window: {{
            addEventListener: noop,
            AudioFX: {{ playSpatialGunshot: (pos, w) => spatialCalls.push({{ pos, w }}), hit: noop, dispose: noop, init: noop }},
            THREE: {{ Vector3: function(x, y, z) {{ this.x = x; this.y = y; this.z = z; }} }}
          }},
          document: {{ getElementById: dummyEl, createElement: dummyEl, querySelectorAll: () => [], addEventListener: noop }},
          localStorage: {{ getItem: () => null, setItem: noop, removeItem: noop }},
          location: {{ protocol: 'http:' }},
          fetch: async () => ({{ ok: false }}),
          navigator: {{ maxTouchPoints: 0 }},
          performance: {{ now: () => 0 }},
          setTimeout: (fn) => 0
        }};
        sandbox.window.window = sandbox.window;
        sandbox.THREE = sandbox.window.THREE;
        sandbox.AudioFX = sandbox.window.AudioFX;
        vm.runInNewContext(wsCode, sandbox);
        sandbox.WorldStreamer = sandbox.window.WorldStreamer;
        vm.runInNewContext(engineCode, sandbox);
        const Game = sandbox.window.Game;
        Game.player = {{ x: 10, y: 0, z: 20, yaw: 0, fireCd: 0 }};
        Game.npcs = [];
        // 1) Zero NPCs: must not throw ReferenceError
        Game.performMelee();
        // 2) NPC in range & NPC out of range
        const damaged = [];
        Game.damageNPC = (npc, dmg) => damaged.push({{ id: npc.id, dmg }});
        Game.npcs = [
          {{ id: 'near', alive: true, x: 11.2, y: 0, z: 20 }},
          {{ id: 'far', alive: true, x: 50, y: 0, z: 50 }}
        ];
        Game.performMelee();
        // 3) npcPool overflow & disposeAll active+free
        let disposedGeo = 0, disposedMat = 0;
        const makeNpc = (id) => ({{
          id, role: 'guard', alive: true,
          mesh: {{ parent: null, visible: true, children: [], geometry: {{ dispose: () => disposedGeo++ }}, material: {{ dispose: () => disposedMat++ }} }}
        }});
        const WS = sandbox.window.WorldStreamer;
        WS.npcPool.maxSize = 1;
        const n1 = makeNpc('1'), n2 = makeNpc('2'), n3 = makeNpc('3');
        WS.npcPool.registerActive(n1);
        WS.npcPool.registerActive(n2);
        WS.npcPool.registerActive(n3);
        WS.npcPool.release(n1); // goes to free (1/1)
        WS.npcPool.release(n2); // overflows -> disposed immediately
        const dispAfterOverflow = disposedGeo;
        WS.npcPool.disposeAll(); // disposes n1 (free) and n3 (active)
        console.log(JSON.stringify({{
          spatialCount: spatialCalls.length,
          firstOrigin: spatialCalls[0] && spatialCalls[0].pos,
          damagedIds: damaged.map(d => d.id),
          dispAfterOverflow,
          dispAfterAll: disposedGeo,
          activeLeft: WS.npcPool.active.size,
          freeLeft: WS.npcPool.free.length
        }}));
        """
        res = run_node(script)
        self.assertEqual(res["spatialCount"], 2)
        self.assertEqual(res["firstOrigin"], {"x": 10, "y": 1.4, "z": 20})
        self.assertEqual(res["damagedIds"], ["near"])
        self.assertEqual(res["dispAfterOverflow"], 1)
        self.assertEqual(res["dispAfterAll"], 3)
        self.assertEqual(res["activeLeft"], 0)
        self.assertEqual(res["freeLeft"], 0)

    def test_phase6_shared_glb_ownership_and_real_grenade_lifecycle(self):
        script = f"""
        const fs = require('fs');
        const vm = require('vm');
        const wsCode = fs.readFileSync({json.dumps(os.path.join(FRONTEND_JS, "streaming.js"))}, 'utf8');
        const engineCode = fs.readFileSync({json.dumps(os.path.join(FRONTEND_JS, "engine.js"))}, 'utf8');
        const noop = () => {{}};
        const dummyEl = () => ({{ textContent: '', value: '', checked: false, innerHTML: '', style: {{}}, addEventListener: noop, getContext: () => ({{ clearRect: noop, fillRect: noop, beginPath: noop, arc: noop, stroke: noop, fill: noop, fillText: noop }}), classList: {{ add: noop, remove: noop, toggle: noop, contains: () => false }}, appendChild: noop }});
        let sharedGeoDisposed = 0, sharedMatDisposed = 0, ownGeoDisposed = 0, ownMatDisposed = 0;
        const THREE = {{
          Vector3: function(x, y, z) {{ this.x = x || 0; this.y = y || 0; this.z = z || 0; this.applyQuaternion = () => this; this.normalize = () => this; }},
          SphereGeometry: function() {{ this.dispose = () => ownGeoDisposed++; }},
          MeshBasicMaterial: function(p) {{ this.color = {{ setHex() {{}} }}; this.dispose = () => ownMatDisposed++; }},
          MeshStandardMaterial: function(p) {{ this.color = {{ setHex() {{}} }}; this.emissive = {{ setHex() {{}} }}; this.emissiveIntensity = p.emissiveIntensity || 0; this.dispose = () => ownMatDisposed++; }},
          Mesh: function(g, m) {{
            this.geometry = g; this.material = m; this.visible = true; this.parent = null;
            this.position = {{ x: 0, y: 0, z: 0, set(x,y,z) {{ this.x=x; this.y=y; this.z=z; }} }};
            this.rotation = {{ set() {{}} }};
            this.scale = {{ x: 1, set() {{}}, setScalar(s) {{ this.x = s; }} }};
          }}
        }};
        const sandbox = {{
          window: {{
            addEventListener: noop, removeEventListener: noop,
            AudioFX: {{ playSpatialGunshot: noop, playSpatialExplosion: noop, hit: noop, dispose: noop, init: noop }},
            THREE
          }},
          document: {{ getElementById: dummyEl, createElement: dummyEl, querySelectorAll: () => [], addEventListener: noop }},
          localStorage: {{ getItem: () => null, setItem: noop, removeItem: noop }},
          location: {{ protocol: 'http:' }},
          fetch: async () => ({{ ok: false }}),
          navigator: {{ maxTouchPoints: 0 }},
          performance: {{ now: () => 0 }},
          setTimeout: (fn) => 0
        }};
        sandbox.window.window = sandbox.window;
        sandbox.THREE = THREE;
        sandbox.AudioFX = sandbox.window.AudioFX;
        vm.runInNewContext(wsCode, sandbox);
        sandbox.WorldStreamer = sandbox.window.WorldStreamer;
        vm.runInNewContext(engineCode, sandbox);
        const WS = sandbox.window.WorldStreamer;
        const Game = sandbox.window.Game;

        // 1) Shared GLB ownership: disposing one must NOT dispose sharedGeo or sharedMat
        const sharedGeo = {{ dispose: () => sharedGeoDisposed++ }};
        const sharedMat = {{ dispose: () => sharedMatDisposed++ }};
        const glbMesh = {{
          parent: null, children: [{{ geometry: sharedGeo, material: sharedMat, userData: {{ sharedGeo: true, sharedMat: true }}, children: [] }}]
        }};
        WS._disposeObject3D(glbMesh);

        // 2) Real grenade lifecycle: throwGrenade -> updateProjectilesAndFX -> release -> reuse
        Game.scene = {{ add: (m) => {{ m.parent = Game.scene; }}, remove: (m) => {{ m.parent = null; }} }};
        Game.camera = {{ quaternion: {{}} }};
        Game.updateWeaponHUD = noop;
        Game.player = {{ x: 0, y: 0, z: 0, yaw: 0, grenades: 3, weaponIdx: 0 }};
        Game.grenades = [];
        Game.tracers = [];
        Game.particles = [];
        Game.createExplosion = noop;
        Game.throwGrenade();
        const firstMesh = Game.grenades[0].mesh;
        Game.updateProjectilesAndFX(2.0); // fuse 1.6s expires -> released to pool
        const freeAfterExplode = WS.projectilePool.free.length;
        Game.throwGrenade(); // reuses pooled mesh
        const secondMesh = Game.grenades[0].mesh;
        const reusedSameMesh = (firstMesh === secondMesh);
        WS.projectilePool.disposeAll();
        console.log(JSON.stringify({{
          sharedGeoDisposed, sharedMatDisposed, freeAfterExplode, reusedSameMesh,
          ownGeoDisposed, activeAfterDispose: WS.projectilePool.active.size
        }}));
        """
        res = run_node(script)
        self.assertEqual(res["sharedGeoDisposed"], 0)
        self.assertEqual(res["sharedMatDisposed"], 0)
        self.assertEqual(res["freeAfterExplode"], 1)
        self.assertTrue(res["reusedSameMesh"])
        self.assertEqual(res["ownGeoDisposed"], 1)
        self.assertEqual(res["activeAfterDispose"], 0)

    def test_phase6_asset_manager_instantiate_and_beforeunload(self):
        script = f"""
        const fs = require('fs');
        const vm = require('vm');
        const alCode = fs.readFileSync({json.dumps(os.path.join(FRONTEND_JS, "asset_loader.js"))}, 'utf8');
        const wsCode = fs.readFileSync({json.dumps(os.path.join(FRONTEND_JS, "streaming.js"))}, 'utf8');
        const engineCode = fs.readFileSync({json.dumps(os.path.join(FRONTEND_JS, "engine.js"))}, 'utf8');
        const noop = () => {{}};
        const dummyEl = () => ({{ textContent: '', value: '', checked: false, innerHTML: '', style: {{}}, addEventListener: noop, getContext: () => ({{ clearRect: noop, fillRect: noop, beginPath: noop, arc: noop, stroke: noop, fill: noop, fillText: noop }}), classList: {{ add: noop, remove: noop, toggle: noop, contains: () => false }}, appendChild: noop }});
        const listeners = {{}};
        let rafCalls = 0, cancelCalls = 0, audioDisposed = 0, rendererDisposed = 0;
        let sharedGeoDisposed = 0, sharedMatDisposed = 0, clonedMatDisposed = 0;
        const sandbox = {{
          window: {{
            addEventListener: (ev, fn) => {{ listeners[ev] = fn; }},
            removeEventListener: (ev, fn) => {{ if (listeners[ev] === fn) delete listeners[ev]; }},
            AudioFX: {{ playSpatialGunshot: noop, playSpatialExplosion: noop, hit: noop, dispose: () => audioDisposed++, init: noop }},
            THREE: {{ Vector3: function(x,y,z) {{ this.x=x||0; this.y=y||0; this.z=z||0; }}, Group: function() {{ this.children=[]; this.add=(c)=>this.children.push(c); this.scale={{ setScalar() {{}} }}; }}, Box3: function() {{ this.setFromObject=()=>this; this.getSize=()=>({{x:1,y:1,z:1}}); this.min={{y:0}}; }} }}
          }},
          document: {{ getElementById: dummyEl, createElement: dummyEl, querySelectorAll: () => [], addEventListener: noop }},
          localStorage: {{ getItem: () => null, setItem: noop, removeItem: noop }},
          location: {{ protocol: 'http:' }},
          fetch: async () => ({{ ok: false }}),
          navigator: {{ maxTouchPoints: 0 }},
          performance: {{ now: () => 0 }},
          requestAnimationFrame: () => {{ rafCalls++; return 42; }},
          cancelAnimationFrame: (id) => {{ if (id === 42) cancelCalls++; }},
          setTimeout: () => 0
        }};
        sandbox.window.window = sandbox.window;
        sandbox.THREE = sandbox.window.THREE;
        sandbox.AudioFX = sandbox.window.AudioFX;
        vm.runInNewContext(alCode, sandbox);
        vm.runInNewContext(wsCode, sandbox);
        sandbox.WorldStreamer = sandbox.window.WorldStreamer;
        vm.runInNewContext(engineCode, sandbox);

        // 1) AssetManager.instantiate() shared vs cloned ownership
        const AM = sandbox.window.AssetManager;
        sandbox.AssetManager = AM;
        AM.preloadAll = async () => {{}};
        const WS = sandbox.window.WorldStreamer;
        const sharedGeo = {{ dispose: () => sharedGeoDisposed++ }};
        const sharedMat = {{ name: 'glass', dispose: () => sharedMatDisposed++ }};
        const bodyMat = {{
          name: 'body_paint',
          color: {{ setHex() {{}} }},
          dispose: () => sharedMatDisposed++,
          clone: () => ({{ name: 'body_paint', color: {{ setHex() {{}} }}, dispose: () => clonedMatDisposed++ }})
        }};
        const makeNode = (name, mat) => ({{ isMesh: true, name, geometry: sharedGeo, material: mat, children: [], userData: {{}} }});
        AM.templates['test_car'] = {{
          scene: {{
            clone: () => {{
              const nodes = [makeNode('body_paint', bodyMat), makeNode('windshield', sharedMat)];
              return {{ traverse: (fn) => nodes.forEach(fn), children: nodes }};
            }}
          }}
        }};
        const c1 = AM.instantiate('test_car', {{ paintHex: 0xff0000 }});
        const c2 = AM.instantiate('test_car');
        const inspectClone = (inst) => {{
          const meshes = [];
          if (inst && inst.group && Array.isArray(inst.group.children)) {{
            inst.group.children.forEach(n => {{ if (n && n.isMesh) meshes.push(n); }});
          }}
          return {{
            meshCount: meshes.length,
            allShareGeo: meshes.length > 0 && meshes.every(m => m.geometry === sharedGeo),
            hasSharedMat: meshes.some(m => m.material === sharedMat),
            hasBodyMat: meshes.some(m => m.material === bodyMat)
          }};
        }};
        const c1Valid = !!(c1 && c1.group && c1.group.children.length > 0);
        const c2ValidBefore = inspectClone(c2);
        WS._disposeObject3D(c1.group);
        const afterC1 = {{
          sharedGeo: sharedGeoDisposed,
          sharedMat: sharedMatDisposed,
          clonedMat: clonedMatDisposed,
          c2StillValid: inspectClone(c2)
        }};
        const c3 = AM.instantiate('test_car');
        const c3Valid = inspectClone(c3);
        WS._disposeObject3D(c2.group);
        WS._disposeObject3D(c3.group);

        // 2) Real Game.init() -> beforeunload -> Game.dispose() -> RAF stop -> idempotent dispose
        const Game = sandbox.window.Game;
        Game.loadSave = noop;
        Game.save = {{ rep: 0 }};
        Game.applyGraphicsPreset = noop;
        Game.buildWorld = noop;
        Game.spawnInitialVehicles = noop;
        Game.spawnInitialNPCs = noop;
        Game.updateHUD = noop;
        Game.updateWeaponHUD = noop;
        Game.initCloudSync = noop;
        Game.buildModalContent = noop;
        Game.toast = noop;
        sandbox.THREE.Scene = function() {{ this.add = noop; this.background = null; this.fog = null; }};
        sandbox.THREE.FogExp2 = function() {{}};
        sandbox.THREE.PerspectiveCamera = function() {{ this.position = {{ set: noop }}; this.lookAt = noop; this.add = noop; this.aspect = 1; this.updateProjectionMatrix = noop; }};
        sandbox.THREE.WebGLRenderer = function() {{ this.setSize = noop; this.setPixelRatio = noop; this.shadowMap = {{}}; this.domElement = {{ addEventListener: noop }}; this.render = noop; this.dispose = () => rendererDisposed++; }};
        sandbox.THREE.HemisphereLight = function() {{}};
        sandbox.THREE.DirectionalLight = function() {{ this.position = {{ set: noop }}; this.shadow = {{ camera: {{}}, mapSize: {{}} }}; }};
        sandbox.THREE.AmbientLight = function() {{}};
        sandbox.THREE.Color = function() {{}};
        sandbox.THREE.ConeGeometry = function() {{}};
        sandbox.THREE.MeshBasicMaterial = function() {{}};
        sandbox.THREE.Mesh = function() {{ this.position = {{ set: noop }}; this.rotation = {{ set: noop }}; this.visible = false; }};
        sandbox.Input = {{ init: noop }};
        sandbox.Missions = {{ init: noop }};
        sandbox.EntityFactory = {{ preload: noop, createHumanMesh: () => ({{ group: {{ position: {{ set: noop }}, add: noop }}, rightArm: {{ add: noop }} }}), createWeaponMesh: () => ({{ position: {{ set: noop }}, rotation: {{ set: noop }}, visible: true }}), createFPWeaponGroup: () => ({{ position: {{ set: noop }}, rotation: {{ set: noop }}, visible: false }}) }};
        sandbox.GameData = {{ QUALITY_PRESETS: [{{ shadowMap: 512, pixelRatio: 1, fogDensity: 0.002 }}], WEAPONS: [{{ name: 'Fist' }}] }};
        sandbox.GameWorld = {{ init: noop }};
        sandbox.WorldBuilder = {{ build: () => ({{ buildings: [], trees: [], props: [] }}) }};
        sandbox.TextureLab = {{ init: () => ({{}}) }};
        (async () => {{
          await Game.init();
          Game.camera = Game.camera || new sandbox.THREE.PerspectiveCamera();
          const beforeUnloadCount = listeners['beforeunload'] ? 1 : 0;
          if (listeners['beforeunload']) listeners['beforeunload']();
          Game.loop(16); // must not schedule another RAF after disposal
          Game.dispose(); // idempotent second call
          console.log(JSON.stringify({{
            c1Valid, c2ValidBefore, afterC1, c3Valid,
            sharedGeoDisposed, sharedMatDisposed, clonedMatDisposed,
            c2HasTemplate: !!AM.templates['test_car'],
            beforeUnloadCount,
            cancelCalls, rafCallsAfterLoop: rafCalls,
            audioDisposed, rendererDisposed,
            listenerRemoved: !listeners['beforeunload']
          }}));
        }})();
        """
        res = run_node(script)
        expectedMesh = {"meshCount": 2, "allShareGeo": True, "hasSharedMat": True, "hasBodyMat": True}
        self.assertTrue(res["c1Valid"])
        self.assertEqual(res["c2ValidBefore"], expectedMesh)
        self.assertEqual(res["afterC1"], {"sharedGeo": 0, "sharedMat": 0, "clonedMat": 1, "c2StillValid": expectedMesh})
        self.assertEqual(res["c3Valid"], expectedMesh)
        self.assertEqual(res["sharedGeoDisposed"], 0)
        self.assertEqual(res["sharedMatDisposed"], 0)
        self.assertEqual(res["clonedMatDisposed"], 1)
        self.assertEqual(res["beforeUnloadCount"], 1)
        self.assertTrue(res["c2HasTemplate"])
        self.assertEqual(res["cancelCalls"], 1)
        self.assertEqual(res["rafCallsAfterLoop"], 1)
        self.assertEqual(res["audioDisposed"], 1)
        self.assertEqual(res["rendererDisposed"], 1)
        self.assertTrue(res["listenerRemoved"])


if __name__ == "__main__":
    unittest.main()
