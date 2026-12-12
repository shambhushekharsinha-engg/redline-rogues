(function(global) {
  'use strict';

  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  const lerp  = (a, b, t) => a + (b - a) * t;
  const dist2D = (ax, az, bx, bz) => Math.hypot(ax - bx, az - bz);
  const angleDiff = (a, b) => {
    let d = b - a;
    while (d > Math.PI) d -= Math.PI * 2;
    while (d < -Math.PI) d += Math.PI * 2;
    return d;
  };

  const DEFAULT_SAVE = {
    schemaVersion: 1,
    cash: 3500,
    rep: 0,
    paintId: 'crimson',
    upgrades: { engine: 1, nitro: 1, handling: 1, armor: 1, weapons: 1 },
    completedParts: {},   // key: "chId_part" -> mastery stars (1..3)
    dailyProgress: {},    // key: dailyId -> count
    dailyClaimed: {},
    passXP: 0,
    endlessBest: 0
  };

  const Game = {
    scene: null,
    camera: null,
    renderer: null,
    tex: null,
    world: null,
    hudCanvas: null,
    hudCtx: null,
    miniCanvas: null,
    miniCtx: null,

    // Entities
    playerMesh: null,
    fpWeapon: null,
    gpsArrow: null,
    vehicles: [],
    npcs: [],
    particles: [],
    tracers: [],
    grenades: [],
    skidmarks: [],
    raceGates: [],
    raceRivals: [],

    // Player state
    player: {
      x: 0, y: 0, z: 32,
      vx: 0, vy: 0, vz: 0,
      yaw: Math.PI,
      camYaw: Math.PI,
      camPitch: -0.14,
      hp: 100, maxHp: 100,
      armor: 100, maxArmor: 100,
      nitro: 100,
      crouch: false,
      onGround: true,
      vehicle: null,
      weaponIdx: 3, // Start with Vortex-47 Carbine ready
      ammo: [999, 15, 8, 36, 6, 3],
      grenades: 4,
      fireCd: 0,
      recoil: 0,
      walkCycle: 0,
      stuntAirTime: 0,
      wanted: 0,
      wantedTimer: 0,
      alarmActive: false
    },

    // Modes & Toggles
    started: false,
    firstPerson: false,
    scoped: false,
    nvgOn: false,
    slowMo: false,
    slowMoTimer: 0,
    aimAssist: true,
    gfxQuality: 2, // 2=ULTRA, 1=HIGH, 0=FAST
    timeIdx: 0,
    timePresets: ['day', 'sunset', 'night', 'storm'],
    waypoint: null,
    lockedTarget: null,
    floatingTexts: [],
    activeInteract: null,

    // Active Mission / Race / Endless State
    mission: null, // { type:'chapter'|'race'|'heist'|'endless', ... }
    raceState: null,
    save: null,
    lastTime: 0,
    fpsSmooth: 60,
    frameMsSmooth: 16.6,
    isMobile: false,
    showDiagnostics: false,
    contextLost: false,
    diagLastRender: 0,
    hudLastRender: 0,
    hudOverlayDirty: true,
    elapsed: 0,
    selectedBiomeTab: 0,

    async init() {
      this.loadSave();
      this.initCloudSync();
      this.setupTelegram();

      const bar = document.getElementById('bootBar');
      const status = document.getElementById('bootStatus');
      const setBoot = (pct, msg) => {
        if (bar) bar.style.width = pct + '%';
        if (status) status.textContent = msg;
      };

      if (typeof window.THREE === 'undefined') {
        setBoot(15, '❌ Failed to load Three.js (CDN unreachable or offline). Connect to the internet and reload.');
        return;
      }

      this.isMobile = ('ontouchstart' in window) || (navigator.maxTouchPoints > 0) || (window.innerWidth <= 900);
      setBoot(25, 'Initializing ACES Filmic WebGL Renderer...');
      const canvas = document.getElementById('gameCanvas');
      try {
        this.renderer = new THREE.WebGLRenderer({ canvas, antialias: !this.isMobile, powerPreference: 'high-performance' });
      } catch (err) {
        setBoot(25, '❌ WebGL is unavailable on this browser/device: ' + (err && err.message ? err.message : 'Init failed'));
        return;
      }

      // Phase 0 Fix (BUG-07): Graceful WebGL context loss / restoration handling
      canvas.addEventListener('webglcontextlost', e => {
        e.preventDefault();
        this.contextLost = true;
        if (global.Input) Input.resetAll();
        const b = document.getElementById('webglLostBanner');
        if (b) b.classList.remove('hidden');
      }, false);
      canvas.addEventListener('webglcontextrestored', () => {
        this.contextLost = false;
        const b = document.getElementById('webglLostBanner');
        if (b) b.classList.add('hidden');
        this.toast('✅ WebGL context restored');
      }, false);

      // Phase 0 Fix (BUG-11): Register service worker only on HTTP(S), never on file://
      if ('serviceWorker' in navigator && (location.protocol === 'https:' || location.hostname === 'localhost' || location.hostname === '127.0.0.1')) {
        navigator.serviceWorker.register('./sw.js').catch(() => {});
      }
      this.renderer.setSize(window.innerWidth, window.innerHeight);
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      this.renderer.outputEncoding = THREE.sRGBEncoding;
      this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
      this.renderer.toneMappingExposure = 1.15;
      this.renderer.shadowMap.enabled = true;
      this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;

      this.scene = new THREE.Scene();
      this.camera = new THREE.PerspectiveCamera(64, window.innerWidth / window.innerHeight, 0.25, 6500);
      this.scene.add(this.camera);

      // 2D Tactical Overlay & Minimap Canvases
      this.hudCanvas = document.getElementById('hudOverlayCanvas');
      this.hudCtx = this.hudCanvas.getContext('2d');
      this.miniCanvas = document.getElementById('minimapCanvas');
      this.miniCtx = this.miniCanvas.getContext('2d');
      this.resize();
      window.addEventListener('resize', () => this.resize());

      setBoot(38, 'Synthesizing PBR asphalt, glass skyscrapers & 5-biome terrain...');
      this.tex = TextureLab.init(this.renderer);

      // Phase 1: Preload cached glTF/GLB Starter Asset Pack with progress & safe fallback
      if (global.AssetManager) {
        await AssetManager.preloadAll((pct, msg) => {
          setBoot(40 + Math.round(pct * 0.34), msg);
        });
      }

      setBoot(78, 'Constructing 6,000m x 6,000m World, 8 Enterable Buildings & IGI Airfield...');
      this.world = WorldBuilder.build(this.scene, this.renderer, this.tex);

      // Player Character + FP Tactical Viewmodel + Floating 3D GPS Arrow
      this.playerMesh = EntityFactory.createHumanMesh('player', this.tex);
      this.scene.add(this.playerMesh.group);

      this.fpWeapon = EntityFactory.createFPWeaponGroup();
      this.fpWeapon.visible = false;
      this.camera.add(this.fpWeapon);

      const arrowGroup = new THREE.Group();
      const cone = new THREE.Mesh(
        new THREE.ConeGeometry(0.55, 1.5, 8),
        new THREE.MeshBasicMaterial({ color: 0xfacc15 })
      );
      cone.rotation.x = Math.PI / 2;
      arrowGroup.add(cone);
      arrowGroup.visible = false;
      this.scene.add(arrowGroup);
      this.gpsArrow = arrowGroup;

      setBoot(90, 'Spawning 30+ Clearcoat Vehicles, Attack Choppers & Tactical AI...');
      this.spawnInitialVehicles();
      this.spawnInitialNPCs();

      // Input Wiring
      this._inputCallbacks = {
        onInteract: () => this.handleInteract(),
        onReload: () => this.reloadWeapon(),
        onMeleeOrRocket: () => this.handleMeleeOrRocket(),
        onSlowMo: () => this.toggleSlowMo(),
        onGrenade: () => this.throwGrenade(),
        onNVG: () => this.toggleNVG(),
        onCameraToggle: () => this.toggleCameraView(),
        onTimeCycle: () => this.cycleTimeOfDay(),
        onMapToggle: () => this.toggleModal('mapModal'),
        onScopeToggle: () => this.toggleScope(),
        onCrouchToggle: () => { if (!this.player.vehicle) { this.player.crouch = !this.player.crouch; this.toast(this.player.crouch ? '🥷 STEALTH CROUCH ON' : '🏃 STANDING'); } },
        onPointerLockToggle: () => this.togglePointerLock(),
        onDiagnosticsToggle: () => this.toggleDiagnostics(),
        onEscape: () => this.closeModals(),
        onWeaponSelect: idx => this.selectWeapon(idx),
        onWeaponStep: dir => this.selectWeapon((this.player.weaponIdx + dir + 6) % 6),
        onFireTap: () => { if (this.started && !this.hasOpenModal()) this.tryFireWeapon(); }
      };
      Input.init(canvas, this._inputCallbacks);

      // Click interact prompt directly
      const ip = document.getElementById('interactPrompt');
      if (ip) ip.addEventListener('click', () => this.handleInteract());

      // Click World Map to drop 3D Sky-Beam GPS Waypoint
      const wm = document.getElementById('worldMapCanvas');
      if (wm) {
        wm.addEventListener('click', e => {
          const rect = wm.getBoundingClientRect();
          const nx = (e.clientX - rect.left) / rect.width;
          const nz = (e.clientY - rect.top) / rect.height;
          const wx = (nx - 0.5) * GameData.WORLD_SIZE;
          const wz = (nz - 0.5) * GameData.WORLD_SIZE;
          this.setWaypoint(wx, wz, 'CUSTOM GPS');
          this.drawWorldMap();
          this.toast(`📍 3D Sky-Beam Waypoint set (${Math.round(wx)}, ${Math.round(wz)})`);
        });
      }

      this.buildModalContent();
      this.applyGraphicsPreset(this.isMobile ? 0 : 2, true); // Phase 0.2 Fix (BUG-14): Auto-FAST on mobile
      this.selectWeapon(this.player.weaponIdx); // Phase 0 Fix (BUG-02): Sync HUD with active weapon
      this.updateRankBadge();                   // Phase 0 Fix (BUG-09): Restore saved Rank Badge
      this.updateHUD();
      this.checkBackendHealth();

      setBoot(100, 'World Engine Ready — Choose your starting deployment!');
      const row = document.getElementById('bootLaunchRow');
      if (row) row.classList.remove('hidden');

      this._disposed = false;
      if (!this._onBeforeUnload) {
        this._onBeforeUnload = () => this.dispose();
        window.addEventListener('beforeunload', this._onBeforeUnload);
      }
      this.lastTime = performance.now();
      this._rafId = requestAnimationFrame(t => this.loop(t));
    },

    setupTelegram() {
      try {
        if (window.Telegram && window.Telegram.WebApp) {
          const tg = window.Telegram.WebApp;
          tg.ready();
          tg.expand();
          if (tg.setHeaderColor) tg.setHeaderColor('#070b14');
        }
      } catch (e) {}
    },

    checkBackendHealth() {
      const el = document.getElementById('backendSyncStatus');
      if (!el) return;
      if (location.protocol === 'file:') {
        el.textContent = 'Offline Local Mode • Auto-saving to browser storage (use Copy Save Code to transfer).';
        return;
      }
      fetch('/api/health').then(r => r.json()).then(d => {
        el.textContent = `Server reachable (${d.version || 'live'}) • Sign in above for Cloud Sync.`;
      }).catch(() => {
        el.textContent = 'Standalone Web Mode • Local auto-save active.';
      });
    },

    resize() {
      const w = window.innerWidth, h = window.innerHeight;
      this.camera.aspect = w / h;
      this.camera.updateProjectionMatrix();
      this.renderer.setSize(w, h);
      if (this.hudCanvas) {
        this.hudCanvas.width = w;
        this.hudCanvas.height = h;
      }
    },

    launchMode(mode) {
      AudioFX.init();
      this.started = true;
      document.getElementById('bootScreen').classList.add('hidden');
      document.getElementById('topHud').classList.remove('hidden');
      document.getElementById('bottomHud').classList.remove('hidden');
      if (mode === 'race') {
        this.startRace('harbor_canyon');
      } else if (mode === 'igi') {
        this.startIGIOperation(true);
      } else {
        this.toast('🏙️ Welcome to Redline Rogues v14! Walk into the Gun Shop on your right or press [E] to hijack your Apex GT-R.');
      }
    },

    // =========================================================
    // SPAWNING VEHICLES & NPCS
    // =========================================================
    spawnVehicle(specType, x, z, yaw, aiMode, customPaint) {
      const spec = GameData.VEHICLE_SPECS.find(v => v.type === specType) || GameData.VEHICLE_SPECS[0];
      const built = EntityFactory.createVehicleMesh(spec, this.tex, customPaint);
      built.group.position.set(x, 0, z);
      built.group.rotation.y = yaw || 0;
      this.scene.add(built.group);

      const v = {
        id: Math.random().toString(36).slice(2),
        spec,
        mesh: built.group,
        refs: built.refs,
        x, y: 0, z,
        vx: 0, vy: 0, vz: 0,
        speed: 0,
        yaw: yaw || 0,
        steerAngle: 0,
        driftSlip: 0,
        hp: spec.hp,
        maxHp: spec.hp,
        aiMode: aiMode || 'parked', // 'parked'|'traffic'|'police'|'convoy'|'racer'|'chopper_police'
        aiTarget: null,
        aiTimer: 0,
        alive: true
      };
      this.vehicles.push(v);
      return v;
    },

    spawnInitialVehicles() {
      const myPaint = (GameData.PAINTS.find(p => p.id === this.save.paintId) || GameData.PAINTS[0]).hex;
      // Player's Personal Hero Cars right near spawn
      this.spawnVehicle('hypercar', 10, 22, Math.PI, 'parked', myPaint);
      this.spawnVehicle('superbike', -12, 24, Math.PI, 'parked');
      this.spawnVehicle('interceptor', 26, -12, -Math.PI / 2, 'parked');
      this.spawnVehicle('police', -35, 12, Math.PI / 2, 'parked');
      this.spawnVehicle('suv', 130, 125, 0, 'parked');

      // 4 Flyable Weaponized Attack Choppers across the 6km world
      this.spawnVehicle('chopper', -28, 74, 0, 'parked');         // Harbor Helipad
      this.spawnVehicle('chopper', -1580, -1330, 0.5, 'parked');  // Red Canyon
      this.spawnVehicle('chopper', 1520, -1480, -0.6, 'parked');  // Glacier Pass
      this.spawnVehicle('chopper', -1540, 1520, 0, 'parked');     // IGI Airfield

      // Biome Parked Performance Cars
      this.spawnVehicle('hypercar', -1605, -1300, 0.4, 'parked', 0xf97316);
      this.spawnVehicle('hypercar', 1545, -1500, -1.2, 'parked', 0x06b6d4);
      this.spawnVehicle('interceptor', 1500, 1400, 2.1, 'parked', 0xeab308);
      this.spawnVehicle('suv', -1440, 1365, 0, 'parked');

      // Roaming Traffic Cars across Downtown & Highways
      const trafficSpots = [
        [6, -90, 0], [-6, 110, Math.PI], [130, 6, -Math.PI / 2], [-140, -6, Math.PI / 2],
        [6, -240, 0], [-6, -150, Math.PI], [260, 6, -Math.PI / 2], [-260, -6, Math.PI / 2],
        [-680, -620, 0.8], [760, -640, -0.8], [680, 620, 0.7], [-760, 740, -0.7]
      ];
      const tTypes = ['hypercar', 'interceptor', 'suv', 'superbike', 'police'];
      trafficSpots.forEach(([tx, tz, ty], i) => {
        const p = GameData.PAINTS[(i * 3) % GameData.PAINTS.length].hex;
        this.spawnVehicle(tTypes[i % tTypes.length], tx, tz, ty, 'traffic', p);
      });

      // Roaming Armored Syndicate Gold Convoy
      this.spawnVehicle('convoy', 180, -180, Math.PI / 2, 'convoy');
    },

    spawnNPC(role, x, z, y) {
      const maxHp = role === 'boss' ? 320 : (role === 'swat' ? 140 : (role === 'guard' ? 100 : 65));
      const pooled = global.WorldStreamer && WorldStreamer.npcPool ? WorldStreamer.npcPool.acquire(role) : null;
      if (pooled) {
        pooled.x = x;
        pooled.y = y || 0;
        pooled.z = z;
        pooled.homeX = x;
        pooled.homeZ = z;
        pooled.yaw = Math.random() * Math.PI * 2;
        pooled.hp = maxHp;
        pooled.maxHp = maxHp;
        pooled.state = 'patrol';
        pooled.alertLevel = 0;
        pooled.fireCd = 0.6 + Math.random();
        pooled.walkPhase = Math.random() * 6;
        pooled.alive = true;
        pooled.missionTag = false;
        if (pooled.mesh) {
          pooled.mesh.position.set(x, y || 0, z);
          pooled.mesh.rotation.set(0, 0, 0);
          pooled.mesh.visible = true;
          if (!pooled.mesh.parent) this.scene.add(pooled.mesh);
        }
        if (pooled.parts && pooled.parts.visionCone) {
          pooled.parts.visionCone.visible = (role === 'guard' || role === 'swat');
        }
        this.npcs.push(pooled);
        return pooled;
      }
      const built = EntityFactory.createHumanMesh(role, this.tex);
      built.group.position.set(x, y || 0, z);
      this.scene.add(built.group);
      const npc = {
        id: Math.random().toString(36).slice(2),
        role,
        mesh: built.group,
        parts: built,
        x, y: y || 0, z,
        homeX: x, homeZ: z,
        yaw: Math.random() * Math.PI * 2,
        hp: maxHp,
        maxHp,
        state: 'patrol', // 'patrol'|'suspicious'|'combat'|'flee'
        alertLevel: 0,
        fireCd: 0.6 + Math.random(),
        walkPhase: Math.random() * 6,
        alive: true,
        missionTag: false
      };
      if (global.WorldStreamer && WorldStreamer.npcPool) WorldStreamer.npcPool.registerActive(npc);
      this.npcs.push(npc);
      return npc;
    },

    spawnInitialNPCs() {
      // Downtown Harbor Pedestrians
      for (let i = 0; i < 16; i++) {
        const ang = (i / 16) * Math.PI * 2;
        const r = 38 + (i % 4) * 32;
        this.spawnNPC('civ', Math.cos(ang) * r, Math.sin(ang) * r, 0);
      }
      // Project IGI Military Airfield Patrol Guards & Watchtower Snipers
      const cx = -1500, cz = 1450;
      const igiPatrols = [
        [cx - 40, cz - 90, 0], [cx - 40, cz + 80, 0], [cx + 25, cz - 50, 0],
        [cx + 30, cz + 55, 0], [cx + 85, cz - 10, 0], [cx - 80, cz + 25, 0],
        [cx - 10, cz - 140, 0], [cx + 55, cz + 130, 0],
        // Elevated Watchtower Snipers!
        [cx - 140, cz - 130, 10.75], [cx - 140, cz + 130, 10.75], [cx + 110, cz - 155, 10.75]
      ];
      igiPatrols.forEach(([x, z, y]) => this.spawnNPC('guard', x, z, y));

      // Outpost Guards in Canyon, Glacier & Volcano
      [[-1600, -1350], [-1640, -1300], [1540, -1540], [1580, -1490], [1495, 1445], [1545, 1410]].forEach(([x, z]) => {
        this.spawnNPC('guard', x, z, 0);
      });
    },

    // =========================================================
    // COMBAT, WEAPONS, GRENADES & EXPLOSIONS
    // =========================================================
    selectWeapon(idx) {
      this.player.weaponIdx = clamp(idx, 0, GameData.WEAPONS.length - 1);
      if (this.player.weaponIdx !== 4 && this.scoped) this.toggleScope(false);
      document.querySelectorAll('.w-slot').forEach(el => {
        el.classList.toggle('active', parseInt(el.dataset.w, 10) === this.player.weaponIdx);
      });
      this.updateWeaponHUD();
    },

    updateWeaponHUD() {
      const w = GameData.WEAPONS[this.player.weaponIdx];
      document.getElementById('weaponName').textContent = w.name;
      document.getElementById('ammoCount').textContent = this.player.weaponIdx === 0 ? 'MELEE' : `${this.player.ammo[this.player.weaponIdx]} / ∞`;
      document.getElementById('nadeVal').textContent = this.player.grenades;
    },

    toggleScope(forceState) {
      if (this.player.vehicle) return;
      const next = forceState !== undefined ? forceState : !this.scoped;
      this.scoped = next;
      const isSniper = (this.player.weaponIdx === 4);
      document.getElementById('sniperScope').classList.toggle('hidden', !(this.scoped && isSniper));
      this.camera.fov = this.scoped ? (isSniper ? 14 : 40) : 64;
      this.camera.updateProjectionMatrix();
    },

    reloadWeapon() {
      if (!this.started || this.player.vehicle) return;
      const idx = this.player.weaponIdx;
      if (idx <= 0) return;
      const w = GameData.WEAPONS[idx];
      if (!w || this.player.ammo[idx] >= w.mag) return;
      if (this.player.fireCd > 0) return;
      this.player.ammo[idx] = w.mag;
      this.player.fireCd = w.reloadTime || 1.2;
      this.toast(`🔄 Reloading ${w.name} (${this.player.fireCd.toFixed(1)}s)`);
      if (AudioFX.play) AudioFX.play('click');
      this.updateWeaponHUD();
    },

    tryFireWeapon() {
      if (this.player.vehicle) {
        if (this.player.vehicle.spec.isChopper) this.fireChopperRocket();
        return;
      }
      if (this.player.fireCd > 0) return;

      const w = GameData.WEAPONS[this.player.weaponIdx];
      if (this.player.weaponIdx > 0 && this.player.ammo[this.player.weaponIdx] <= 0) {
        this.reloadWeapon();
        return;
      }

      if (this.player.weaponIdx === 0) {
        this.performMelee();
        return;
      }

      this.player.fireCd = w.rate;
      this.player.ammo[this.player.weaponIdx]--;
      this.player.recoil = Math.min(0.18, this.player.recoil + (w.explosive ? 0.14 : 0.055));
      AudioFX.gunshot(this.player.weaponIdx);

      // FP Muzzle Flash
      if (this.fpWeapon && this.fpWeapon.visible) {
        this.fpWeapon.userData.flash.visible = true;
        setTimeout(() => { if (this.fpWeapon) this.fpWeapon.userData.flash.visible = false; }, 50);
      }

      // Noise alerts nearby guards based on weapon soundRadius
      const soundRad = w.soundRadius || (w.silenced ? 15 : 65);
      this.alertGuardsInRadius(this.player.x, this.player.z, soundRad);

      // Compute Camera-Center Ray (with Smart Magnetic Aim-Assist if enabled)
      const origin = this.camera.position.clone();
      const baseDir = new THREE.Vector3(0, 0, -1).applyQuaternion(this.camera.quaternion).normalize();

      if (this.aimAssist && this.lockedTarget && this.lockedTarget.alive) {
        const targetPos = new THREE.Vector3(
          this.lockedTarget.x,
          this.lockedTarget.y + (this.scoped ? 1.72 : 1.38),
          this.lockedTarget.z
        );
        const toTarget = targetPos.sub(origin).normalize();
        if (toTarget.dot(baseDir) > 0.965) {
          baseDir.lerp(toTarget, 0.78).normalize();
        }
      }

      const dmgScale = 1 + (this.save.upgrades.weapons - 1) * 0.08;

      for (let p = 0; p < w.pellets; p++) {
        const dir = baseDir.clone();
        if (w.spread > 0) {
          dir.x += (Math.random() - 0.5) * w.spread;
          dir.y += (Math.random() - 0.5) * w.spread;
          dir.z += (Math.random() - 0.5) * w.spread;
          dir.normalize();
        }
        this.castBulletRay(origin, dir, w, dmgScale);
      }

      this.updateWeaponHUD();
    },

    castBulletRay(origin, dir, weapon, dmgScale) {
      const endPos = origin.clone().addScaledVector(dir, weapon.range);
      let bestDist = weapon.range;
      let hitPoint = endPos;
      let hitNPC = null;
      let isHead = false;
      let hitBarrel = null;
      let hitCCTV = null;
      let hitAlarm = null;
      let hitVehicle = null;

      // Check NPCs (exact sphere-ray check for body & head!)
      for (const npc of this.npcs) {
        if (!npc.alive) continue;
        // Head sphere
        const headCenter = new THREE.Vector3(npc.x, npc.y + 1.74, npc.z);
        const hDist = this.raySphereDist(origin, dir, headCenter, 0.36);
        if (hDist > 0 && hDist < bestDist) {
          bestDist = hDist; hitNPC = npc; isHead = true;
          hitPoint = origin.clone().addScaledVector(dir, hDist);
        }
        // Torso sphere
        const bodyCenter = new THREE.Vector3(npc.x, npc.y + 1.05, npc.z);
        const bDist = this.raySphereDist(origin, dir, bodyCenter, 0.58);
        if (bDist > 0 && bDist < bestDist) {
          bestDist = bDist; hitNPC = npc; isHead = false;
          hitPoint = origin.clone().addScaledVector(dir, bDist);
        }
      }

      // Check Explosive Barrels
      for (const b of this.world.barrels) {
        if (!b.alive) continue;
        const d = this.raySphereDist(origin, dir, new THREE.Vector3(b.x, 0.9, b.z), 1.05);
        if (d > 0 && d < bestDist) {
          bestDist = d; hitNPC = null; hitBarrel = b;
          hitPoint = origin.clone().addScaledVector(dir, d);
        }
      }

      // Check Rotating IGI CCTV Cameras
      for (const cam of this.world.cctvs) {
        if (!cam.alive) continue;
        const d = this.raySphereDist(origin, dir, new THREE.Vector3(cam.x, cam.y, cam.z), 1.35);
        if (d > 0 && d < bestDist) {
          bestDist = d; hitNPC = null; hitBarrel = null; hitCCTV = cam;
          hitPoint = origin.clone().addScaledVector(dir, d);
        }
      }

      // Check Sabotagable Alarms
      for (const al of this.world.alarms) {
        if (!al.active) continue;
        const d = this.raySphereDist(origin, dir, new THREE.Vector3(al.x, 1.3, al.z), 1.3);
        if (d > 0 && d < bestDist) {
          bestDist = d; hitNPC = null; hitBarrel = null; hitCCTV = null; hitAlarm = al;
          hitPoint = origin.clone().addScaledVector(dir, d);
        }
      }

      // Check Vehicles (Convoy / Police)
      for (const v of this.vehicles) {
        if (!v.alive || v === this.player.vehicle) continue;
        const d = this.raySphereDist(origin, dir, new THREE.Vector3(v.x, v.y + 1.2, v.z), 2.5);
        if (d > 0 && d < bestDist) {
          bestDist = d; hitNPC = null; hitBarrel = null; hitCCTV = null; hitAlarm = null; hitVehicle = v;
          hitPoint = origin.clone().addScaledVector(dir, d);
        }
      }

      // Tracer Beam from player weapon to hitPoint
      const startTracer = origin.clone().addScaledVector(dir, 1.4);
      startTracer.y -= 0.15;
      this.spawnTracer(startTracer, hitPoint, weapon.explosive ? 0xf97316 : 0xfef08a);

      if (weapon.explosive) {
        this.createExplosion(hitPoint.x, hitPoint.y, hitPoint.z, 13, weapon.dmg * dmgScale);
        return;
      }

      if (hitBarrel) {
        hitBarrel.alive = false;
        hitBarrel.mesh.visible = false;
        this.createExplosion(hitBarrel.x, 1.0, hitBarrel.z, 15, 240);
        this.addKillfeed('💥 FUEL BARREL DETONATED');
      } else if (hitCCTV) {
        hitCCTV.alive = false;
        hitCCTV.group.visible = false;
        this.spawnSparkBurst(hitPoint, 0x38bdf8, 12);
        this.reward(250, 40);
        this.addKillfeed('📹 CCTV CAMERA DISABLED (+250 🪙)');
        if (global.MissionDirector) MissionDirector.onCCTVDisabled(this);
      } else if (hitAlarm) {
        hitAlarm.active = false;
        hitAlarm.mesh.material.color.setHex(0x22c55e);
        hitAlarm.mesh.material.emissive.setHex(0x22c55e);
        this.player.alarmActive = false;
        this.reward(400, 60);
        this.toast('🔓 IGI BASE ALARM SABOTAGED!');
        if (global.MissionDirector) MissionDirector.onAlarmSabotaged(this);
      } else if (hitVehicle) {
        hitVehicle.hp -= weapon.dmg * dmgScale;
        this.spawnSparkBurst(hitPoint, 0xfacc15, 8);
        this.flashHitmarker(false);
        if (hitVehicle.hp <= 0) this.destroyVehicle(hitVehicle);
      } else if (hitNPC) {
        const dmg = Math.round(weapon.dmg * dmgScale * (isHead ? weapon.headMult : 1));
        this.damageNPC(hitNPC, dmg, isHead, hitPoint);
      } else {
        this.spawnSparkBurst(hitPoint, 0xcbd5e1, 4);
      }
    },

    raySphereDist(orig, dir, center, radius) {
      const ocX = orig.x - center.x, ocY = orig.y - center.y, ocZ = orig.z - center.z;
      const b = ocX * dir.x + ocY * dir.y + ocZ * dir.z;
      const c = ocX * ocX + ocY * ocY + ocZ * ocZ - radius * radius;
      const disc = b * b - c;
      if (disc < 0) return -1;
      const t = -b - Math.sqrt(disc);
      return t > 0 ? t : -1;
    },

    damageNPC(npc, dmg, isHead, pos) {
      if (!npc.alive) return;
      npc.hp -= dmg;
      npc.state = 'combat';
      npc.alertLevel = 100;
      this.flashHitmarker(isHead);
      AudioFX.hit(isHead);
      this.spawnSparkBurst(pos || new THREE.Vector3(npc.x, npc.y + 1.3, npc.z), 0xef4444, isHead ? 12 : 6);
      this.floatingTexts.push({
        x: npc.x, y: npc.y + 2.2, z: npc.z,
        text: isHead ? `💀 -${dmg}` : `-${dmg}`,
        color: isHead ? '#facc15' : '#f87171',
        life: 0.9
      });

      if (npc.hp <= 0) {
        npc.alive = false;
        npc.mesh.rotation.x = Math.PI / 2;
        npc.mesh.position.y = npc.y + 0.25;
        if (npc.parts.visionCone) npc.parts.visionCone.visible = false;
        setTimeout(() => {
          if (npc.mesh.parent) this.scene.remove(npc.mesh);
          const idx = this.npcs.indexOf(npc);
          if (idx !== -1) this.npcs.splice(idx, 1);
          if (npc.mesh) npc.mesh.rotation.set(0, 0, 0);
          if (global.WorldStreamer && WorldStreamer.npcPool) WorldStreamer.npcPool.release(npc);
        }, 7000);

        const cashBonus = npc.role === 'boss' ? 950 : (npc.role === 'swat' ? 280 : (npc.role === 'guard' ? 180 : 60));
        this.reward(cashBonus, isHead ? 45 : 25);
        this.addKillfeed(`${isHead ? '💀 HEADSHOT' : '🎯 ELIMINATED'} ${npc.role.toUpperCase()} (+${cashBonus} 🪙)`);
        if (isHead) this.progressDaily('d_head', 1);
        if (npc.role === 'civ' || npc.role === 'swat') this.addWanted(1);
        this.checkMissionKill(npc);
        if (global.MissionDirector && npc.role !== 'civ') {
          const curW = GameData.WEAPONS[this.player.weaponIdx];
          MissionDirector.onContractKill(this, !!isHead, !!(curW && curW.silenced));
        }
      }
    },

    performMelee() {
      this.player.fireCd = 0.38;
      AudioFX.playSpatialGunshot({ x: this.player.x, y: this.player.y + 1.4, z: this.player.z }, 0);
      let hitAny = false;
      for (const npc of this.npcs) {
        if (!npc.alive) continue;
        if (dist2D(this.player.x, this.player.z, npc.x, npc.z) < 4.2 && Math.abs(this.player.y - npc.y) < 2.2) {
          const isStealth = this.player.crouch && npc.state !== 'combat';
          this.damageNPC(npc, isStealth ? 999 : 55, isStealth, new THREE.Vector3(npc.x, npc.y + 1.4, npc.z));
          if (isStealth) this.toast('🥷 SILENT STEALTH TAKEDOWN!');
          hitAny = true;
          break;
        }
      }
      if (!hitAny) this.toast('👊 Melee Strike');
    },

    handleMeleeOrRocket() {
      if (this.player.vehicle && this.player.vehicle.spec.isChopper) {
        this.fireChopperRocket();
      } else if (!this.player.vehicle) {
        this.performMelee();
      }
    },

    fireChopperRocket() {
      const v = this.player.vehicle;
      if (!v || this.player.fireCd > 0) return;
      this.player.fireCd = 0.45;
      AudioFX.gunshot(5);
      const fwd = new THREE.Vector3(Math.sin(v.yaw), -0.18, Math.cos(v.yaw)).normalize();
      const orig = new THREE.Vector3(v.x, v.y + 1.2, v.z).addScaledVector(fwd, 4.5);
      const target = orig.clone().addScaledVector(fwd, 95);
      if (target.y < 0.5) target.y = 0.5;
      this.spawnTracer(orig, target, 0xf97316);
      this.createExplosion(target.x, target.y, target.z, 15, 220);
    },

    throwGrenade() {
      if (this.player.vehicle || this.player.grenades <= 0) return;
      this.player.grenades--;
      this.updateWeaponHUD();
      const dir = new THREE.Vector3(0, 0, -1).applyQuaternion(this.camera.quaternion).normalize();
      const mesh = (global.WorldStreamer && WorldStreamer.projectilePool)
        ? WorldStreamer.projectilePool.acquire(THREE, 0x365314, { emissive: 0xef4444, emissiveIntensity: 0.7, scale: 1.22 })
        : new THREE.Mesh(
            new THREE.SphereGeometry(0.22, 8, 8),
            new THREE.MeshStandardMaterial({ color: 0x365314, emissive: 0xef4444, emissiveIntensity: 0.7 })
          );
      mesh.position.set(this.player.x, this.player.y + 1.5, this.player.z);
      this.scene.add(mesh);
      this.grenades.push({
        mesh,
        vx: dir.x * 24,
        vy: dir.y * 18 + 8,
        vz: dir.z * 24,
        fuse: 1.6
      });
      this.toast('💣 FRAG OUT!');
    },

    createExplosion(x, y, z, radius, maxDmg) {
      AudioFX.playSpatialExplosion({ x, y, z });
      const sphere = new THREE.Mesh(
        new THREE.SphereGeometry(radius * 0.45, 14, 10),
        new THREE.MeshBasicMaterial({ color: 0xf97316, transparent: true, opacity: 0.85 })
      );
      sphere.position.set(x, y, z);
      this.scene.add(sphere);
      this.particles.push({ mesh: sphere, vx: 0, vy: 1.5, vz: 0, life: 0.42, maxLife: 0.42, scaleUp: 2.2 });
      this.spawnSparkBurst(new THREE.Vector3(x, y, z), 0xfacc15, 20);

      for (const npc of this.npcs) {
        if (!npc.alive) continue;
        const d = Math.hypot(npc.x - x, npc.z - z);
        if (d < radius) this.damageNPC(npc, Math.round(maxDmg * (1 - d / radius)), false);
      }
      for (const v of this.vehicles) {
        if (!v.alive || v === this.player.vehicle) continue;
        const d = Math.hypot(v.x - x, v.z - z);
        if (d < radius) {
          v.hp -= maxDmg * (1 - d / radius);
          if (v.hp <= 0) this.destroyVehicle(v);
        }
      }
      for (const b of this.world.barrels) {
        if (!b.alive) continue;
        if (Math.hypot(b.x - x, b.z - z) < radius) {
          b.alive = false; b.mesh.visible = false;
          setTimeout(() => this.createExplosion(b.x, 1, b.z, 14, 220), 120);
        }
      }
    },

    destroyVehicle(v) {
      if (!v.alive) return;
      v.alive = false;
      this.createExplosion(v.x, v.y + 1, v.z, 12, 160);
      v.mesh.visible = false;
      if (v.aiMode === 'convoy') {
        this.reward(2200, 180);
        this.progressDaily('d_convoy', 1);
        this.addWanted(3);
        this.toast('💰 SYNDICATE GOLD CONVOY DESTROYED! +2,200 🪙');
        // Respawn a new convoy elsewhere after 25s
        setTimeout(() => {
          v.alive = true; v.hp = v.maxHp; v.x = -400; v.z = -400; v.mesh.visible = true;
        }, 25000);
      } else {
        this.addWanted(1);
        this.reward(300, 40);
      }
    },

    // =========================================================
    // INTERACTIONS (HIJACK, ENTER BUILDINGS, SABOTAGE)
    // =========================================================
    findBestInteraction() {
      const p = this.player;
      if (p.vehicle) {
        return { kind: 'exit_veh', label: `EXIT ${p.vehicle.spec.name}` };
      }
      // Phase 2: Mission-specific interactive terminals (Bank Security, Vault Drill, Gold Loot, IGI Mainframe)
      if (global.MissionDirector) {
        const mAct = MissionDirector.findInteraction(this);
        if (mAct) return mAct;
      }
      // Nearby vehicle to hijack/enter
      let bestV = null, bestVD = 6.2;
      for (const v of this.vehicles) {
        if (!v.alive) continue;
        const d = dist2D(p.x, p.z, v.x, v.z);
        if (d < bestVD) { bestVD = d; bestV = v; }
      }
      if (bestV) {
        const verb = bestV.aiMode === 'traffic' || bestV.aiMode === 'police' ? 'HIJACK' : (bestV.spec.isChopper ? 'FLY' : 'DRIVE');
        return { kind: 'enter_veh', target: bestV, label: `${verb} ${bestV.spec.name}` };
      }
      // Interior Building Pedestals (Phase 0 Fix BUG-08 + Phase 2 mission suppression)
      for (const pk of this.world.pickups) {
        if (global.MissionDirector && MissionDirector.isPickupBlocked(pk)) continue;
        if (dist2D(p.x, p.z, pk.x, pk.z) < pk.radius + 1.5) {
          if (pk.cooldown > 0) {
            return { kind: 'pickup_wait', target: pk, label: `${pk.label} (${Math.ceil(pk.cooldown)}s COOLDOWN)` };
          }
          return { kind: 'pickup', target: pk, label: `USE ${pk.label}` };
        }
      }
      // IGI Alarm Panels
      for (const al of this.world.alarms) {
        if (al.active && dist2D(p.x, p.z, al.x, al.z) < 4.5) {
          return { kind: 'alarm', target: al, label: 'SABOTAGE BASE ALARM' };
        }
      }
      return null;
    },

    handleInteract() {
      const act = this.findBestInteraction();
      if (!act) return;
      const p = this.player;

      if (act.kind === 'mission_action' && global.MissionDirector) {
        MissionDirector.handleInteraction(this, act);
        return;
      }
      if (act.kind === 'exit_veh') {
        const v = p.vehicle;
        p.vehicle = null;
        p.x = v.x + Math.cos(v.yaw) * 3.2;
        p.z = v.z - Math.sin(v.yaw) * 3.2;
        p.y = Math.max(0, v.y);
        p.vy = 0;
        this.playerMesh.group.visible = !this.firstPerson;
        document.getElementById('weaponDock').classList.remove('hidden');
        document.getElementById('speedoDock').classList.add('hidden');
        this.toast(`🚶 Exited ${v.spec.name}`);
      } else if (act.kind === 'enter_veh') {
        const v = act.target;
        if (v.aiMode === 'traffic' || v.aiMode === 'police') {
          this.addWanted(v.aiMode === 'police' ? 2 : 1);
          this.progressDaily('d_hijack', 1);
        } else {
          this.progressDaily('d_hijack', 1);
        }
        v.aiMode = 'player';
        p.vehicle = v;
        this.toggleScope(false);
        this.playerMesh.group.visible = false;
        document.getElementById('weaponDock').classList.add('hidden');
        document.getElementById('speedoDock').classList.remove('hidden');
        document.getElementById('vehName').textContent = v.spec.name;
        AudioFX.pickup();
        this.toast(v.spec.isChopper ? `🚁 Flying ${v.spec.name} — [SPACE/⚡] Lift • [C/💨] Descend • [F/🔥] Rockets` : `🏎️ Driving ${v.spec.name} — [SHIFT] Drift • [SPACE] Nitro • [Q] Slow-Mo`);
      } else if (act.kind === 'alarm') {
        act.target.active = false;
        act.target.mesh.material.color.setHex(0x22c55e);
        act.target.mesh.material.emissive.setHex(0x22c55e);
        p.alarmActive = false;
        this.reward(450, 75);
        AudioFX.pickup();
        this.toast('🔓 Base Alarm Disabled Silently! +450 🪙');
        if (global.MissionDirector) MissionDirector.onAlarmSabotaged(this);
      } else if (act.kind === 'pickup_wait') {
        this.toast(`⏳ ${act.target.label} ready in ${Math.ceil(act.target.cooldown)}s`);
      } else if (act.kind === 'pickup') {
        const pk = act.target;
        if (pk.cooldown > 0) {
          this.toast(`⏳ ${pk.label} on cooldown (${Math.ceil(pk.cooldown)}s)`);
          return;
        }
        AudioFX.pickup();
        if (pk.action === 'armory') {
          GameData.WEAPONS.forEach((w, idx) => { p.ammo[idx] = w.mag; });
          p.grenades = 6;
          p.armor = p.maxArmor;
          this.updateWeaponHUD();
          this.toast('🔫 Ammo-Nation: All 6 Weapons, Armor & 6 Grenades Restocked!');
        } else if (pk.action === 'heal') {
          p.hp = p.maxHp; p.armor = p.maxArmor;
          this.persistSave();
          this.toast('🏠 Safehouse: Full Health Restored & Progress Saved!');
        } else if (pk.action === 'spray') {
          this.clearWanted();
          this.vehicles.forEach(v => { if (dist2D(v.x, v.z, p.x, p.z) < 40) v.hp = v.maxHp; });
          this.toast('🎨 Spray-n-Pay: Police Heat Wiped & Nearby Vehicles Repaired!');
        } else if (pk.action === 'heist' || pk.action === 'vault') {
          this.startBankHeist(pk);
        } else if (pk.action === 'bunker' || pk.action === 'intel') {
          pk.cooldown = 60;
          this.world.alarms.forEach(al => { al.active = false; al.mesh.material.color.setHex(0x22c55e); });
          p.alarmActive = false;
          p.ammo[4] = 6; p.ammo[5] = 3;
          this.reward(900, 120);
          this.toast('💻 Mainframe Hacked: Alarms Disabled + Sniper/RPG Restocked (+900 🪙)!');
        }
      }
    },

    // =========================================================
    // NFS MOST WANTED LONG-TRACK RACING
    // =========================================================
    startRace(trackId, chapterCtx) {
      this.closeModals();
      const track = GameData.RACE_TRACKS.find(t => t.id === trackId) || GameData.RACE_TRACKS[0];

      // Set track weather
      this.setTimeOfDay(track.weather || 'sunset');

      // Put player in a tuned Hypercar at start line
      const [sx, sz] = track.points[0];
      const [nx, nz] = track.points[1];
      const startYaw = Math.atan2(nx - sx, nz - sz);
      const myPaint = (GameData.PAINTS.find(p => p.id === this.save.paintId) || GameData.PAINTS[0]).hex;

      if (this.player.vehicle && !this.player.vehicle.spec.isChopper) {
        this.player.vehicle.x = sx; this.player.vehicle.z = sz; this.player.vehicle.y = 0;
        this.player.vehicle.vy = 0;
        this.player.vehicle.yaw = startYaw; this.player.vehicle.speed = 0;
        document.getElementById('vehName').textContent = this.player.vehicle.spec.name;
      } else {
        if (this.player.vehicle && this.player.vehicle.spec.isChopper) {
          this.player.vehicle.aiMode = 'parked';
          this.player.vehicle.y = 0; this.player.vehicle.vy = 0; this.player.vehicle.speed = 0;
          this.player.vehicle.mesh.position.y = 0;
          this.player.vehicle.mesh.rotation.x = 0; this.player.vehicle.mesh.rotation.z = 0;
        }
        const car = this.spawnVehicle('hypercar', sx, sz, startYaw, 'player', myPaint);
        this.player.vehicle = car;
        this.playerMesh.group.visible = false;
        document.getElementById('weaponDock').classList.add('hidden');
        document.getElementById('speedoDock').classList.remove('hidden');
        document.getElementById('vehName').textContent = car.spec.name;
      }
      this.player.x = sx; this.player.z = sz; this.player.y = 0;
      this.player.camYaw = startYaw + Math.PI;
      this.player.nitro = 100;

      // Clear old race gates & rivals (Phase 0 Fix BUG-05: purge from vehicles array & dispose)
      this.cleanupRaceEntities();

      // Create Glowing Checkpoint Gates
      track.points.forEach(([px, pz], idx) => {
        if (idx === 0) return;
        const g = new THREE.Mesh(
          new THREE.TorusGeometry(9.5, 0.55, 8, 20),
          new THREE.MeshBasicMaterial({ color: idx === track.points.length - 1 ? 0x22c55e : 0x38bdf8 })
        );
        const prev = track.points[idx - 1];
        g.position.set(px, 6.2, pz);
        g.rotation.y = Math.atan2(px - prev[0], pz - prev[1]);
        g.visible = (idx === 1);
        this.scene.add(g);
        this.raceGates.push(g);
      });

      // Spawn 4 Competitive AI Blacklist Racers
      const rivalPaints = [0xf97316, 0x2563eb, 0xeab308, 0x7c3aed];
      for (let i = 0; i < 4; i++) {
        const sideOff = (i % 2 === 0 ? -4.2 : 4.2);
        const backOff = 6 + Math.floor(i / 2) * 8;
        const rx = sx + Math.cos(startYaw) * sideOff - Math.sin(startYaw) * backOff;
        const rz = sz - Math.sin(startYaw) * sideOff - Math.cos(startYaw) * backOff;
        const rv = this.spawnVehicle(i === 0 ? 'hypercar' : 'interceptor', rx, rz, startYaw, 'racer', rivalPaints[i]);
        rv.racerCp = 1;
        rv.baseSpeed = 54 + i * 3.8 + (chapterCtx ? chapterCtx.chapterId * 0.45 : 0);
        this.raceRivals.push(rv);
      }

      this.raceState = {
        track,
        cpIndex: 1,
        timer: 0,
        chapterCtx: chapterCtx || null
      };
      this.setWaypoint(track.points[1][0], track.points[1][1], 'CHECKPOINT 1');
      document.getElementById('raceHud').classList.remove('hidden');
      document.getElementById('raceTrackName').textContent = track.name.split('(')[0].trim();
      this.setMissionBanner('🏁 NFS MOST WANTED CIRCUIT', `${track.name} — Use [SHIFT] Drift to charge Nitro & [Q] Speed-Breaker!`);
      this.toast(`🏁 GO! ${track.name}`);
    },

    updateRace(dt) {
      if (!this.raceState) return;
      const rs = this.raceState;
      rs.timer += dt;
      const pts = rs.track.points;
      const target = pts[rs.cpIndex];
      if (!target) return;

      // Update AI Rivals along track
      for (const rv of this.raceRivals) {
        if (!rv.alive) continue;
        const rPt = pts[Math.min(rv.racerCp, pts.length - 1)];
        const dx = rPt[0] - rv.x, dz = rPt[1] - rv.z;
        const d = Math.hypot(dx, dz);
        const desiredYaw = Math.atan2(dx, dz);
        rv.yaw += angleDiff(rv.yaw, desiredYaw) * Math.min(1, dt * 4.5);

        // Mild rubber-banding for exciting NFS battles
        const playerProgress = rs.cpIndex * 1000 - dist2D(this.player.x, this.player.z, target[0], target[1]);
        const rivalProgress  = rv.racerCp * 1000 - d;
        const rubber = clamp((playerProgress - rivalProgress) * 0.04, -12, 14);
        const spd = clamp(rv.baseSpeed + rubber, 32, 84);
        rv.x += Math.sin(rv.yaw) * spd * dt;
        rv.z += Math.cos(rv.yaw) * spd * dt;
        rv.mesh.position.set(rv.x, 0, rv.z);
        rv.mesh.rotation.y = rv.yaw;
        rv.refs.wheels.forEach(w => { w.rotation.x += spd * dt * 0.6; });

        if (d < 22 && rv.racerCp < pts.length - 1) rv.racerCp++;
      }

      // Compute Player Race Position
      const pScore = rs.cpIndex * 2000 - dist2D(this.player.x, this.player.z, target[0], target[1]);
      let pos = 1;
      for (const rv of this.raceRivals) {
        const rPt = pts[Math.min(rv.racerCp, pts.length - 1)];
        const rScore = rv.racerCp * 2000 - dist2D(rv.x, rv.z, rPt[0], rPt[1]);
        if (rScore > pScore) pos++;
      }

      const mm = String(Math.floor(rs.timer / 60)).padStart(2, '0');
      const ss = String(Math.floor(rs.timer % 60)).padStart(2, '0');
      document.getElementById('racePos').textContent = `${pos} / 5`;
      document.getElementById('raceCp').textContent = `${rs.cpIndex - 1} / ${pts.length - 1}`;
      document.getElementById('raceTime').textContent = `${mm}:${ss}`;

      // Check Player Checkpoint Hit
      if (dist2D(this.player.x, this.player.z, target[0], target[1]) < 24) {
        AudioFX.checkpoint();
        if (this.raceGates[rs.cpIndex - 1]) this.raceGates[rs.cpIndex - 1].visible = false;
        rs.cpIndex++;
        if (rs.cpIndex >= pts.length) {
          // Race Complete!
          const bonus = pos === 1 ? rs.track.reward : Math.round(rs.track.reward * (0.75 - pos * 0.1));
          this.reward(bonus, pos === 1 ? 260 : 110);
          this.toast(`🏆 FINISHED #${pos}! Earned +${bonus.toLocaleString()} 🪙`);
          if (rs.chapterCtx && pos <= 2) {
            this.completeChapterPart(rs.chapterCtx.chapterId, 3, pos === 1 ? 3 : 2);
          }
          this.endRace();
        } else {
          if (this.raceGates[rs.cpIndex - 1]) this.raceGates[rs.cpIndex - 1].visible = true;
          const nxt = pts[rs.cpIndex];
          this.setWaypoint(nxt[0], nxt[1], `CP ${rs.cpIndex}`);
        }
      }
    },

    cleanupRaceEntities() {
      this.raceGates.forEach(g => {
        if (g.parent) this.scene.remove(g);
        if (g.geometry) g.geometry.dispose();
        if (g.material) g.material.dispose();
      });
      this.raceGates = [];
      const rivalIds = new Set(this.raceRivals.map(r => r.id));
      this.raceRivals.forEach(r => {
        r.alive = false;
        if (r.mesh && r.mesh.parent) this.scene.remove(r.mesh);
      });
      this.vehicles = this.vehicles.filter(v => !rivalIds.has(v.id));
      this.raceRivals = [];
    },

    endRace() {
      this.raceState = null;
      this.cleanupRaceEntities();
      document.getElementById('raceHud').classList.add('hidden');
      this.clearWaypoint();
      this.setMissionBanner('OPEN WORLD SANDBOX', 'Explore 5 Biomes, raid IGI Airfield, or launch another Chapter [📖 50 CH]');
    },

    // =========================================================
    // 50-CHAPTER CAMPAIGN, BANK HEIST & IGI ENDLESS SIEGE
    // =========================================================
    launchChapterPart(chId, partNum) {
      this.closeModals();
      const ch = GameData.CHAPTERS.find(c => c.id === chId);
      if (!ch) return;
      const part = ch.parts[partNum - 1];
      this.setTimeOfDay(ch.weather);

      if (part.kind === 'nfs') {
        this.startRace(part.trackId, { chapterId: chId });
        return;
      }

      // Teleport to chapter biome center & spawn tactical mission squad
      const biome = GameData.BIOMES.find(b => b.id === ch.biomeId) || GameData.BIOMES[0];
      if (this.player.vehicle) this.handleInteract();
      this.player.x = biome.center.x + 15;
      this.player.z = biome.center.z + 55;
      this.player.y = 0;
      this.player.hp = this.player.maxHp;
      this.player.armor = this.player.maxArmor;

      const count = part.targetKills || 5;
      for (let i = 0; i < count; i++) {
        const ang = (i / count) * Math.PI * 2;
        const rad = 28 + (i % 3) * 14;
        const role = (i === 0 && part.kind === 'gta') ? 'boss' : (part.kind === 'gta' ? 'swat' : 'guard');
        const npc = this.spawnNPC(role, biome.center.x + Math.cos(ang) * rad, biome.center.z + Math.sin(ang) * rad, 0);
        npc.missionTag = true;
      }
      if (part.kind === 'gta') this.addWanted(3);

      this.mission = {
        type: 'chapter',
        chapterId: chId,
        partNum,
        remaining: count,
        reward: part.reward
      };
      this.setWaypoint(biome.center.x, biome.center.z, `${ch.title}`);
      this.setMissionBanner(`${ch.title} • ${part.label}`, `${part.desc} (Remaining: ${count})`);
      this.toast(`🎯 Started ${ch.title} — ${part.label}`);
    },

    startBankHeist(pk) {
      if (global.MissionDirector) {
        MissionDirector.startBankHeist(this, !!pk);
      }
    },

    startIGIOperation(teleport) {
      if (global.MissionDirector) {
        MissionDirector.startIGIOperation(this, teleport !== false);
      }
    },

    retryLastMission() {
      if (global.MissionDirector) MissionDirector.retryLastMission(this);
    },

    dismissMissionResult() {
      if (global.MissionDirector) MissionDirector.dismissResultBanner();
    },

    startEndlessSiege() {
      this.closeModals();
      this.fastTravel(-1500, 1450, 'IGI Endless Airfield Siege');
      this.mission = { type: 'endless', wave: 1, remaining: 5 };
      this.spawnSiegeWave(1);
    },

    spawnSiegeWave(wave) {
      const count = 4 + wave * 2;
      const cx = -1500, cz = 1450;
      for (let i = 0; i < count; i++) {
        const ang = (i / count) * Math.PI * 2;
        const role = (i === 0 && wave % 3 === 0) ? 'boss' : (wave >= 2 ? 'swat' : 'guard');
        const npc = this.spawnNPC(role, cx + Math.cos(ang) * 48, cz + Math.sin(ang) * 48, 0);
        npc.missionTag = true;
        npc.state = 'combat';
      }
      this.mission.remaining = count;
      this.setMissionBanner(`♾️ IGI ENDLESS SIEGE — WAVE ${wave}`, `Eliminate all incoming Syndicate operatives (${count} left)`);
      this.toast(`🔥 WAVE ${wave} INCOMING (${count} HOSTILES)`);
    },

    checkMissionKill(npc) {
      if (!this.mission) return;
      if (!npc.missionTag && this.mission.type !== 'endless') return;
      this.mission.remaining = Math.max(0, this.mission.remaining - 1);
      if (this.mission.type === 'chapter') {
        if (this.mission.remaining <= 0) {
          this.reward(this.mission.reward, 180);
          this.completeChapterPart(this.mission.chapterId, this.mission.partNum, 3);
          this.toast(`🏆 OPERATION COMPLETE! +${this.mission.reward.toLocaleString()} 🪙`);
          this.mission = null;
          this.clearWaypoint();
          this.setMissionBanner('OPEN WORLD SANDBOX', 'Operation Cleared! Launch the next Part from [📖 50 CH]');
        } else {
          document.getElementById('missionDesc').textContent = `Neutralize remaining targets (${this.mission.remaining} left)`;
        }
      } else if (this.mission.type === 'endless') {
        if (this.mission.remaining <= 0) {
          const w = this.mission.wave;
          this.reward(600 + w * 250, 90);
          if (w > this.save.endlessBest) { this.save.endlessBest = w; this.persistSave(); }
          this.mission.wave++;
          this.toast(`✅ Wave ${w} Cleared! Next wave in 3s...`);
          setTimeout(() => { if (this.mission && this.mission.type === 'endless') this.spawnSiegeWave(this.mission.wave); }, 3000);
        } else {
          document.getElementById('missionDesc').textContent = `Wave ${this.mission.wave} — ${this.mission.remaining} hostiles remaining`;
        }
      }
    },

    completeChapterPart(chId, partNum, stars) {
      const key = `${chId}_${partNum}`;
      this.save.completedParts[key] = Math.max(this.save.completedParts[key] || 0, stars);
      this.save.passXP += 120;
      this.persistSave();
    },

    // =========================================================
    // MAIN PHYSICS & AI LOOP
    // =========================================================
    loop(now) {
      if (this._disposed) return;
      this._rafId = requestAnimationFrame(t => this.loop(t));
      if (this.contextLost) return;
      const frameMs = Math.max(1, now - this.lastTime);
      const rawDt = Math.min(0.05, frameMs / 1000);
      this.lastTime = now;
      this.elapsed += rawDt;

      // Phase 0 Telemetry (BUG-12): Smooth FPS & Frame Time
      this.frameMsSmooth = lerp(this.frameMsSmooth, frameMs, 0.1);
      this.fpsSmooth = lerp(this.fpsSmooth, 1000 / Math.max(1, this.frameMsSmooth), 0.1);

      // Tick building pickup cooldowns (BUG-08)
      if (this.world && this.world.pickups) {
        for (const pk of this.world.pickups) {
          if (pk.cooldown > 0) pk.cooldown = Math.max(0, pk.cooldown - rawDt);
        }
      }

      // Speed-Breaker Bullet-Time scaling
      if (this.slowMo) {
        this.slowMoTimer -= rawDt;
        if (this.slowMoTimer <= 0) this.toggleSlowMo(false);
      }
      const dt = this.slowMo ? rawDt * 0.35 : rawDt;

      if (this.started && !this.hasOpenModal()) {
        this.updatePlayer(dt, rawDt);
        this.updateVehiclesAI(dt);
        if (global.PoliceDirector) PoliceDirector.update(this, dt);
        this.updateNPCs(dt);
        this.updateRace(dt);
        if (global.MissionDirector) MissionDirector.update(this, dt);
        this.updateProjectilesAndFX(dt);
        if (global.WorldStreamer) WorldStreamer.update(this, rawDt);
        this.updateEnvironment(rawDt);
        this.updateCamera(rawDt);
        this.drawTacticalOverlay();
        if (now - this.hudLastRender >= 100) {
          this.hudLastRender = now;
          this.updateHUD();
          this.drawMinimap();
        }
      } else {
        // Gentle orbital showcase on Boot screen
        const ang = this.elapsed * 0.14;
        this.camera.position.set(Math.cos(ang) * 58, 22, 24 + Math.sin(ang) * 58);
        this.camera.lookAt(0, 6, 0);
      }

      this.renderer.render(this.scene, this.camera);
      if (this.showDiagnostics && now - this.diagLastRender > 250) {
        this.diagLastRender = now;
        this.renderDiagnostics();
      }
    },

    updatePlayer(dt, rawDt) {
      const p = this.player;
      if (p.fireCd > 0) p.fireCd -= dt;
      if (p.recoil > 0) p.recoil = Math.max(0, p.recoil - rawDt * 0.45);

      // Look Input
      const look = Input.consumeLook();
      const sens = this.scoped ? 0.38 : 1.0;
      p.camYaw -= look.dx * sens;
      p.camPitch = clamp(p.camPitch - look.dy * sens, -0.78, 0.72);

      // Hold-breath Sniper stabilization vs gentle breath sway
      if (this.scoped && p.weaponIdx === 4) {
        const holdingBreath = Input.isSprintingOrDrifting();
        document.getElementById('scopeBreath').textContent = holdingBreath ? 'BREATH HELD • LOCKED' : 'STEADY [SHIFT]';
        if (!holdingBreath) {
          p.camYaw += Math.sin(this.elapsed * 2.1) * 0.00035;
          p.camPitch += Math.cos(this.elapsed * 1.7) * 0.00028;
        }
      }

      const move = Input.getMoveAxis();

      if (p.vehicle) {
        this.updatePlayerVehicle(dt, move);
      } else {
        this.updatePlayerOnFoot(dt, move);
      }

      // Context Interact Prompt
      this.activeInteract = this.findBestInteraction();
      const ip = document.getElementById('interactPrompt');
      if (this.activeInteract) {
        ip.classList.remove('hidden');
        document.getElementById('interactText').textContent = this.activeInteract.label;
      } else {
        ip.classList.add('hidden');
      }

      // Wanted escalation & evasion are driven by Phase 2 PoliceDirector (PURSUIT -> SEARCH -> ESCAPED)

      // Follow Shadow Light cleanly around player
      const sl = this.world.sunLight;
      sl.position.set(p.x + 120, 180, p.z + 90);
      sl.target.position.set(p.x, 0, p.z);
      sl.target.updateMatrixWorld();

      // Update Audio Engine & 3D Listener
      AudioFX.updateListener(p.x, p.y + 1.7, p.z, p.yaw);
      const spdKmh = p.vehicle ? Math.abs(p.vehicle.speed) * 3.6 : 0;
      AudioFX.updateEngine(!!p.vehicle, spdKmh, Input.isJumpOrNitro() && p.nitro > 5, p.vehicle && p.vehicle.spec.isChopper, p.wanted, rawDt);
    },

    updatePlayerOnFoot(dt, move) {
      const p = this.player;
      const isSprint = Input.isSprintingOrDrifting() && !p.crouch;
      const carryMult = (global.MissionDirector && MissionDirector.isCarryingLoot()) ? 0.88 : 1.0;
      const speed = (p.crouch ? 5.2 : (isSprint ? 15.5 : 9.4)) * carryMult;

      // Camera-relative movement vector
      const fwdX = -Math.sin(p.camYaw);
      const fwdZ = -Math.cos(p.camYaw);
      const rightX = Math.cos(p.camYaw);
      const rightZ = -Math.sin(p.camYaw);

      let mx = fwdX * move.y + rightX * move.x;
      let mz = fwdZ * move.y + rightZ * move.x;
      const mLen = Math.hypot(mx, mz);
      if (mLen > 0.05) {
        mx /= mLen; mz /= mLen;
        p.vx = mx * speed;
        p.vz = mz * speed;
        if (!this.firstPerson && !this.scoped) {
          const targetYaw = Math.atan2(mx, mz);
          p.yaw += angleDiff(p.yaw, targetYaw) * Math.min(1, dt * 12);
        }
        p.walkCycle += dt * (isSprint ? 13 : 8.5);
      } else {
        p.vx *= 0.72;
        p.vz *= 0.72;
      }

      if (this.firstPerson || this.scoped) {
        p.yaw = p.camYaw + Math.PI;
      }

      // Jump & Gravity
      if (Input.isJumpOrNitro() && p.onGround) {
        p.vy = 9.2;
        p.onGround = false;
      }
      p.vy -= 24 * dt;

      // Smooth Wall-Sliding Collision
      const nextX = clamp(p.x + p.vx * dt, -2950, 2950);
      const nextZ = clamp(p.z + p.vz * dt, -2950, 2950);
      const resolved = this.resolveCollisions(p.x, p.z, nextX, nextZ, p.y, 0.75);
      p.x = resolved.x;
      p.z = resolved.z;

      // Ground + Climbable Watchtower Ramp Elevation
      const floorY = this.getWalkableHeight(p.x, p.z);
      p.y += p.vy * dt;
      if (p.y <= floorY) {
        p.y = floorY;
        p.vy = 0;
        p.onGround = true;
      }

      // Animate Articulated Human Character
      this.playerMesh.group.position.set(p.x, p.y, p.z);
      this.playerMesh.group.rotation.y = p.yaw;
      this.playerMesh.rig.scale.y = p.crouch ? 0.74 : 1.0;
      const swing = mLen > 0.05 ? Math.sin(p.walkCycle) * 0.55 : 0;
      this.playerMesh.legL.rotation.x = swing;
      this.playerMesh.legR.rotation.x = -swing;
      this.playerMesh.armL.rotation.x = -swing * 0.7;

      // Full-Auto Fire OR Smart Aim-Assist Auto-Fire!
      if (Input.pollGamepad) Input.pollGamepad(dt, this._inputCallbacks);
      const w = GameData.WEAPONS[p.weaponIdx];
      const wantsAuto = Input.isFiring() && w.auto;
      const smartAuto = this.aimAssist && Input.isTouch && this.lockedTarget && this.lockedTarget.alive && p.weaponIdx > 0 && p.weaponIdx !== 5;
      if (wantsAuto || smartAuto) this.tryFireWeapon();
    },

    updatePlayerVehicle(dt, move) {
      const p = this.player;
      const v = p.vehicle;
      const engMult = 1 + (this.save.upgrades.engine - 1) * 0.025;
      const handMult = 1 + (this.save.upgrades.handling - 1) * 0.02;

      if (v.spec.isChopper) {
        // Smooth Apache Strike Chopper Flight Physics + Live Airspeed / Altitude Readout
        const lift = (Input.isJumpOrNitro() ? 28 : 0) - (Input.isChopperDescending() ? 22 : 0);
        v.vy = lerp(v.vy, lift, Math.min(1, dt * 5.5));
        v.y = clamp(v.y + v.vy * dt, 0, 180);

        v.yaw -= move.x * 2.1 * dt;
        const thrust = move.y * 74 * engMult;
        v.speed = lerp(v.speed, thrust, Math.min(1, dt * 3.2));
        v.x = clamp(v.x + Math.sin(v.yaw) * v.speed * dt, -2940, 2940);
        v.z = clamp(v.z + Math.cos(v.yaw) * v.speed * dt, -2940, 2940);

        v.mesh.position.set(v.x, v.y, v.z);
        v.mesh.rotation.y = v.yaw;
        v.mesh.rotation.x = clamp(v.speed * 0.0045, -0.25, 0.28);
        v.mesh.rotation.z = clamp(-move.x * 0.28, -0.35, 0.35);
        v.refs.rotors.forEach(r => { if (r.name === 'rotor_tail') r.rotation.x += dt * 34; else r.rotation.y += dt * 24; });
        p.x = v.x; p.y = v.y; p.z = v.z;
        if (!Input.draggingLook) {
          p.camYaw += angleDiff(p.camYaw, v.yaw + Math.PI) * Math.min(1, dt * 3.8);
        }
        const airSpdKmh = Math.round(Math.hypot(v.speed, v.vy) * 3.6);
        document.getElementById('speedNum').textContent = airSpdKmh;
        document.getElementById('gearNum').textContent = `ALT ${Math.round(v.y)}m`;
        document.getElementById('vehHpFill').style.width = clamp((v.hp / v.maxHp) * 100, 0, 100) + '%';
        document.getElementById('driftBadge').classList.add('hidden');
        return;
      }

      // Pro NFS Most Wanted Ground Vehicle Physics (Silky, Speed-Sensitive, Controlled Drifting!)
      const maxSpd = (v.spec.topSpeed / 3.6) * engMult; // m/s
      const isNitro = Input.isJumpOrNitro() && p.nitro > 2 && move.y >= 0;
      const isDrift = Input.isSprintingOrDrifting() && Math.abs(v.speed) > 14;

      if (isNitro) {
        p.nitro = Math.max(0, p.nitro - dt * 24);
        v.speed += v.spec.accel * 1.15 * dt;
      } else {
        p.nitro = Math.min(100, p.nitro + dt * (isDrift ? 16 : 4.5));
      }

      // Phase 2 Tuned Vehicle Handling: crisp braking vs reverse, progressive traction & controlled drift recovery
      const speedNorm = clamp(Math.abs(v.speed) / Math.max(1, maxSpd), 0, 1);
      if (move.y > 0.05) {
        // Torque curve: stronger off-the-line launch, smooth top-end pull
        const torqueCurve = lerp(1.18, 0.52, speedNorm);
        v.speed += v.spec.accel * torqueCurve * move.y * engMult * dt;
      } else if (move.y < -0.05) {
        if (v.speed > 1.2) {
          // Dedicated high-grip braking before shifting into reverse
          v.speed = Math.max(0, v.speed + 82 * move.y * dt);
        } else {
          v.speed += 24 * move.y * dt;
        }
      } else {
        // Natural rolling & aerodynamic drag
        v.speed *= Math.pow(isDrift ? 0.34 : 0.56, dt);
      }

      const cap = isNitro ? maxSpd * 1.24 : maxSpd;
      v.speed = clamp(v.speed, -24, cap);

      // Speed-Sensitive Steering Curve (responsive low speed, composed at 300+ km/h)
      const speedRatio = clamp(Math.abs(v.speed) / 72, 0, 1);
      const steerSens = lerp(v.spec.handling * 1.08, v.spec.handling * 0.42, speedRatio) * handMult;
      const dirSign = v.speed >= -0.5 ? 1 : -1;
      if (Math.abs(v.speed) > 0.6) {
        const turnBoost = isDrift ? 1.38 : 1.0;
        const targetSteer = move.x * steerSens * turnBoost * dirSign;
        v.steerAngle = lerp(v.steerAngle || 0, targetSteer, Math.min(1, dt * 11));
        v.yaw -= v.steerAngle * dt;
      } else {
        v.steerAngle = lerp(v.steerAngle || 0, 0, Math.min(1, dt * 10));
      }

      // Controlled Drift Slip Angle + Progressive Counter-Steer Grip Recovery
      const targetSlip = isDrift ? clamp(-move.x * 0.40, -0.44, 0.44) : 0;
      const slipLerpRate = isDrift ? 5.2 : 8.5;
      v.driftSlip = lerp(v.driftSlip, targetSlip, Math.min(1, dt * slipLerpRate));
      document.getElementById('driftBadge').classList.toggle('hidden', !isDrift);
      if (isDrift && Math.abs(move.x) > 0.2) {
        if (Math.random() < 0.35) this.spawnTireSmoke(v.x, v.z);
        if (Math.random() < 0.2) AudioFX.driftScreech();
        if (Math.random() < 0.025) this.progressDaily('d_drift', 1);
      }

      // Stunt Mega-Ramp Launch Physics!
      let onRamp = false;
      for (const r of this.world.stuntRamps) {
        const dx = v.x - r.x, dz = v.z - r.z;
        const localX = dx * Math.cos(-r.yaw) - dz * Math.sin(-r.yaw);
        const localZ = dx * Math.sin(-r.yaw) + dz * Math.cos(-r.yaw);
        if (Math.abs(localX) < r.w * 0.55 && Math.abs(localZ) < r.len * 0.55) {
          const frac = clamp((localZ + r.len / 2) / r.len, 0, 1);
          const rampY = frac * r.h;
          if (v.y <= rampY + 1.0) {
            v.y = rampY;
            onRamp = true;
            if (frac > 0.72 && Math.abs(v.speed) > 22) {
              v.vy = Math.abs(v.speed) * 0.42;
            }
          }
        }
      }

      if (!onRamp) {
        v.vy -= 26 * dt;
        v.y += v.vy * dt;
        if (v.y <= 0) {
          if (p.stuntAirTime > 0.95) {
            const stuntCash = Math.round(p.stuntAirTime * 320);
            this.reward(stuntCash, 55);
            this.progressDaily('d_stunt', 1);
            this.toast(`🚀 MEGA STUNT JUMP (${p.stuntAirTime.toFixed(1)}s AIR) +${stuntCash} 🪙`);
          }
          v.y = 0; v.vy = 0; p.stuntAirTime = 0;
        } else {
          p.stuntAirTime += dt;
        }
      }

      // Move + Smooth Wall Sliding Collision
      const moveYaw = v.yaw - v.driftSlip * 0.55;
      const nx = clamp(v.x + Math.sin(moveYaw) * v.speed * dt, -2950, 2950);
      const nz = clamp(v.z + Math.cos(moveYaw) * v.speed * dt, -2950, 2950);
      const res = this.resolveCollisions(v.x, v.z, nx, nz, v.y, 1.8);
      if (res.hit) {
        v.speed *= 0.84; // Smooth wall slide instead of dead-stop!
        this.spawnSparkBurst(new THREE.Vector3(res.x, v.y + 0.8, res.z), 0xf97316, 4);
      }
      v.x = res.x; v.z = res.z;

      // Visual Polish: Wheels, Lean, Nitro Flames, Brake Lights, Headlights
      v.mesh.position.set(v.x, v.y, v.z);
      v.mesh.rotation.y = v.yaw;
      v.mesh.rotation.z = v.spec.type === 'superbike' ? clamp(move.x * 0.42, -0.45, 0.45) : clamp(move.x * 0.045, -0.06, 0.06);
      v.mesh.rotation.x = clamp(-v.vy * 0.025, -0.35, 0.35);

      v.refs.wheels.forEach(w => { w.rotation.x += v.speed * dt * 0.9; });
      v.refs.flames.forEach(fl => { fl.visible = isNitro; if (isNitro) fl.scale.y = 0.8 + Math.random() * 0.7; });
      if (v.refs.tailMat) v.refs.tailMat.emissiveIntensity = (move.y < -0.1 || isDrift) ? 2.4 : 0.7;
      const dark = (this.world.timePreset === 'night' || this.world.timePreset === 'sunset' || this.world.timePreset === 'storm');
      v.refs.headBeams.forEach(b => { b.visible = dark; });

      // Speed Lines & Dynamic Speed FOV Warp
      const kmh = Math.abs(v.speed) * 3.6;
      document.getElementById('speedLines').style.opacity = kmh > 195 ? clamp((kmh - 195) / 140, 0, 0.85) : 0;
      const targetFov = 64 + clamp(kmh / 18, 0, 16) + (isNitro ? 7 : 0);
      this.camera.fov = lerp(this.camera.fov, targetFov, Math.min(1, dt * 6));
      this.camera.updateProjectionMatrix();

      // Smoothly auto-align chase camera behind car while driving
      if (!Input.draggingLook) {
        p.camYaw += angleDiff(p.camYaw, v.yaw + Math.PI) * Math.min(1, dt * 4.5);
      }

      // Sync player coordinates
      p.x = v.x; p.y = v.y; p.z = v.z;

      // Update Speedometer HUD
      document.getElementById('speedNum').textContent = Math.round(kmh);
      const gear = v.speed < -0.5 ? 'R' : (kmh < 5 ? 'N' : Math.min(6, Math.max(1, Math.ceil(kmh / 52))));
      document.getElementById('gearNum').textContent = gear;
      document.getElementById('vehHpFill').style.width = clamp((v.hp / v.maxHp) * 100, 0, 100) + '%';

      // Auto-trigger Spray-n-Pay if driving inside!
      const sp = this.world.pickups.find(pk => pk.action === 'spray');
      if (sp && dist2D(v.x, v.z, sp.x, sp.z) < 7 && (p.wanted > 0 || v.hp < v.maxHp)) {
        this.clearWanted();
        v.hp = v.maxHp;
        AudioFX.pickup();
        this.toast('🎨 Spray-n-Pay Drive-Thru: Heat Cleared & Car Repaired!');
      }
    },

    resolveCollisions(oldX, oldZ, newX, newZ, y, radius) {
      let rx = newX, rz = newZ, hit = false;
      const list = (global.WorldStreamer && WorldStreamer.totalChunks > 0)
        ? WorldStreamer.queryColliders(newX, newZ, radius + 2)
        : this.world.colliders;
      for (const c of list) {
        if (y > c.maxY) continue;
        // Test X slide
        if (rx + radius > c.minX && rx - radius < c.maxX && oldZ + radius > c.minZ && oldZ - radius < c.maxZ) {
          rx = oldX; hit = true;
        }
        // Test Z slide
        if (rx + radius > c.minX && rx - radius < c.maxX && rz + radius > c.minZ && rz - radius < c.maxZ) {
          rz = oldZ; hit = true;
        }
      }
      return { x: rx, z: rz, hit };
    },

    getWalkableHeight(x, z) {
      let maxH = 0;
      for (const w of this.world.walkables) {
        if (x >= w.minX && x <= w.maxX && z >= w.minZ && z <= w.maxZ) {
          if (w.axis === 'flat') {
            maxH = Math.max(maxH, w.y0);
          } else if (w.axis === 'z') {
            const t = clamp((z - w.minZ) / (w.maxZ - w.minZ), 0, 1);
            maxH = Math.max(maxH, lerp(w.y0, w.y1, t));
          }
        }
      }
      return maxH;
    },

    updateVehiclesAI(dt) {
      const p = this.player;
      for (const v of this.vehicles) {
        if (!v.alive || v === p.vehicle || v.aiMode === 'parked' || v.aiMode === 'racer') continue;

        if (v.refs.sirenL && v.refs.sirenR) {
          const flash = Math.floor(this.elapsed * 8) % 2 === 0;
          v.refs.sirenL.visible = flash;
          v.refs.sirenR.visible = !flash;
        }

        if (v.aiMode === 'traffic') {
          const spd = 16;
          v.x += Math.sin(v.yaw) * spd * dt;
          v.z += Math.cos(v.yaw) * spd * dt;
          if (Math.abs(v.x) > 350 || Math.abs(v.z) > 350) v.yaw += Math.PI;
          v.mesh.position.set(v.x, 0, v.z);
          v.mesh.rotation.y = v.yaw;
          v.refs.wheels.forEach(w => { w.rotation.x += spd * dt * 0.6; });
        } else if (v.aiMode === 'convoy') {
          v.aiTimer += dt * 0.14;
          const tx = Math.cos(v.aiTimer) * 420;
          const tz = Math.sin(v.aiTimer) * 420;
          v.yaw = Math.atan2(tx - v.x, tz - v.z);
          v.x = lerp(v.x, tx, dt * 0.4);
          v.z = lerp(v.z, tz, dt * 0.4);
          v.mesh.position.set(v.x, 0, v.z);
          v.mesh.rotation.y = v.yaw;
        } else if (v.aiMode === 'police' || v.aiMode === 'chopper_police') {
          // Handled by Phase 2 PoliceDirector (DETECTED / PURSUIT / SEARCH / ESCAPED)
          continue;
        }
      }
    },

    updateNPCs(dt) {
      const p = this.player;
      let anyAlert = false;
      let anySuspicious = false;

      // Rotating CCTV Cameras Detection
      for (const cam of this.world.cctvs) {
        if (!cam.alive) continue;
        cam.phase += dt * 0.85;
        cam.head.rotation.y = Math.sin(cam.phase) * 0.95;
        const d = dist2D(p.x, p.z, cam.x, cam.z);
        if (d < 24 && !p.crouch) {
          this.alertGuardsInRadius(cam.x, cam.z, 75);
          if (!p.alarmActive) {
            p.alarmActive = true;
            if (global.MissionDirector) MissionDirector.onAlarmTripped();
            this.toast('🚨 SPOTTED BY IGI CCTV! Shoot cameras or sabotage the Alarm Panel!');
          }
        }
      }

      for (const npc of this.npcs) {
        if (!npc.alive) continue;
        const d = dist2D(p.x, p.z, npc.x, npc.z);
        if (d > 260) continue; // Far culling for silky 60fps

        if (npc.role === 'civ') {
          npc.walkPhase += dt * 5;
          npc.x += Math.sin(npc.yaw) * 2.8 * dt;
          npc.z += Math.cos(npc.yaw) * 2.8 * dt;
          if (dist2D(npc.x, npc.z, npc.homeX, npc.homeZ) > 35) npc.yaw += Math.PI * 0.85;
          npc.mesh.position.set(npc.x, npc.y, npc.z);
          npc.mesh.rotation.y = npc.yaw;
          npc.parts.legL.rotation.x = Math.sin(npc.walkPhase) * 0.4;
          npc.parts.legR.rotation.x = -Math.sin(npc.walkPhase) * 0.4;
          continue;
        }

        // Hostile IGI Guard / SWAT / Boss AI
        const detectRange = p.crouch ? 16 : 34;
        if (npc.state === 'patrol') {
          npc.walkPhase += dt * 3.8;
          if (npc.y < 1) { // Ground patrol
            npc.x += Math.sin(npc.yaw) * 2.6 * dt;
            npc.z += Math.cos(npc.yaw) * 2.6 * dt;
            if (dist2D(npc.x, npc.z, npc.homeX, npc.homeZ) > 20) npc.yaw += Math.PI * 0.75;
          } else {
            // Watchtower sniper scanning
            npc.yaw += dt * 0.5;
          }
          if (d < detectRange) {
            const angToPlayer = Math.atan2(p.x - npc.x, p.z - npc.z);
            if (Math.abs(angleDiff(npc.yaw, angToPlayer)) < 0.85 || d < 8) {
              npc.alertLevel += dt * 80;
              anySuspicious = true;
              npc.investigateX = p.x;
              npc.investigateZ = p.z;
              if (npc.alertLevel >= 100) npc.state = 'combat';
              else if (npc.alertLevel >= 35 && npc.state === 'patrol') npc.state = 'investigate';
            }
          } else if (npc.alertLevel > 0) {
            npc.alertLevel = Math.max(0, npc.alertLevel - dt * 12);
          }
        }

        if (npc.state === 'investigate') {
          anySuspicious = true;
          const tx = npc.investigateX !== undefined ? npc.investigateX : p.x;
          const tz = npc.investigateZ !== undefined ? npc.investigateZ : p.z;
          const desYaw = Math.atan2(tx - npc.x, tz - npc.z);
          npc.yaw += angleDiff(npc.yaw, desYaw) * Math.min(1, dt * 6);
          if (npc.y < 1 && dist2D(npc.x, npc.z, tx, tz) > 4) {
            npc.x += Math.sin(npc.yaw) * 3.6 * dt;
            npc.z += Math.cos(npc.yaw) * 3.6 * dt;
            npc.walkPhase += dt * 5;
          }
          if (d < detectRange) {
            npc.alertLevel += dt * 110;
            if (npc.alertLevel >= 100) npc.state = 'combat';
          } else {
            npc.alertLevel = Math.max(0, npc.alertLevel - dt * 14);
            if (npc.alertLevel <= 10) npc.state = 'patrol';
          }
        }

        if (npc.state === 'combat') {
          anyAlert = true;
          const desYaw = Math.atan2(p.x - npc.x, p.z - npc.z);
          npc.yaw += angleDiff(npc.yaw, desYaw) * Math.min(1, dt * 8);
          if (npc.y < 1) {
            if (d > 22) {
              npc.x += Math.sin(npc.yaw) * 6.2 * dt;
              npc.z += Math.cos(npc.yaw) * 6.2 * dt;
              npc.walkPhase += dt * 8;
            } else if (d > 6) {
              // Tactical strafe / flank in close-medium combat
              if (!npc.strafeDir) npc.strafeDir = Math.random() < 0.5 ? 1 : -1;
              npc.strafeTimer = (npc.strafeTimer || 0) - dt;
              if (npc.strafeTimer <= 0) {
                npc.strafeDir *= -1;
                npc.strafeTimer = 1.6 + Math.random() * 1.4;
              }
              const strafeYaw = npc.yaw + (Math.PI / 2) * npc.strafeDir;
              npc.x += Math.sin(strafeYaw) * 2.8 * dt;
              npc.z += Math.cos(strafeYaw) * 2.8 * dt;
              npc.walkPhase += dt * 6;
            }
          }
          npc.fireCd -= dt;
          if (npc.fireCd <= 0 && d < 95) {
            npc.fireCd = npc.role === 'boss' ? 0.55 : 1.05;
            this.spawnTracer(
              new THREE.Vector3(npc.x, npc.y + 1.4, npc.z),
              new THREE.Vector3(p.x + (Math.random() - 0.5) * 1.6, p.y + 1.1, p.z + (Math.random() - 0.5) * 1.6),
              0xef4444
            );
            if (Math.random() < (p.vehicle ? 0.25 : 0.42)) {
              this.damagePlayer(npc.role === 'boss' ? 11 : 6);
            }
          }
        }

        npc.mesh.position.set(npc.x, npc.y, npc.z);
        npc.mesh.rotation.y = npc.yaw;
        npc.parts.legL.rotation.x = Math.sin(npc.walkPhase) * 0.4;
        npc.parts.legR.rotation.x = -Math.sin(npc.walkPhase) * 0.4;
        if (npc.parts.visionCone) {
          npc.parts.visionCone.material.color.setHex(npc.state === 'combat' ? 0xef4444 : 0xfacc15);
        }
      }

      // Stealth Status Pill (Project IGI feedback)
      const pill = document.getElementById('stealthIndicator');
      if (pill) {
        const nearEnemies = this.npcs.some(n => n.alive && n.role !== 'civ' && dist2D(p.x, p.z, n.x, n.z) < 90);
        pill.classList.toggle('hidden', !nearEnemies);
        if (anyAlert) {
          pill.textContent = p.alarmActive ? '🚨 BASE ALARM • COMBAT' : '🔴 HOSTILES ENGAGED';
          pill.style.borderColor = '#ef4444';
        } else if (anySuspicious) {
          pill.textContent = '🟡 GUARD SUSPICIOUS';
          pill.style.borderColor = '#facc15';
        } else {
          pill.textContent = p.crouch ? '🥷 STEALTH GHOST' : '🟢 UNDETECTED';
          pill.style.borderColor = '#22c55e';
        }
      }
    },

    alertGuardsInRadius(x, z, r) {
      for (const npc of this.npcs) {
        if (npc.alive && npc.role !== 'civ') {
          const d = dist2D(npc.x, npc.z, x, z);
          if (d < r * 0.6) {
            npc.state = 'combat';
            npc.alertLevel = 100;
          } else if (d < r && npc.state === 'patrol') {
            npc.state = 'investigate';
            npc.alertLevel = Math.max(npc.alertLevel || 0, 55);
            npc.investigateX = x;
            npc.investigateZ = z;
          }
        }
      }
    },

    damagePlayer(amt) {
      const p = this.player;
      const armorMit = 1 - Math.min(0.45, (this.save.upgrades.armor - 1) * 0.018);
      let rem = Math.max(1, Math.round(amt * armorMit));
      if (p.armor > 0) {
        const absorb = Math.min(p.armor, rem);
        p.armor -= absorb;
        rem -= absorb;
      }
      p.hp = Math.max(0, p.hp - rem);
      const dv = document.getElementById('damageVignette');
      dv.style.opacity = 0.85;
      setTimeout(() => { dv.style.opacity = 0; }, 160);

      if (p.hp <= 0) {
        p.hp = p.maxHp;
        p.armor = 50;
        if (global.MissionDirector) MissionDirector.onPlayerDeath(this);
        if (global.PoliceDirector) PoliceDirector.reset(this);
        p.wanted = 0;
        p.wantedTimer = 0;
        if (p.vehicle) this.handleInteract();
        p.x = -72; p.z = -18; p.y = 0; // Respawn outside Downtown Safehouse
        this.toast('🏥 WASTED — Respawned at Rogue Downtown Safehouse!');
      }
    },

    // =========================================================
    // CAMERA, PARTICLES, ENVIRONMENT & 2D TACTICAL HUD
    // =========================================================
    updateCamera(dt) {
      const p = this.player;
      if (p.vehicle) {
        const v = p.vehicle;
        const dist = v.spec.isChopper ? 15.5 : 8.2;
        const height = v.spec.isChopper ? 5.6 : 3.1;
        const cx = v.x + Math.sin(p.camYaw) * dist;
        const cz = v.z + Math.cos(p.camYaw) * dist;
        const cy = v.y + height - p.camPitch * 4.5;
        this.camera.position.lerp(new THREE.Vector3(cx, Math.max(1.2, cy), cz), Math.min(1, dt * 10));
        this.camera.lookAt(v.x, v.y + 1.5, v.z);
        this.fpWeapon.visible = false;
      } else if (this.firstPerson || this.scoped) {
        const eyeH = p.crouch ? 1.15 : 1.65;
        this.camera.position.set(p.x, p.y + eyeH, p.z);
        const euler = new THREE.Euler(p.camPitch + p.recoil, p.camYaw, 0, 'YXZ');
        this.camera.quaternion.setFromEuler(euler);
        this.fpWeapon.visible = !this.scoped && p.weaponIdx > 0;
        if (this.fpWeapon.visible) {
          this.fpWeapon.position.set(0.28, -0.24 + Math.sin(p.walkCycle) * 0.012, -0.52 + p.recoil * 0.45);
        }
      } else {
        // GTA Over-the-Shoulder Third-Person Camera
        const dist = 4.6;
        const shoulder = 0.72;
        const eyeH = p.crouch ? 1.35 : 1.95;
        const backX = Math.sin(p.camYaw) * dist + Math.cos(p.camYaw) * shoulder;
        const backZ = Math.cos(p.camYaw) * dist - Math.sin(p.camYaw) * shoulder;
        const targetPos = new THREE.Vector3(p.x + backX, Math.max(0.8, p.y + eyeH - p.camPitch * 2.8), p.z + backZ);
        this.camera.position.lerp(targetPos, Math.min(1, dt * 14));
        const lookAtPos = new THREE.Vector3(
          p.x - Math.sin(p.camYaw) * 28,
          p.y + eyeH + Math.sin(p.camPitch) * 28,
          p.z - Math.cos(p.camYaw) * 28
        );
        this.camera.lookAt(lookAtPos);
        this.fpWeapon.visible = false;
      }

      // Floating 3D GPS Guidance Arrow above player/car
      if (this.waypoint) {
        this.gpsArrow.visible = true;
        this.gpsArrow.position.set(p.x, p.y + (p.vehicle ? 3.8 : 2.9), p.z);
        this.gpsArrow.rotation.y = Math.atan2(this.waypoint.x - p.x, this.waypoint.z - p.z);
      } else {
        this.gpsArrow.visible = false;
      }
    },

    updateProjectilesAndFX(dt) {
      // Grenades
      for (let i = this.grenades.length - 1; i >= 0; i--) {
        const g = this.grenades[i];
        g.vy -= 22 * dt;
        g.mesh.position.x += g.vx * dt;
        g.mesh.position.y += g.vy * dt;
        g.mesh.position.z += g.vz * dt;
        if (g.mesh.position.y < 0.25) {
          g.mesh.position.y = 0.25;
          g.vy = -g.vy * 0.42;
          g.vx *= 0.72; g.vz *= 0.72;
        }
        g.fuse -= dt;
        if (g.fuse <= 0) {
          this.createExplosion(g.mesh.position.x, g.mesh.position.y, g.mesh.position.z, 14, 210);
          if (global.WorldStreamer && WorldStreamer.projectilePool) {
            WorldStreamer.projectilePool.release(g.mesh);
          } else {
            this.scene.remove(g.mesh);
            if (g.mesh.geometry) g.mesh.geometry.dispose();
            if (g.mesh.material) g.mesh.material.dispose();
          }
          this.grenades.splice(i, 1);
        }
      }

      // Bullet Tracers
      for (let i = this.tracers.length - 1; i >= 0; i--) {
        const tr = this.tracers[i];
        tr.life -= dt;
        if (tr.life <= 0) {
          this.scene.remove(tr.line);
          if (tr.line.geometry) tr.line.geometry.dispose();
          if (tr.line.material) tr.line.material.dispose();
          this.tracers.splice(i, 1);
        }
      }

      // Particles (Explosions, Sparks, Tire Smoke) — Phase 0 Fix (BUG-06): Full GPU disposal
      for (let i = this.particles.length - 1; i >= 0; i--) {
        const pt = this.particles[i];
        pt.life -= dt;
        pt.mesh.position.x += pt.vx * dt;
        pt.mesh.position.y += pt.vy * dt;
        pt.mesh.position.z += pt.vz * dt;
        if (pt.scaleUp) pt.mesh.scale.addScalar(pt.scaleUp * dt);
        pt.mesh.material.opacity = clamp(pt.life / pt.maxLife, 0, 1);
        if (pt.life <= 0) {
          this.scene.remove(pt.mesh);
          if (pt.mesh.geometry) pt.mesh.geometry.dispose();
          if (pt.mesh.material) pt.mesh.material.dispose();
          this.particles.splice(i, 1);
        }
      }
    },

    updateEnvironment(dt) {
      // Animate Ocean Shimmer
      if (this.world.waterMesh && this.world.waterMesh.material.map) {
        this.world.waterMesh.material.map.offset.x += dt * 0.03;
        this.world.waterMesh.material.map.offset.y += dt * 0.02;
      }
      // Keep Sky Dome centered on player
      this.world.skyMesh.position.set(this.player.x, 0, this.player.z);
      // Animate Storm Rain
      if (this.world.rainPoints && this.world.rainPoints.visible) {
        this.world.rainPoints.position.set(this.player.x, 0, this.player.z);
        const pos = this.world.rainPoints.geometry.attributes.position;
        for (let i = 0; i < pos.count; i++) {
          let y = pos.getY(i) - 48 * dt;
          if (y < 0) y = 55;
          pos.setY(i, y);
        }
        pos.needsUpdate = true;
      }
    },

    spawnTracer(from, to, color) {
      const geo = new THREE.BufferGeometry().setFromPoints([from, to]);
      const line = new THREE.Line(geo, new THREE.LineBasicMaterial({ color: color || 0xfef08a }));
      this.scene.add(line);
      this.tracers.push({ line, life: 0.07 });
    },

    spawnSparkBurst(pos, color, count) {
      const cap = global.WorldStreamer ? WorldStreamer.getParticleCap(this.gfxQuality) : 160;
      const allowed = Math.max(0, Math.min(count, cap - this.particles.length));
      for (let i = 0; i < allowed; i++) {
        const m = new THREE.Mesh(
          new THREE.BoxGeometry(0.18, 0.18, 0.18),
          new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 1 })
        );
        m.position.copy(pos);
        this.scene.add(m);
        this.particles.push({
          mesh: m,
          vx: (Math.random() - 0.5) * 14,
          vy: 2 + Math.random() * 9,
          vz: (Math.random() - 0.5) * 14,
          life: 0.32,
          maxLife: 0.32
        });
      }
    },

    spawnTireSmoke(x, z) {
      const cap = global.WorldStreamer ? WorldStreamer.getParticleCap(this.gfxQuality) : 160;
      if (this.particles.length >= cap) return;
      const m = new THREE.Mesh(
        new THREE.SphereGeometry(0.55, 6, 6),
        new THREE.MeshBasicMaterial({ color: 0xe2e8f0, transparent: true, opacity: 0.45 })
      );
      m.position.set(x + (Math.random() - 0.5) * 1.4, 0.35, z + (Math.random() - 0.5) * 1.4);
      this.scene.add(m);
      this.particles.push({ mesh: m, vx: 0, vy: 1.6, vz: 0, life: 0.55, maxLife: 0.55, scaleUp: 2.0 });
    },

    // =========================================================
    // 2D PROJECTED TACTICAL HUD (TARGET LOCK, HP BARS, FLOATING DMG)
    // =========================================================
    drawTacticalOverlay() {
      const ctx = this.hudCtx;
      const w = this.hudCanvas.width, h = this.hudCanvas.height;
      if (this.hudOverlayDirty) {
        ctx.clearRect(0, 0, w, h);
        this.hudOverlayDirty = false;
      }

      let bestLock = null, bestScreenDist = 74;
      const vTmp = new THREE.Vector3();

      for (const npc of this.npcs) {
        if (!npc.alive || npc.role === 'civ') continue;
        const d3d = dist2D(this.player.x, this.player.z, npc.x, npc.z);
        if (d3d > 170) continue;

        vTmp.set(npc.x, npc.y + 2.25, npc.z);
        vTmp.project(this.camera);
        if (vTmp.z > 1) continue;

        const sx = (vTmp.x * 0.5 + 0.5) * w;
        const sy = (-vTmp.y * 0.5 + 0.5) * h;

        // Magnetic Aim-Assist Lock Detection near Crosshair Center
        const cDist = Math.hypot(sx - w / 2, sy + 18 - h / 2);
        if (cDist < bestScreenDist && !this.player.vehicle) {
          bestScreenDist = cDist;
          bestLock = npc;
        }

        // Draw Enemy HP Bar & Role Tag
        const bw = 38;
        ctx.fillStyle = 'rgba(0,0,0,0.65)';
        ctx.fillRect(sx - bw / 2, sy - 8, bw, 5);
        ctx.fillStyle = npc.state === 'combat' ? '#ef4444' : '#facc15';
        ctx.fillRect(sx - bw / 2, sy - 8, bw * clamp(npc.hp / npc.maxHp, 0, 1), 5);
        ctx.fillStyle = '#fff';
        ctx.font = 'bold 10px Segoe UI';
        ctx.textAlign = 'center';
        const icon = npc.state === 'combat' ? '!' : (npc.alertLevel > 10 ? '?' : '');
        ctx.fillText(`${icon} ${npc.role.toUpperCase()} ${Math.round(d3d)}m`, sx, sy - 12);
        this.hudOverlayDirty = true;
      }

      this.lockedTarget = bestLock;
      const ch = document.getElementById('crosshair');
      const lb = document.getElementById('lockBadge');
      if (ch && lb) {
        const locked = !!(this.aimAssist && bestLock && !this.player.vehicle);
        ch.classList.toggle('locked', locked);
        lb.classList.toggle('hidden', !locked);
        if (locked && this.scoped) {
          document.getElementById('scopeRange').textContent = Math.round(dist2D(this.player.x, this.player.z, bestLock.x, bestLock.z)) + ' m';
        }
      }

      // Floating Damage Numbers
      for (let i = this.floatingTexts.length - 1; i >= 0; i--) {
        const ft = this.floatingTexts[i];
        ft.y += 0.025;
        ft.life -= 0.016;
        vTmp.set(ft.x, ft.y, ft.z).project(this.camera);
        if (vTmp.z < 1) {
          const sx = (vTmp.x * 0.5 + 0.5) * w;
          const sy = (-vTmp.y * 0.5 + 0.5) * h;
          ctx.fillStyle = ft.color;
          ctx.font = '900 15px Segoe UI';
          ctx.textAlign = 'center';
          ctx.fillText(ft.text, sx, sy);
          this.hudOverlayDirty = true;
        }
        if (ft.life <= 0) this.floatingTexts.splice(i, 1);
      }
    },

    drawMinimap() {
      const ctx = this.miniCtx;
      const S = 160, half = 80, scale = 0.24; // ~330m radar radius
      ctx.fillStyle = '#071224';
      ctx.fillRect(0, 0, S, S);

      const px = this.player.x, pz = this.player.z;

      // Grid lines
      ctx.strokeStyle = 'rgba(56,189,248,0.12)';
      ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(half, 0); ctx.lineTo(half, S); ctx.moveTo(0, half); ctx.lineTo(S, half); ctx.stroke();

      // Enterable Buildings (Green)
      ctx.fillStyle = '#22c55e';
      for (const b of GameData.ENTERABLE_BUILDINGS) {
        const mx = half + (b.x - px) * scale;
        const my = half + (b.z - pz) * scale;
        if (mx > -6 && mx < S + 6 && my > -6 && my < S + 6) ctx.fillRect(mx - 3, my - 3, 6, 6);
      }

      // Hostiles (Red)
      ctx.fillStyle = '#ef4444';
      for (const npc of this.npcs) {
        if (!npc.alive || npc.role === 'civ') continue;
        const mx = half + (npc.x - px) * scale;
        const my = half + (npc.z - pz) * scale;
        if (mx > 0 && mx < S && my > 0 && my < S) {
          ctx.beginPath(); ctx.arc(mx, my, 2.5, 0, Math.PI * 2); ctx.fill();
        }
      }

      // Waypoint (Yellow)
      if (this.waypoint) {
        const wx = clamp(half + (this.waypoint.x - px) * scale, 6, S - 6);
        const wy = clamp(half + (this.waypoint.z - pz) * scale, 6, S - 6);
        ctx.fillStyle = '#facc15';
        ctx.beginPath(); ctx.arc(wx, wy, 4.5, 0, Math.PI * 2); ctx.fill();
      }

      // Player Arrow
      ctx.save();
      ctx.translate(half, half);
      ctx.rotate(-(this.player.vehicle ? this.player.vehicle.yaw : this.player.yaw) + Math.PI);
      ctx.fillStyle = '#38bdf8';
      ctx.beginPath(); ctx.moveTo(0, -6); ctx.lineTo(4.5, 5); ctx.lineTo(-4.5, 5); ctx.closePath(); ctx.fill();
      ctx.restore();
    },

    drawWorldMap() {
      const c = document.getElementById('worldMapCanvas');
      if (!c) return;
      const ctx = c.getContext('2d');
      const W = c.width, H = c.height;
      const toMap = (x, z) => [((x / GameData.WORLD_SIZE) + 0.5) * W, ((z / GameData.WORLD_SIZE) + 0.5) * H];

      // Ocean
      ctx.fillStyle = '#07223d';
      ctx.fillRect(0, 0, W, H);
      // Continent
      ctx.fillStyle = '#1b3526';
      ctx.fillRect(14, 14, W - 28, H - 28);

      // Biome Zones
      const zones = [
        [-1650, -1350, 2300, 2200, 'rgba(194,97,51,0.45)', 'RED CANYON'],
        [1550, -1550, 2300, 2200, 'rgba(203,232,255,0.35)', 'GLACIER PASS'],
        [1500, 1450, 2300, 2200, 'rgba(185,28,28,0.4)', 'VOLCANIC RING'],
        [-1500, 1450, 2200, 2200, 'rgba(34,197,94,0.28)', 'IGI AIRFIELD'],
        [0, 0, 950, 950, 'rgba(56,189,248,0.25)', 'HARBOR METRO']
      ];
      zones.forEach(([x, z, zw, zd, col, name]) => {
        const [mx, my] = toMap(x - zw / 2, z - zd / 2);
        const mw = (zw / GameData.WORLD_SIZE) * W;
        const mh = (zd / GameData.WORLD_SIZE) * H;
        ctx.fillStyle = col;
        ctx.fillRect(mx, my, mw, mh);
        ctx.fillStyle = '#f8fafc';
        ctx.font = 'bold 11px Segoe UI';
        ctx.textAlign = 'center';
        ctx.fillText(name, mx + mw / 2, my + mh / 2);
      });

      // Paved NFS Circuits
      ctx.strokeStyle = '#fb923c';
      ctx.lineWidth = 2;
      GameData.RACE_TRACKS.forEach(tr => {
        ctx.beginPath();
        tr.points.forEach(([x, z], i) => {
          const [mx, my] = toMap(x, z);
          if (i === 0) ctx.moveTo(mx, my); else ctx.lineTo(mx, my);
        });
        ctx.stroke();
      });

      // Enterable Buildings
      ctx.fillStyle = '#22c55e';
      GameData.ENTERABLE_BUILDINGS.forEach(b => {
        const [mx, my] = toMap(b.x, b.z);
        ctx.fillRect(mx - 4, my - 4, 8, 8);
      });

      // Choppers
      ctx.fillStyle = '#c084fc';
      this.vehicles.filter(v => v.spec.isChopper).forEach(v => {
        const [mx, my] = toMap(v.x, v.z);
        ctx.beginPath(); ctx.arc(mx, my, 4.5, 0, Math.PI * 2); ctx.fill();
      });

      // Waypoint
      if (this.waypoint) {
        const [wx, wy] = toMap(this.waypoint.x, this.waypoint.z);
        ctx.fillStyle = '#facc15';
        ctx.beginPath(); ctx.arc(wx, wy, 7, 0, Math.PI * 2); ctx.fill();
      }

      // Player
      const [px, py] = toMap(this.player.x, this.player.z);
      ctx.fillStyle = '#38bdf8';
      ctx.beginPath(); ctx.arc(px, py, 6, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = '#fff'; ctx.lineWidth = 2; ctx.stroke();
    },

    // =========================================================
    // HUD, TOGGLES, MODALS & SAVE SYSTEM
    // =========================================================
    updateHUD() {
      const p = this.player;
      document.getElementById('hpBar').style.width = clamp((p.hp / p.maxHp) * 100, 0, 100) + '%';
      document.getElementById('hpVal').textContent = Math.round(p.hp);
      document.getElementById('armorBar').style.width = clamp((p.armor / p.maxArmor) * 100, 0, 100) + '%';
      document.getElementById('armorVal').textContent = Math.round(p.armor);
      document.getElementById('nitroBar').style.width = clamp(p.nitro, 0, 100) + '%';
      document.getElementById('nitroVal').textContent = Math.round(p.nitro) + '%';
      document.getElementById('cashVal').textContent = this.save.cash.toLocaleString();
      document.getElementById('repVal').textContent = this.save.rep.toLocaleString();

      let stars = '';
      for (let i = 1; i <= 5; i++) stars += (i <= p.wanted ? '★ ' : '☆ ');
      document.getElementById('wantedStars').textContent = stars.trim();

      // Current Biome Name
      let nearest = GameData.BIOMES[0], nd = 99999;
      for (const b of GameData.BIOMES) {
        const d = dist2D(p.x, p.z, b.center.x, b.center.z);
        if (d < nd) { nd = d; nearest = b; }
      }
      document.getElementById('biomeLabel').textContent = nearest.name.toUpperCase();
    },

    setMissionBanner(title, desc) {
      document.getElementById('missionTitle').textContent = title;
      document.getElementById('missionDesc').textContent = desc;
    },

    setWaypoint(x, z, label) {
      this.waypoint = { x, z, label };
      this.world.gpsBeacon.position.set(x, 0, z);
      this.world.gpsBeacon.visible = true;
    },

    clearWaypoint() {
      this.waypoint = null;
      this.world.gpsBeacon.visible = false;
    },

    fastTravel(x, z, name) {
      this.closeModals();
      if (this.player.vehicle) {
        this.player.vehicle.x = x; this.player.vehicle.z = z; this.player.vehicle.y = 0; this.player.vehicle.speed = 0;
      }
      this.player.x = x; this.player.z = z; this.player.y = 0;
      this.toast(`⚡ Fast-Traveled to ${name}`);
    },

    addWanted(stars) {
      if (global.PoliceDirector) {
        PoliceDirector.onWantedAdded(this, stars);
      } else {
        this.player.wanted = clamp(this.player.wanted + stars, 0, 5);
      }
    },

    clearWanted() {
      if (global.PoliceDirector) {
        PoliceDirector.onHeatCleared(this, null);
      } else {
        this.player.wanted = 0;
        this.player.wantedTimer = 0;
      }
    },

    updateRankBadge() {
      const ranks = ['ROOKIE', 'STREET RUNNER', 'OPERATIVE', 'BLACKLIST', 'SYNDICATE', 'REDLINE LEGEND'];
      const rIdx = Math.min(ranks.length - 1, Math.floor((this.save.rep || 0) / 1200));
      const el = document.getElementById('rankBadge');
      if (el) el.textContent = ranks[rIdx];
    },

    reward(cash, rep) {
      this.save.cash += cash;
      this.save.rep += rep;
      this.save.passXP += Math.round(rep * 0.5);
      this.updateRankBadge();
      this.persistSave();
    },

    progressDaily(id, amt) {
      const op = GameData.DAILY_OPS.find(d => d.id === id);
      if (!op || this.save.dailyClaimed[id]) return;
      this.save.dailyProgress[id] = Math.min(op.target, (this.save.dailyProgress[id] || 0) + amt);
      if (this.save.dailyProgress[id] >= op.target) {
        this.save.dailyClaimed[id] = true;
        this.reward(op.reward, 140);
        this.toast(`📋 DAILY OP COMPLETE: ${op.title} (+${op.reward} 🪙)`);
      }
      this.persistSave();
    },

    flashHitmarker(isHead) {
      const hm = document.getElementById('hitmarker');
      if (!hm) return;
      hm.style.color = isHead ? '#facc15' : '#ef4444';
      hm.classList.add('show');
      setTimeout(() => hm.classList.remove('show'), 110);
    },

    addKillfeed(msg) {
      const kf = document.getElementById('killfeed');
      if (!kf) return;
      const div = document.createElement('div');
      div.className = 'kf-item';
      div.textContent = msg;
      kf.prepend(div);
      while (kf.children.length > 4) kf.lastChild.remove();
      setTimeout(() => div.remove(), 4200);
    },

    toast(msg) {
      const area = document.getElementById('toastArea');
      if (!area) return;
      const div = document.createElement('div');
      div.className = 'toast';
      div.textContent = msg;
      area.appendChild(div);
      setTimeout(() => div.remove(), 3400);
    },

    toggleSlowMo(force) {
      this.slowMo = force !== undefined ? force : !this.slowMo;
      if (this.slowMo) this.slowMoTimer = 5.0;
      document.getElementById('slowMoVignette').style.opacity = this.slowMo ? 1 : 0;
    },

    toggleNVG() {
      this.nvgOn = !this.nvgOn;
      document.getElementById('nvgOverlay').classList.toggle('active', this.nvgOn);
      document.getElementById('nvgBtn').classList.toggle('on', this.nvgOn);
    },

    toggleCameraView() {
      this.firstPerson = !this.firstPerson;
      if (!this.player.vehicle) this.playerMesh.group.visible = !this.firstPerson;
      document.getElementById('camBtn').textContent = this.firstPerson ? '👁️ 1ST FPS' : '👁️ 3RD';
    },

    toggleAimAssist() {
      this.aimAssist = !this.aimAssist;
      document.getElementById('assistBtn').textContent = this.aimAssist ? '🤖 ASSIST: ON' : '🤖 ASSIST: OFF';
      document.getElementById('assistBtn').classList.toggle('on', this.aimAssist);
    },

    togglePointerLock() {
      const canvas = document.getElementById('gameCanvas');
      if (document.pointerLockElement === canvas) {
        document.exitPointerLock();
      } else if (canvas.requestPointerLock) {
        canvas.requestPointerLock();
      }
    },

    toggleAudio() {
      AudioFX.setEnabled(!AudioFX.enabled);
      document.getElementById('audioBtn').textContent = AudioFX.enabled ? '🔊 SFX' : '🔇 MUTE';
    },

    dispose() {
      if (this._disposed) return;
      this._disposed = true;
      if (this._rafId !== null && typeof cancelAnimationFrame === 'function') {
        cancelAnimationFrame(this._rafId);
        this._rafId = null;
      }
      if (this._onBeforeUnload) {
        window.removeEventListener('beforeunload', this._onBeforeUnload);
        this._onBeforeUnload = null;
      }
      if (this._beforeUnloadHandler && typeof window !== 'undefined') {
        window.removeEventListener('beforeunload', this._beforeUnloadHandler);
        this._beforeUnloadHandler = null;
      }
      if (global.AudioFX && typeof AudioFX.dispose === 'function') AudioFX.dispose();
      if (global.WorldStreamer && WorldStreamer.projectilePool) WorldStreamer.projectilePool.disposeAll();
      if (global.WorldStreamer && WorldStreamer.npcPool) WorldStreamer.npcPool.disposeAll();
      if (this.renderer && typeof this.renderer.dispose === 'function') this.renderer.dispose();
    },

    toggleContractBoard() {
      const modal = document.getElementById('contractModal');
      if (!modal) return;
      const opening = modal.classList.contains('hidden');
      if (opening) {
        this.renderContractBoard();
        modal.classList.remove('hidden');
        if (document.pointerLockElement) document.exitPointerLock();
        const firstCard = modal.querySelector('button');
        if (firstCard) firstCard.focus();
      } else {
        modal.classList.add('hidden');
      }
    },

    renderContractBoard() {
      const listEl = document.getElementById('contractList');
      const detailEl = document.getElementById('contractDetail');
      const statusEl = document.getElementById('contractBoardStatus');
      if (!listEl || !detailEl) return;
      const contracts = (global.GameData && GameData.SYNDICATE_CONTRACTS) || [];
      const md = global.MissionDirector;
      const activeId = md && md.active && md.active.type === 'syndicate_contract' ? md.active.contract.id : null;
      const completed = new Set((this.save && this.save.completedContracts) || []);
      if (md && md.completedContracts) md.completedContracts.forEach(id => completed.add(id));

      if (!this._selectedContractId || !contracts.some(c => c.id === this._selectedContractId)) {
        this._selectedContractId = activeId || (contracts[0] && contracts[0].id) || null;
      }

      if (statusEl) {
        statusEl.textContent = activeId
          ? `Active Contract: ${activeId}`
          : 'Select a Syndicate Contract to deploy.';
      }

      listEl.replaceChildren();
      contracts.forEach(c => {
        const isActive = c.id === activeId;
        const isDone = completed.has(c.id);
        const stateLabel = isActive ? 'ACTIVE' : (isDone ? 'COMPLETED' : 'AVAILABLE');
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'pill';
        btn.style.cssText = 'text-align:left;padding:10px;display:flex;flex-direction:column;gap:4px;border:1px solid ' +
          (c.id === this._selectedContractId ? '#38bdf8' : 'rgba(148,163,184,0.25)') + ';border-radius:8px;width:100%;';
        const titleEl = document.createElement('strong');
        titleEl.textContent = c.title;
        const metaEl = document.createElement('span');
        metaEl.style.fontSize = '11px';
        metaEl.style.color = isActive ? '#facc15' : (isDone ? '#4ade80' : '#94a3b8');
        metaEl.textContent = `${stateLabel} • ${c.biome.toUpperCase()} • +$${c.reward}`;
        btn.appendChild(titleEl);
        btn.appendChild(metaEl);
        btn.onclick = () => this.selectContract(c.id);
        listEl.appendChild(btn);
      });

      const sel = contracts.find(c => c.id === this._selectedContractId);
      detailEl.replaceChildren();
      if (!sel) {
        detailEl.textContent = 'No contracts available.';
        return;
      }
      const isActive = sel.id === activeId;
      const h3 = document.createElement('h3');
      h3.style.margin = '0 0 6px 0';
      h3.textContent = sel.title;
      const p1 = document.createElement('div');
      p1.style.fontSize = '12px';
      p1.textContent = `Primary: Eliminate ${sel.targetKills} hostiles in ${sel.biome.toUpperCase()} (+$${sel.reward})`;
      const p2 = document.createElement('div');
      p2.style.fontSize = '12px';
      p2.style.color = '#facc15';
      p2.textContent = `Secondary: ${sel.secondary.label} (+$${sel.secondary.bonus} bonus)`;
      const launchBtn = document.createElement('button');
      launchBtn.type = 'button';
      launchBtn.id = 'launchContractBtn';
      launchBtn.className = 'pill';
      launchBtn.style.marginTop = '10px';
      launchBtn.textContent = isActive ? '▶ RESUME CONTRACT' : '🚀 ACCEPT & LAUNCH';
      launchBtn.onclick = () => this.launchContract(sel.id);
      detailEl.appendChild(h3);
      detailEl.appendChild(p1);
      detailEl.appendChild(p2);
      detailEl.appendChild(launchBtn);
    },

    selectContract(contractId) {
      this._selectedContractId = contractId;
      this.renderContractBoard();
    },

    launchContract(contractId) {
      if (!global.MissionDirector) return false;
      const md = global.MissionDirector;
      if (md.active && md.active.type === 'syndicate_contract' && md.active.contract.id === contractId) {
        this.toggleContractBoard();
        return true;
      }
      const ok = md.startContract(this, contractId);
      if (ok) {
        const modal = document.getElementById('contractModal');
        if (modal) modal.classList.add('hidden');
      } else {
        this.toast('⚠️ Invalid contract.');
      }
      return ok;
    },

    showContractResult(res) {
      const modal = document.getElementById('contractResultModal');
      const titleEl = document.getElementById('contractResultTitle');
      const bodyEl = document.getElementById('contractResultBody');
      if (!modal || !bodyEl) return;
      if (titleEl) titleEl.textContent = res.won ? `🏁 ${res.contract.title} COMPLETE` : `💀 ${res.contract.title} FAILED`;
      bodyEl.replaceChildren();
      const lines = [
        `Status: ${res.won ? 'COMPLETED' : 'FAILED'}`,
        `Primary: ${res.kills}/${res.contract.targetKills} hostiles eliminated`,
        `Secondary (${res.contract.secondary.label}): ${res.bonus > 0 ? 'ACHIEVED (+$' + res.bonus + ')' : 'NOT MET'}`,
        `Total Reward: $${(res.reward || 0) + (res.bonus || 0)}`
      ];
      lines.forEach(txt => {
        const div = document.createElement('div');
        div.textContent = txt;
        bodyEl.appendChild(div);
      });
      modal.classList.remove('hidden');
    },

    closeContractResult() {
      const modal = document.getElementById('contractResultModal');
      if (modal) modal.classList.add('hidden');
    },

    replayLastContract() {
      this.closeContractResult();
      const id = global.MissionDirector && global.MissionDirector.lastContractId;
      if (id) this.launchContract(id);
    },

    toggleSettingsModal() {
      const modal = document.getElementById('settingsModal');
      if (!modal) return;
      const opening = modal.classList.contains('hidden');
      modal.classList.toggle('hidden');
      if (opening) {
        this.syncSettingsUI();
        if (AudioFX.uiClick) AudioFX.uiClick();
      }
    },

    onAudioSlider(channel, val) {
      const pct = Math.max(0, Math.min(100, Number(val) || 0));
      AudioFX.setVolume(channel, pct / 100);
      const labelMap = { master: 'volMasterVal', sfx: 'volSfxVal', engine: 'volEngineVal', ambient: 'volAmbientVal' };
      const el = document.getElementById(labelMap[channel]);
      if (el) el.textContent = `${Math.round(pct)}%`;
    },

    onAutoAdaptToggle(checked) {
      if (global.WorldStreamer) global.WorldStreamer.autoAdaptEnabled = !!checked;
    },

    resetKeybindsUI() {
      if (global.Input && typeof Input.resetKeybinds === 'function') {
        Input.resetKeybinds();
        this.syncSettingsUI();
        if (AudioFX.uiSuccess) AudioFX.uiSuccess();
      }
    },

    syncSettingsUI() {
      const chs = [
        ['master', 'volMaster', 'volMasterVal'],
        ['sfx', 'volSfx', 'volSfxVal'],
        ['engine', 'volEngine', 'volEngineVal'],
        ['ambient', 'volAmbient', 'volAmbientVal']
      ];
      for (const [ch, inpId, valId] of chs) {
        const pct = Math.round(AudioFX.getVolume(ch) * 100);
        const inp = document.getElementById(inpId);
        const val = document.getElementById(valId);
        if (inp) inp.value = String(pct);
        if (val) val.textContent = `${pct}%`;
      }
      const gfxBtn = document.getElementById('gfxBtn');
      const sGfxBtn = document.getElementById('settingsGfxBtn');
      if (gfxBtn && sGfxBtn) sGfxBtn.textContent = gfxBtn.textContent;
      const chk = document.getElementById('autoAdaptChk');
      if (chk && global.WorldStreamer) chk.checked = !!global.WorldStreamer.autoAdaptEnabled;

      const grid = document.getElementById('keybindGrid');
      if (grid && global.Input && Input.keybinds) {
        const labels = {
          interact: 'Interact / Enter',
          meleeOrRocket: 'Melee / Rocket',
          slowMo: 'Slow-Mo',
          grenade: 'Grenade',
          nvg: 'Night Vision',
          cameraToggle: 'Camera Mode',
          timeCycle: 'Time Cycle',
          mapToggle: 'World Map',
          scopeToggle: 'Scope / Aim',
          crouchToggle: 'Crouch / Descend',
          pointerLock: 'Lock Aim',
          diagnostics: 'Diagnostics'
        };
        grid.innerHTML = '';
        for (const [action, label] of Object.entries(labels)) {
          const row = document.createElement('div');
          row.className = 'keybind-item';
          const span = document.createElement('span');
          span.textContent = label;
          const btn = document.createElement('button');
          btn.className = 'keybind-btn';
          btn.textContent = Input.formatKeyCode(Input.keybinds[action]);
          btn.onclick = () => {
            btn.classList.add('listening');
            btn.textContent = '...';
            Input.startRebind(action, () => this.syncSettingsUI());
          };
          row.appendChild(span);
          row.appendChild(btn);
          grid.appendChild(row);
        }
      }
    },

    toggleDiagnostics() {
      this.showDiagnostics = !this.showDiagnostics;
      const panel = document.getElementById('diagPanel');
      const btn = document.getElementById('diagBtn');
      if (panel) panel.classList.toggle('hidden', !this.showDiagnostics);
      if (btn) btn.classList.toggle('on', this.showDiagnostics);
      if (this.showDiagnostics) this.renderDiagnostics();
    },

    renderDiagnostics() {
      const body = document.getElementById('diagBody');
      if (!body || !this.renderer) return;
      const info = this.renderer.info;
      const mem = (performance && performance.memory)
        ? `${(performance.memory.usedJSHeapSize / 1048576).toFixed(1)} MB`
        : 'N/A';
      const aliveNpcs = this.npcs.filter(n => n.alive).length;
      const aliveVeh = this.vehicles.filter(v => v.alive).length;
      const gfxNames = ['FAST', 'HIGH', 'ULTRA'];
      const aStats = (global.AssetManager && AssetManager.getStats) ? AssetManager.getStats() : null;
      const aLine = aStats
        ? `Assets: <b>${aStats.loaded}/${aStats.total}</b> GLB (${aStats.fallbacks} fb, ${aStats.mode})<br>`
        : '';
      const p2Line = (global.MissionDirector && MissionDirector.getDiagSummary)
        ? MissionDirector.getDiagSummary() + '<br>'
        : '';
      const p3Line = (global.WorldStreamer && WorldStreamer.getDiagSummary)
        ? WorldStreamer.getDiagSummary() + '<br>'
        : '';
      body.innerHTML =
        `FPS: <b>${this.fpsSmooth.toFixed(1)}</b> (${this.frameMsSmooth.toFixed(1)} ms)<br>` +
        `Draw Calls: <b>${info.render.calls}</b> | Tris: <b>${(info.render.triangles / 1000).toFixed(1)}k</b><br>` +
        `VRAM: <b>${info.memory.geometries}</b> geo / <b>${info.memory.textures}</b> tex<br>` +
        `JS Heap: <b>${mem}</b> | DPR: <b>${this.renderer.getPixelRatio().toFixed(2)}</b><br>` +
        aLine +
        p2Line +
        p3Line +
        `Entities: <b>${aliveVeh}</b> veh / <b>${aliveNpcs}</b> npc / <b>${this.particles.length}</b> fx<br>` +
        `Quality: <b>${gfxNames[this.gfxQuality]}</b> | Pos: ${Math.round(this.player.x)}, ${Math.round(this.player.z)}`;
    },

    cycleTimeOfDay() {
      this.timeIdx = (this.timeIdx + 1) % this.timePresets.length;
      this.setTimeOfDay(this.timePresets[this.timeIdx]);
    },

    setTimeOfDay(preset) {
      const idx = this.timePresets.indexOf(preset);
      if (idx >= 0) this.timeIdx = idx;
      WorldBuilder.applyTimeOfDay(this.scene, this.world, preset);
      if (this.gfxQuality === 0) {
        this.scene.environment = null;
      }
      if (this.world && this.world.sunOrb) {
        const orbDist = this.camera.far * 0.74;
        const dir = this.world.sunOrb.position.clone().normalize();
        if (dir.lengthSq() > 0.01) {
          this.world.sunOrb.position.copy(dir.multiplyScalar(orbDist));
          this.world.sunOrb.scale.setScalar(orbDist / 3000);
        }
      }
      const labels = { day: '☀️ DAY', sunset: '🌅 SUNSET', night: '🌙 NIGHT', storm: '⛈️ STORM' };
      document.getElementById('timeBtn').textContent = labels[preset] || '☀️ DAY';
    },

    applyGraphicsPreset(qualityIdx, silent) {
      this.gfxQuality = clamp(qualityIdx, 0, 2);
      const names = ['⚡ FAST', '💎 HIGH', '✨ ULTRA'];
      const dpr = window.devicePixelRatio || 1;
      const pr = [
        Math.min(dpr, this.isMobile ? 0.85 : 1.0),
        Math.min(dpr, 1.25),
        Math.min(dpr, 2.0)
      ][this.gfxQuality];
      this.renderer.setPixelRatio(pr);

      const useShadows = this.gfxQuality > 0;
      this.renderer.shadowMap.enabled = useShadows;
      if (this.world && this.world.sunLight) {
        this.world.sunLight.castShadow = useShadows;
      }
      if (this.world) {
        // In FAST mode, disable PMREM environment map lookup on PBR fragments for a big mobile GPU boost
        this.scene.environment = this.gfxQuality === 0 ? null : this.world.envTex;
      }
      this.camera.far = [1800, 3400, 6500][this.gfxQuality];
      this.camera.updateProjectionMatrix();
      // Phase 0.3 Fix (BUG-15): Keep sky dome & sun orb inside camera.far so sky never clips black in FAST/HIGH
      if (this.world && this.world.skyMesh) {
        const skyScale = (this.camera.far * 0.82) / 5200;
        this.world.skyMesh.scale.setScalar(skyScale);
      }
      if (this.world && this.world.sunOrb) {
        const orbDist = this.camera.far * 0.74;
        const dir = this.world.sunOrb.position.clone().normalize();
        if (dir.lengthSq() > 0.01) {
          this.world.sunOrb.position.copy(dir.multiplyScalar(orbDist));
          this.world.sunOrb.scale.setScalar(orbDist / 3000);
        }
      }

      const btn = document.getElementById('gfxBtn');
      if (btn) btn.textContent = names[this.gfxQuality];
      if (!silent) {
        this.toast(`Graphics Quality set to ${names[this.gfxQuality]} (DPR ${pr.toFixed(2)})`);
      }
    },

    cycleGraphics() {
      const next = (this.gfxQuality + 2) % 3; // 2->1->0->2
      this.applyGraphicsPreset(next, false);
    },

    toggleMobileMenu(force) {
      const drawer = document.getElementById('extraPills');
      const btn = document.getElementById('morePillsBtn');
      if (!drawer) return;
      const open = force !== undefined ? force : !drawer.classList.contains('open');
      drawer.classList.toggle('open', open);
      if (btn) btn.classList.toggle('on', open);
    },

    // Modals & UI Rendering
    hasOpenModal() {
      return !!document.querySelector('.modal:not(.hidden)');
    },

    toggleModal(id) {
      const target = document.getElementById(id);
      if (!target) return;
      const wasHidden = target.classList.contains('hidden');
      this.closeModals();
      if (wasHidden) {
        if (document.pointerLockElement) document.exitPointerLock();
        if (global.Input) Input.resetAll(); // Phase 0 Fix (BUG-03): prevent stuck movement in modals
        target.classList.remove('hidden');
        if (id === 'mapModal') this.drawWorldMap();
        if (id === 'campaignModal') this.renderCampaignModal();
        if (id === 'garageModal') this.renderGarageModal();
        if (id === 'dailyModal') this.renderDailyModal();
      }
    },

    closeModals() {
      document.querySelectorAll('.modal').forEach(m => m.classList.add('hidden'));
      this.toggleMobileMenu(false);
    },

    buildModalContent() {
      // Fast Travel List
      const ft = document.getElementById('fastTravelList');
      if (ft) {
        ft.innerHTML = '';
        GameData.BIOMES.forEach(b => {
          const btn = document.createElement('button');
          btn.className = 'btn-small';
          btn.textContent = '📍 ' + b.name;
          btn.onclick = () => this.fastTravel(b.center.x, b.center.z + 32, b.name);
          ft.appendChild(btn);
        });
        GameData.ENTERABLE_BUILDINGS.forEach(b => {
          const btn = document.createElement('button');
          btn.className = 'btn-small';
          btn.textContent = '🚪 ' + b.name.split(' ').slice(0, 3).join(' ');
          btn.onclick = () => this.fastTravel(b.x, b.z + b.d / 2 + 8, b.name);
          ft.appendChild(btn);
        });
      }

      // Race Launch List
      const rl = document.getElementById('raceLaunchList');
      if (rl) {
        rl.innerHTML = '';
        GameData.RACE_TRACKS.forEach(tr => {
          const btn = document.createElement('button');
          btn.className = 'btn-accent';
          btn.style.fontSize = '11px'; btn.style.padding = '7px 8px';
          btn.textContent = '🏁 ' + tr.name;
          btn.onclick = () => this.startRace(tr.id);
          rl.appendChild(btn);
        });
      }
    },

    renderCampaignModal() {
      const tabs = document.getElementById('biomeTabs');
      tabs.innerHTML = '';
      GameData.BIOMES.forEach((b, idx) => {
        const btn = document.createElement('button');
        btn.className = idx === this.selectedBiomeTab ? 'btn-primary' : 'btn-small';
        btn.textContent = `${b.name} (Ch.${idx * 10 + 1}–${idx * 10 + 10})`;
        btn.onclick = () => { this.selectedBiomeTab = idx; this.renderCampaignModal(); };
        tabs.appendChild(btn);
      });

      const totalStars = Object.values(this.save.completedParts).reduce((a, b) => a + b, 0);
      const clearedOps = Object.keys(this.save.completedParts).length;
      document.getElementById('campStatsBar').innerHTML =
        `<span>⭐ Mastery Stars: <b>${totalStars} / 450</b></span><span>✅ Operations Cleared: <b>${clearedOps} / 150</b></span><span>📅 2-Year Full Campaign Progression</span>`;

      const grid = document.getElementById('chapterGrid');
      grid.innerHTML = '';
      const slice = GameData.CHAPTERS.slice(this.selectedBiomeTab * 10, this.selectedBiomeTab * 10 + 10);
      slice.forEach(ch => {
        const card = document.createElement('div');
        card.className = 'ch-card';
        let partsHtml = '';
        ch.parts.forEach(pt => {
          const st = this.save.completedParts[`${ch.id}_${pt.part}`] || 0;
          const starsTxt = st > 0 ? '★'.repeat(st) : 'NEW';
          partsHtml += `<div class="part-row">
            <span><b>${pt.label}</b> <small style="color:#facc15">${starsTxt}</small></span>
            <button class="btn-small" onclick="Game.launchChapterPart(${ch.id},${pt.part})">PLAY</button>
          </div>`;
        });
        card.innerHTML = `<h4>${ch.title}</h4><p>Boss: <b>${ch.boss}</b> • Weather: ${ch.weather.toUpperCase()}</p>${partsHtml}`;
        grid.appendChild(card);
      });
    },

    renderGarageModal() {
      const ul = document.getElementById('upgradeList');
      ul.innerHTML = '';
      const specs = [
        ['engine', '🏎️ Twin-Turbo Engine (Top Speed)'],
        ['nitro', '⚡ Plasma Nitrous Injection'],
        ['handling', '🛞 Carbon Aero & Drift Grip'],
        ['armor', '🛡️ Kevlar Tactical Armor'],
        ['weapons', '🔫 Ballistics & Scope Optics']
      ];
      specs.forEach(([key, label]) => {
        const lv = this.save.upgrades[key] || 1;
        const cost = lv * 650;
        const row = document.createElement('div');
        row.className = 'upg-row';
        row.innerHTML = `<span>${label}<br><small style="color:#38bdf8">Level ${lv} / 25</small></span>
          <button class="btn-primary" ${lv >= 25 ? 'disabled' : ''} onclick="Game.buyUpgrade('${key}')">${lv >= 25 ? 'MAX' : cost + ' 🪙'}</button>`;
        ul.appendChild(row);
      });

      const pg = document.getElementById('paintGrid');
      pg.innerHTML = '';
      GameData.PAINTS.forEach(pt => {
        const sw = document.createElement('div');
        sw.className = 'paint-swatch' + (this.save.paintId === pt.id ? ' active' : '');
        sw.style.background = pt.css;
        sw.textContent = pt.name.split(' ')[0];
        sw.onclick = () => {
          this.save.paintId = pt.id;
          if (this.player.vehicle && this.player.vehicle.refs.bodyMat) {
            this.player.vehicle.refs.bodyMat.color.setHex(pt.hex);
          }
          this.persistSave();
          this.renderGarageModal();
          this.toast(`🎨 Applied Clearcoat Paint: ${pt.name}`);
        };
        pg.appendChild(sw);
      });

      const sg = document.getElementById('spawnVehGrid');
      sg.innerHTML = '';
      ['hypercar', 'superbike', 'interceptor', 'suv', 'police', 'chopper'].forEach(t => {
        const spec = GameData.VEHICLE_SPECS.find(v => v.type === t);
        const btn = document.createElement('button');
        btn.className = 'btn-small';
        btn.textContent = (spec.isChopper ? '🚁 ' : '🏎️ ') + spec.name;
        btn.onclick = () => {
          this.closeModals();
          const myPaint = (GameData.PAINTS.find(p => p.id === this.save.paintId) || GameData.PAINTS[0]).hex;
          this.spawnVehicle(t, this.player.x + 7, this.player.z + 7, this.player.yaw, 'parked', spec.isChopper || spec.isPolice ? undefined : myPaint);
          this.toast(`🚗 Delivered ${spec.name} right beside you! Press [E] to enter.`);
        };
        sg.appendChild(btn);
      });
    },

    buyUpgrade(key) {
      const lv = this.save.upgrades[key] || 1;
      const cost = lv * 650;
      if (lv >= 25) return;
      if (this.save.cash < cost) { this.toast('❌ Need ' + cost + ' 🪙'); return; }
      this.save.cash -= cost;
      this.save.upgrades[key] = lv + 1;
      this.persistSave();
      AudioFX.pickup();
      this.renderGarageModal();
      this.toast(`⬆️ Upgraded ${key.toUpperCase()} to Level ${lv + 1}!`);
    },

    renderDailyModal() {
      const dl = document.getElementById('dailyOpsList');
      dl.innerHTML = '';
      GameData.DAILY_OPS.forEach(op => {
        const cur = this.save.dailyProgress[op.id] || 0;
        const done = !!this.save.dailyClaimed[op.id];
        const row = document.createElement('div');
        row.className = 'upg-row';
        row.innerHTML = `<span><b>${op.title}</b><br><small style="color:#94a3b8">${op.desc} (${cur}/${op.target})</small></span>
          <span style="color:${done ? '#22c55e' : '#facc15'};font-weight:800">${done ? '✅ DONE' : '+' + op.reward + ' 🪙'}</span>`;
        dl.appendChild(row);
      });

      const weekTier = Math.min(52, 1 + Math.floor(this.save.passXP / 500));
      document.getElementById('passProgress').innerHTML =
        `<div class="upg-row"><span>🏆 52-Week Free Mastery Pass<br><small style="color:#38bdf8">Week Tier ${weekTier} / 52 • XP: ${this.save.passXP}</small></span>
         <span>♾️ Best Siege Wave: <b>${this.save.endlessBest}</b></span></div>`;
    },

    sanitizeSave(rawObj) {
      const base = JSON.parse(JSON.stringify(DEFAULT_SAVE));
      if (!rawObj || typeof rawObj !== 'object' || Array.isArray(rawObj)) return base;
      const num = (v, fallback, min, max) => {
        const n = Number(v);
        return Number.isFinite(n) ? clamp(Math.floor(n), min, max) : fallback;
      };
      base.schemaVersion = 1;
      base.cash = num(rawObj.cash, base.cash, 0, 999999999);
      base.rep = num(rawObj.rep, base.rep, 0, 999999999);
      base.passXP = num(rawObj.passXP, base.passXP, 0, 999999999);
      base.endlessBest = num(rawObj.endlessBest, base.endlessBest, 0, 9999);
      if (typeof rawObj.paintId === 'string' && GameData.PAINTS.some(p => p.id === rawObj.paintId)) {
        base.paintId = rawObj.paintId;
      }
      if (rawObj.upgrades && typeof rawObj.upgrades === 'object') {
        Object.keys(base.upgrades).forEach(k => {
          base.upgrades[k] = num(rawObj.upgrades[k], 1, 1, 25);
        });
      }
      if (rawObj.completedParts && typeof rawObj.completedParts === 'object') {
        Object.entries(rawObj.completedParts).forEach(([k, v]) => {
          if (/^\d+_[1-3]$/.test(k)) base.completedParts[k] = num(v, 1, 1, 3);
        });
      }
      if (rawObj.dailyProgress && typeof rawObj.dailyProgress === 'object') {
        Object.entries(rawObj.dailyProgress).forEach(([k, v]) => {
          base.dailyProgress[k] = num(v, 0, 0, 100);
        });
      }
      if (rawObj.dailyClaimed && typeof rawObj.dailyClaimed === 'object') {
        Object.entries(rawObj.dailyClaimed).forEach(([k, v]) => {
          base.dailyClaimed[k] = !!v;
        });
      }
      return base;
    },

    loadSave() {
      try {
        const raw = localStorage.getItem('redline_rogues_v14_save');
        this.save = raw ? this.sanitizeSave(JSON.parse(raw)) : this.sanitizeSave(null);
      } catch (e) {
        this.save = this.sanitizeSave(null);
      }
    },

    persistSave() {
      try { localStorage.setItem('redline_rogues_v14_save', JSON.stringify(this.save)); } catch (e) {}
      if (this.cloud) this.cloud.scheduleSync();
    },

    initCloudSync() {
      if (typeof global.CloudSync === 'undefined') return;
      this.cloud = global.CloudSync.createCloudSync({
        getLocalSave: () => this.save,
        applyCloudSave: (cs) => this.applyCloudSave(cs),
        onStateChange: (st) => this.renderCloudSyncUI(st),
      });
      if (location.protocol !== 'file:') {
        this.cloud.recoverSession();
      }
    },

    applyCloudSave(cloudSave) {
      this.save = this.sanitizeSave(cloudSave);
      try { localStorage.setItem('redline_rogues_v14_save', JSON.stringify(this.save)); } catch (e) {}
      this.updateRankBadge();
      this.updateHUD();
    },

    renderCloudSyncUI(st) {
      const badge = document.getElementById('cloudStatusBadge');
      const authBox = document.getElementById('cloudAuthControls');
      const logoutBtn = document.getElementById('cloudLogoutBtn');
      const conflictBar = document.getElementById('cloudConflictBar');
      if (badge) badge.textContent = st.status + (st.profile && st.profile.runner_name ? ` (${st.profile.runner_name})` : '');
      const signedIn = !!st.accessToken;
      if (authBox) authBox.classList.toggle('hidden', signedIn);
      if (logoutBtn) logoutBtn.classList.toggle('hidden', !signedIn);
      if (conflictBar) {
        const isConflict = st.status === 'Conflict';
        conflictBar.classList.toggle('hidden', !isConflict);
        const diffEl = document.getElementById('cloudConflictDiff');
        if (diffEl) {
          const diff = isConflict && this.cloud && typeof this.cloud.getConflictDiffPreview === 'function'
            ? this.cloud.getConflictDiffPreview()
            : null;
          if (diff) {
            const esc = (s) => String(s == null ? '' : s).split('&').join('&amp;').split('<').join('&lt;').split('>').join('&gt;');
            diffEl.innerHTML =
              `<div style="background:rgba(15,23,42,0.65);padding:4px 6px;border-radius:4px;"><b>📱 Local</b><br>Cash: $${Number(diff.local.cash || 0).toLocaleString()} · Lv.${Number(diff.local.level || 1)}<br>Parts: ${Number(diff.local.completedParts || 0)} · Garage: Lv.${Number(diff.local.garageLevel || 1)}<br><span style="opacity:0.75">${esc(diff.local.updatedAt)}</span></div>` +
              `<div style="background:rgba(15,23,42,0.65);padding:4px 6px;border-radius:4px;"><b>☁️ Cloud</b><br>Cash: $${Number(diff.cloud.cash || 0).toLocaleString()} · Lv.${Number(diff.cloud.level || 1)}<br>Parts: ${Number(diff.cloud.completedParts || 0)} · Garage: Lv.${Number(diff.cloud.garageLevel || 1)}<br><span style="opacity:0.75">${esc(diff.cloud.updatedAt)}</span></div>`;
          } else {
            diffEl.innerHTML = '';
          }
        }
      }
    },

    cloudGuest() {
      if (this.cloud) this.cloud.loginGuest();
    },

    cloudLogin() {
      if (!this.cloud) return;
      const email = (document.getElementById('cloudEmail').value || '').trim();
      const pass = document.getElementById('cloudPass').value || '';
      this.cloud.loginEmail(email, pass).then(ok => {
        if (!ok) this.toast('❌ ' + (this.cloud.getState().lastError || 'Login failed'));
      });
    },

    cloudRegister() {
      if (!this.cloud) return;
      const email = (document.getElementById('cloudEmail').value || '').trim();
      const pass = document.getElementById('cloudPass').value || '';
      this.cloud.registerEmail(email, pass, 'Rogue').then(ok => {
        if (!ok) this.toast('❌ ' + (this.cloud.getState().lastError || 'Registration failed'));
      });
    },

    cloudLogout() {
      if (this.cloud) this.cloud.logout().then(ok => {
        this.toast(ok ? 'Signed out of Cloud Sync (local save kept).' : '⚠️ ' + (this.cloud.getState().lastError || 'Sign-out unconfirmed.'));
      });
    },

    cloudUseCloud() {
      if (this.cloud && this.cloud.resolveConflictUseCloud()) {
        this.toast('☁️ Loaded Cloud Save!');
      }
    },

    cloudUploadLocal() {
      if (this.cloud) this.cloud.resolveConflictUploadLocal().then(ok => {
        if (ok) this.toast('☁️ Uploaded Local Save to Cloud!');
      });
    },

    exportSave() {
      const code = btoa(unescape(encodeURIComponent(JSON.stringify(this.save))));
      const box = document.getElementById('saveCodeBox');
      if (box) { box.value = code; box.select(); }
      if (navigator.clipboard) navigator.clipboard.writeText(code).catch(() => {});
      this.toast('📋 Save Code copied! Paste it on any device or Telegram.');
    },

    importSave() {
      const box = document.getElementById('saveCodeBox');
      if (!box || !box.value.trim()) return;
      try {
        const parsed = JSON.parse(decodeURIComponent(escape(atob(box.value.trim()))));
        if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) throw new Error('Invalid object');
        this.save = this.sanitizeSave(parsed);
        this.persistSave();
        this.updateRankBadge();
        this.updateHUD();
        this.toast('✅ Save Code Validated & Loaded!');
      } catch (e) {
        this.toast('❌ Invalid or Corrupted Save Code');
      }
    }
  };

  global.Game = Game;
  window.addEventListener('load', () => Game.init());
})(window);
