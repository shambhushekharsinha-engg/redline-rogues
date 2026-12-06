window.RREngine3D = (() => {
  const G = window.RRGraphics;
  const wrap = document.getElementById('canvas-wrap');
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(window.innerWidth, window.innerHeight);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.2;
  wrap.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(62, window.innerWidth / window.innerHeight, 0.1, 500);

  let mode = 'garage'; // garage | race | boss_race | sniper | gunner | freeroam
  let paused = false;
  let lastT = performance.now();
  let carColorHex = '#e11d48';
  let carModelType = 'coupe';
  let gfxPreset = 'ultra';
  let nvgActive = false;
  let aimSensMult = 1.0;
  let invertY = false;
  let onMissionEnd = null;
  let onHudUpdate = null;
  let onCallout = null;
  let onWorldEvent = null;

  let qualityLevel = 3;
  let fpsAccum = 0, fpsFrames = 0;

  let worldGroup = new THREE.Group();
  scene.add(worldGroup);
  scene.add(camera);

  const envMaps = {
    sunset: G.createUltraEnvMap(renderer, 'sunset'),
    neon_night: G.createUltraEnvMap(renderer, 'neon_night'),
    monsoon: G.createUltraEnvMap(renderer, 'monsoon'),
    volcanic: G.createUltraEnvMap(renderer, 'volcanic'),
    glacier: G.createUltraEnvMap(renderer, 'glacier'),
    golden: G.createUltraEnvMap(renderer, 'golden'),
  };
  scene.environment = envMaps.sunset;

  const asphaltSet = G.makeUltraAsphaltSet(26);
  const bldMats = [
    G.makeUltraBuildingMat('#162033', '#fbbf24', '#38bdf8'),
    G.makeUltraBuildingMat('#1c2438', '#f59e0b', '#a855f7'),
    G.makeUltraBuildingMat('#131b2b', '#fef08a', '#22d3ee'),
  ];
  const signTexList = [
    G.makeGantrySignTex('HARBOR PIER 14  ▲', '#065f46'),
    G.makeGantrySignTex('MONSOON EXPWY  >>>', '#1e3a8a'),
    G.makeGantrySignTex('NEON TUNNEL 9  ▲', '#581c87'),
    G.makeGantrySignTex('BLACKLIST HEAT ZONE ⚡', '#991b1b'),
  ];
  const containerMats = [
    G.makeContainerMat('#991b1b'), G.makeContainerMat('#1e3a8a'),
    G.makeContainerMat('#065f46'), G.makeContainerMat('#92400e'),
  ];

  let garageCar = null, garageOrbitYaw = 0.45;
  let rainPoints = null, explosions = [], driftParticles = [], skidMarks = [], tracers = [];
  let muzzleLight = null, sunLight = null, watchtowers = [];
  let lightningTimer = 4.5, lightningFlash = 0, camShake = 0;
  let weaponView = null, weaponRecoil = 0;

  let race = {};
  let shoot = {};
  let freeroam = {};
  const keys = { left: false, right: false, up: false, down: false, nitro: false, drift: false, cover: false, breath: false };

  const markerLayer = document.getElementById('marker-layer');
  const reticleEl = document.getElementById('reticle');
  const reticleLabel = document.getElementById('reticle-label');
  const scopeVig = document.getElementById('scope-vignette');
  const nvgOverlay = document.getElementById('nvg-overlay');
  const hitFlash = document.getElementById('hit-flash');
  const speedLinesEl = document.getElementById('speed-lines');
  const pauseOverlay = document.getElementById('pause-overlay');
  const radarCanvas = document.getElementById('mini-radar');
  const radarCtx = radarCanvas ? radarCanvas.getContext('2d') : null;

  let telemetry = { startedAt: 0, lastInputAt: 0, inputCount: 0, intervals: [] };
  function resetTelemetry() { telemetry = { startedAt: performance.now(), lastInputAt: 0, inputCount: 0, intervals: [] }; }
  function noteInput() {
    const now = performance.now();
    telemetry.inputCount += 1;
    if (telemetry.lastInputAt > 0 && telemetry.intervals.length < 40) telemetry.intervals.push(Math.round(now - telemetry.lastInputAt));
    telemetry.lastInputAt = now;
  }
  function getTelemetry() {
    return { input_count: telemetry.inputCount, input_intervals_ms: telemetry.intervals, client_elapsed_sec: Number(((performance.now() - telemetry.startedAt) / 1000).toFixed(2)) };
  }

  function setGraphicsPreset(preset) {
    gfxPreset = preset;
    if (preset === 'ultra') {
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      renderer.shadowMap.enabled = true; qualityLevel = 3;
    } else if (preset === 'high') {
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
      renderer.shadowMap.enabled = true; qualityLevel = 2;
    } else {
      renderer.setPixelRatio(1); renderer.shadowMap.enabled = false; qualityLevel = 1;
    }
    renderer.setSize(window.innerWidth, window.innerHeight);
  }

  function toggleNightVision() {
    if (mode !== 'sniper' && mode !== 'gunner' && mode !== 'freeroam') return;
    nvgActive = !nvgActive;
    if (nvgOverlay) nvgOverlay.classList.toggle('hidden', !nvgActive);
    renderer.toneMappingExposure = nvgActive ? 1.65 : 1.2;
    window.RRAudio.click();
    if (onCallout) onCallout(nvgActive ? '🟢 THERMAL / NVG OPTICS ONLINE' : '👁️ STANDARD OPTICS');
  }

  // ---------------- Shared VFX, Skidmarks & Weapon Viewmodel ----------------
  function buildWeaponViewmodel(weaponId) {
    const g = new THREE.Group();
    const gunMat = new THREE.MeshStandardMaterial({ color: 0x1e293b, metalness: 0.88, roughness: 0.22 });
    const accentMat = new THREE.MeshBasicMaterial({ color: weaponId === 'astral_raillance' ? 0x22d3ee : (weaponId === 'phoenix_pulse' ? 0xf97316 : (weaponId === 'longshot_mk4' ? 0xa855f7 : (weaponId === 'vortex_carbine' ? 0xf59e0b : 0x38bdf8))) });
    const receiver = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.18, 0.78), gunMat);
    const barrel = new THREE.Mesh(new THREE.CylinderGeometry(0.036, 0.042, weaponId === 'longshot_mk4' ? 1.05 : 0.68, 10), gunMat);
    barrel.rotation.x = Math.PI / 2; barrel.position.set(0, 0.04, -0.64);
    const scopeTube = new THREE.Mesh(new THREE.CylinderGeometry(0.045, 0.045, 0.34, 10).rotateX(Math.PI / 2), gunMat);
    scopeTube.position.set(0, 0.14, -0.08);
    const rail = new THREE.Mesh(new THREE.BoxGeometry(0.07, 0.04, 0.38), accentMat);
    rail.position.set(0, 0.1, -0.2);
    const muzzle = G.makeGlowSprite(0xfef08a, 0.75, 0.95);
    muzzle.position.set(0, 0.04, -1.12); muzzle.visible = false;
    g.add(receiver, barrel, scopeTube, rail, muzzle);
    g.userData.muzzle = muzzle;
    g.position.set(0.42, -0.36, -0.82);
    return g;
  }

  function spawnRain(heavy = false, particleKind = 'rain') {
    const count = qualityLevel >= 3 ? (heavy ? 540 : 320) : (qualityLevel === 2 ? 150 : 0);
    if (!count) return null;
    const geo = new THREE.BufferGeometry();
    const pos = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      pos[i * 3] = (Math.random() - 0.5) * 38;
      pos[i * 3 + 1] = Math.random() * 20;
      pos[i * 3 + 2] = -Math.random() * 52 + 12;
    }
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    const col = particleKind === 'ember' ? 0xf97316 : (particleKind === 'snow' ? 0xe0f2fe : (particleKind === 'void' ? 0xc084fc : (particleKind === 'sand' ? 0xfbbf24 : (particleKind === 'spore' ? 0x34d399 : 0xbae6fd))));
    const sz = particleKind === 'snow' ? 0.28 : (particleKind === 'ember' || particleKind === 'spore' ? 0.24 : (particleKind === 'sand' ? 0.2 : (heavy ? 0.2 : 0.14)));
    const pts = new THREE.Points(geo, new THREE.PointsMaterial({ color: col, size: sz, transparent: true, opacity: 0.78 }));
    pts.userData.kind = particleKind;
    worldGroup.add(pts);
    return pts;
  }

  function spawnExplosion(pos, scale = 1.0) {
    camShake = Math.max(camShake, 0.38 * scale);
    const count = qualityLevel >= 2 ? 18 : 7;
    const parts = [];
    for (let i = 0; i < count; i++) {
      const m = new THREE.Mesh(
        new THREE.BoxGeometry(0.34 * scale, 0.34 * scale, 0.34 * scale),
        new THREE.MeshBasicMaterial({ color: i % 3 === 0 ? 0xf97316 : (i % 3 === 1 ? 0xfef08a : 0xef4444) })
      );
      m.position.copy(pos);
      const vel = new THREE.Vector3((Math.random() - 0.5) * 18, 5 + Math.random() * 11, (Math.random() - 0.5) * 18);
      worldGroup.add(m); parts.push({ mesh: m, vel });
    }
    const ring = new THREE.Mesh(
      new THREE.RingGeometry(0.45, 0.95, 24),
      new THREE.MeshBasicMaterial({ color: 0xfb923c, side: THREE.DoubleSide, transparent: true, opacity: 0.94 })
    );
    ring.rotation.x = -Math.PI / 2; ring.position.set(pos.x, 0.18, pos.z);
    const flash = G.makeGlowSprite(0xfb923c, 7.5 * scale, 0.95);
    flash.position.copy(pos).add(new THREE.Vector3(0, 0.8, 0));
    worldGroup.add(ring, flash);
    explosions.push({ parts, ring, flash, age: 0, maxAge: 0.72 });
  }

  function spawnDriftPuff(x, y, z, spark = false) {
    if (qualityLevel < 2 || driftParticles.length > 48) return;
    const m = new THREE.Mesh(
      new THREE.BoxGeometry(spark ? 0.14 : 0.42, spark ? 0.14 : 0.26, spark ? 0.14 : 0.42),
      new THREE.MeshBasicMaterial({ color: spark ? 0xfbbf24 : 0xcbd5e1, transparent: true, opacity: spark ? 0.95 : 0.42 })
    );
    m.position.set(x + (Math.random() - 0.5) * 0.45, y + 0.24, z);
    worldGroup.add(m);
    driftParticles.push({ mesh: m, age: 0, maxAge: spark ? 0.28 : 0.46, vy: spark ? 3.8 : 1.2, vz: mode === 'freeroam' ? 0 : 18 });
  }

  function spawnSkidMark(x, z, yaw = 0) {
    if (qualityLevel < 2) return;
    if (skidMarks.length > 44) { const old = skidMarks.shift(); worldGroup.remove(old.mesh); }
    const g = new THREE.Group();
    const mat = new THREE.MeshBasicMaterial({ color: 0x05070c, transparent: true, opacity: 0.52, depthWrite: false });
    [-0.78, 0.78].forEach(ox => {
      const m = new THREE.Mesh(new THREE.PlaneGeometry(0.28, 1.45), mat);
      m.rotation.x = -Math.PI / 2; m.position.set(ox, 0.08, 0); g.add(m);
    });
    g.position.set(x, 0, z); g.rotation.y = yaw;
    worldGroup.add(g);
    skidMarks.push({ mesh: g, age: 0, scroll: mode !== 'freeroam' });
  }

  function spawnTracer(fromPos, toPos, colorHex = 0xfef08a) {
    const geo = new THREE.BufferGeometry().setFromPoints([fromPos.clone(), toPos.clone()]);
    const line = new THREE.Line(geo, new THREE.LineBasicMaterial({ color: colorHex, transparent: true, opacity: 0.96 }));
    worldGroup.add(line);
    tracers.push({ line, age: 0, maxAge: 0.16 });
    if (colorHex === 0xfef08a && muzzleLight) {
      muzzleLight.intensity = 4.2;
      setTimeout(() => { if (muzzleLight) muzzleLight.intensity = 0; }, 65);
    }
  }

  function updateVfx(dt, scrollSpeed = 0) {
    for (let i = explosions.length - 1; i >= 0; i--) {
      const ex = explosions[i]; ex.age += dt;
      const t = ex.age / ex.maxAge;
      ex.parts.forEach(p => { p.vel.y -= 22 * dt; p.mesh.position.addScaledVector(p.vel, dt); p.mesh.scale.setScalar(Math.max(0.01, 1 - t)); });
      ex.ring.scale.setScalar(1 + t * 11); ex.ring.material.opacity = Math.max(0, 1 - t);
      if (ex.flash) ex.flash.material.opacity = Math.max(0, 1 - t * 2.2);
      if (ex.age >= ex.maxAge) { ex.parts.forEach(p => worldGroup.remove(p.mesh)); worldGroup.remove(ex.ring); if (ex.flash) worldGroup.remove(ex.flash); explosions.splice(i, 1); }
    }
    for (let i = driftParticles.length - 1; i >= 0; i--) {
      const dp = driftParticles[i]; dp.age += dt;
      dp.mesh.position.y += dp.vy * dt; dp.mesh.position.z += dp.vz * dt;
      dp.mesh.scale.multiplyScalar(1 + dt * 2.1);
      dp.mesh.material.opacity = Math.max(0, 0.45 * (1 - dp.age / dp.maxAge));
      if (dp.age >= dp.maxAge) { worldGroup.remove(dp.mesh); driftParticles.splice(i, 1); }
    }
    for (let i = skidMarks.length - 1; i >= 0; i--) {
      const sm = skidMarks[i]; sm.age += dt;
      if (sm.scroll) sm.mesh.position.z += scrollSpeed * dt;
      if (sm.age > 3.5 || sm.mesh.position.z > 22) { worldGroup.remove(sm.mesh); skidMarks.splice(i, 1); }
    }
    for (let i = tracers.length - 1; i >= 0; i--) {
      const tr = tracers[i]; tr.age += dt;
      tr.line.material.opacity = Math.max(0, 1 - tr.age / tr.maxAge);
      if (tr.age >= tr.maxAge) { worldGroup.remove(tr.line); tracers.splice(i, 1); }
    }
    camShake = Math.max(0, camShake - dt * 1.45);
  }

  function flashHud(cls) {
    hitFlash.classList.remove('hit', 'dmg');
    void hitFlash.offsetWidth;
    hitFlash.classList.add(cls);
    setTimeout(() => hitFlash.classList.remove(cls), 140);
  }

  function clearWorld() {
    window.RRAudio.stopEngine();
    if (window.RRAudio.stopMusic) window.RRAudio.stopMusic();
    scene.remove(worldGroup);
    worldGroup = new THREE.Group();
    scene.add(worldGroup);
    if (weaponView) { camera.remove(weaponView); weaponView = null; }
    rainPoints = null; explosions = []; driftParticles = []; skidMarks = []; tracers = []; watchtowers = [];
    muzzleLight = null; sunLight = null;
    nvgActive = false; renderer.toneMappingExposure = 1.2;
    markerLayer.innerHTML = '';
    scopeVig.classList.add('hidden');
    if (nvgOverlay) nvgOverlay.classList.add('hidden');
    if (speedLinesEl) speedLinesEl.classList.add('hidden');
    if (pauseOverlay) pauseOverlay.classList.add('hidden');
    paused = false;
    Object.keys(keys).forEach(k => { keys[k] = false; });
  }

  // ---------------- Radars: Highway + Circular GTA City Map with Objective Beacon ----------------
  function drawHighwayRadar(r) {
    if (!radarCtx || !radarCanvas) return;
    radarCanvas.classList.remove('gta-round');
    const W = radarCanvas.width, H = radarCanvas.height;
    radarCtx.clearRect(0, 0, W, H);
    radarCtx.fillStyle = 'rgba(8,14,26,0.85)'; radarCtx.fillRect(0, 0, W, H);
    radarCtx.strokeStyle = 'rgba(148,163,184,0.28)'; radarCtx.lineWidth = 1;
    for (let lx = W * 0.25; lx < W; lx += W * 0.25) { radarCtx.beginPath(); radarCtx.moveTo(lx, 0); radarCtx.lineTo(lx, H); radarCtx.stroke(); }
    const mapX = x => ((x + 7.5) / 15) * W;
    const mapY = z => H - 18 + (z / 120) * (H - 22);

    if (r.roadblock && r.roadblock.active && r.roadblock.z > -120 && r.roadblock.z < 16) {
      radarCtx.fillStyle = '#f59e0b'; radarCtx.fillRect(4, mapY(r.roadblock.z) - 3, W - 8, 5);
      radarCtx.fillStyle = '#10b981'; radarCtx.fillRect(mapX(r.roadblock.gapX) - 7, mapY(r.roadblock.z) - 4, 14, 7);
    }
    r.traffic.forEach(c => {
      if (c.position.z < -120 || c.position.z > 16) return;
      radarCtx.fillStyle = c.userData.isPolice ? '#38bdf8' : '#94a3b8';
      radarCtx.fillRect(mapX(c.position.x) - 3, mapY(c.position.z) - 4, 6, 8);
    });
    if (r.boss) {
      radarCtx.fillStyle = '#ef4444';
      radarCtx.beginPath(); radarCtx.arc(mapX(r.boss.position.x), Math.max(8, Math.min(H - 8, mapY(r.boss.position.z))), 5, 0, Math.PI * 2); radarCtx.fill();
    }
    const px = mapX(r.player.position.x), py = H - 18;
    radarCtx.fillStyle = '#10b981';
    radarCtx.beginPath(); radarCtx.moveTo(px, py - 6); radarCtx.lineTo(px - 5, py + 5); radarCtx.lineTo(px + 5, py + 5); radarCtx.closePath(); radarCtx.fill();
  }

  const gpsTileImg = new Image();
  gpsTileImg.crossOrigin = 'anonymous';
  let gpsTileReady = false;
  gpsTileImg.onload = () => { gpsTileReady = true; };
  gpsTileImg.src = 'https://a.basemaps.cartocdn.com/dark_all/14/11509/7318.png';

  function drawGtaCityMinimap(f) {
    if (!radarCtx || !radarCanvas) return;
    radarCanvas.classList.add('gta-round');
    const W = radarCanvas.width, H = radarCanvas.height;
    const cx = W / 2, cy = H / 2, rad = Math.min(W, H) / 2 - 2;
    radarCtx.clearRect(0, 0, W, H);
    radarCtx.save();
    radarCtx.beginPath(); radarCtx.arc(cx, cy, rad, 0, Math.PI * 2); radarCtx.clip();
    radarCtx.fillStyle = '#09111f'; radarCtx.fillRect(0, 0, W, H);
    if (gpsTileReady) {
      radarCtx.globalAlpha = 0.42;
      radarCtx.drawImage(gpsTileImg, 0, 0, W, H);
      radarCtx.globalAlpha = 1.0;
    }

    const scale = 0.22;
    const px = f.onFoot ? f.avatar.position.x : f.car.position.x;
    const pz = f.onFoot ? f.avatar.position.z : f.car.position.z;
    const toMap = (wx, wz) => [cx + (wx - px) * scale, cy + (wz - pz) * scale];

    radarCtx.strokeStyle = 'rgba(148,163,184,0.45)'; radarCtx.lineWidth = 4;
    [-200, -100, 0, 100, 200].forEach(coord => {
      const [x1, y1] = toMap(coord, -300), [x2, y2] = toMap(coord, 300);
      radarCtx.beginPath(); radarCtx.moveTo(x1, y1); radarCtx.lineTo(x2, y2); radarCtx.stroke();
      const [rx1, ry1] = toMap(-300, coord), [rx2, ry2] = toMap(300, coord);
      radarCtx.beginPath(); radarCtx.moveTo(rx1, ry1); radarCtx.lineTo(rx2, ry2); radarCtx.stroke();
    });

    (f.cityData.districts || []).forEach(d => {
      const [dx, dy] = toMap(d.x, d.z);
      radarCtx.fillStyle = d.color; radarCtx.beginPath(); radarCtx.arc(dx, dy, 4, 0, Math.PI * 2); radarCtx.fill();
    });
    f.stashMeshes.forEach(s => {
      if (s.collected) return;
      const [sx, sy] = toMap(s.data.x, s.data.z);
      radarCtx.fillStyle = '#fde047'; radarCtx.fillRect(sx - 2, sy - 2, 4, 4);
    });
    // Active Heist Objective Ping + Glowing GPS Route Line
    if (f.heist && f.heist.objPos) {
      const [ox, oy] = toMap(f.heist.objPos.x, f.heist.objPos.z);
      const ang = Math.atan2(oy - cy, ox - cx);
      const dEdge = Math.min(rad - 7, Math.hypot(ox - cx, oy - cy));
      const bx = cx + Math.cos(ang) * dEdge, by = cy + Math.sin(ang) * dEdge;
      radarCtx.save();
      radarCtx.strokeStyle = 'rgba(56,189,248,0.78)'; radarCtx.lineWidth = 2; radarCtx.setLineDash([4, 3]);
      radarCtx.beginPath(); radarCtx.moveTo(cx, cy); radarCtx.lineTo(bx, by); radarCtx.stroke();
      radarCtx.restore();
      radarCtx.strokeStyle = '#38bdf8'; radarCtx.lineWidth = 2.5;
      radarCtx.beginPath(); radarCtx.arc(bx, by, 6, 0, Math.PI * 2); radarCtx.stroke();
      radarCtx.fillStyle = '#fef08a'; radarCtx.beginPath(); radarCtx.arc(bx, by, 3, 0, Math.PI * 2); radarCtx.fill();
    }
    f.policeUnits.forEach(p => {
      const [ux, uy] = toMap(p.mesh.position.x, p.mesh.position.z);
      radarCtx.fillStyle = Math.floor(performance.now() / 180) % 2 === 0 ? '#ef4444' : '#38bdf8';
      radarCtx.beginPath(); radarCtx.arc(ux, uy, 3.8, 0, Math.PI * 2); radarCtx.fill();
    });

    const yaw = f.onFoot ? f.footYaw : f.carYaw;
    radarCtx.translate(cx, cy); radarCtx.rotate(-yaw);
    radarCtx.fillStyle = '#10b981';
    radarCtx.beginPath(); radarCtx.moveTo(0, -7); radarCtx.lineTo(-5, 6); radarCtx.lineTo(5, 6); radarCtx.closePath(); radarCtx.fill();
    radarCtx.restore();
  }

  // ================= 1. ULTRA 3D GARAGE SHOWROOM =================
  function enterGarage(colorHex, modelType) {
    carColorHex = colorHex || carColorHex;
    carModelType = modelType || carModelType;
    mode = 'garage';
    clearWorld();
    scene.environment = envMaps.sunset;
    scene.background = new THREE.Color(0x070a12);
    scene.fog = new THREE.Fog(0x070a12, 14, 38);

    worldGroup.add(new THREE.HemisphereLight(0xfde68a, 0x0f172a, 0.85));
    sunLight = new THREE.DirectionalLight(0xfff1d0, 1.9);
    sunLight.position.set(6, 11, 6); sunLight.castShadow = true; worldGroup.add(sunLight);
    const rimL = new THREE.PointLight(0xe11d48, 2.6, 22); rimL.position.set(-4.8, 3.5, -4); worldGroup.add(rimL);
    const rimB = new THREE.PointLight(0x38bdf8, 2.5, 22); rimB.position.set(4.8, 3.5, 4); worldGroup.add(rimB);

    const floor = new THREE.Mesh(new THREE.CircleGeometry(18, 40), new THREE.MeshStandardMaterial({ color: 0x0e1525, roughness: 0.16, metalness: 0.76 }));
    floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; worldGroup.add(floor);
    const grid = new THREE.GridHelper(24, 24, 0x334155, 0x1e293b); grid.position.y = 0.01; worldGroup.add(grid);
    const ring = new THREE.Mesh(new THREE.RingGeometry(2.9, 3.24, 6), new THREE.MeshBasicMaterial({ color: 0xf59e0b, side: THREE.DoubleSide }));
    ring.rotation.x = -Math.PI / 2; ring.position.y = 0.03; worldGroup.add(ring);

    [-2.5, 2.5].forEach(lx => {
      const bar = new THREE.Mesh(new THREE.BoxGeometry(0.22, 0.08, 6.4), new THREE.MeshBasicMaterial({ color: 0xf8fafc }));
      bar.position.set(lx, 5.1, 0); worldGroup.add(bar);
    });

    garageCar = G.buildUltraCar(carColorHex, carModelType, false, true);
    worldGroup.add(garageCar);

    camera.fov = 50; camera.updateProjectionMatrix();
    camera.position.set(0, 2.45, 6.8);
    camera.lookAt(0, 0.78, 0);
  }

  function setCarVisual(hex, modelType) {
    if (hex) carColorHex = hex;
    if (modelType) carModelType = modelType;
    if (mode === 'garage') enterGarage(carColorHex, carModelType);
  }

  // ================= 2. STAGE-SCALED HARDCORE NFS MOST WANTED RACING =================
  function startRace(cfg, garageStats, carSpec, flags, mutator, jugaadActive, callbacks, stageId = 1) {
    mode = cfg.boss_name ? 'boss_race' : 'race';
    onMissionEnd = callbacks.onEnd;
    onHudUpdate = callbacks.onHud;
    onCallout = callbacks.onCallout;
    clearWorld();

    const diffScale = 1 + Math.min(2.2, (Math.max(1, stageId) - 1) * 0.045);
    const biome = cfg.biome || 'coastal_highway';
    const diffTier = cfg.difficulty || 'standard';
    const diffSpeedMult = diffTier === 'sovereign' ? 1.32 : (diffTier === 'blacklist' ? 1.16 : 1.0);
    const mech = cfg.mechanic || '';
    const secMech = (diffTier !== 'standard' || cfg.secondary_mechanic) ? (cfg.secondary_mechanic || '') : '';
    const hasMech = m => mech === m || secMech === m;
    const isEndless = !!cfg.endless;
    const isBlackout = cfg.weather === 'neon_night' || hasMech('blackout');
    const isStorm = cfg.weather === 'storm' || cfg.weather === 'monsoon' || hasMech('acid_storm');
    const isWet = isStorm || cfg.weather === 'rain';
    const isIce = hasMech('ice_drift') || biome === 'glacier_pass';
    const isThermalFog = hasMech('thermal_fog') || biome === 'mountain_fog';
    const isSeismic = hasMech('seismic_quake');
    const isLowGrav = hasMech('low_gravity');

    const envPick = biome === 'volcanic_caldera' ? envMaps.volcanic
      : (isIce ? envMaps.glacier : (biome === 'golden_spire' ? envMaps.golden
      : ((biome === 'neon_city' || biome === 'void_rift' || biome === 'orbital_ring' || isBlackout) ? envMaps.neon_night
      : (isStorm ? envMaps.monsoon : envMaps.sunset))));
    scene.environment = envPick;

    const skyMap = {
      harbor_night: 0x060b18, coastal_highway: 0x1f1419, neon_city: 0x0c061f, mountain_fog: 0x1e293b, harbor_dusk: 0x2e1312,
      volcanic_caldera: 0x240905, glacier_pass: 0x092438, crystal_desert: 0x3b1f09, sky_jungle: 0x052418,
      orbital_ring: 0x040717, void_rift: 0x140529, golden_spire: 0x2e1c05,
    };
    const baseSky = isBlackout ? 0x03050c : (skyMap[biome] || 0x18121a);
    scene.background = new THREE.Color(baseSky);
    scene.fog = new THREE.Fog(baseSky, isBlackout ? 18 : (isThermalFog ? 20 : 46), isBlackout ? 82 : (isThermalFog ? 88 : 195));
    G.addUltraSkyDome(worldGroup, isBlackout ? 'harbor_night' : (biome === 'coastal_highway' ? 'sunset' : biome));

    worldGroup.add(new THREE.HemisphereLight(isBlackout ? 0x1e293b : 0xfde68a, 0x0f172a, isBlackout ? 0.25 : 0.85));
    sunLight = new THREE.DirectionalLight(isBlackout ? 0x38bdf8 : (biome === 'neon_city' || biome === 'void_rift' ? 0xc4b5fd : 0xffd29d), isBlackout ? 0.45 : 1.65);
    sunLight.position.set(16, 30, 14); sunLight.castShadow = true; worldGroup.add(sunLight);

    const roadTint = isIce ? 0xbae6fd : (biome === 'volcanic_caldera' ? 0xfdba74 : (biome === 'golden_spire' ? 0xfef3c7 : 0xffffff));
    const road = new THREE.Mesh(
      new THREE.PlaneGeometry(16, 460),
      new THREE.MeshStandardMaterial({
        color: roadTint, map: asphaltSet.map, bumpMap: asphaltSet.bumpMap, bumpScale: 0.08,
        roughnessMap: asphaltSet.roughnessMap, roughness: (isWet || isIce) ? 0.1 : 0.54, metalness: (isWet || isIce) ? 0.56 : 0.24,
      })
    );
    road.rotation.x = -Math.PI / 2; road.position.z = -175; road.receiveShadow = true; worldGroup.add(road);

    const barrierMat = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.78 });
    [-8.4, 8.4].forEach(bx => {
      const wall = new THREE.Mesh(new THREE.BoxGeometry(0.65, 1.25, 460), barrierMat);
      wall.position.set(bx, 0.62, -175); wall.receiveShadow = true; worldGroup.add(wall);
    });

    const props = [];
    const poleMat = new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.7 });
    const lampMat = new THREE.MeshBasicMaterial({ color: 0xfef08a });

    for (let i = 0; i < 36; i++) {
      const z = -i * 12;
      [-13.5, 13.5].forEach((side, sIdx) => {
        const h = 11 + ((i * 7 + sIdx * 5) % 22);
        const bw = 5.8 + (i % 3) * 1.2;
        const b = G.buildUltraSkyscraper(bw, h, 6.4, bldMats[(i + sIdx) % bldMats.length], i % 6 === 0, i + sIdx);
        b.position.set(side + (side < 0 ? -2.2 : 2.2), 0, z);
        worldGroup.add(b); props.push(b);

        if (i % 2 === 0) {
          const pole = new THREE.Mesh(new THREE.BoxGeometry(0.18, 6.2, 0.18), poleMat);
          pole.position.set(side * 0.66, 3.1, z);
          const arm = new THREE.Mesh(new THREE.BoxGeometry(1.5, 0.12, 0.16), poleMat);
          arm.position.set(side < 0 ? 0.7 : -0.7, 3.0, 0);
          const bulb = new THREE.Mesh(new THREE.BoxGeometry(0.9, 0.14, 0.34), lampMat);
          bulb.position.set(side < 0 ? 1.05 : -1.05, 2.9, 0);
          const halo = G.makeGlowSprite(0xfef08a, 2.8, 0.55); halo.position.copy(bulb.position);
          pole.add(arm, bulb, halo); worldGroup.add(pole); props.push(pole);
        }
      });

      if (i % 8 === 4) {
        const gantry = new THREE.Group();
        const beam = new THREE.Mesh(new THREE.BoxGeometry(18.4, 0.55, 0.65), poleMat); beam.position.y = 7.4;
        const pL = new THREE.Mesh(new THREE.BoxGeometry(0.45, 7.4, 0.45), poleMat); pL.position.set(-8.9, 3.7, 0);
        const pR = new THREE.Mesh(new THREE.BoxGeometry(0.45, 7.4, 0.45), poleMat); pR.position.set(8.9, 3.7, 0);
        const sign = new THREE.Mesh(new THREE.BoxGeometry(8.8, 1.7, 0.18), new THREE.MeshBasicMaterial({ map: signTexList[(i >> 3) % signTexList.length] }));
        sign.position.set(0, 7.5, 0.42);
        gantry.add(beam, pL, pR, sign); gantry.position.z = z;
        worldGroup.add(gantry); props.push(gantry);
      }
    }

    if (isWet) {
      rainPoints = spawnRain(isStorm, 'rain');
    } else if (isIce) {
      rainPoints = spawnRain(true, 'snow');
    } else if (biome === 'volcanic_caldera') {
      rainPoints = spawnRain(false, 'ember');
    } else if (biome === 'void_rift') {
      rainPoints = spawnRain(false, 'void');
    } else if (biome === 'crystal_desert') {
      rainPoints = spawnRain(false, 'sand');
    } else if (biome === 'sky_jungle') {
      rainPoints = spawnRain(false, 'spore');
    }
    if (biome === 'volcanic_caldera') {
      const lavaMat = new THREE.MeshBasicMaterial({ color: 0xf97316 });
      [-15, 15].forEach(lx => {
        const riv = new THREE.Mesh(new THREE.PlaneGeometry(10, 460), lavaMat);
        riv.rotation.x = -Math.PI / 2; riv.position.set(lx, 0.02, -175); worldGroup.add(riv);
      });
      for (let v = 0; v < 14; v++) {
        [-18, 18].forEach(sx => { const sp = G.buildVolcanicSpire(); sp.position.set(sx, 0, -v * 30 - 12); worldGroup.add(sp); props.push(sp); });
      }
    } else if (biome === 'glacier_pass') {
      for (let v = 0; v < 14; v++) {
        [-17, 17].forEach(sx => { const ic = G.buildGlacierCrystal(); ic.position.set(sx, 0, -v * 30 - 10); worldGroup.add(ic); props.push(ic); });
      }
    } else if (biome === 'crystal_desert') {
      for (let v = 0; v < 12; v++) {
        [-19, 19].forEach(sx => { const ms = G.buildDesertCrystalMesa(); ms.position.set(sx, 0, -v * 34 - 14); worldGroup.add(ms); props.push(ms); });
      }
    } else if (biome === 'sky_jungle') {
      for (let v = 0; v < 16; v++) {
        [-15, 15].forEach(sx => { const tr = G.buildBiolumeTree(); tr.position.set(sx, 0, -v * 26 - 10); worldGroup.add(tr); props.push(tr); });
      }
    } else if (biome === 'golden_spire') {
      for (let v = 0; v < 14; v++) {
        [-15, 15].forEach(sx => { const gp = G.buildGoldenPillar(); gp.position.set(sx, 0, -v * 30 - 10); worldGroup.add(gp); props.push(gp); });
      }
    } else if (biome === 'void_rift' || biome === 'orbital_ring') {
      for (let a = 0; a < 10; a++) {
        const arch = new THREE.Mesh(new THREE.TorusGeometry(10.4, 0.26, 8, 26, Math.PI), new THREE.MeshBasicMaterial({ color: biome === 'void_rift' ? 0xc084fc : 0x38bdf8 }));
        arch.position.set(0, 0.4, -a * 40 - 18); worldGroup.add(arch); props.push(arch);
      }
    }
    // Overdrive Boost Gates right on the highway for overdrive_gates mechanic!
    // Seismic Quake magma boulders & Low-Gravity orbital jump pads!
    const seismicRocks = [];
    if (isSeismic) {
      const rockMat = new THREE.MeshStandardMaterial({ color: 0x292524, emissive: 0xea580c, emissiveIntensity: 0.75, roughness: 0.7 });
      for (let ri = 0; ri < 4; ri++) {
        const rk = new THREE.Mesh(new THREE.DodecahedronGeometry(1.45, 0), rockMat);
        rk.position.set([-4.8, -1.6, 1.6, 4.8][ri], 1.3, -95 - ri * 95);
        worldGroup.add(rk);
        seismicRocks.push({ mesh: rk, hit: false });
      }
    }
    const gravPads = [];
    if (isLowGrav) {
      const padMat = new THREE.MeshBasicMaterial({ color: 0x22d3ee, transparent: true, opacity: 0.75, side: THREE.DoubleSide });
      for (let pi = 0; pi < 4; pi++) {
        const pd = new THREE.Mesh(new THREE.PlaneGeometry(3.8, 7.5), padMat);
        pd.rotation.x = -Math.PI / 2;
        pd.position.set([-3.6, 0, 3.6, 0][pi], 0.09, -85 - pi * 100);
        worldGroup.add(pd);
        gravPads.push({ mesh: pd, hit: false });
      }
    }
    const highwayGates = [];
    if (hasMech('overdrive_gates')) {
      for (let gIdx = 0; gIdx < 5; gIdx++) {
        const gt = G.buildArcaneBoostGate(gIdx % 2 === 0 ? 0x06b6d4 : 0xa855f7);
        gt.scale.set(0.55, 0.55, 0.55);
        const gx = [-3.6, 0, 3.6][gIdx % 3];
        gt.position.set(gx, 0, -75 - gIdx * 82);
        worldGroup.add(gt);
        highwayGates.push({ mesh: gt, x: gx, hit: false });
      }
    }
    if (isWet) {
      const puddleMat = new THREE.MeshStandardMaterial({ color: 0x38bdf8, roughness: 0.04, metalness: 0.96, transparent: true, opacity: 0.24 });
      for (let p = 0; p < 14; p++) {
        const pud = new THREE.Mesh(new THREE.CircleGeometry(1.5 + Math.random() * 1.4, 14), puddleMat);
        pud.rotation.x = -Math.PI / 2; pud.position.set((Math.random() - 0.5) * 11, 0.025, -p * 28 - 10);
        worldGroup.add(pud); props.push(pud);
      }
    }
    if (biome === 'neon_city') {
      for (let a = 0; a < 10; a++) {
        const arch = new THREE.Mesh(new THREE.TorusGeometry(9.8, 0.24, 8, 22, Math.PI), new THREE.MeshBasicMaterial({ color: a % 2 === 0 ? 0xa855f7 : 0x38bdf8 }));
        arch.position.set(0, 0.4, -a * 40 - 18); worldGroup.add(arch); props.push(arch);
      }
    } else if (biome === 'mountain_fog') {
      const rockMat = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.95 });
      for (let m = 0; m < 16; m++) {
        [-19, 19].forEach(sx => {
          const peak = new THREE.Mesh(new THREE.ConeGeometry(8 + (m % 4) * 2, 20 + (m % 5) * 4, 6), rockMat);
          peak.position.set(sx + (sx < 0 ? -3 : 3), 9, -m * 26); worldGroup.add(peak); props.push(peak);
        });
      }
    }

    const rbGroup = new THREE.Group();
    const rbLeft = G.buildUltraCar('#1e293b', 'interceptor', true, false); rbLeft.rotation.y = Math.PI / 2;
    const rbRight = G.buildUltraCar('#1e293b', 'interceptor', true, false); rbRight.rotation.y = -Math.PI / 2;
    const spikeStrip = new THREE.Mesh(new THREE.BoxGeometry(3.6, 0.16, 0.7), new THREE.MeshBasicMaterial({ color: 0xf59e0b })); spikeStrip.position.y = 0.08;
    const gapBeacon = new THREE.Mesh(new THREE.BoxGeometry(3.2, 0.12, 0.5), new THREE.MeshBasicMaterial({ color: 0x10b981 })); gapBeacon.position.y = 0.06;
    rbGroup.add(rbLeft, rbRight, spikeStrip, gapBeacon); rbGroup.visible = false; worldGroup.add(rbGroup);

    const player = G.buildUltraCar(carColorHex, carSpec.model_type || 'coupe', false, true);
    worldGroup.add(player);

    const trafficFactor = (flags.clean_exit_9 || flags.bridge_traps_off || flags.clean_toll_lane || flags.drones_hacked) ? 0.8 : 1.0;
    const trafficCount = Math.max(9, Math.round(((cfg.traffic || 10) + 3 + stageId) * trafficFactor));
    const traffic = [];
    const lanes = [-5.4, -1.8, 1.8, 5.4];
    const tColors = [0x64748b, 0x475569, 0x0f766e, 0xd97706, 0x334155, 0x991b1b];
    const policeTotal = Math.max(2, (cfg.police || 1) + 1 + Math.floor(stageId / 2));
    for (let i = 0; i < trafficCount; i++) {
      const isPol = i < policeTotal;
      const mType = isPol ? 'interceptor' : (i % 3 === 0 ? 'suv' : 'coupe');
      const c = G.buildUltraCar(isPol ? '#0f172a' : tColors[i % tColors.length], mType, isPol, false);
      c.position.set(lanes[i % 4], 0, -36 - i * 24 - Math.random() * 14);
      c.userData.speed = isPol ? 35 : 21 + Math.random() * 11;
      c.userData.nearMissed = false; c.userData.isPolice = isPol;
      worldGroup.add(c); traffic.push(c);
    }

    let boss = null;
    if (cfg.boss_name) {
      boss = G.buildUltraCar(cfg.boss_color || 0xef4444, 'hypercar', false, false);
      boss.position.set(1.8, 0, -28); worldGroup.add(boss);
    }

    const engBonus = (1 + ((garageStats.engine_lv || 1) - 1) * 0.055) * (carSpec.stats.speed_mult || 1);
    const armorBase = 100 + ((garageStats.armor_lv || 1) - 1) * 16 + (carSpec.stats.armor_bonus || 0);
    const maxHp = Math.round(armorBase * (mutator && mutator.effect === 'extra_armor' ? 1.25 : 1) * (jugaadActive ? 1.3 : 1));
    const bossSlow = (flags.rocky_nerfed || flags.sabotaged_viper || flags.sabotaged_rao) ? 0.90 : 1.0;

    // Escalating Multi-Checkpoint Duration matched to Chapter 1's 7-day difficulty curve
    const hardGoal = isEndless ? 999999 : Math.round((cfg.distance || 1800) * (2.4 + Math.min(2.4, (stageId - 1) * 0.08)));
    const hardTime = isEndless ? 45 : (Math.round((cfg.time_limit || 58) * (1.9 + Math.min(1.5, (stageId - 1) * 0.04))) + (jugaadActive ? 15 : 0));

    race = {
      cfg, baseSky, player, traffic, props, boss, stageId, diffScale,
      dist: 0, goal: hardGoal, timeLeft: hardTime,
      hp: maxHp, maxHp,
      nitro: (flags.scout_drift || flags.wax_shield || flags.train_intercept) ? 100 : 55,
      nitroHeat: 0, nitroOverheated: false, nitroDisabled: !!cfg.nitro_disabled,
      nitroRegen: (5.6 + ((garageStats.nitro_lv || 1) - 1) * 1.2) * (carSpec.stats.nitro_mult || 1) * (mutator && mutator.effect === 'fast_nitro' ? 1.25 : 1),
      driftMult: (carSpec.stats.drift_mult || 1) * (1 + ((garageStats.tires_lv || 1) - 1) * 0.04),
      speed: (isEndless ? 24 : 28) * engBonus, baseSpeed: (isEndless ? 46 : 56) * (cfg.speed_mult || 1.02) * engBonus * diffSpeedMult, isEndless, diffTier, secMech, isSeismic, isLowGrav, quakeTimer: 6.5, playerY: 0, playerVy: 0, seismicRocks, gravPads,
      bossDist: 70, bossSpeed: 60 * (cfg.speed_mult || 1.05) * bossSlow * (1 + (stageId - 1) * 0.04),
      nearMisses: 0, hitCooldown: 0, finished: false, sirenT: 0, camRoll: 0, skidCd: 0,
      heatLevel: 1, nextCheckpoint: isEndless ? 1200 : hardGoal * 0.33, checkpointsCleared: 0,
      curveCur: 0, curveTarget: 0, curveTimer: 3.5, hillPhase: 0, mechanic: mech, isIce, isStorm, isBlackout, latVel: 0, windForce: 0, windTimer: 5.5, empTimer: 11, empActive: 0, overdriveBoost: 0, highwayGates,
      roadblock: { group: rbGroup, left: rbLeft, right: rbRight, spikes: spikeStrip, gapBeacon, active: false, z: -220, gapX: 1.8, spikeX: -1.8, timer: Math.max(5.5, 9.5 - stageId * 0.7) },
    };
    camera.fov = 64; camera.updateProjectionMatrix();
    window.RRAudio.startEngine();
    if (window.RRAudio.startMusic) window.RRAudio.startMusic(cfg.boss_name ? 'boss' : 'race');
    resetTelemetry();
    const hzNote = [mech, secMech].filter(Boolean).map(x => x.replace(/_/g, ' ').toUpperCase()).join(' + ');
    if (hzNote && onCallout) onCallout(`⚡ ${isEndless ? 'ENDLESS HIGHWAY' : diffTier.toUpperCase()} • ${hzNote}`);
  }

  // ================= 3. STAGE-SCALED HARDCORE PROJECT IGI 3-WAVE SHOOTING =================
  function startShoot(cfg, garageStats, weaponSpec, flags, mutator, jugaadActive, callbacks, stageId = 1) {
    mode = cfg.web_mode === 'gunner' ? 'gunner' : 'sniper';
    onMissionEnd = callbacks.onEnd;
    onHudUpdate = callbacks.onHud;
    onCallout = callbacks.onCallout;
    clearWorld();

    const isGunner = mode === 'gunner';
    const biome = cfg.biome || 'harbor_night';
    const mech = cfg.mechanic || '';
    const isBlackout = cfg.weather === 'neon_night' || mech === 'blackout';
    const isFog = mech === 'thermal_fog' || biome === 'mountain_fog';
    scene.environment = envMaps.neon_night;
    const shootBg = isBlackout ? 0x030610 : (biome === 'volcanic_caldera' ? 0x1c0805 : (biome === 'glacier_pass' ? 0x081e30 : (isGunner ? 0x071022 : 0x0c1322)));
    scene.background = new THREE.Color(shootBg);
    scene.fog = new THREE.Fog(shootBg, isFog ? 12 : (isBlackout ? 16 : 26), isFog ? 56 : (isBlackout ? 68 : 150));
    G.addUltraSkyDome(worldGroup, biome);

    worldGroup.add(new THREE.HemisphereLight(isBlackout ? 0x1e293b : 0xcbd5e1, 0x0f172a, isBlackout ? 0.32 : 0.85));
    sunLight = new THREE.DirectionalLight(0xffedd5, isBlackout ? 0.55 : 1.4);
    sunLight.position.set(12, 26, 14); sunLight.castShadow = true; worldGroup.add(sunLight);
    muzzleLight = new THREE.PointLight(0xfef08a, 0, 28);
    muzzleLight.position.set(0, isGunner ? 2.4 : 5.0, 1.2); worldGroup.add(muzzleLight);

    const ground = new THREE.Mesh(
      new THREE.PlaneGeometry(120, 180),
      new THREE.MeshStandardMaterial({ map: isGunner ? asphaltSet.map : null, bumpMap: isGunner ? asphaltSet.bumpMap : null, bumpScale: 0.06, color: isGunner ? 0xffffff : 0x162032, roughness: 0.55 })
    );
    ground.rotation.x = -Math.PI / 2; ground.position.set(0, 0, -48); ground.receiveShadow = true; worldGroup.add(ground);

    const parapet = new THREE.Mesh(new THREE.BoxGeometry(10, 1.35, 0.8), new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.88 }));
    parapet.position.set(0, isGunner ? 1.5 : 4.1, 0.5); worldGroup.add(parapet);

    for (let i = 0; i < 9; i++) {
      const c = new THREE.Mesh(new THREE.BoxGeometry(3.9, 2.4, 2.4), containerMats[i % containerMats.length]);
      c.position.set(-16 + i * 4.0, 1.2, -24 - (i % 3) * 12); c.castShadow = true; c.receiveShadow = true; worldGroup.add(c);
    }

    // Project IGI Elevated Military Watchtowers with Spinning Alarm Beacons!
    if (!isGunner) {
      [-18, 18].forEach(wx => {
        const wt = G.buildWatchtower(); wt.position.set(wx, 0, -34); worldGroup.add(wt); watchtowers.push(wt);
      });
    }

    const extraTime = ((flags.clean_hotwire || flags.scout_snipers) ? 12 : 0) + (jugaadActive ? 15 : 0);
    const scopeBonus = (garageStats.scope_lv || 1) - 1;
    const wStats = weaponSpec.stats;
    const maxHp = Math.round((100 + ((garageStats.armor_lv || 1) - 1) * 15) * (jugaadActive ? 1.3 : 1));

    const diffTier = cfg.difficulty || 'standard';
    const hpMult = diffTier === 'sovereign' ? 1.8 : (diffTier === 'blacklist' ? 1.35 : 1.0);
    const isEndless = !!cfg.endless;
    shoot = {
      cfg, isGunner, stageId, diffTier, hpMult, isEndless, weaponId: weaponSpec.weapon_id, weaponName: weaponSpec.name, wStats,
      targets: [], wave: 1, maxWaves: isEndless ? 999 : 3,
      alarmPct: 0, alarmTriggered: false,
      yaw: 0, pitch: -0.05, scoped: false,
      inCover: false, breathStamina: 100, swayPhase: 0,
      ammo: wStats.mag_size + Math.min(4, scopeBonus),
      maxAmmo: wStats.mag_size + Math.min(4, scopeBonus),
      reloading: false, hp: maxHp, maxHp,
      timeLeft: Math.round((cfg.time_limit || 55) * 1.95) + extraTime,
      totalKills: 0, headshots: 0,
      lockedTarget: null, lockedPart: null, slowMo: 0, finished: false,
      extraBarrels: (mutator && mutator.effect === 'extra_barrels') ? 2 : 0,
    };

    spawnShootWave(1);

    camera.position.set(0, isGunner ? 2.6 : 5.2, 2);
    camera.fov = 58; camera.updateProjectionMatrix();
    weaponView = buildWeaponViewmodel(weaponSpec.weapon_id);
    camera.add(weaponView);
    if (window.RRAudio.startMusic) window.RRAudio.startMusic(isGunner ? 'boss' : 'stealth');
    resetTelemetry();
    if ((isBlackout || isFog) && onCallout) onCallout('🟢 LOW VISIBILITY! TAP NVG (N) FOR THERMAL OPTICS!');
  }

  function spawnShootWave(waveNum) {
    shoot.targets.forEach(t => { if (t.mesh) worldGroup.remove(t.mesh); if (t.marker && t.marker.parentNode) t.marker.parentNode.removeChild(t.marker); });
    shoot.targets = [];
    shoot.wave = waveNum;

    const isGunner = shoot.isGunner;
    const stBonus = Math.max(0, (shoot.stageId || 1) - 1);
    const baseCount = Math.max(5, Math.round((shoot.cfg.targets || 6) * 0.75)) + Math.floor(stBonus / 2);
    const count = baseCount + waveNum + (shoot.alarmTriggered ? 2 : 0);
    const barrelCount = 2 + (waveNum % 2) + shoot.extraBarrels;

    if (!isGunner && waveNum <= 2) {
      for (let c = 0; c < 2; c++) {
        const camMesh = G.buildSecurityCamera();
        camMesh.position.set(c === 0 ? -11 : 11, 0, -20 - c * 10); worldGroup.add(camMesh);
        const mk = document.createElement('div');
        mk.className = 'target-marker barrel'; mk.innerHTML = '<span>📷 CCTV</span>'; markerLayer.appendChild(mk);
        shoot.targets.push({ type: 'cctv', mesh: camMesh, marker: mk, alive: true, hp: 1, maxHp: 1, phase: c * 2.1, speed: 0.95 + waveNum * 0.25 + stBonus * 0.1 });
      }
    }

    for (let i = 0; i < count; i++) {
      const hBonus = (shoot.cfg.heavy_bonus || 0) + (shoot.cfg.mechanic === 'armored_convoy' ? 2 : 0);
      const isHeavy = !isGunner && (waveNum >= 3 || (waveNum === 2 && i <= stBonus + hBonus) || (shoot.cfg.mechanic === 'armored_convoy' && i < 2));
      const isCounter = !isGunner && (waveNum >= 2 || !!shoot.cfg.counter_snipers) && (i % 3 === 0);
      let mesh;
      if (isGunner) {
        mesh = G.buildUltraCar(i % 2 === 0 ? '#111827' : '#7f1d1d', i % 3 === 0 ? 'suv' : 'interceptor', false, false);
        mesh.scale.set(0.75, 0.75, 0.75);
      } else {
        mesh = G.buildTacticalGuard(isHeavy, isCounter);
      }
      const laneX = -14 + (i % 6) * 5.6 + (Math.random() - 0.5) * 1.8;
      const z = -22 - Math.floor(i / 6) * 13 - Math.random() * 8;
      mesh.position.set(laneX, 0, z); worldGroup.add(mesh);

      let laserLine = null;
      if (isCounter) {
        const lGeo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 1.5, 0), new THREE.Vector3(0, 4.9, 30)]);
        laserLine = new THREE.Line(lGeo, new THREE.LineBasicMaterial({ color: 0xef4444, transparent: true, opacity: 0.8 }));
        laserLine.visible = false; mesh.add(laserLine);
      }

      const arcScale = Math.min(8, Math.floor(stBonus / 8));
      const baseHp = isGunner ? (waveNum >= 3 ? 4 : 3) + arcScale : (isHeavy ? 4 + arcScale * 2 : 2 + Math.floor(arcScale / 2));
      const maxHp = Math.max(1, Math.round(baseHp * (shoot.hpMult || 1) * (shoot.isEndless ? (1 + (waveNum - 1) * 0.14) : 1)));
      const mk = document.createElement('div');
      mk.className = 'target-marker guard';
      mk.innerHTML = `<span>${isHeavy ? '🛡️ HVY' : (isCounter ? '🎯 SNP' : '◈')}</span><div class="t-hp"><div style="width:100%"></div></div>`;
      markerLayer.appendChild(mk);

      shoot.targets.push({
        type: 'enemy', mesh, marker: mk, laserLine, alive: true, hp: maxHp, maxHp, isHeavy, isCounter,
        baseX: laneX, phase: Math.random() * 6.28,
        speed: ((shoot.cfg.enemy_speed || 1.2) + waveNum * 0.22 + stBonus * 0.1) * (1.1 + Math.random() * 0.6),
        fireTimer: Math.max(1.2, 2.2 - stBonus * 0.15) + Math.random() * 2.2,
      });
    }

    for (let i = 0; i < barrelCount; i++) {
      const b = new THREE.Mesh(new THREE.CylinderGeometry(0.65, 0.65, 1.55, 14), new THREE.MeshStandardMaterial({ color: 0xdc2626, emissive: 0x7f1d1d, roughness: 0.32 }));
      b.add(new THREE.Mesh(new THREE.CylinderGeometry(0.68, 0.68, 0.25, 14), new THREE.MeshBasicMaterial({ color: 0xfbbf24 })));
      b.position.set(-11 + i * 5.8 + (Math.random() - 0.5) * 1.5, 0.8, -24 - (i % 2) * 11); worldGroup.add(b);
      const mk = document.createElement('div');
      mk.className = 'target-marker barrel'; mk.innerHTML = '<span>💥</span>'; markerLayer.appendChild(mk);
      shoot.targets.push({ type: 'barrel', mesh: b, marker: mk, alive: true, hp: 1, maxHp: 1 });
    }
    if (onCallout) onCallout(`⚔️ WAVE ${waveNum}/${shoot.maxWaves} — ${waveNum === 3 ? 'ELITE JUGGERNAUTS INBOUND!' : 'STAY SHARP!'}`);
  }

  function toggleScope() {
    if (mode !== 'sniper' && mode !== 'gunner') return;
    shoot.scoped = !shoot.scoped;
    camera.fov = shoot.scoped ? (shoot.wStats.scope_fov || 22) : 58;
    camera.updateProjectionMatrix();
    scopeVig.classList.toggle('hidden', !shoot.scoped);
    if (weaponView) weaponView.visible = !shoot.scoped;
    noteInput(); window.RRAudio.click();
  }

  function reloadWeapon() {
    if ((mode !== 'sniper' && mode !== 'gunner') || shoot.reloading || shoot.ammo === shoot.maxAmmo) return;
    shoot.reloading = true; window.RRAudio.reload();
    setTimeout(() => { if (shoot) { shoot.ammo = shoot.maxAmmo; shoot.reloading = false; } }, shoot.wStats.reload_ms || 880);
  }

  function fireShot() {
    if (mode === 'freeroam') { fireFreeRoamShot(); return; }
    if ((mode !== 'sniper' && mode !== 'gunner') || paused || shoot.finished || shoot.reloading || shoot.inCover) return;
    if (shoot.ammo <= 0) { reloadWeapon(); return; }
    noteInput();
    shoot.ammo -= 1; shoot.pitch += 0.022; weaponRecoil = 0.25;
    if (weaponView && weaponView.userData.muzzle) {
      weaponView.userData.muzzle.visible = true;
      setTimeout(() => { if (weaponView && weaponView.userData.muzzle) weaponView.userData.muzzle.visible = false; }, 65);
    }
    camShake = Math.max(camShake, 0.14);
    window.RRAudio.shot((shoot.wStats.damage || 1) >= 2);
    window.RRAdapter.haptic('medium');

    const hit = shoot.lockedTarget;
    const isHead = shoot.lockedPart === 'head';
    const muzzleOrigin = camera.position.clone().add(new THREE.Vector3(0.35, -0.35, -0.8));

    if (hit && hit.alive) {
      const wCol = shoot.weaponId === 'astral_raillance' ? 0x22d3ee : (shoot.weaponId === 'phoenix_pulse' ? 0xf97316 : 0xfef08a);
      spawnTracer(muzzleOrigin, hit.mesh.position.clone().add(new THREE.Vector3(0, isHead ? 1.88 : 1.15, 0)), wCol);
      if (hit.type === 'cctv') {
        hit.alive = false; hit.mesh.visible = false; hit.marker.style.display = 'none';
        spawnExplosion(hit.mesh.position.clone().add(new THREE.Vector3(0, 4.3, 0)), 0.7);
        shoot.alarmPct = Math.max(0, shoot.alarmPct - 25);
        window.RRAudio.hit(); flashHud('hit');
        if (onCallout) onCallout('📷 CCTV DISABLED! -25% ALARM');
      } else if (hit.type === 'barrel') {
        hit.alive = false; hit.mesh.visible = false; hit.marker.style.display = 'none';
        spawnExplosion(hit.mesh.position, 1.7);
        window.RRAudio.boom(); window.RRAdapter.haptic('heavy'); flashHud('hit');
        let blastKills = 0;
        shoot.targets.forEach(t => {
          if (t.type === 'enemy' && t.alive && t.mesh.position.distanceTo(hit.mesh.position) < 9.5) {
            t.hp = 0; t.alive = false; t.mesh.visible = false; t.marker.style.display = 'none';
            spawnExplosion(t.mesh.position, 0.85); shoot.totalKills += 1; blastKills += 1;
          }
        });
        if (onCallout && blastKills > 0) onCallout(`💥 BARREL BLAST! +${blastKills} KO!`);
      } else {
        const dmg = isHead ? hit.maxHp : (shoot.wStats.damage || 1);
        hit.hp -= dmg; window.RRAudio.hit(); flashHud('hit');
        if (hit.hp <= 0) {
          hit.alive = false; hit.mesh.visible = false; hit.marker.style.display = 'none';
          spawnExplosion(hit.mesh.position.clone().add(new THREE.Vector3(0, 1.1, 0)), 0.75);
          shoot.totalKills += 1;
          if (isHead) { shoot.headshots += 1; if (onCallout) onCallout('💀 1-SHOT HEADSHOT!'); }
        } else {
          const bar = hit.marker.querySelector('.t-hp > div');
          if (bar) bar.style.width = Math.round((hit.hp / hit.maxHp) * 100) + '%';
          if (onCallout) onCallout('🛡️ ARMOR HIT! AIM FOR HEAD!');
        }
      }

      const remaining = shoot.targets.filter(t => t.type === 'enemy' && t.alive).length;
      if (remaining === 0 && !shoot.finished) {
        if (shoot.wave < shoot.maxWaves) {
          shoot.hp = Math.min(shoot.maxHp, shoot.hp + (shoot.isEndless ? 24 : 20));
          if (shoot.isEndless) shoot.timeLeft += 18;
          spawnShootWave(shoot.wave + 1);
        } else {
          shoot.finished = true; shoot.slowMo = 0.6;
          if (onCallout) onCallout('🎯 COMPOUND SECURED! ALL 3 WAVES CLEARED!');
          setTimeout(() => {
            if (onMissionEnd) onMissionEnd({ won: true, score: Math.round(shoot.timeLeft * 25 + shoot.totalKills * 120 + shoot.headshots * 150), telemetry: getTelemetry() });
          }, 680);
        }
      }
    } else {
      const forward = new THREE.Vector3(0, 0, -50).applyEuler(camera.rotation).add(camera.position);
      spawnTracer(muzzleOrigin, forward, 0xfef08a);
      if (!shoot.isGunner && !shoot.alarmTriggered) shoot.alarmPct = Math.min(100, shoot.alarmPct + 8);
    }
    if (shoot.ammo === 0) reloadWeapon();
  }

  // ================= 4. GTA LIVING OPEN-CITY + 4-PHASE ADVENTURE HEIST ENGINE =================
  function startFreeRoam(cityData, discoveredIds, carSpec, weaponSpec, weatherId, callbacks, activeHeist = null) {
    mode = 'freeroam';
    onHudUpdate = callbacks.onHud;
    onCallout = callbacks.onCallout;
    onWorldEvent = callbacks.onWorldEvent;
    onMissionEnd = callbacks.onHeistEnd || null;
    clearWorld();

    const wId = (activeHeist && activeHeist.weather) || weatherId || 'sunset';
    const preset = (cityData.weather_presets || []).find(w => w.id === wId) || { id: 'sunset', sky: '#3b1d14', fog: '#7c3a1d', sun: '#fbbf24' };
    scene.environment = wId === 'neon_night' ? envMaps.neon_night : (wId === 'monsoon' ? envMaps.monsoon : envMaps.sunset);
    scene.background = new THREE.Color(preset.sky);
    scene.fog = new THREE.Fog(preset.fog, 60, 310);
    G.addUltraSkyDome(worldGroup, wId === 'monsoon' ? 'harbor_night' : wId);

    worldGroup.add(new THREE.HemisphereLight(0xfde68a, 0x0f172a, 0.88));
    sunLight = new THREE.DirectionalLight(new THREE.Color(preset.sun), 1.7);
    sunLight.position.set(85, 130, 65); sunLight.castShadow = true; worldGroup.add(sunLight);

    const ground = new THREE.Mesh(new THREE.PlaneGeometry(680, 680), new THREE.MeshStandardMaterial({ color: 0x151c29, roughness: 0.85 }));
    ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true; worldGroup.add(ground);

    const water = new THREE.Mesh(new THREE.PlaneGeometry(250, 700), new THREE.MeshPhysicalMaterial({ color: 0x0c4a6e, roughness: 0.1, metalness: 0.72, clearcoat: 1.0 }));
    water.rotation.x = -Math.PI / 2; water.position.set(-345, 0.08, 0); worldGroup.add(water);

    const roadMat = new THREE.MeshStandardMaterial({ map: asphaltSet.map, bumpMap: asphaltSet.bumpMap, bumpScale: 0.05, roughness: wId === 'monsoon' ? 0.16 : 0.6, metalness: 0.28 });
    [-200, -100, 0, 100, 200].forEach(pos => {
      const ns = new THREE.Mesh(new THREE.PlaneGeometry(24, 560), roadMat); ns.rotation.x = -Math.PI / 2; ns.position.set(pos, 0.05, 0); ns.receiveShadow = true; worldGroup.add(ns);
      const ew = new THREE.Mesh(new THREE.PlaneGeometry(560, 24), roadMat); ew.rotation.x = -Math.PI / 2; ew.position.set(0, 0.06, pos); ew.receiveShadow = true; worldGroup.add(ew);
    });

    // Multi-tiered GTA Skyscrapers with Neon Billboards + Trees + Landmarks!
    const colliders = [];
    const blockCoords = [-150, -50, 50, 150];
    const trunkMat = new THREE.MeshStandardMaterial({ color: 0x5c4033 });
    const leafMat = new THREE.MeshStandardMaterial({ color: 0x15803d, roughness: 0.85 });

    blockCoords.forEach((bx, ix) => {
      blockCoords.forEach((bz, iz) => {
        if ((Math.abs(bx) < 60 && Math.abs(bz) < 60) || (bx > 40 && bx < 120 && bz > 30 && bz < 90)) return;
        const seed = (ix * 7 + iz * 13) % 5;
        const h = bx > 80 && bz < 0 ? 30 + seed * 9 : 15 + seed * 5;
        const bld = G.buildUltraSkyscraper(24, h, 24, bldMats[(ix + iz) % bldMats.length], (ix + iz) % 2 === 0, ix * 4 + iz);
        bld.position.set(bx, 0, bz); worldGroup.add(bld);
        colliders.push({ x: bx, z: bz, hw: 13.4, hd: 13.4 });

        [[-16, -16], [16, 16]].forEach(([ox, oz]) => {
          const tr = new THREE.Mesh(new THREE.CylinderGeometry(0.35, 0.45, 4, 6), trunkMat);
          tr.position.set(bx + ox, 2, bz + oz);
          const crown = new THREE.Mesh(new THREE.ConeGeometry(2.2, 4.2, 7), leafMat); crown.position.y = 3.2; tr.add(crown);
          worldGroup.add(tr);
        });
      });
    });

    // Iconic District Landmarks: Harbor Cranes + Docked Cargo Ship + Refinery Silos + Citadel Helipad!
    const crane1 = G.buildHarborCrane(); crane1.position.set(-202, 0, -172); worldGroup.add(crane1);
    const crane2 = G.buildHarborCrane(); crane2.position.set(-202, 0, -135); worldGroup.add(crane2);
    const ship = G.buildCargoShip(); ship.position.set(-245, 0, -155); worldGroup.add(ship);
    [[-210, 132], [-210, 162], [-172, 168]].forEach(([sx, sz]) => {
      const silo = G.buildRefinerySilo(); silo.position.set(sx, 0, sz); worldGroup.add(silo);
      colliders.push({ x: sx, z: sz, hw: 7.5, hd: 7.5 });
    });
    const helipad = G.buildCitadelHelipad(); helipad.position.set(0, 0, -230); worldGroup.add(helipad);
    // ---- v7.0 HIGH-FANTASY AETHER-HARBOR PRIME SETPIECES ----
    const aurora = G.buildSkyAurora();
    worldGroup.add(aurora);

    // 4 Floating Aether Crystal Monoliths hovering over key skyline corners
    const monoliths = [];
    [[-140, -140, 0x38bdf8], [140, -140, 0xa855f7], [-140, 140, 0xf97316], [140, 140, 0x10b981]].forEach(([mx, mz, mc], idx) => {
      const m = G.buildAetherMonolith(mc);
      m.position.set(mx, 0, mz);
      worldGroup.add(m);
      monoliths.push({ mesh: m, phase: idx * 1.4 });
    });

    // 4 Arcane Speed-Boost Gates across main avenues (+45% Overdrive Speed & Shield!)
    const boostGates = [];
    [[0, -100, 0, 0x06b6d4], [100, 0, Math.PI / 2, 0xa855f7], [0, 100, 0, 0x10b981], [-100, 0, Math.PI / 2, 0xf59e0b]].forEach(([gx, gz, rot, gc]) => {
      const gate = G.buildArcaneBoostGate(gc);
      gate.position.set(gx, 0, gz); gate.rotation.y = rot;
      worldGroup.add(gate);
      boostGates.push({ mesh: gate, x: gx, z: gz, cd: 0 });
    });

    // Shared 3D GPS Guidance Arrow for Free-Roam Live Events (when not in Heist)
    const liveGpsArrow = new THREE.Mesh(
      new THREE.ConeGeometry(0.6, 2.0, 6).rotateX(-Math.PI / 2),
      new THREE.MeshBasicMaterial({ color: 0xc084fc })
    );
    liveGpsArrow.visible = false;
    worldGroup.add(liveGpsArrow);


    (cityData.districts || []).forEach(d => {
      const col = new THREE.Color(d.color);
      const ring = new THREE.Mesh(new THREE.RingGeometry(4.5, 5.5, 32), new THREE.MeshBasicMaterial({ color: col, side: THREE.DoubleSide }));
      ring.rotation.x = -Math.PI / 2; ring.position.set(d.x, 0.14, d.z); worldGroup.add(ring);
      const beam = new THREE.Mesh(new THREE.CylinderGeometry(0.7, 1.4, 52, 12, 1, true), new THREE.MeshBasicMaterial({ color: col, transparent: true, opacity: 0.16, side: THREE.DoubleSide, depthWrite: false }));
      beam.position.set(d.x, 26, d.z); worldGroup.add(beam);

      if (d.type === 'spray' || d.type === 'garage') {
        const arch = new THREE.Mesh(new THREE.BoxGeometry(10.5, 5.4, 9), new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.5 }));
        arch.position.set(d.x, 2.7, d.z - 8); worldGroup.add(arch);
        const sign = new THREE.Mesh(new THREE.BoxGeometry(8.6, 1.7, 0.2), new THREE.MeshBasicMaterial({ map: G.makeGantrySignTex(d.type === 'spray' ? 'CHACHA SPRAY & PAY' : 'KIRAN GARAGE', d.type === 'spray' ? '#15803d' : '#b45309') }));
        sign.position.set(d.x, 6.0, d.z - 3.4); worldGroup.add(sign);
      }
    });

    const rampMeshes = [];
    const rampMat = new THREE.MeshStandardMaterial({ color: 0xf59e0b, roughness: 0.45 });
    (cityData.stunt_ramps || []).forEach(rmp => {
      const rg = new THREE.Group();
      const wedge = new THREE.Mesh(new THREE.BoxGeometry(7.5, 0.45, 13), rampMat);
      wedge.rotation.x = 0.28; wedge.position.y = 1.65; rg.add(wedge);
      rg.position.set(rmp.x, 0, rmp.z); rg.rotation.y = rmp.rot_y || 0; worldGroup.add(rg);
      rampMeshes.push({ data: rmp, mesh: rg, cooldown: 0 });
    });

    const doneSet = new Set(discoveredIds || []);
    const stashMeshes = [];
    (cityData.stashes || []).forEach(st => {
      const collected = doneSet.has(st.id);
      const box = new THREE.Mesh(new THREE.OctahedronGeometry(1.15, 0), new THREE.MeshStandardMaterial({ color: 0xfbbf24, emissive: 0xd97706, emissiveIntensity: 0.9, metalness: 0.7, roughness: 0.2 }));
      box.position.set(st.x, 1.5, st.z); box.visible = !collected; worldGroup.add(box);
      stashMeshes.push({ data: st, mesh: box, collected });
    });

    // 14 Live Autonomous AI Civilian Traffic Cars driving along Harbor Bay avenues!
    const civTraffic = [];
    const civCols = ['#475569', '#0f766e', '#b45309', '#334155', '#64748b', '#1d4ed8'];
    const avenues = [-200, -100, 0, 100, 200];
    for (let i = 0; i < 14; i++) {
      const horiz = i % 2 === 0;
      const laneCoord = avenues[i % avenues.length];
      const dirSign = i % 4 < 2 ? 1 : -1;
      const cm = G.buildUltraCar(civCols[i % civCols.length], i % 3 === 0 ? 'suv' : 'coupe', false, false);
      const along = -220 + (i * 37) % 440;
      if (horiz) { cm.position.set(along, 0, laneCoord + dirSign * 4.2); cm.rotation.y = dirSign > 0 ? -Math.PI / 2 : Math.PI / 2; }
      else { cm.position.set(laneCoord + dirSign * 4.2, 0, along); cm.rotation.y = dirSign > 0 ? Math.PI : 0; }
      worldGroup.add(cm);
      civTraffic.push({ mesh: cm, horiz, laneCoord, dirSign, speed: 14 + (i % 4) * 3 });
    }

    // Street Guards (Free-Roam Patrols OR Full Heist Garrison + Terminals + CCTV!)
    const streetGuards = [];
    let heistState = null;

    if (activeHeist) {
      // Spawn Heist Guard Garrison around Target District
      const tx = activeHeist.target_x, tz = activeHeist.target_z;
      const totalG = activeHeist.guards_count || 8;
      const heavies = activeHeist.heavy_count || 1;
      for (let i = 0; i < totalG; i++) {
        const isH = i < heavies;
        const ang = (i / totalG) * Math.PI * 2;
        const rad = 11 + (i % 3) * 7;
        const gx = tx + Math.cos(ang) * rad, gz = tz + Math.sin(ang) * rad;
        const gm = G.buildTacticalGuard(isH, !isH && i % 3 === 0);
        gm.position.set(gx, 0, gz); worldGroup.add(gm);
        streetGuards.push({ mesh: gm, alive: true, hp: isH ? 4 : 2, maxHp: isH ? 4 : 2, isHeavy: isH, baseX: gx, baseZ: gz, phase: i, fireTimer: 1.5 + Math.random() * 2.0 });
      }
      // Spawn Hackable 3D Security Terminals!
      const terminals = (activeHeist.terminals || []).map(tm => {
        const mesh = G.buildHackTerminal();
        mesh.position.set(tm.x, 0, tm.z); worldGroup.add(mesh);
        return { data: tm, mesh, progress: 0, hacked: false };
      });
      // Spawn Floating 3D GPS Guidance Arrow over Player!
      const gpsArrow = new THREE.Mesh(
        new THREE.ConeGeometry(0.65, 2.2, 6).rotateX(-Math.PI / 2),
        new THREE.MeshBasicMaterial({ color: 0x38bdf8 })
      );
      gpsArrow.position.set(0, 4.8, 0);
      worldGroup.add(gpsArrow);

      heistState = {
        data: activeHeist,
        phase: 'DRIVE_TO_TARGET', // DRIVE_TO_TARGET -> INFILTRATE_AND_HACK -> ESCAPE_SPRAY -> RETURN_SAFEHOUSE
        terminals, gpsArrow,
        timeLeft: activeHeist.time_limit || 420,
        startedAt: performance.now(),
        objPos: new THREE.Vector3(tx, 0, tz),
        finished: false,
      };
    } else {
      [[-185, 140], [-170, -150], [165, -135], [-12, -218], [16, -218], [-98, 72]].forEach(([gx, gz], idx) => {
        const gm = G.buildTacticalGuard(idx >= 3, false); gm.position.set(gx, 0, gz); worldGroup.add(gm);
        streetGuards.push({ mesh: gm, alive: true, hp: 2, maxHp: 2, isHeavy: idx >= 3, baseX: gx, baseZ: gz, phase: idx, fireTimer: 2.2 });
      });
    }

    const policeUnits = [];
    [[-100, -100], [100, -100], [100, 100], [-100, 100], [0, -160]].forEach(([px, pz], idx) => {
      const pm = G.buildUltraCar('#0f172a', 'interceptor', true, false); pm.position.set(px, 0, pz); worldGroup.add(pm);
      policeUnits.push({ mesh: pm, yaw: idx * 1.5, patrolAngle: idx * 1.5 });
    });

    if (wId === 'monsoon') rainPoints = spawnRain(true);

    const car = G.buildUltraCar(carColorHex, carSpec.model_type || 'coupe', false, true);
    car.position.set(0, 0, 12); worldGroup.add(car);
    const avatar = G.buildPlayerAvatar(); avatar.visible = false; worldGroup.add(avatar);

    freeroam = {
      cityData, weatherId: wId, water, aurora, monoliths, boostGates, liveGpsArrow, colliders, rampMeshes, stashMeshes, civTraffic, streetGuards, policeUnits,
      autoCycle: true, cycleT: 0, overdriveTimer: 0, liveEvent: null, liveEventCooldown: 18, liveGroup: null,
      car, avatar, carSpec, weaponSpec, heist: heistState,
      onFoot: false, carYaw: 0, carSpeed: 0, carVy: 0, carAirborne: false, footYaw: 0, skidCd: 0,
      hp: 100 + (carSpec.stats.armor_bonus || 0), maxHp: 100 + (carSpec.stats.armor_bonus || 0),
      nitro: 100, wantedStars: 0, wantedCoolTimer: 0,
      curDistrict: "Kiran's Harbor Safe House", sirenT: 0,
      stashesFound: stashMeshes.filter(s => s.collected).length, sprayCooldown: 0,
    };
    camera.fov = 64; camera.updateProjectionMatrix();
    window.RRAudio.startEngine();
    if (window.RRAudio.startMusic) window.RRAudio.startMusic(activeHeist ? 'boss' : 'city');
    resetTelemetry();
    if (activeHeist && onCallout) onCallout(`🔥 ${activeHeist.name.toUpperCase()} — FOLLOW CYAN GPS ARROW!`);
  }

  function toggleFreeRoamVehicle() {
    if (mode !== 'freeroam') return;
    const f = freeroam;
    if (!f.onFoot) {
      f.onFoot = true; f.carSpeed = 0; window.RRAudio.stopEngine();
      f.avatar.position.set(f.car.position.x + Math.cos(f.carYaw) * 2.5, 0, f.car.position.z - Math.sin(f.carYaw) * 2.5);
      f.footYaw = f.carYaw; f.avatar.visible = true;
      if (onCallout) onCallout('🚶 ON FOOT! Fight Guards, Stand Inside Cyan Terminals to Hack!');
    } else {
      if (f.avatar.position.distanceTo(f.car.position) > 9.5) {
        if (onCallout) onCallout('🚗 Walk closer to your parked car to enter!'); return;
      }
      f.onFoot = false; f.avatar.visible = false; window.RRAudio.startEngine();
      if (onCallout) onCallout(`🚗 DRIVING ${f.carSpec.name.toUpperCase()}!`);
    }
    window.RRAudio.click();
  }

  function fireFreeRoamShot() {
    const f = freeroam;
    if (!f.onFoot) { if (onCallout) onCallout('🚶 Tap CAR / press E to exit car & shoot on foot!'); return; }
    noteInput();
    window.RRAudio.shot(true);
    const origin = f.avatar.position.clone().add(new THREE.Vector3(0, 1.35, 0));
    const fwd = new THREE.Vector3(-Math.sin(f.footYaw), 0, -Math.cos(f.footYaw));
    let hitGuard = null, bestD = 44;
    f.streetGuards.forEach(sg => {
      if (!sg.alive) return;
      const to = sg.mesh.position.clone().sub(f.avatar.position);
      const d = to.length();
      if (d < bestD && to.normalize().dot(fwd) > 0.72) { bestD = d; hitGuard = sg; }
    });
    if (hitGuard) {
      const fCol = f.weaponSpec.weapon_id === 'astral_raillance' ? 0x22d3ee : (f.weaponSpec.weapon_id === 'phoenix_pulse' ? 0xf97316 : 0xfef08a);
      spawnTracer(origin, hitGuard.mesh.position.clone().add(new THREE.Vector3(0, 1.35, 0)), fCol);
      hitGuard.hp -= (f.weaponSpec.stats.damage || 1);
      window.RRAudio.hit(); flashHud('hit');
      if (hitGuard.hp <= 0) {
        hitGuard.alive = false; hitGuard.mesh.visible = false;
        spawnExplosion(hitGuard.mesh.position, 0.85);
        if (!f.heist) {
          f.wantedStars = Math.min(5, Math.max(f.wantedStars + 1, 2)); f.wantedCoolTimer = 20;
        }
        if (onCallout) onCallout(hitGuard.isHeavy ? '💀 HEAVY JUGGERNAUT ELIMINATED!' : '💥 GUARD DOWN!');
      } else {
        if (onCallout) onCallout(`🛡️ HEAVY ARMOR (${hitGuard.hp}/${hitGuard.maxHp} HP)`);
      }
    } else {
      spawnTracer(origin, origin.clone().addScaledVector(fwd, 34), 0xfef08a);
    }
  }

  
  function toggleDayNightCycle() {
    if (mode !== 'freeroam') return;
    freeroam.autoCycle = !freeroam.autoCycle;
    window.RRAudio.click();
    if (onCallout) onCallout(freeroam.autoCycle ? '🌗 LIVE DAY/NIGHT ATMOSPHERE: ON' : '⏸️ ATMOSPHERE CYCLE LOCKED');
  }

  function clearLiveEvent() {
    if (!freeroam || !freeroam.liveGroup) return;
    worldGroup.remove(freeroam.liveGroup);
    freeroam.liveGroup = null;
    freeroam.liveEvent = null;
    if (freeroam.liveGpsArrow) freeroam.liveGpsArrow.visible = false;
  }

  function triggerLiveEvent(forcedKind = null) {
    if (mode !== 'freeroam' || freeroam.heist) {
      if (onCallout) onCallout('⚠️ Finish active Heist before launching a Live World Event!');
      return;
    }
    clearLiveEvent();
    const f = freeroam;
    const kinds = ['rift_surge', 'vault_convoy', 'street_drag'];
    const kind = forcedKind || kinds[Math.floor(Math.random() * kinds.length)];
    const grp = new THREE.Group();
    worldGroup.add(grp);
    f.liveGroup = grp;

    const districts = (f.cityData.districts || []).filter(d => d.type !== 'garage' && d.type !== 'spray');
    const pick = districts[Math.floor(Math.random() * districts.length)] || { id: 'd_pier14', name: 'Pier 14', x: -180, z: -160 };

    if (kind === 'rift_surge') {
      const portal = G.buildAetherRiftPortal();
      portal.position.set(pick.x, 0, pick.z);
      grp.add(portal);
      const riftGuards = [];
      for (let i = 0; i < 4; i++) {
        const ang = (i / 4) * Math.PI * 2;
        const gm = G.buildTacticalGuard(i === 0, i === 1);
        gm.position.set(pick.x + Math.cos(ang) * 11, 0, pick.z + Math.sin(ang) * 11);
        grp.add(gm);
        const sgObj = { mesh: gm, alive: true, hp: i === 0 ? 4 : 2, maxHp: i === 0 ? 4 : 2, isHeavy: i === 0, baseX: gm.position.x, baseZ: gm.position.z, phase: i, fireTimer: 2.0, isRiftGuard: true };
        riftGuards.push(sgObj);
        f.streetGuards.push(sgObj);
      }
      f.liveEvent = { kind, district: pick, portal, guards: riftGuards, objPos: new THREE.Vector3(pick.x, 0, pick.z), timeLeft: 120 };
      if (onCallout) onCallout(`🌀 LIVE EVENT: AETHER RIFT OPENED AT ${pick.name.toUpperCase()}!`);
    } else if (kind === 'vault_convoy') {
      const truck = G.buildUltraCar('#f59e0b', 'dragon_rig', false, false);
      truck.position.set(0, 0, -100);
      grp.add(truck);
      f.liveEvent = { kind, district: pick, truck, hp: 100, maxHp: 100, angle: 0, objPos: truck.position.clone(), timeLeft: 95 };
      if (onCallout) onCallout('🚛 LIVE EVENT: ARMORED SYNDICATE VAULT CONVOY SPOTTED! RAM OR SHOOT IT!');
    } else {
      const gate = G.buildArcaneBoostGate(0x10b981);
      gate.position.set(pick.x, 0, pick.z);
      grp.add(gate);
      f.liveEvent = { kind, district: pick, gate, objPos: new THREE.Vector3(pick.x, 0, pick.z), timeLeft: 32 };
      if (onCallout) onCallout(`🏁 LIVE DRAG SPRINT: REACH ${pick.name.toUpperCase()} IN 32s!`);
    }
    if (onWorldEvent && f.liveEvent) onWorldEvent('live_spawn', { event_kind: kind, district_id: kind === 'rift_surge' && pick ? (pick.id || '') : '' });
    if (f.liveGpsArrow) f.liveGpsArrow.visible = true;
  }

  function teleportFreeRoamDistrict(districtId) {
    if (mode !== 'freeroam') return;
    if (freeroam.heist) { if (onCallout) onCallout('🚫 GPS Fast-Travel disabled during Active Heist — DRIVE IT!'); return; }
    const d = (freeroam.cityData.districts || []).find(x => x.id === districtId);
    if (!d) return;
    freeroam.onFoot = false; freeroam.avatar.visible = false;
    const avenues = [-200, -100, 0, 100, 200];
    const nearest = v => avenues.reduce((a, b) => Math.abs(b - v) < Math.abs(a - v) ? b : a, 0);
    const sx = Math.abs(d.x - nearest(d.x)) <= Math.abs(d.z - nearest(d.z)) ? nearest(d.x) : d.x;
    const sz = Math.abs(d.x - nearest(d.x)) <= Math.abs(d.z - nearest(d.z)) ? d.z : nearest(d.z);
    freeroam.car.position.set(sx, 0, sz); freeroam.carSpeed = 0; freeroam.carYaw = 0;
    window.RRAudio.startEngine();
    if (onCallout) onCallout(`📍 ARRIVED AT ${d.name.toUpperCase()}`);
  }

  // ---------------- Pointer & Keyboard Input ----------------
  let dragId = null, lastX = 0, lastY = 0, dragDist = 0;
  renderer.domElement.addEventListener('pointerdown', e => {
    if (paused) return;
    if (mode === 'garage' || mode === 'sniper' || mode === 'gunner') {
      dragId = e.pointerId; lastX = e.clientX; lastY = e.clientY; dragDist = 0;
    }
  });
  window.addEventListener('pointermove', e => {
    if (paused || dragId !== e.pointerId) return;
    const dx = e.clientX - lastX, dy = e.clientY - lastY;
    lastX = e.clientX; lastY = e.clientY; dragDist += Math.hypot(dx, dy);
    if (mode === 'garage') garageOrbitYaw += dx * 0.01;
    else if (mode === 'sniper' || mode === 'gunner') {
      const sens = (shoot.scoped ? 0.0012 : 0.003) * aimSensMult;
      shoot.yaw = Math.max(-0.92, Math.min(0.92, shoot.yaw - dx * sens));
      shoot.pitch = Math.max(-0.44, Math.min(0.3, shoot.pitch - (invertY ? -dy : dy) * sens));
    }
  });
  window.addEventListener('pointerup', e => {
    if (dragId !== e.pointerId) return;
    dragId = null;
    if (!paused && (mode === 'sniper' || mode === 'gunner') && dragDist < 14 && e.button === 0) fireShot();
  });

  window.addEventListener('keydown', e => {
    if (e.code === 'ArrowLeft' || e.code === 'KeyA') { if (!keys.left) noteInput(); keys.left = true; }
    if (e.code === 'ArrowRight' || e.code === 'KeyD') { if (!keys.right) noteInput(); keys.right = true; }
    if (e.code === 'ArrowUp' || e.code === 'KeyW') { if (!keys.up) noteInput(); keys.up = true; }
    if (e.code === 'ArrowDown' || e.code === 'KeyS') { if (!keys.down) noteInput(); keys.down = true; }
    if (e.code === 'KeyC') keys.cover = true;
    if (e.code === 'KeyB') keys.breath = true;
    if (e.code === 'KeyN') toggleNightVision();
    if (e.code === 'KeyE' && mode === 'freeroam') toggleFreeRoamVehicle();
    if (e.code === 'Space') {
      if (mode === 'sniper' || mode === 'gunner' || (mode === 'freeroam' && freeroam.onFoot)) { e.preventDefault(); fireShot(); }
      else keys.nitro = true;
    }
    if (e.code === 'ShiftLeft' || e.code === 'ShiftRight') {
      if (mode === 'sniper' || mode === 'gunner') toggleScope();
      else keys.drift = true;
    }
    if (e.code === 'KeyR') reloadWeapon();
  });
  window.addEventListener('keyup', e => {
    if (e.code === 'ArrowLeft' || e.code === 'KeyA') keys.left = false;
    if (e.code === 'ArrowRight' || e.code === 'KeyD') keys.right = false;
    if (e.code === 'ArrowUp' || e.code === 'KeyW') keys.up = false;
    if (e.code === 'ArrowDown' || e.code === 'KeyS') keys.down = false;
    if (e.code === 'KeyC') keys.cover = false;
    if (e.code === 'KeyB') keys.breath = false;
    if (e.code === 'Space') keys.nitro = false;
    if (e.code === 'ShiftLeft' || e.code === 'ShiftRight') keys.drift = false;
  });
  renderer.domElement.addEventListener('contextmenu', e => {
    if (mode === 'sniper' || mode === 'gunner') { e.preventDefault(); toggleScope(); }
  });

  function setPaused(val) {
    if (mode === 'garage') return;
    paused = val;
    if (paused) { window.RRAudio.stopEngine(); if (window.RRAudio.stopMusic) window.RRAudio.stopMusic(); }
    else {
      if (mode === 'race' || mode === 'boss_race' || (mode === 'freeroam' && !freeroam.onFoot)) window.RRAudio.startEngine();
      if (window.RRAudio.startMusic) window.RRAudio.startMusic(mode === 'boss_race' ? 'boss' : (mode === 'race' ? 'race' : (mode === 'freeroam' ? 'city' : 'stealth')));
    }
    if (pauseOverlay) pauseOverlay.classList.toggle('hidden', !paused);
  }
  document.addEventListener('visibilitychange', () => { if (document.hidden && mode !== 'garage') setPaused(true); });
  window.addEventListener('blur', () => { if (mode !== 'garage') setPaused(true); });

  // ================= MAIN LOOP =================
  const projVec = new THREE.Vector3();
  function tick(now) {
    requestAnimationFrame(tick);
    let dt = Math.min(0.05, (now - lastT) / 1000);
    lastT = now;
    if (paused) return;

    fpsAccum += dt; fpsFrames += 1;
    if (fpsAccum >= 2.0) {
      const fps = fpsFrames / fpsAccum;
      if (fps < 30 && qualityLevel > 1) { qualityLevel -= 1; if (rainPoints && qualityLevel === 1) rainPoints.visible = false; }
      fpsAccum = 0; fpsFrames = 0;
    }

    const curScroll = (mode === 'race' || mode === 'boss_race') ? (race.speed || 0) : 0;
    updateVfx(dt, curScroll);

    if (mode === 'garage' && garageCar) {
      if (dragId === null) garageOrbitYaw += dt * 0.42;
      garageCar.rotation.y = garageOrbitYaw;
      renderer.render(scene, camera); return;
    }

    // ---- RACING ----
    if ((mode === 'race' || mode === 'boss_race') && !race.finished) {
      const r = race;
      r.timeLeft -= dt; r.hitCooldown = Math.max(0, r.hitCooldown - dt); r.skidCd = Math.max(0, r.skidCd - dt);
      // ---- v8.0 REAL MECHANICS: EMP PULSE, CROSSWIND, OVERDRIVE RINGS & ICE DRIFT ----
      if (r.overdriveBoost > 0) r.overdriveBoost = Math.max(0, r.overdriveBoost - dt);
      if (r.mechanic === 'emp_jammer' || r.secMech === 'emp_jammer') {
        if (r.empActive > 0) { r.empActive = Math.max(0, r.empActive - dt); }
        else {
          r.empTimer -= dt;
          if (r.empTimer <= 0) {
            r.empActive = 4.0; r.empTimer = 13.0;
            if (window.RRAudio.emp) window.RRAudio.emp();
            flashHud('dmg');
            if (onCallout) onCallout('⚡ EMP SURGE! NITRO JAMMED FOR 4s!');
          }
        }
      }
      if (r.mechanic === 'wind_gust' || r.secMech === 'wind_gust') {
        r.windTimer -= dt;
        if (r.windTimer <= 0) {
          r.windTimer = 5.2 + Math.random() * 3.5;
          r.windForce = (Math.random() > 0.5 ? 1 : -1) * (3.2 + Math.random() * 1.8);
          if (onCallout) onCallout(r.windForce > 0 ? '💨 CROSSWIND RIGHT — COUNTER-STEER!' : '💨 CROSSWIND LEFT — COUNTER-STEER!');
        }
        r.windForce *= Math.pow(0.75, dt);
      }

      const empBlocked = r.empActive > 0;
      const wantBoost = (keys.nitro && !r.nitroDisabled && !empBlocked && !r.nitroOverheated && r.nitro > 2) || r.overdriveBoost > 0;
      if (wantBoost && r.overdriveBoost <= 0) {
        r.nitro = Math.max(0, r.nitro - dt * 26); r.nitroHeat = Math.min(100, r.nitroHeat + dt * 32);
        if (r.nitroHeat >= 100) { r.nitroOverheated = true; if (onCallout) onCallout('🔥 TURBO OVERHEAT! COOLING DOWN!'); }
      } else if (r.overdriveBoost <= 0) {
        r.nitro = Math.min(100, r.nitro + dt * r.nitroRegen); r.nitroHeat = Math.max(0, r.nitroHeat - dt * 24);
        if (r.nitroOverheated && r.nitroHeat <= 25) r.nitroOverheated = false;
      }
      if (speedLinesEl) speedLinesEl.classList.toggle('hidden', !wantBoost);

      r.curveTimer -= dt;
      if (r.curveTimer <= 0) {
        r.curveTimer = 4.2 + Math.random() * 4.2;
        r.curveTarget = (Math.random() - 0.5) * (2.2 + Math.min(2.0, (r.stageId - 1) * 0.12));
        if (Math.abs(r.curveTarget) > 0.75 && onCallout) onCallout(r.curveTarget > 0 ? '↪️ SHARP RIGHT CURVE — DRIFT!' : '↩️ SHARP LEFT CURVE — DRIFT!');
      }
      r.curveCur += (r.curveTarget - r.curveCur) * dt * 0.9;
      r.hillPhase += dt * (r.speed * 0.018);

      const braking = keys.down;
      const boostMult = r.overdriveBoost > 0 ? 1.68 : (wantBoost ? 1.52 : (keys.drift ? 0.88 : 1.0));
      const targetSpeed = braking ? r.baseSpeed * 0.42 : r.baseSpeed * boostMult;
      r.speed += (targetSpeed - r.speed) * Math.min(1, dt * (braking ? 6.5 : 3.2));
      r.dist += r.speed * dt;
      window.RRAudio.setEngineRpm(r.speed / 60, wantBoost);

      // Highway Overdrive Boost Gates collision
      if (r.highwayGates && r.highwayGates.length) {
        r.highwayGates.forEach(gt => {
          gt.mesh.position.z += r.speed * dt;
          if (!gt.hit && Math.abs(gt.mesh.position.z) < 2.2 && Math.abs(r.player.position.x - gt.x) < 3.4) {
            gt.hit = true; r.overdriveBoost = 3.0; r.nitro = Math.min(100, r.nitro + 30);
            window.RRAudio.nitro(); flashHud('hit');
            if (onCallout) onCallout('🌀 OVERDRIVE RING! +35% SPEED & +30% NITRO!');
          }
          if (gt.mesh.position.z > 20) {
            gt.mesh.position.z -= 410; gt.hit = false;
            gt.x = [-3.8, 0, 3.8][Math.floor(Math.random() * 3)];
            gt.mesh.position.x = gt.x;
          }
        });
      }

      // ---- v9.0 SEISMIC QUAKE & LOW-GRAVITY MECHANICS ----
      if (r.isSeismic) {
        r.quakeTimer -= dt;
        if (r.quakeTimer <= 0) {
          r.quakeTimer = 7.5 + Math.random() * 4.0;
          camShake = Math.max(camShake, 0.32);
          window.RRAudio.thunder();
          if (onCallout) onCallout('🌋 SEISMIC SHOCKWAVE! DODGE MAGMA BOULDERS!');
        }
        (r.seismicRocks || []).forEach(rk => {
          rk.mesh.position.z += r.speed * dt;
          rk.mesh.rotation.x += dt * 3.2; rk.mesh.rotation.y += dt * 2.1;
          if (!rk.hit && r.playerY < 1.8 && Math.abs(rk.mesh.position.z) < 2.2 && Math.abs(r.player.position.x - rk.mesh.position.x) < 2.0 && r.hitCooldown <= 0) {
            rk.hit = true; r.hp -= 24; r.speed *= 0.55; r.hitCooldown = 0.85;
            spawnExplosion(rk.mesh.position, 1.1); window.RRAudio.crash(); flashHud('dmg');
          }
          if (rk.mesh.position.z > 20) {
            rk.mesh.position.z -= 380; rk.hit = false;
            rk.mesh.position.x = [-5.0, -1.7, 1.7, 5.0][Math.floor(Math.random() * 4)];
          }
        });
      }
      if (r.isLowGrav) {
        (r.gravPads || []).forEach(pd => {
          pd.mesh.position.z += r.speed * dt;
          if (!pd.hit && r.playerY <= 0.1 && Math.abs(pd.mesh.position.z) < 3.6 && Math.abs(r.player.position.x - pd.mesh.position.x) < 2.3) {
            pd.hit = true; r.playerVy = 11.5; r.overdriveBoost = Math.max(r.overdriveBoost, 2.2);
            window.RRAudio.nitro();
            if (onCallout) onCallout('🚀 LOW-G THRUSTER JUMP! +AIRBORNE OVERDRIVE!');
          }
          if (pd.mesh.position.z > 20) {
            pd.mesh.position.z -= 400; pd.hit = false;
            pd.mesh.position.x = [-3.8, 0, 3.8][Math.floor(Math.random() * 3)];
          }
        });
        if (r.playerY > 0 || r.playerVy > 0) {
          r.playerVy -= 15 * dt; // Low gravity!
          r.playerY = Math.max(0, r.playerY + r.playerVy * dt);
          if (r.playerY <= 0) r.playerVy = 0;
        }
        r.player.position.y = r.playerY;
        r.player.rotation.x = r.playerY > 0.1 ? r.playerVy * 0.032 : 0;
      }

      if (r.isEndless) {
        r.heatLevel = Math.min(10, 1 + Math.floor(r.dist / 1200));
        if (r.dist >= r.nextCheckpoint) {
          r.checkpointsCleared += 1; r.nextCheckpoint += 1200; r.timeLeft += 14;
          r.baseSpeed = Math.min(82, r.baseSpeed * 1.03);
          r.hp = Math.min(r.maxHp, r.hp + 15);
          window.RRAudio.coin();
          if (onCallout) onCallout(`🔥 ENDLESS KM ${r.checkpointsCleared}! +14s • HEAT LV.${r.heatLevel}`);
        }
      } else {
        r.heatLevel = Math.min(5, 1 + Math.floor((r.dist / r.goal) * 4.5));
        if (r.dist >= r.nextCheckpoint && r.checkpointsCleared < 2) {
          r.checkpointsCleared += 1; r.nextCheckpoint += r.goal * 0.33; r.timeLeft += 8;
          window.RRAudio.coin();
          if (onCallout) onCallout(`🏁 CHECKPOINT ${r.checkpointsCleared}/3! +8s • HEAT LV.${r.heatLevel}`);
        }
      }

      const steerRate = (keys.drift ? 11.2 : 7.8) * r.driftMult;
      const dir = (keys.right ? 1 : 0) - (keys.left ? 1 : 0);
      const centrifugal = -r.curveCur * (r.speed / 62) * (keys.drift ? 1.8 : 3.2) + (r.windForce || 0);
      const desiredVel = dir * steerRate * (r.isIce ? 1.1 : 1.0) + centrifugal;
      r.latVel = (r.latVel || 0) + (desiredVel - (r.latVel || 0)) * Math.min(1, dt * (r.isIce ? 3.1 : 9.5));
      r.player.position.x = Math.max(-6.5, Math.min(6.5, r.player.position.x + r.latVel * dt));
      r.player.rotation.y = -dir * (keys.drift ? 0.28 : 0.13) + r.curveCur * 0.04;
      r.player.rotation.z = -dir * 0.06;

      if (Math.abs(r.player.position.x) > 6.32) { r.speed *= (1 - dt * 1.15); r.hp -= dt * 7; spawnDriftPuff(r.player.position.x, 0, 1.2, true); }
      if (keys.drift && Math.abs(dir) > 0) {
        spawnDriftPuff(r.player.position.x, 0, 1.6, false);
        if (r.skidCd <= 0) { spawnSkidMark(r.player.position.x, 1.3, r.player.rotation.y); r.skidCd = 0.06; }
      }
      if (r.player.userData.flames) { r.player.userData.flames.visible = wantBoost; if (wantBoost) r.player.userData.flames.scale.z = 0.85 + Math.random() * 0.5; }
      if (r.player.userData.tailRibbon) r.player.userData.tailRibbon.material.color.setHex(braking ? 0xffffff : 0xff1e42);
      if (r.player.userData.brakeFlares) r.player.userData.brakeFlares.forEach(bf => bf.scale.setScalar(braking ? 2.4 : 1.4));
      if (r.player.userData.wheels) r.player.userData.wheels.forEach(w => { w.rotation.x -= r.speed * dt * 0.36; });

      const targetFov = wantBoost ? 82 : (braking ? 59 : 65);
      camera.fov += (targetFov - camera.fov) * dt * 6; camera.updateProjectionMatrix();
      const hillY = Math.sin(r.hillPhase) * 0.38;
      const sx = (Math.random() - 0.5) * camShake, sy = (Math.random() - 0.5) * camShake;
      camera.position.set(r.player.position.x * 0.64 + sx, 3.45 + hillY + sy, 7.6);
      camera.lookAt(r.player.position.x * 0.5 + r.curveCur * 3.2, 1.15 + hillY * 0.5, -20);
      r.camRoll += (-dir * 0.038 - r.curveCur * 0.02 - r.camRoll) * dt * 6; camera.rotation.z = r.camRoll;

      asphaltSet.map.offset.y -= r.speed * dt * 0.045;
      asphaltSet.bumpMap.offset.y = asphaltSet.map.offset.y; asphaltSet.roughnessMap.offset.y = asphaltSet.map.offset.y;
      r.props.forEach(p => { p.position.z += r.speed * dt; if (p.position.z > 18) p.position.z -= 432; });

      if (rainPoints && rainPoints.visible) {
        const arr = rainPoints.geometry.attributes.position.array;
        const pKind = rainPoints.userData.kind || 'rain'; const vy = (pKind === 'ember' || pKind === 'void') ? 5.5 : (pKind === 'snow' ? -7.5 : -30);
        for (let i = 0; i < arr.length; i += 3) { arr[i + 1] += vy * dt; arr[i + 2] += r.speed * dt * 0.58; if (arr[i + 1] < 0) arr[i + 1] = 19; if (arr[i + 1] > 20) arr[i + 1] = 0.5; if (arr[i + 2] > 12) arr[i + 2] = -42; }
        rainPoints.geometry.attributes.position.needsUpdate = true;
      }
      if (r.isStorm) {
        lightningTimer -= dt;
        if (lightningTimer <= 0) { lightningTimer = 5 + Math.random() * 6; lightningFlash = 0.24; window.RRAudio.thunder(); }
        if (lightningFlash > 0) { lightningFlash -= dt; scene.background.setHex(lightningFlash > 0.1 ? 0x3b4f6e : r.baseSky); }
      }

      const rb = r.roadblock;
      if (!rb.active) {
        rb.timer -= dt;
        if (rb.timer <= 0 && r.dist < r.goal - 350) {
          rb.active = true; rb.z = -210; rb.group.visible = true;
          const lanes = [-4.2, -1.4, 1.4, 4.2];
          rb.gapX = lanes[Math.floor(Math.random() * lanes.length)];
          rb.spikeX = rb.gapX > 0 ? rb.gapX - 3.6 : rb.gapX + 3.6;
          rb.left.position.set(rb.gapX - 4.8, 0, 0); rb.right.position.set(rb.gapX + 4.8, 0, 0);
          rb.spikes.position.set(rb.spikeX, 0.08, 0); rb.gapBeacon.position.set(rb.gapX, 0.06, 0);
          if (onCallout) onCallout('🚔 POLICE ROADBLOCK & SPIKES AHEAD! AIM FOR GREEN GAP!');
        }
      } else {
        rb.z += r.speed * dt; rb.group.position.z = rb.z;
        if (Math.abs(rb.z) < 2.2 && r.hitCooldown <= 0) {
          const hitGap = Math.abs(r.player.position.x - rb.gapX) < 2.3;
          const hitSpike = Math.abs(r.player.position.x - rb.spikeX) < 1.9;
          if (hitSpike) { r.hp -= 30; r.speed *= 0.42; r.hitCooldown = 1.0; spawnExplosion(r.player.position, 1.0); window.RRAudio.crash(); flashHud('dmg'); if (onCallout) onCallout('💥 SPIKE STRIP HIT!'); }
          else if (!hitGap) { r.hp -= 26; r.speed *= 0.48; r.hitCooldown = 1.0; spawnExplosion(r.player.position, 0.9); window.RRAudio.crash(); flashHud('dmg'); if (onCallout) onCallout('💥 SMASHED ROADBLOCK!'); }
          else { r.nitro = Math.min(100, r.nitro + 25); window.RRAudio.hit(); if (onCallout) onCallout('🔥 CLEAN EVASION! +25% NITRO'); rb.z = 22; }
        }
        if (rb.z > 20) { rb.active = false; rb.group.visible = false; rb.timer = Math.max(5.5, 13 - r.heatLevel - r.stageId * 0.6); }
      }

      r.sirenT += dt * 11;
      r.traffic.forEach(c => {
        c.position.z += (r.speed - c.userData.speed) * dt;
        if (c.userData.wheels) c.userData.wheels.forEach(w => { w.rotation.x -= c.userData.speed * dt * 0.36; });
        if (c.userData.siren) { c.userData.siren[0].visible = Math.floor(r.sirenT) % 2 === 0; c.userData.siren[1].visible = Math.floor(r.sirenT) % 2 === 1; }
        if (c.userData.isPolice && c.position.z > -75 && c.position.z < -4) {
          c.position.x += Math.sign(r.player.position.x - c.position.x) * dt * (1.8 + r.heatLevel * 0.45);
        }
        const dx = Math.abs(c.position.x - r.player.position.x), dz = Math.abs(c.position.z - r.player.position.z);
        if (dx < 1.68 && dz < 3.7 && r.hitCooldown <= 0) {
          r.hp -= c.userData.isPolice ? 26 : 19; r.speed *= 0.52; r.hitCooldown = 0.85;
          spawnExplosion(r.player.position, 0.85); window.RRAudio.crash(); window.RRAdapter.haptic('heavy'); flashHud('dmg');
        } else if (!c.userData.nearMissed && dz < 3.9 && dx >= 1.68 && dx < 3.2) {
          c.userData.nearMissed = true; r.nearMisses += 1; r.nitro = Math.min(100, r.nitro + 12); window.RRAudio.hit();
          if (onCallout) onCallout(`⚡ NEAR MISS x${r.nearMisses}! +12% NITRO`);
        }
        if (c.position.z > 20) {
          const lanes = [-5.4, -1.8, 1.8, 5.4]; c.position.z = -180 - Math.random() * 90; c.position.x = lanes[Math.floor(Math.random() * 4)]; c.userData.nearMissed = false;
        }
      });

      if (r.boss) {
        r.bossDist += r.bossSpeed * dt;
        r.boss.position.z = Math.max(-105, Math.min(18, -(r.bossDist - r.dist) * 0.52));
        r.boss.position.x = Math.sin(now * 0.0022) * 4.2;
        if (r.boss.userData.flames) r.boss.userData.flames.visible = true;
      }

      drawHighwayRadar(r);
      const kmh = Math.round(r.speed * 3.5), gear = Math.min(6, Math.max(1, Math.ceil(kmh / 46)));
      const rpm = Math.min(8500, 1800 + ((kmh % 46) / 46) * 6200 + (wantBoost ? 900 : 0));
      if (onHudUpdate) {
        onHudUpdate({
          kind: 'race', kmh, gear, rpm: Math.round(rpm), heatLevel: r.heatLevel,
          pct: Math.min(100, Math.round((r.dist / r.goal) * 100)), hpPct: Math.max(0, Math.round((r.hp / r.maxHp) * 100)),
          nitroPct: Math.round(r.nitro), overheated: r.nitroOverheated, timeLeft: Math.max(0, Math.ceil(r.timeLeft)),
          nearMisses: r.nearMisses, bossLead: r.boss ? Math.round(r.dist - r.bossDist) : null, q: qualityLevel,
        });
      }
      if (r.dist >= r.goal) {
        r.finished = true; window.RRAudio.stopEngine();
        const beatBoss = !r.boss || r.dist >= r.bossDist - 8;
        if (onMissionEnd) onMissionEnd({ won: beatBoss, score: Math.round(r.timeLeft * 30 + r.nearMisses * 70), telemetry: getTelemetry(), reason: beatBoss ? null : `${r.cfg.boss_name} beat you to the finish!` });
      } else if (r.hp <= 0 || r.timeLeft <= 0) {
        r.finished = true; window.RRAudio.stopEngine();
        if (r.isEndless) {
          if (onMissionEnd) onMissionEnd({ won: true, endless: true, modeKind: 'endless_race', metricValue: Math.round(r.dist), score: Math.round(r.dist + r.nearMisses * 150), telemetry: getTelemetry() });
        } else {
          if (onMissionEnd) onMissionEnd({ won: false, reason: r.hp <= 0 ? 'Vehicle totaled by pursuit!' : 'Checkpoint timer expired!' });
        }
      }
      renderer.render(scene, camera); return;
    }

    // ---- PROJECT IGI SHOOTING ----
    if (mode === 'sniper' || mode === 'gunner') {
      const s = shoot;
      const effDt = s.slowMo > 0 ? dt * 0.25 : dt;
      if (!s.finished) s.timeLeft -= dt;
      if (s.isGunner) { asphaltSet.map.offset.y -= 2.0 * effDt; asphaltSet.bumpMap.offset.y = asphaltSet.map.offset.y; }

      // Spin watchtower alarm beacons when alarm triggered
      if (s.alarmTriggered) {
        watchtowers.forEach(wt => { if (wt.userData.alarmBeacon) wt.userData.alarmBeacon.visible = Math.floor(now / 180) % 2 === 0; });
      }

      s.inCover = keys.cover;
      camera.position.y += (((s.isGunner ? 2.6 : 5.2) - (s.inCover ? 1.45 : 0)) - camera.position.y) * dt * 10;

      const holdingBreath = keys.breath && s.breathStamina > 5;
      if (holdingBreath) s.breathStamina = Math.max(0, s.breathStamina - dt * 34);
      else s.breathStamina = Math.min(100, s.breathStamina + dt * 18);

      s.swayPhase += dt * (s.scoped ? 1.9 : 1.1);
      const swayAmp = holdingBreath ? 0.001 : (s.scoped ? 0.011 : 0.004);
      camera.rotation.order = 'YXZ';
      camera.rotation.y = s.yaw + Math.sin(s.swayPhase) * swayAmp + (Math.random() - 0.5) * camShake * 0.05;
      camera.rotation.x = s.pitch + Math.cos(s.swayPhase * 1.5) * swayAmp * 0.7 + (Math.random() - 0.5) * camShake * 0.05;
      camera.rotation.z = 0;

      if (weaponView) {
        weaponRecoil = Math.max(0, weaponRecoil - dt * 1.4);
        weaponView.position.z = -0.82 + weaponRecoil;
        weaponView.position.y = -0.36 + (s.inCover ? -0.25 : Math.sin(now * 0.004) * 0.008);
      }

      const w = window.innerWidth, h = window.innerHeight, cx = w / 2, cy = h / 2;
      let bestTarget = null, bestPart = null, bestDist = 32;

      s.targets.forEach(t => {
        if (!t.alive) return;
        if (t.type === 'cctv') {
          t.phase += effDt * t.speed;
          const ang = Math.sin(t.phase) * 0.85;
          t.mesh.userData.headPivot.rotation.y = ang;
          if (!s.inCover && Math.abs(ang) < 0.25 && !s.alarmTriggered) {
            s.alarmPct = Math.min(100, s.alarmPct + dt * 14);
            if (s.alarmPct >= 100) { s.alarmTriggered = true; window.RRAudio.crash(); if (onCallout) onCallout('🚨 ALARM TRIGGERED! HEAVY REINFORCEMENTS!'); }
          }
        } else if (t.type === 'enemy') {
          t.phase += effDt * t.speed;
          t.mesh.position.x = t.baseX + Math.sin(t.phase) * (s.isGunner ? 3.8 : 2.6);
          const ducking = !s.isGunner && Math.sin(t.phase * 1.35) < -0.45;
          t.mesh.position.y = ducking ? -0.95 : 0;

          if (!ducking && !s.finished) {
            t.fireTimer -= effDt;
            const aiming = t.fireTimer < 1.1;
            t.marker.classList.toggle('sniper-warn', aiming);
            if (t.laserLine) t.laserLine.visible = aiming;
            if (t.fireTimer <= 0) {
              t.fireTimer = (t.isCounter ? 2.7 : 3.3) + Math.random() * 1.7;
              spawnTracer(t.mesh.position.clone().add(new THREE.Vector3(0, 1.45, 0)), camera.position.clone().add(new THREE.Vector3((Math.random()-0.5)*1.2, -0.3, -1)), 0xef4444);
              if (!s.inCover) { s.hp -= (t.isCounter ? 15 : (t.isHeavy ? 12 : 9)); camShake = 0.24; flashHud('dmg'); window.RRAudio.crash(); }
              else if (onCallout) onCallout('🛡️ BLOCKED BY COVER!');
            }
          }
        }

        if (t.type === 'enemy' && !s.isGunner) {
          projVec.copy(t.mesh.position); projVec.y += 1.90; projVec.project(camera);
          if (projVec.z < 1) {
            const hd = Math.hypot((projVec.x * 0.5 + 0.5) * w - cx, (-projVec.y * 0.5 + 0.5) * h - cy);
            if (hd < 20) { bestDist = hd; bestTarget = t; bestPart = 'head'; }
          }
        }
        projVec.copy(t.mesh.position);
        projVec.y += t.type === 'cctv' ? 4.4 : (t.type === 'barrel' ? 0.85 : (s.isGunner ? 0.85 : 1.18));
        projVec.project(camera);
        if (projVec.z < 1) {
          const sx = (projVec.x * 0.5 + 0.5) * w, sy = (-projVec.y * 0.5 + 0.5) * h;
          t.marker.style.display = 'flex'; t.marker.style.left = sx + 'px'; t.marker.style.top = sy + 'px';
          const d = Math.hypot(sx - cx, sy - cy);
          if (d < bestDist && bestPart !== 'head') { bestDist = d; bestTarget = t; bestPart = 'body'; }
        } else { t.marker.style.display = 'none'; }
      });

      s.lockedTarget = bestTarget; s.lockedPart = bestPart;
      reticleEl.classList.toggle('locked', !!bestTarget);
      reticleLabel.textContent = bestTarget
        ? (bestPart === 'head' ? '💀 HEADSHOT LOCK' : (bestTarget.type === 'barrel' ? '💥 EXPLOSIVE' : (bestTarget.type === 'cctv' ? '📷 CCTV' : 'ARMOR LOCK')))
        : (s.inCover ? '🛡️ IN COVER' : (holdingBreath ? '🫁 BREATH STEADY' : ''));

      const aliveLeft = s.targets.filter(t => t.type === 'enemy' && t.alive).length;
      if (onHudUpdate) {
        onHudUpdate({
          kind: 'shoot', wave: s.wave, maxWaves: s.maxWaves, aliveLeft, totalKills: s.totalKills, headshots: s.headshots,
          weapon: s.weaponName, ammo: s.reloading ? 'RELOAD...' : `${s.ammo}/${s.maxAmmo}`,
          hpPct: Math.max(0, Math.round((s.hp / s.maxHp) * 100)), alarmPct: Math.round(s.alarmPct),
          inCover: s.inCover, breathPct: Math.round(s.breathStamina), timeLeft: Math.max(0, Math.ceil(s.timeLeft)), q: qualityLevel,
        });
      }
      if (!s.finished && (s.hp <= 0 || s.timeLeft <= 0)) {
        s.finished = true;
        if (s.isEndless) {
          if (onMissionEnd) onMissionEnd({ won: true, endless: true, modeKind: 'endless_siege', metricValue: Math.max(0, s.wave - 1), score: s.totalKills * 120 + s.headshots * 180 + (s.wave - 1) * 400, telemetry: getTelemetry() });
        } else {
          if (onMissionEnd) onMissionEnd({ won: false, reason: s.hp <= 0 ? 'Eliminated by Syndicate gunfire! Use 🛡️ COVER!' : 'Extraction window closed!' });
        }
      }
      renderer.render(scene, camera); return;
    }

    // ---- GTA LIVING OPEN-CITY + 4-PHASE ADVENTURE HEIST ----
    if (mode === 'freeroam') {
      const f = freeroam;
      f.sprayCooldown = Math.max(0, f.sprayCooldown - dt);
      f.skidCd = Math.max(0, f.skidCd - dt);
      if (f.water) f.water.position.y = 0.08 + Math.sin(now * 0.002) * 0.06;

      const activePos = f.onFoot ? f.avatar.position : f.car.position;

      
      // ---- v7.0 HIGH-FANTASY ANIMATIONS, LIVE DAY/NIGHT CYCLE & ARCANE BOOST GATES ----
      if (f.aurora) f.aurora.rotation.z = Math.sin(now * 0.0004) * 0.08;
      if (f.monoliths) {
        f.monoliths.forEach(m => {
          m.mesh.userData.crystal.rotation.y += dt * 0.65;
          m.mesh.userData.crystal.position.y = 26 + Math.sin(now * 0.0018 + m.phase) * 2.2;
          m.mesh.userData.ring1.rotation.z += dt * 0.9;
          m.mesh.userData.ring2.rotation.y -= dt * 1.1;
        });
      }
      if (f.overdriveTimer > 0) f.overdriveTimer = Math.max(0, f.overdriveTimer - dt);
      if (f.boostGates) {
        f.boostGates.forEach(bg => {
          bg.cd = Math.max(0, bg.cd - dt);
          if (!f.onFoot && bg.cd <= 0 && Math.hypot(activePos.x - bg.x, activePos.z - bg.z) < 7.2) {
            bg.cd = 6; f.overdriveTimer = 4.5; f.nitro = 100; f.hp = Math.min(f.maxHp, f.hp + 25);
            f.carSpeed = Math.max(f.carSpeed, 84);
            spawnExplosion(f.car.position, 0.7); window.RRAudio.nitro();
            if (onCallout) onCallout('⚡ ARCANE BOOST GATE! AETHER OVERDRIVE + SHIELD!');
          }
        });
      }
      if (f.autoCycle && !f.heist) {
        f.cycleT = (f.cycleT + dt * 0.022) % 3;
        const cA = [new THREE.Color('#3b1d14'), new THREE.Color('#060b18'), new THREE.Color('#13092b')];
        const idx0 = Math.floor(f.cycleT) % 3, idx1 = (idx0 + 1) % 3, frac = f.cycleT - Math.floor(f.cycleT);
        const skyCol = cA[idx0].clone().lerp(cA[idx1], frac);
        scene.background.copy(skyCol);
        if (scene.fog) scene.fog.color.copy(skyCol);
      }

      // Live Open-World Random Dynamic Events Loop!
      let liveEventLine = null;
      if (!f.heist) {
        if (!f.liveEvent) {
          f.liveEventCooldown -= dt;
          if (f.liveEventCooldown <= 0) {
            f.liveEventCooldown = 35;
            triggerLiveEvent(null);
          }
        } else {
          const ev = f.liveEvent;
          ev.timeLeft -= dt;
          if (f.liveGpsArrow) {
            f.liveGpsArrow.position.set(activePos.x, (f.onFoot ? 3.2 : 4.2) + Math.sin(now * 0.005) * 0.25, activePos.z);
            f.liveGpsArrow.lookAt(ev.objPos.x, f.liveGpsArrow.position.y, ev.objPos.z);
          }
          const dEv = Math.hypot(activePos.x - ev.objPos.x, activePos.z - ev.objPos.z);

          if (ev.kind === 'rift_surge') {
            ev.portal.userData.outer.rotation.z += dt * 1.8;
            ev.portal.userData.inner.rotation.z -= dt * 2.6;
            // Allow car-ramming Rift Guardians too!
            if (!f.onFoot && Math.abs(f.carSpeed) > 16) {
              ev.guards.forEach(g => {
                if (g.alive && g.mesh.position.distanceTo(activePos) < 4.0) {
                  g.alive = false; g.mesh.visible = false; spawnExplosion(g.mesh.position, 0.85); window.RRAudio.hit();
                }
              });
            }
            const left = ev.guards.filter(g => g.alive).length;
            liveEventLine = `🌀 AETHER RIFT (${ev.district.name}): ${left} Guardians • ${Math.round(dEv)}m • ⏱ ${Math.ceil(ev.timeLeft)}s`;
            if (left === 0 && dEv < 10) {
              const distId = ev.district.id;
              spawnExplosion(ev.objPos, 1.5); window.RRAudio.coin();
              clearLiveEvent();
              if (onCallout) onCallout(`🌀 AETHER RIFT SEALED! ${ev.district.name.toUpperCase()} TURF CAPTURED!`);
              if (onWorldEvent) onWorldEvent('live_event', { event_kind: 'rift_surge', district_id: distId });
            }
          } else if (ev.kind === 'vault_convoy') {
            ev.angle += dt * 0.16;
            const cx = Math.cos(ev.angle) * 145, cz = Math.sin(ev.angle) * 145;
            ev.truck.position.set(cx, 0, cz);
            ev.truck.rotation.y = -ev.angle;
            ev.objPos.set(cx, 0, cz);
            if (!f.onFoot && dEv < 5.2 && Math.abs(f.carSpeed) > 14) {
              ev.hp -= 28 * dt * 3;
              f.carSpeed *= 0.65; camShake = 0.28; spawnDriftPuff(cx, 0.5, cz, true); window.RRAudio.crash();
            }
            liveEventLine = `🚛 VAULT CONVOY: Hull ${Math.max(0, Math.round(ev.hp))}% • ${Math.round(dEv)}m • ⏱ ${Math.ceil(ev.timeLeft)}s`;
            if (ev.hp <= 0) {
              spawnExplosion(ev.objPos, 1.6); window.RRAudio.coin();
              clearLiveEvent();
              if (onCallout) onCallout('💰 ARMORED VAULT CONVOY DESTROYED! +800 COINS & +2 CHIPS!');
              if (onWorldEvent) onWorldEvent('live_event', { event_kind: 'vault_convoy', district_id: '' });
            }
          } else if (ev.kind === 'street_drag') {
            liveEventLine = `🏁 STREET DRAG SPRINT (${ev.district.name}): ${Math.round(dEv)}m • ⏱ ${Math.ceil(ev.timeLeft)}s`;
            if (dEv < 14) {
              window.RRAudio.coin();
              clearLiveEvent();
              if (onCallout) onCallout('🏆 LIVE STREET DRAG WON! +500 COINS & +1 CIPHER KEY!');
              if (onWorldEvent) onWorldEvent('live_event', { event_kind: 'street_drag', district_id: '' });
            }
          }

          if (f.liveEvent && ev.timeLeft <= 0) {
            clearLiveEvent();
            if (onCallout) onCallout('⏳ Live World Event expired — watch for the next anomaly!');
          }
        }
      }

      // Move 14 Live AI Civilian Traffic Cars along avenues
      f.civTraffic.forEach(ct => {
        const dPlayer = ct.mesh.position.distanceTo(activePos);
        if (dPlayer > 8.5) {
          if (ct.horiz) { ct.mesh.position.x += ct.dirSign * ct.speed * dt; if (Math.abs(ct.mesh.position.x) > 260) ct.mesh.position.x = -ct.dirSign * 255; }
          else { ct.mesh.position.z += ct.dirSign * ct.speed * dt; if (Math.abs(ct.mesh.position.z) > 260) ct.mesh.position.z = -ct.dirSign * 255; }
        } else if (!f.onFoot && dPlayer < 3.8 && Math.abs(f.carSpeed) > 18) {
          f.carSpeed *= 0.45; window.RRAudio.crash(); camShake = 0.22;
          f.wantedStars = Math.min(5, Math.max(1, f.wantedStars)); f.wantedCoolTimer = 18;
        }
      });

      if (!f.onFoot) {
        const accel = keys.up ? 38 : (keys.down ? -28 : 0);
        const boosting = keys.nitro && f.nitro > 2;
        if (boosting) f.nitro = Math.max(0, f.nitro - dt * 24);
        else f.nitro = Math.min(100, f.nitro + dt * 12);
        if (speedLinesEl) speedLinesEl.classList.toggle('hidden', !boosting);

        const maxSpd = ((f.overdriveTimer > 0 ? 96 : (boosting ? 78 : 54))) * (f.carSpec.stats.speed_mult || 1);
        if (accel !== 0 || boosting) f.carSpeed += (boosting ? 50 : accel) * dt;
        else f.carSpeed *= Math.pow(0.28, dt);
        f.carSpeed = Math.max(-20, Math.min(maxSpd, f.carSpeed));

        const steerDir = (keys.left ? 1 : 0) - (keys.right ? 1 : 0);
        if (Math.abs(f.carSpeed) > 1.2) f.carYaw += steerDir * (keys.drift ? 2.5 : 1.85) * Math.sign(f.carSpeed) * dt;
        const nx = f.car.position.x - Math.sin(f.carYaw) * f.carSpeed * dt;
        const nz = f.car.position.z - Math.cos(f.carYaw) * f.carSpeed * dt;

        let blocked = Math.abs(nx) > 265 || Math.abs(nz) > 265;
        if (!blocked) {
          for (let i = 0; i < f.colliders.length; i++) {
            const c = f.colliders[i];
            if (Math.abs(nx - c.x) < c.hw && Math.abs(nz - c.z) < c.hd) { blocked = true; break; }
          }
        }
        if (!blocked) { f.car.position.x = nx; f.car.position.z = nz; }
        else { f.carSpeed *= -0.35; window.RRAudio.crash(); camShake = 0.2; }

        if (f.carAirborne) {
          f.carVy -= 26 * dt; f.car.position.y += f.carVy * dt;
          if (f.car.position.y <= 0) { f.car.position.y = 0; f.carAirborne = false; f.carVy = 0; camShake = 0.25; window.RRAudio.hit(); }
        }
        f.rampMeshes.forEach(rm => {
          rm.cooldown = Math.max(0, rm.cooldown - dt);
          if (!f.carAirborne && rm.cooldown <= 0 && Math.abs(f.carSpeed) > 28 && f.car.position.distanceTo(rm.mesh.position) < 6.5) {
            f.carAirborne = true; f.carVy = 14.5; rm.cooldown = 5; window.RRAudio.nitro();
            if (onCallout) onCallout(`🚀 STUNT JUMP: ${rm.data.name.toUpperCase()}!`);
            if (onWorldEvent) onWorldEvent('ramp', rm.data);
          }
        });

        f.car.rotation.y = f.carYaw; f.car.rotation.x = f.carAirborne ? f.carVy * 0.035 : 0;
        if (f.car.userData.flames) f.car.userData.flames.visible = boosting;
        if (f.car.userData.wheels) f.car.userData.wheels.forEach(w => { w.rotation.x -= f.carSpeed * dt * 0.35; });
        if (keys.drift && Math.abs(f.carSpeed) > 15) {
          spawnDriftPuff(f.car.position.x, f.car.position.y, f.car.position.z, false);
          if (f.skidCd <= 0) { spawnSkidMark(f.car.position.x, f.car.position.z, f.carYaw); f.skidCd = 0.07; }
        }
        window.RRAudio.setEngineRpm(Math.abs(f.carSpeed) / 55, boosting);

        const camBackX = f.car.position.x + Math.sin(f.carYaw) * 9.8;
        const camBackZ = f.car.position.z + Math.cos(f.carYaw) * 9.8;
        camera.position.lerp(new THREE.Vector3(camBackX, f.car.position.y + 4.4, camBackZ), Math.min(1, dt * 7));
        camera.lookAt(f.car.position.x, f.car.position.y + 1.3, f.car.position.z);
      } else {
        const walkSpd = keys.nitro ? 16.5 : 10.0;
        const turn = (keys.left ? 1 : 0) - (keys.right ? 1 : 0);
        f.footYaw += turn * 2.6 * dt;
        const move = (keys.up ? 1 : 0) - (keys.down ? 1 : 0);
        const fx = f.avatar.position.x - Math.sin(f.footYaw) * move * walkSpd * dt;
        const fz = f.avatar.position.z - Math.cos(f.footYaw) * move * walkSpd * dt;
        if (Math.abs(fx) < 265 && Math.abs(fz) < 265) { f.avatar.position.x = fx; f.avatar.position.z = fz; }
        f.avatar.rotation.y = f.footYaw;
        camera.position.lerp(new THREE.Vector3(f.avatar.position.x + Math.sin(f.footYaw) * 6.0, 3.2, f.avatar.position.z + Math.cos(f.footYaw) * 6.0), Math.min(1, dt * 8));
        camera.lookAt(f.avatar.position.x, 1.4, f.avatar.position.z);
      }

      // Active Street Guards shoot back when you get close OR get rammed by your car!
      f.streetGuards.forEach(sg => {
        if (!sg.alive) return;
        sg.phase += dt * 1.4;
        sg.mesh.position.x = sg.baseX + Math.sin(sg.phase) * 2.2;
        const dToPlayer = sg.mesh.position.distanceTo(activePos);
        if (!f.onFoot && dToPlayer < 3.4 && Math.abs(f.carSpeed) > 14) {
          sg.hp = 0; sg.alive = false; sg.mesh.visible = false;
          spawnExplosion(sg.mesh.position, 0.9);
          window.RRAudio.hit(); camShake = 0.2;
          if (!f.heist) { f.wantedStars = Math.min(5, Math.max(f.wantedStars + 1, 1)); f.wantedCoolTimer = 20; }
          if (onCallout) onCallout('💥 VEHICULAR TAKEDOWN!');
          return;
        }
        if (dToPlayer < 36) {
          sg.mesh.rotation.y = Math.atan2(activePos.x - sg.mesh.position.x, activePos.z - sg.mesh.position.z);
          sg.fireTimer -= dt;
          if (sg.fireTimer <= 0) {
            sg.fireTimer = (sg.isHeavy ? 1.8 : 2.5) + Math.random() * 1.2;
            spawnTracer(sg.mesh.position.clone().add(new THREE.Vector3(0, 1.4, 0)), activePos.clone().add(new THREE.Vector3(0, 1.2, 0)), 0xef4444);
            const hitDmg = f.onFoot ? (sg.isHeavy ? 14 : 9) : 5;
            f.hp = Math.max(0, f.hp - hitDmg); flashHud('dmg'); window.RRAudio.crash();
          }
        }
      });

      // ---- 4-PHASE ADVENTURE HEIST STATE MACHINE ----
      let heistObjectiveLine = null;
      if (f.heist && !f.heist.finished) {
        const hs = f.heist;
        hs.timeLeft -= dt;

        // Position floating 3D GPS chevron above player pointing at current objective!
        hs.gpsArrow.position.set(activePos.x, (f.onFoot ? 3.2 : 4.2) + Math.sin(now * 0.005) * 0.25, activePos.z);
        hs.gpsArrow.lookAt(hs.objPos.x, hs.gpsArrow.position.y, hs.objPos.z);

        const distObj = Math.hypot(activePos.x - hs.objPos.x, activePos.z - hs.objPos.z);
        const hackedCnt = hs.terminals.filter(t => t.hacked).length;
        const guardsLeft = f.streetGuards.filter(g => g.alive).length;

        if (hs.phase === 'DRIVE_TO_TARGET') {
          heistObjectiveLine = `PHASE 1/4: Drive to ${hs.data.target_name} (${Math.round(distObj)}m)`;
          if (distObj < 32) {
            hs.phase = 'INFILTRATE_AND_HACK';
            if (onCallout) onCallout(`🎯 ARRIVED! EXIT CAR, CLEAR GUARDS & HACK ${hs.terminals.length} TERMINALS!`);
          }
        } else if (hs.phase === 'INFILTRATE_AND_HACK') {
          // Point GPS arrow to next unhacked terminal
          const nextTerm = hs.terminals.find(t => !t.hacked);
          if (nextTerm) hs.objPos.set(nextTerm.data.x, 0, nextTerm.data.z);

          let hackingNote = '';
          hs.terminals.forEach(t => {
            if (t.hacked) return;
            t.mesh.userData.halo.rotation.z += dt * 1.5;
            const dT = Math.hypot(activePos.x - t.data.x, activePos.z - t.data.z);
            if (f.onFoot && dT < 5.0) {
              t.progress += dt;
              const pct = Math.min(100, Math.round((t.progress / t.data.hack_sec) * 100));
              hackingNote = ` — 💻 HACKING ${t.data.label}: ${pct}%`;
              if (t.progress >= t.data.hack_sec) {
                t.hacked = true;
                t.mesh.userData.screenMat.color.setHex(0x10b981);
                t.mesh.userData.halo.material.color.setHex(0x10b981);
                t.mesh.userData.beam.visible = false;
                window.RRAudio.coin();
                if (onCallout) onCallout(`✅ HACKED: ${t.data.label.toUpperCase()}!`);
              }
            }
          });
          heistObjectiveLine = `PHASE 2/4: Terminals ${hackedCnt}/${hs.terminals.length} • Guards ${guardsLeft}${hackingNote}`;
          if (hackedCnt >= hs.terminals.length && guardsLeft <= Math.floor(hs.data.guards_count * 0.25)) {
            hs.phase = 'ESCAPE_SPRAY';
            hs.objPos.set(90, 0, 55); // Chacha's Spray & Pay
            f.wantedStars = hs.data.escape_stars || 3; f.wantedCoolTimer = 45;
            window.RRAudio.crash();
            if (onCallout) onCallout(`🚨 ${'★'.repeat(f.wantedStars)} HEAT! GET IN CAR & HIT CHACHA SPRAY & PAY!`);
          }
        } else if (hs.phase === 'ESCAPE_SPRAY') {
          heistObjectiveLine = `PHASE 3/4: Escape ${'★'.repeat(f.wantedStars)} Heat at Chacha's Spray & Pay (${Math.round(distObj)}m)`;
          if (f.wantedStars === 0) {
            hs.phase = 'RETURN_SAFEHOUSE';
            hs.objPos.set(0, 0, 0); // Kiran's Safe House
            if (onCallout) onCallout('🎨 HEAT WIPED! RETURN TO KIRAN SAFE HOUSE TO COLLECT LOOT!');
          }
        } else if (hs.phase === 'RETURN_SAFEHOUSE') {
          heistObjectiveLine = `PHASE 4/4: Return to Kiran's Safe House (${Math.round(distObj)}m)`;
          if (distObj < 16) {
            hs.finished = true;
            window.RRAudio.stopEngine(); window.RRAudio.coin();
            const elapsedSec = Math.round((performance.now() - hs.startedAt) / 1000);
            if (onMissionEnd) onMissionEnd({ won: true, heist: hs.data, elapsedSec, telemetry: getTelemetry() });
          }
        }

        if ((f.hp <= 0 || hs.timeLeft <= 0) && !hs.finished) {
          hs.finished = true; window.RRAudio.stopEngine();
          if (onMissionEnd) onMissionEnd({ won: false, heist: hs.data, reason: f.hp <= 0 ? 'Wasted / Busted during Adventure Heist!' : 'Heist extraction timer expired!' });
        }
      }

      // District Checks (Chacha Spray & Pay, Kiran Garage Repair, Restricted Citadel)
      let nearestDist = 999, nearestName = f.curDistrict;
      (f.cityData.districts || []).forEach(d => {
        const dist = Math.hypot(activePos.x - d.x, activePos.z - d.z);
        if (dist < nearestDist) { nearestDist = dist; nearestName = d.name; }
        if (dist < 12) {
          if (d.type === 'spray' && f.wantedStars > 0 && f.sprayCooldown <= 0) {
            f.wantedStars = 0; f.hp = f.maxHp; f.sprayCooldown = 8; window.RRAudio.coin();
            if (onCallout) onCallout('🎨 CHACHA SPRAY & PAY: WANTED CLEARED & 100% REPAIRED!');
          } else if (d.type === 'garage' && f.hp < f.maxHp) {
            f.hp = f.maxHp; window.RRAudio.coin();
            if (onCallout) onCallout('🔧 KIRAN GARAGE: 100% HULL REPAIRED!');
          } else if (d.type === 'restricted' && !f.heist && f.wantedStars < 3) {
            f.wantedStars = 3; f.wantedCoolTimer = 25; window.RRAudio.crash();
            if (onCallout) onCallout('🚨 RESTRICTED CITADEL! ★★★ POLICE PURSUIT!');
          }
        }
      });
      if (nearestName !== f.curDistrict && nearestDist < 55) {
        f.curDistrict = nearestName;
        if (!f.heist && onCallout) onCallout(`📍 ENTERED: ${nearestName.toUpperCase()}`);
      }

      f.stashMeshes.forEach(s => {
        if (s.collected) return;
        s.mesh.rotation.y += dt * 2.2; s.mesh.position.y = 1.4 + Math.sin(now * 0.004 + s.data.x) * 0.35;
        if (Math.hypot(activePos.x - s.data.x, activePos.z - s.data.z) < 4.5) {
          s.collected = true; s.mesh.visible = false; f.stashesFound += 1; window.RRAudio.coin();
          if (onCallout) onCallout(`💰 STASH LOOTED (${f.stashesFound}/12): ${s.data.name}!`);
          if (onWorldEvent) onWorldEvent('stash', s.data);
        }
      });

      // Police Cruiser Pursuit AI
      f.sirenT += dt * 10;
      if (f.wantedStars > 0 && !(f.heist && f.heist.phase === 'ESCAPE_SPRAY')) {
        f.wantedCoolTimer -= dt;
        if (f.wantedCoolTimer <= 0) { f.wantedStars = Math.max(0, f.wantedStars - 1); f.wantedCoolTimer = 14; }
      }
      f.policeUnits.forEach(p => {
        if (p.mesh.userData.siren) {
          const fl = f.wantedStars > 0;
          p.mesh.userData.siren[0].visible = fl && Math.floor(f.sirenT) % 2 === 0;
          p.mesh.userData.siren[1].visible = fl && Math.floor(f.sirenT) % 2 === 1;
        }
        const dx = activePos.x - p.mesh.position.x, dz = activePos.z - p.mesh.position.z;
        const dist = Math.hypot(dx, dz);
        if (f.wantedStars > 0 && dist < 210) {
          p.yaw = Math.atan2(-dx, -dz);
          const chaseSpd = 26 + f.wantedStars * 5.0;
          p.mesh.position.x += (dx / Math.max(1, dist)) * chaseSpd * dt;
          p.mesh.position.z += (dz / Math.max(1, dist)) * chaseSpd * dt;
          p.mesh.rotation.y = p.yaw;
          if (dist < 3.8) {
            f.hp = Math.max(0, f.hp - dt * 20); f.wantedCoolTimer = 20; flashHud('dmg');
            if (f.hp <= 0 && !f.heist) {
              f.hp = f.maxHp; f.wantedStars = 0; f.onFoot = false; f.avatar.visible = false;
              f.car.position.set(0, 0, 12); f.carSpeed = 0;
              if (onCallout) onCallout('🚔 BUSTED! RESPAWNED AT KIRAN GARAGE!');
            }
          }
        } else {
          p.patrolAngle += dt * 0.25;
          p.mesh.position.x += Math.cos(p.patrolAngle) * 12 * dt;
          p.mesh.position.z += Math.sin(p.patrolAngle) * 12 * dt;
          p.mesh.rotation.y = -p.patrolAngle;
          if (dist < 4.2 && !f.onFoot && Math.abs(f.carSpeed) > 16) {
            f.wantedStars = Math.min(5, f.wantedStars + 1); f.wantedCoolTimer = 20; window.RRAudio.crash();
            if (onCallout) onCallout(`🚔 HIT PATROL CAR! WANTED ${'★'.repeat(f.wantedStars)}`);
          }
        }
      });

      if (rainPoints && rainPoints.visible) {
        const arr = rainPoints.geometry.attributes.position.array;
        for (let i = 0; i < arr.length; i += 3) {
          arr[i + 1] -= 28 * dt;
          if (arr[i + 1] < 0) { arr[i] = activePos.x + (Math.random() - 0.5) * 38; arr[i + 1] = 19; arr[i + 2] = activePos.z + (Math.random() - 0.5) * 38; }
        }
        rainPoints.geometry.attributes.position.needsUpdate = true;
      }

      drawGtaCityMinimap(f);
      if (onHudUpdate) {
        onHudUpdate({
          kind: 'freeroam', kmh: f.onFoot ? 0 : Math.abs(Math.round(f.carSpeed * 3.5)),
          onFoot: f.onFoot, district: f.curDistrict, hpPct: Math.max(0, Math.round((f.hp / f.maxHp) * 100)),
          nitroPct: Math.round(f.nitro), wantedStars: f.wantedStars,
          stashesFound: f.stashesFound, stashesTotal: f.stashMeshes.length,
          heistObjective: heistObjectiveLine || liveEventLine,
          heistTimeLeft: f.heist ? Math.max(0, Math.ceil(f.heist.timeLeft)) : null,
          q: qualityLevel,
        });
      }
      renderer.render(scene, camera);
    }
  }
  requestAnimationFrame(tick);

  window.addEventListener('resize', () => {
    camera.aspect = window.innerWidth / window.innerHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(window.innerWidth, window.innerHeight);
  });

  return {
    enterGarage, setCarVisual, setGraphicsPreset, toggleNightVision, setControlSettings: opts => { if (opts && typeof opts.aimSens === 'number') aimSensMult = opts.aimSens; if (opts && typeof opts.invertY === 'boolean') invertY = opts.invertY; },
    startRace, startShoot, startFreeRoam,
    fireShot, toggleScope, reloadWeapon, setPaused,
    toggleFreeRoamVehicle, teleportFreeRoamDistrict, triggerLiveEvent, toggleDayNightCycle,
    setKey: (k, v) => { if (v && !keys[k]) noteInput(); keys[k] = v; },
    stopMission: () => enterGarage(carColorHex, carModelType),
  };
})();
