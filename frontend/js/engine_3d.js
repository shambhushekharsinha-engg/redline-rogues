window.RREngine3D = (() => {
  const wrap = document.getElementById('canvas-wrap');
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(window.innerWidth, window.innerHeight);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.12;
  wrap.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(62, window.innerWidth / window.innerHeight, 0.1, 360);

  let mode = 'garage';
  let paused = false;
  let lastT = performance.now();
  let carColorHex = '#e11d48';
  let carModelType = 'coupe';
  let onMissionEnd = null;
  let onHudUpdate = null;
  let onCallout = null;

  let qualityLevel = 3;
  let fpsAccum = 0, fpsFrames = 0;

  let worldGroup = new THREE.Group();
  scene.add(worldGroup);
  scene.add(camera);

  let garageCar = null;
  let garageOrbitYaw = 0.4;
  let rainPoints = null;
  let explosions = [];
  let driftParticles = [];
  let tracers = [];
  let muzzleLight = null;
  let lightningTimer = 4.5, lightningFlash = 0;
  let camShake = 0;
  let weaponView = null;
  let weaponRecoil = 0;
  const radarCanvas = document.getElementById('mini-radar');
  const radarCtx = radarCanvas ? radarCanvas.getContext('2d') : null;
  let telemetry = { startedAt: 0, lastInputAt: 0, inputCount: 0, intervals: [] };
  function resetTelemetry() {
    telemetry = { startedAt: performance.now(), lastInputAt: 0, inputCount: 0, intervals: [] };
  }
  function noteInput() {
    const now = performance.now();
    telemetry.inputCount += 1;
    if (telemetry.lastInputAt > 0 && telemetry.intervals.length < 40) {
      telemetry.intervals.push(Math.round(now - telemetry.lastInputAt));
    }
    telemetry.lastInputAt = now;
  }
  function getTelemetry() {
    return {
      input_count: telemetry.inputCount,
      input_intervals_ms: telemetry.intervals,
      client_elapsed_sec: Number(((performance.now() - telemetry.startedAt) / 1000).toFixed(2)),
    };
  }
  function buildWeaponViewmodel(weaponId) {
    const g = new THREE.Group();
    const gunMat = new THREE.MeshStandardMaterial({ color: 0x1e293b, metalness: 0.85, roughness: 0.25 });
    const accentMat = new THREE.MeshBasicMaterial({ color: weaponId === 'longshot_mk4' ? 0xa855f7 : (weaponId === 'vortex_carbine' ? 0xf59e0b : 0x38bdf8) });
    const receiver = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.18, 0.72), gunMat);
    const barrel = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.04, weaponId === 'longshot_mk4' ? 0.95 : 0.62, 10), gunMat);
    barrel.rotation.x = Math.PI / 2; barrel.position.set(0, 0.04, -0.58);
    const rail = new THREE.Mesh(new THREE.BoxGeometry(0.07, 0.05, 0.36), accentMat);
    rail.position.set(0, 0.12, -0.1);
    const muzzle = new THREE.Mesh(new THREE.ConeGeometry(0.11, 0.32, 6), new THREE.MeshBasicMaterial({ color: 0xfef08a, transparent: true, opacity: 0.95 }));
    muzzle.rotation.x = -Math.PI / 2; muzzle.position.set(0, 0.04, -1.05);
    muzzle.visible = false;
    g.add(receiver, barrel, rail, muzzle);
    g.userData.muzzle = muzzle;
    g.position.set(0.42, -0.36, -0.82);
    return g;
  }
  function drawMiniRadar(r) {
    if (!radarCtx || !radarCanvas) return;
    const W = radarCanvas.width, H = radarCanvas.height;
    radarCtx.clearRect(0, 0, W, H);
    radarCtx.fillStyle = 'rgba(8,14,26,0.82)';
    radarCtx.fillRect(0, 0, W, H);
    radarCtx.strokeStyle = 'rgba(148,163,184,0.28)';
    radarCtx.lineWidth = 1;
    for (let lx = W * 0.25; lx < W; lx += W * 0.25) {
      radarCtx.beginPath(); radarCtx.moveTo(lx, 0); radarCtx.lineTo(lx, H); radarCtx.stroke();
    }
    const mapX = x => ((x + 7.5) / 15) * W;
    const mapY = z => H - 18 + (z / 110) * (H - 22);
    // Traffic & police
    r.traffic.forEach(c => {
      if (c.position.z < -110 || c.position.z > 16) return;
      radarCtx.fillStyle = c.userData.isPolice ? '#38bdf8' : '#94a3b8';
      radarCtx.fillRect(mapX(c.position.x) - 3, mapY(c.position.z) - 4, 6, 8);
    });
    if (r.boss) {
      radarCtx.fillStyle = '#ef4444';
      radarCtx.beginPath(); radarCtx.arc(mapX(r.boss.position.x), Math.max(8, Math.min(H - 8, mapY(r.boss.position.z))), 5, 0, Math.PI * 2); radarCtx.fill();
    }
    // Player green chevron
    const px = mapX(r.player.position.x), py = H - 18;
    radarCtx.fillStyle = '#10b981';
    radarCtx.beginPath(); radarCtx.moveTo(px, py - 6); radarCtx.lineTo(px - 5, py + 5); radarCtx.lineTo(px + 5, py + 5); radarCtx.closePath(); radarCtx.fill();
  }

  let race = {};
  const keys = { left: false, right: false, nitro: false, drift: false };
  let shoot = {};

  const markerLayer = document.getElementById('marker-layer');
  const reticleEl = document.getElementById('reticle');
  const reticleLabel = document.getElementById('reticle-label');
  const scopeVig = document.getElementById('scope-vignette');
  const hitFlash = document.getElementById('hit-flash');
  const speedLinesEl = document.getElementById('speed-lines');
  const pauseOverlay = document.getElementById('pause-overlay');

  // ================= PROCEDURAL HIGH-DETAIL TEXTURES =================
  function makeAsphaltTex() {
    const c = document.createElement('canvas');
    c.width = 512; c.height = 512;
    const g = c.getContext('2d');
    g.fillStyle = '#151b26'; g.fillRect(0, 0, 512, 512);
    // Subtle dark tire wear grooves per lane
    [82, 198, 314, 430].forEach(lx => {
      const gr = g.createLinearGradient(lx - 34, 0, lx + 34, 0);
      gr.addColorStop(0, 'rgba(0,0,0,0)');
      gr.addColorStop(0.5, 'rgba(5,8,14,0.34)');
      gr.addColorStop(1, 'rgba(0,0,0,0)');
      g.fillStyle = gr; g.fillRect(lx - 34, 0, 68, 512);
    });
    // Aggregate road grain + wet specular flecks
    for (let i = 0; i < 3200; i++) {
      g.fillStyle = Math.random() > 0.55 ? 'rgba(148,163,184,0.055)' : 'rgba(0,0,0,0.16)';
      g.fillRect(Math.random() * 512, Math.random() * 512, 2, 5);
    }
    // Red & white motorsport safety curbs along edges
    for (let y = 0; y < 512; y += 64) {
      g.fillStyle = (y / 64) % 2 === 0 ? '#e11d48' : '#e2e8f0';
      g.fillRect(0, y, 16, 64);
      g.fillRect(496, y, 16, 64);
    }
    // Crisp lane dividers & double amber centerline
    g.fillStyle = 'rgba(241,245,249,0.85)';
    for (let y = 0; y < 512; y += 64) {
      g.fillRect(136, y, 6, 36);
      g.fillRect(370, y, 6, 36);
    }
    g.fillStyle = '#f59e0b';
    g.fillRect(250, 0, 4, 512);
    g.fillRect(258, 0, 4, 512);
    const tex = new THREE.CanvasTexture(c);
    tex.wrapS = THREE.RepeatWrapping; tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(1, 24);
    return tex;
  }

  function makeBuildingTex(tint = '#1e293b', winWarm = '#fbbf24', winCool = '#38bdf8') {
    const c = document.createElement('canvas');
    c.width = 128; c.height = 256;
    const g = c.getContext('2d');
    g.fillStyle = tint; g.fillRect(0, 0, 128, 256);
    // Horizontal concrete floor slabs
    g.fillStyle = 'rgba(0,0,0,0.32)';
    for (let y = 0; y < 256; y += 16) g.fillRect(0, y, 128, 3);
    // Randomly illuminated realistic office/apartment windows
    for (let row = 0; row < 15; row++) {
      for (let col = 0; col < 6; col++) {
        const r = Math.random();
        if (r > 0.68) g.fillStyle = winWarm;
        else if (r > 0.48) g.fillStyle = winCool;
        else g.fillStyle = '#0f172a';
        g.fillRect(10 + col * 19, 6 + row * 16, 12, 8);
      }
    }
    const tex = new THREE.CanvasTexture(c);
    tex.wrapS = THREE.RepeatWrapping; tex.wrapT = THREE.RepeatWrapping;
    return tex;
  }

  function makeGantrySignTex(label) {
    const c = document.createElement('canvas');
    c.width = 512; c.height = 96;
    const g = c.getContext('2d');
    g.fillStyle = '#065f46'; g.fillRect(0, 0, 512, 96);
    g.strokeStyle = '#e2e8f0'; g.lineWidth = 6; g.strokeRect(5, 5, 502, 86);
    g.fillStyle = '#ffffff'; g.font = 'bold 34px sans-serif'; g.textAlign = 'center';
    g.fillText(label, 256, 60);
    return new THREE.CanvasTexture(c);
  }

  function makeContainerTex(baseCol = '#991b1b') {
    const c = document.createElement('canvas');
    c.width = 128; c.height = 64;
    const g = c.getContext('2d');
    g.fillStyle = baseCol; g.fillRect(0, 0, 128, 64);
    for (let x = 0; x < 128; x += 8) {
      g.fillStyle = 'rgba(0,0,0,0.22)'; g.fillRect(x, 0, 3, 64);
      g.fillStyle = 'rgba(255,255,255,0.08)'; g.fillRect(x + 3, 0, 2, 64);
    }
    return new THREE.CanvasTexture(c);
  }

  function makeSkyBackdrop(biome) {
    const pal = {
      harbor_night: ['#050814', '#0f1c38', '#1e293b', 0xfef08a],
      coastal_highway: ['#071020', '#162847', '#334155', 0xfde68a],
      neon_city: ['#0a061c', '#231347', '#4c1d95', 0xf472b6],
      harbor_dusk: ['#1a0d22', '#7c2d12', '#ea580c', 0xfbbf24],
      mountain_fog: ['#111827', '#334155', '#475569', 0xe2e8f0],
    }[biome] || ['#060b18', '#13223f', '#1e293b', 0xfef08a];

    const c = document.createElement('canvas');
    c.width = 512; c.height = 256;
    const g = c.getContext('2d');
    const gr = g.createLinearGradient(0, 0, 0, 256);
    gr.addColorStop(0, pal[0]); gr.addColorStop(0.58, pal[1]); gr.addColorStop(1, pal[2]);
    g.fillStyle = gr; g.fillRect(0, 0, 512, 256);
    // Crisp stars in upper half
    if (biome !== 'mountain_fog') {
      g.fillStyle = 'rgba(255,255,255,0.65)';
      for (let i = 0; i < 90; i++) g.fillRect(Math.random() * 512, Math.random() * 115, 1.5, 1.5);
    }
    // Distant horizon skyline silhouette painted onto sky dome
    g.fillStyle = '#070b14';
    for (let x = 0; x < 512; x += 18) {
      const bh = 16 + ((x * 37) % 44);
      g.fillRect(x, 210 - bh, 15, bh + 50);
    }
    const tex = new THREE.CanvasTexture(c);
    const dome = new THREE.Mesh(
      new THREE.SphereGeometry(240, 20, 14),
      new THREE.MeshBasicMaterial({ map: tex, side: THREE.BackSide, fog: false })
    );
    worldGroup.add(dome);

    // Glowing moon or low sunset orb
    const orb = new THREE.Mesh(
      new THREE.CircleGeometry(14, 24),
      new THREE.MeshBasicMaterial({ color: pal[3], fog: false })
    );
    orb.position.set(28, 52, -195);
    worldGroup.add(orb);
  }

  const asphaltTex = makeAsphaltTex();
  const bldTexList = [
    makeBuildingTex('#1a2335', '#fbbf24', '#38bdf8'),
    makeBuildingTex('#1e293b', '#f59e0b', '#a855f7'),
    makeBuildingTex('#162032', '#fef08a', '#22d3ee'),
  ];
  const signTexList = [
    makeGantrySignTex('HARBOR PIER 14  ▲'),
    makeGantrySignTex('MONSOON EXPWY  >>>'),
    makeGantrySignTex('NEON TUNNEL 9  ▲'),
    makeGantrySignTex('SYNDICATE RING  ⚡'),
  ];
  const containerMats = [
    new THREE.MeshStandardMaterial({ map: makeContainerTex('#991b1b'), roughness: 0.65 }),
    new THREE.MeshStandardMaterial({ map: makeContainerTex('#1e3a8a'), roughness: 0.65 }),
    new THREE.MeshStandardMaterial({ map: makeContainerTex('#065f46'), roughness: 0.65 }),
    new THREE.MeshStandardMaterial({ map: makeContainerTex('#92400e'), roughness: 0.65 }),
  ];

  // ================= SCULPTED 3D VEHICLES (4 MODELS + LIGHT CONES + SPIN) =================
  function buildCar(colorHex, modelType = 'coupe', isPolice = false, isPlayer = false) {
    const g = new THREE.Group();
    const col = new THREE.Color(colorHex);
    const bodyMat = new THREE.MeshStandardMaterial({ color: col, roughness: modelType === 'hypercar' ? 0.14 : 0.24, metalness: 0.78 });
    const trimMat = new THREE.MeshStandardMaterial({ color: 0x0b1120, roughness: 0.4, metalness: 0.6 });
    const glassMat = new THREE.MeshStandardMaterial({ color: 0x1e3a5f, emissive: 0x0c4a6e, emissiveIntensity: 0.35, roughness: 0.08, metalness: 0.92 });
    const wheelMat = new THREE.MeshStandardMaterial({ color: 0x0f172a, roughness: 0.88 });
    const rimMat = new THREE.MeshStandardMaterial({ color: 0xf1f5f9, metalness: 0.94, roughness: 0.15 });
    const caliperMat = new THREE.MeshBasicMaterial({ color: 0xef4444 });

    const isSuv = modelType === 'suv';
    const isHyper = modelType === 'hypercar';
    const isInter = modelType === 'interceptor';

    const w = isHyper ? 2.18 : (isInter ? 2.06 : 1.92);
    const h = isSuv ? 0.72 : (isHyper ? 0.34 : 0.46);
    const l = isHyper ? 4.55 : 4.25;

    // Lower splitter & aerodynamic side skirts
    const skirt = new THREE.Mesh(new THREE.BoxGeometry(w + 0.08, 0.14, l + 0.12), trimMat);
    skirt.position.y = 0.28; g.add(skirt);

    // Main sculpted chassis
    const chassis = new THREE.Mesh(new THREE.BoxGeometry(w, h, l), bodyMat);
    chassis.position.y = isSuv ? 0.68 : (isHyper ? 0.46 : 0.56);
    g.add(chassis);

    // Sloped front nose hood
    const hood = new THREE.Mesh(new THREE.BoxGeometry(w * 0.92, isHyper ? 0.16 : 0.22, 1.55), bodyMat);
    hood.position.set(0, isSuv ? 1.02 : (isHyper ? 0.62 : 0.80), -1.16);
    hood.rotation.x = isSuv ? 0.04 : 0.12;
    g.add(hood);

    // Rear diffuser
    const diff = new THREE.Mesh(new THREE.BoxGeometry(w * 0.84, 0.2, 0.25), trimMat);
    diff.position.set(0, 0.34, l / 2 + 0.04); g.add(diff);

    if (isInter) {
      [-0.42, 0.42].forEach(x => {
        const scoop = new THREE.Mesh(new THREE.BoxGeometry(0.32, 0.12, 0.78), trimMat);
        scoop.position.set(x, 0.94, -1.08); g.add(scoop);
      });
    }
    if (isSuv) {
      const bullbar = new THREE.Mesh(new THREE.BoxGeometry(1.75, 0.42, 0.24), trimMat);
      bullbar.position.set(0, 0.68, -2.26); g.add(bullbar);
      const rack = new THREE.Mesh(new THREE.BoxGeometry(1.45, 0.12, 1.9), trimMat);
      rack.position.set(0, 1.66, 0.2); g.add(rack);
    }

    // Greenhouse cabin + roof
    const cabin = new THREE.Mesh(new THREE.BoxGeometry(w * 0.78, isSuv ? 0.6 : (isHyper ? 0.34 : 0.46), isSuv ? 2.45 : 1.82), glassMat);
    cabin.position.set(0, isSuv ? 1.24 : (isHyper ? 0.76 : 0.99), 0.22);
    g.add(cabin);
    const roof = new THREE.Mesh(new THREE.BoxGeometry(w * 0.73, 0.08, isSuv ? 2.25 : 1.44), bodyMat);
    roof.position.set(0, isSuv ? 1.55 : (isHyper ? 0.95 : 1.24), 0.25);
    g.add(roof);

    // GT Wing with twin struts
    if (!isSuv) {
      const wing = new THREE.Mesh(new THREE.BoxGeometry(w * 1.02, 0.08, isHyper ? 0.46 : 0.34), trimMat);
      wing.position.set(0, isHyper ? 0.96 : 1.12, l / 2 - 0.16);
      g.add(wing);
      [-0.6, 0.6].forEach(sx => {
        const strut = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.26, 0.22), trimMat);
        strut.position.set(sx, isHyper ? 0.80 : 0.96, l / 2 - 0.22); g.add(strut);
      });
    }

    // Full-width glowing LED tail-light bar + sharp headlights
    const hlMat = new THREE.MeshBasicMaterial({ color: isHyper ? 0x38bdf8 : 0xfef08a });
    const tlMat = new THREE.MeshBasicMaterial({ color: 0xff1e42 });
    const tailRibbon = new THREE.Mesh(new THREE.BoxGeometry(w * 0.88, 0.11, 0.08), tlMat);
    tailRibbon.position.set(0, isSuv ? 0.82 : 0.64, l / 2 + 0.03);
    g.add(tailRibbon);
    [-0.66, 0.66].forEach(x => {
      const hl = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.13, 0.08), hlMat);
      hl.position.set(x, isSuv ? 0.78 : 0.58, -l / 2 - 0.02); g.add(hl);
    });

    // Volumetric translucent headlight cones on wet asphalt (Player car)
    if (isPlayer) {
      const beamMat = new THREE.MeshBasicMaterial({ color: 0xfef9c3, transparent: true, opacity: 0.13, depthWrite: false, side: THREE.DoubleSide });
      [-0.65, 0.65].forEach(x => {
        const beam = new THREE.Mesh(new THREE.PlaneGeometry(1.7, 11), beamMat);
        beam.rotation.x = -Math.PI / 2;
        beam.position.set(x * 1.15, 0.04, -l / 2 - 5.4);
        g.add(beam);
      });
      // Subtle underglow strip
      const glow = new THREE.Mesh(
        new THREE.PlaneGeometry(w * 1.18, l * 1.05),
        new THREE.MeshBasicMaterial({ color: col, transparent: true, opacity: 0.22, depthWrite: false, side: THREE.DoubleSide })
      );
      glow.rotation.x = -Math.PI / 2; glow.position.y = 0.03;
      g.add(glow);
      g.userData.underglow = glow;
    }

    // Twin layered Nitro exhaust flames
    const flameOuter = new THREE.MeshBasicMaterial({ color: isHyper ? 0xa855f7 : 0x38bdf8, transparent: true, opacity: 0.88 });
    const flameCore = new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.95 });
    const flames = new THREE.Group();
    [-0.48, 0.48].forEach(x => {
      const fl = new THREE.Mesh(new THREE.ConeGeometry(0.17, 1.35, 7), flameOuter);
      fl.rotation.x = Math.PI / 2; fl.position.set(x, 0.35, l / 2 + 0.68);
      const fc = new THREE.Mesh(new THREE.ConeGeometry(0.08, 0.78, 6), flameCore);
      fc.rotation.x = Math.PI / 2; fc.position.set(x, 0.35, l / 2 + 0.42);
      flames.add(fl, fc);
    });
    flames.visible = false;
    g.add(flames);
    g.userData.flames = flames;

    if (isPolice) {
      const barR = new THREE.Mesh(new THREE.BoxGeometry(0.58, 0.16, 0.24), new THREE.MeshBasicMaterial({ color: 0xef4444 }));
      const barB = new THREE.Mesh(new THREE.BoxGeometry(0.58, 0.16, 0.24), new THREE.MeshBasicMaterial({ color: 0x3b82f6 }));
      barR.position.set(-0.32, 1.38, 0.15); barB.position.set(0.32, 1.38, 0.15);
      g.add(barR, barB);
      g.userData.siren = [barR, barB];
    }

    // Spinning Wheels with Rims & Red Brake Calipers
    const r = isSuv ? 0.46 : 0.38;
    const wheelGeo = new THREE.CylinderGeometry(r, r, 0.3, 16);
    wheelGeo.rotateZ(Math.PI / 2);
    const wx = w / 2 + 0.03;
    const wheels = [];
    [[-wx, r, -1.32], [wx, r, -1.32], [-wx, r, 1.32], [wx, r, 1.32]].forEach(([x, y, z]) => {
      const wh = new THREE.Mesh(wheelGeo, wheelMat);
      wh.position.set(x, y, z);
      const hub = new THREE.Mesh(new THREE.CylinderGeometry(r * 0.56, r * 0.56, 0.32, 8).rotateZ(Math.PI / 2), rimMat);
      const spoke = new THREE.Mesh(new THREE.BoxGeometry(0.33, r * 0.9, 0.09), caliperMat);
      wh.add(hub, spoke);
      g.add(wh);
      wheels.push(wh);
    });
    g.userData.wheels = wheels;
    return g;
  }

  // ================= VFX SYSTEMS (RAIN, EXPLOSIONS, DRIFT SMOKE, TRACERS) =================
  function spawnRain(heavy = false) {
    const count = qualityLevel >= 3 ? (heavy ? 420 : 250) : (qualityLevel === 2 ? 120 : 0);
    if (!count) return null;
    const geo = new THREE.BufferGeometry();
    const pos = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      pos[i * 3] = (Math.random() - 0.5) * 32;
      pos[i * 3 + 1] = Math.random() * 18;
      pos[i * 3 + 2] = -Math.random() * 48 + 8;
    }
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    const pts = new THREE.Points(geo, new THREE.PointsMaterial({ color: 0xbae6fd, size: heavy ? 0.19 : 0.13, transparent: true, opacity: 0.7 }));
    worldGroup.add(pts);
    return pts;
  }

  function spawnExplosion(pos, scale = 1.0) {
    camShake = Math.max(camShake, 0.32 * scale);
    const count = qualityLevel >= 2 ? 16 : 6;
    const parts = [];
    for (let i = 0; i < count; i++) {
      const m = new THREE.Mesh(
        new THREE.BoxGeometry(0.32 * scale, 0.32 * scale, 0.32 * scale),
        new THREE.MeshBasicMaterial({ color: i % 3 === 0 ? 0xf97316 : (i % 3 === 1 ? 0xfef08a : 0xef4444) })
      );
      m.position.copy(pos);
      const vel = new THREE.Vector3((Math.random() - 0.5) * 16, 4.5 + Math.random() * 10, (Math.random() - 0.5) * 16);
      worldGroup.add(m);
      parts.push({ mesh: m, vel });
    }
    const ring = new THREE.Mesh(
      new THREE.RingGeometry(0.45, 0.9, 24),
      new THREE.MeshBasicMaterial({ color: 0xfb923c, side: THREE.DoubleSide, transparent: true, opacity: 0.92 })
    );
    ring.rotation.x = -Math.PI / 2; ring.position.set(pos.x, 0.16, pos.z);
    worldGroup.add(ring);
    explosions.push({ parts, ring, age: 0, maxAge: 0.68 });
  }

  function spawnDriftPuff(x, z, spark = false) {
    if (qualityLevel < 2 || driftParticles.length > 36) return;
    const m = new THREE.Mesh(
      new THREE.BoxGeometry(spark ? 0.14 : 0.36, spark ? 0.14 : 0.24, spark ? 0.14 : 0.36),
      new THREE.MeshBasicMaterial({ color: spark ? 0xfbbf24 : 0xcbd5e1, transparent: true, opacity: spark ? 0.95 : 0.42 })
    );
    m.position.set(x + (Math.random() - 0.5) * 0.4, 0.22, z + 1.5);
    worldGroup.add(m);
    driftParticles.push({ mesh: m, age: 0, maxAge: spark ? 0.28 : 0.42, vy: spark ? 3.5 : 1.1 });
  }

  function spawnTracer(fromPos, toPos) {
    const geo = new THREE.BufferGeometry().setFromPoints([fromPos.clone(), toPos.clone()]);
    const line = new THREE.Line(geo, new THREE.LineBasicMaterial({ color: 0xfef08a, transparent: true, opacity: 0.95 }));
    worldGroup.add(line);
    tracers.push({ line, age: 0, maxAge: 0.14 });
    if (muzzleLight) { muzzleLight.intensity = 3.5; setTimeout(() => { if (muzzleLight) muzzleLight.intensity = 0; }, 60); }
  }

  function updateVfx(dt) {
    for (let i = explosions.length - 1; i >= 0; i--) {
      const ex = explosions[i]; ex.age += dt;
      const t = ex.age / ex.maxAge;
      ex.parts.forEach(p => { p.vel.y -= 20 * dt; p.mesh.position.addScaledVector(p.vel, dt); p.mesh.scale.setScalar(Math.max(0.01, 1 - t)); });
      ex.ring.scale.setScalar(1 + t * 10); ex.ring.material.opacity = Math.max(0, 1 - t);
      if (ex.age >= ex.maxAge) { ex.parts.forEach(p => worldGroup.remove(p.mesh)); worldGroup.remove(ex.ring); explosions.splice(i, 1); }
    }
    for (let i = driftParticles.length - 1; i >= 0; i--) {
      const dp = driftParticles[i]; dp.age += dt;
      dp.mesh.position.y += dp.vy * dt; dp.mesh.position.z += 18 * dt;
      dp.mesh.scale.multiplyScalar(1 + dt * 2.2);
      dp.mesh.material.opacity = Math.max(0, 0.45 * (1 - dp.age / dp.maxAge));
      if (dp.age >= dp.maxAge) { worldGroup.remove(dp.mesh); driftParticles.splice(i, 1); }
    }
    for (let i = tracers.length - 1; i >= 0; i--) {
      const tr = tracers[i]; tr.age += dt;
      tr.line.material.opacity = Math.max(0, 1 - tr.age / tr.maxAge);
      if (tr.age >= tr.maxAge) { worldGroup.remove(tr.line); tracers.splice(i, 1); }
    }
    camShake = Math.max(0, camShake - dt * 1.4);
  }

  function clearWorld() {
    window.RRAudio.stopEngine();
    scene.remove(worldGroup);
    worldGroup = new THREE.Group();
    scene.add(worldGroup);
    if (weaponView) { camera.remove(weaponView); weaponView = null; }
    rainPoints = null; explosions = []; driftParticles = []; tracers = []; muzzleLight = null;
    markerLayer.innerHTML = '';
    scopeVig.classList.add('hidden');
    if (speedLinesEl) speedLinesEl.classList.add('hidden');
    if (pauseOverlay) pauseOverlay.classList.add('hidden');
    paused = false;
  }

  // ================= INTERACTIVE 3D GARAGE SHOWROOM =================
  function enterGarage(colorHex, modelType) {
    carColorHex = colorHex || carColorHex;
    carModelType = modelType || carModelType;
    mode = 'garage';
    clearWorld();
    scene.background = new THREE.Color(0x070b14);
    scene.fog = new THREE.Fog(0x070b14, 14, 38);

    worldGroup.add(new THREE.AmbientLight(0x94a3b8, 0.72));
    const keyL = new THREE.DirectionalLight(0xfff1d0, 1.45); keyL.position.set(5, 10, 6); worldGroup.add(keyL);
    const rimL = new THREE.PointLight(0xe11d48, 2.2, 20); rimL.position.set(-4.5, 3.5, -4); worldGroup.add(rimL);
    const rimB = new THREE.PointLight(0x38bdf8, 2.0, 20); rimB.position.set(4.5, 3.5, 4); worldGroup.add(rimB);

    // Showroom floor + glowing studio lightbar + hex turntable
    const floor = new THREE.Mesh(new THREE.CircleGeometry(18, 36), new THREE.MeshStandardMaterial({ color: 0x0f172a, roughness: 0.25, metalness: 0.65 }));
    floor.rotation.x = -Math.PI / 2; worldGroup.add(floor);
    const grid = new THREE.GridHelper(24, 24, 0x334155, 0x1e293b);
    grid.position.y = 0.01; worldGroup.add(grid);

    const ring = new THREE.Mesh(new THREE.RingGeometry(2.85, 3.16, 6), new THREE.MeshBasicMaterial({ color: 0xf59e0b, side: THREE.DoubleSide }));
    ring.rotation.x = -Math.PI / 2; ring.position.y = 0.03; worldGroup.add(ring);

    // Overhead glowing studio light strips
    [-2.4, 2.4].forEach(lx => {
      const bar = new THREE.Mesh(new THREE.BoxGeometry(0.2, 0.08, 6.2), new THREE.MeshBasicMaterial({ color: 0xe2e8f0 }));
      bar.position.set(lx, 5.0, 0); worldGroup.add(bar);
    });

    garageCar = buildCar(carColorHex, carModelType, false, true);
    worldGroup.add(garageCar);

    camera.fov = 50; camera.updateProjectionMatrix();
    camera.position.set(0, 2.45, 6.6);
    camera.lookAt(0, 0.78, 0);
  }

  function setCarVisual(hex, modelType) {
    if (hex) carColorHex = hex;
    if (modelType) carModelType = modelType;
    if (mode === 'garage') enterGarage(carColorHex, carModelType);
  }

  // ================= 3D RACING & BOSS SHOWDOWN =================
  function startRace(cfg, garageStats, carSpec, flags, mutator, jugaadActive, callbacks) {
    mode = cfg.boss_name ? 'boss_race' : 'race';
    onMissionEnd = callbacks.onEnd;
    onHudUpdate = callbacks.onHud;
    onCallout = callbacks.onCallout;
    clearWorld();

    const biome = cfg.biome || 'harbor_night';
    const skyMap = { harbor_night: 0x070d1c, coastal_highway: 0x0d1729, neon_city: 0x110b29, mountain_fog: 0x1e293b, harbor_dusk: 0x2c1420 };
    const baseSky = skyMap[biome] || 0x09111f;
    scene.background = new THREE.Color(baseSky);
    scene.fog = new THREE.Fog(baseSky, biome === 'mountain_fog' ? 22 : 42, biome === 'mountain_fog' ? 92 : 175);
    makeSkyBackdrop(biome);

    worldGroup.add(new THREE.AmbientLight(0xcbd5e1, 0.85));
    const sun = new THREE.DirectionalLight(0xffedd5, 1.3); sun.position.set(14, 28, 12); worldGroup.add(sun);

    const road = new THREE.Mesh(
      new THREE.PlaneGeometry(16, 440),
      new THREE.MeshStandardMaterial({ map: asphaltTex, roughness: (cfg.weather === 'rain' || cfg.weather === 'storm') ? 0.16 : 0.62, metalness: 0.34 })
    );
    road.rotation.x = -Math.PI / 2; road.position.z = -170;
    worldGroup.add(road);

    // Concrete Highway Jersey Barriers
    const barrierMat = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.75 });
    [-8.35, 8.35].forEach(bx => {
      const wall = new THREE.Mesh(new THREE.BoxGeometry(0.6, 1.15, 440), barrierMat);
      wall.position.set(bx, 0.58, -170); worldGroup.add(wall);
    });

    // Lit City Buildings, Streetlamps & Overhead Highway Gantry Bridges
    const props = [];
    const poleMat = new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.6 });
    const lampMat = new THREE.MeshBasicMaterial({ color: 0xfef08a });
    const beaconMat = new THREE.MeshBasicMaterial({ color: 0xef4444 });
    for (let i = 0; i < 34; i++) {
      const z = -i * 12;
      [-12.2, 12.2].forEach((side, sIdx) => {
        const h = 9 + ((i * 7 + sIdx * 5) % 18);
        const bw = 5.4 + (i % 3) * 1.1;
        const bMat = new THREE.MeshStandardMaterial({ map: bldTexList[(i + sIdx) % bldTexList.length], roughness: 0.65 });
        const b = new THREE.Mesh(new THREE.BoxGeometry(bw, h, 6.2), bMat);
        b.position.set(side + (side < 0 ? -2.2 : 2.2), h / 2, z);
        if (h > 18) {
          const beacon = new THREE.Mesh(new THREE.SphereGeometry(0.28, 6, 6), beaconMat);
          beacon.position.y = h / 2 + 0.4; b.add(beacon);
        }
        worldGroup.add(b); props.push(b);

        if (i % 2 === 0) {
          const pole = new THREE.Mesh(new THREE.BoxGeometry(0.18, 6.0, 0.18), poleMat);
          pole.position.set(side * 0.72, 3.0, z);
          const arm = new THREE.Mesh(new THREE.BoxGeometry(1.4, 0.12, 0.16), poleMat);
          arm.position.set(side < 0 ? 0.65 : -0.65, 2.95, 0);
          const bulb = new THREE.Mesh(new THREE.BoxGeometry(0.85, 0.14, 0.34), lampMat);
          bulb.position.set(side < 0 ? 1.0 : -1.0, 2.86, 0);
          pole.add(arm, bulb); worldGroup.add(pole); props.push(pole);
        }
      });

      // Overhead Highway Gantry Bridge every 8 segments
      if (i % 8 === 4) {
        const gantry = new THREE.Group();
        const beam = new THREE.Mesh(new THREE.BoxGeometry(18.2, 0.55, 0.65), poleMat);
        beam.position.y = 7.4;
        const pL = new THREE.Mesh(new THREE.BoxGeometry(0.45, 7.4, 0.45), poleMat); pL.position.set(-8.8, 3.7, 0);
        const pR = new THREE.Mesh(new THREE.BoxGeometry(0.45, 7.4, 0.45), poleMat); pR.position.set(8.8, 3.7, 0);
        const sign = new THREE.Mesh(new THREE.BoxGeometry(8.6, 1.65, 0.18), new THREE.MeshBasicMaterial({ map: signTexList[(i >> 3) % signTexList.length] }));
        sign.position.set(0, 7.5, 0.42);
        gantry.add(beam, pL, pR, sign);
        gantry.position.z = z;
        worldGroup.add(gantry); props.push(gantry);
      }
    }

    if (cfg.weather === 'rain' || cfg.weather === 'storm') {
      rainPoints = spawnRain(cfg.weather === 'storm');
      // Glossy wet puddles along the asphalt reflecting city glow
      const puddleMat = new THREE.MeshStandardMaterial({ color: 0x38bdf8, roughness: 0.05, metalness: 0.95, transparent: true, opacity: 0.22 });
      for (let p = 0; p < 14; p++) {
        const pud = new THREE.Mesh(new THREE.CircleGeometry(1.4 + Math.random() * 1.4, 14), puddleMat);
        pud.rotation.x = -Math.PI / 2;
        pud.position.set((Math.random() - 0.5) * 11, 0.025, -p * 28 - 10);
        worldGroup.add(pud); props.push(pud);
      }
    }
    if (biome === 'neon_city') {
      // Glowing Cyber-Metro Neon Tunnel Arches
      for (let a = 0; a < 10; a++) {
        const archCol = a % 2 === 0 ? 0xa855f7 : 0x38bdf8;
        const arch = new THREE.Mesh(new THREE.TorusGeometry(9.6, 0.22, 8, 22, Math.PI), new THREE.MeshBasicMaterial({ color: archCol }));
        arch.position.set(0, 0.4, -a * 40 - 18);
        worldGroup.add(arch); props.push(arch);
      }
    } else if (biome === 'mountain_fog') {
      // Rocky Alpine Crags flanking the highway
      const rockMat = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.95 });
      for (let m = 0; m < 16; m++) {
        [-18, 18].forEach(sx => {
          const peak = new THREE.Mesh(new THREE.ConeGeometry(8 + (m % 4) * 2, 18 + (m % 5) * 4, 6), rockMat);
          peak.position.set(sx + (sx < 0 ? -3 : 3), 8, -m * 26);
          worldGroup.add(peak); props.push(peak);
        });
      }
    }
    resetTelemetry();

    const player = buildCar(carColorHex, carSpec.model_type || 'coupe', false, true);
    worldGroup.add(player);

    const trafficFactor = (flags.clean_exit_9 || flags.bridge_traps_off || flags.clean_toll_lane || flags.drones_hacked) ? 0.75 : 1.0;
    const trafficCount = Math.max(4, Math.round((cfg.traffic || 8) * trafficFactor));
    const traffic = [];
    const lanes = [-5.4, -1.8, 1.8, 5.4];
    const tColors = [0x64748b, 0x475569, 0x0f766e, 0xd97706, 0x334155];
    for (let i = 0; i < trafficCount; i++) {
      const isPol = i < (cfg.police || 1);
      const mType = isPol ? 'interceptor' : (i % 3 === 0 ? 'suv' : 'coupe');
      const c = buildCar(isPol ? '#1e293b' : tColors[i % tColors.length], mType, isPol, false);
      c.position.set(lanes[i % 4], 0, -30 - i * 24 - Math.random() * 12);
      c.userData.speed = isPol ? 28 : 18 + Math.random() * 10;
      c.userData.nearMissed = false; c.userData.isPolice = isPol;
      worldGroup.add(c); traffic.push(c);
    }

    let boss = null;
    if (cfg.boss_name) {
      boss = buildCar(cfg.boss_color || 0xef4444, 'hypercar', false, false);
      boss.position.set(1.8, 0, -26);
      worldGroup.add(boss);
    }

    const engBonus = (1 + ((garageStats.engine_lv || 1) - 1) * 0.06) * (carSpec.stats.speed_mult || 1);
    const armorBase = 100 + ((garageStats.armor_lv || 1) - 1) * 18 + (carSpec.stats.armor_bonus || 0);
    const maxHp = Math.round(armorBase * (mutator && mutator.effect === 'extra_armor' ? 1.25 : 1) * (jugaadActive ? 1.3 : 1));
    const bossSlow = (flags.rocky_nerfed || flags.sabotaged_viper || flags.sabotaged_rao) ? 0.88 : 1.0;

    race = {
      cfg, baseSky, player, traffic, props, boss,
      dist: 0, goal: cfg.distance || 1600,
      timeLeft: (cfg.time_limit || 55) + (jugaadActive ? 10 : 0),
      hp: maxHp, maxHp,
      nitro: (flags.scout_drift || flags.wax_shield || flags.train_intercept) ? 100 : 65,
      nitroDisabled: !!cfg.nitro_disabled,
      nitroRegen: (7 + ((garageStats.nitro_lv || 1) - 1) * 1.4) * (carSpec.stats.nitro_mult || 1) * (mutator && mutator.effect === 'fast_nitro' ? 1.25 : 1),
      driftMult: (carSpec.stats.drift_mult || 1) * (1 + ((garageStats.tires_lv || 1) - 1) * 0.04),
      speed: 36 * engBonus, baseSpeed: 54 * (cfg.speed_mult || 1.0) * engBonus,
      bossDist: 45, bossSpeed: 52 * (cfg.speed_mult || 1.0) * bossSlow,
      nearMisses: 0, hitCooldown: 0, finished: false, sirenT: 0, camRoll: 0,
    };
    camera.fov = 64; camera.updateProjectionMatrix();
    window.RRAudio.startEngine();
  }

  // ================= 3D TACTICAL SHOOTING (SNIPER & GUNNER + TRACERS + LASERS) =================
  function startShoot(cfg, garageStats, weaponSpec, flags, mutator, jugaadActive, callbacks) {
    mode = cfg.web_mode === 'gunner' ? 'gunner' : 'sniper';
    onMissionEnd = callbacks.onEnd;
    onHudUpdate = callbacks.onHud;
    onCallout = callbacks.onCallout;
    clearWorld();

    const isGunner = mode === 'gunner';
    const biome = cfg.biome || 'harbor_night';
    scene.background = new THREE.Color(isGunner ? 0x091122 : 0x0e1525);
    scene.fog = new THREE.Fog(isGunner ? 0x091122 : 0x0e1525, 24, 130);
    makeSkyBackdrop(biome);

    worldGroup.add(new THREE.AmbientLight(0xcbd5e1, 0.9));
    const dir = new THREE.DirectionalLight(0xffedd5, 1.2); dir.position.set(10, 24, 12); worldGroup.add(dir);
    muzzleLight = new THREE.PointLight(0xfef08a, 0, 26);
    muzzleLight.position.set(0, isGunner ? 2.4 : 5.0, 1.2);
    worldGroup.add(muzzleLight);

    const ground = new THREE.Mesh(
      new THREE.PlaneGeometry(110, 170),
      new THREE.MeshStandardMaterial({ map: isGunner ? asphaltTex : null, color: isGunner ? 0xffffff : 0x172030, roughness: 0.6 })
    );
    ground.rotation.x = -Math.PI / 2; ground.position.set(0, 0, -45);
    worldGroup.add(ground);

    // Ribbed Harbor Shipping Containers for authentic tactical cover
    for (let i = 0; i < 8; i++) {
      const c = new THREE.Mesh(new THREE.BoxGeometry(3.8, 2.3, 2.3), containerMats[i % containerMats.length]);
      c.position.set(-14 + i * 4.2, 1.15, -24 - (i % 3) * 11);
      worldGroup.add(c);
    }

    const targets = [];
    const totalTargets = cfg.targets || 6;
    const totalBarrels = (cfg.barrels || 3) + ((mutator && mutator.effect === 'extra_barrels') ? 2 : 0);

    for (let i = 0; i < totalTargets; i++) {
      let mesh;
      if (isGunner) {
        mesh = buildCar(i % 2 === 0 ? '#1e293b' : '#7f1d1d', 'suv', false, false);
        mesh.scale.set(0.75, 0.75, 0.75);
      } else {
        mesh = new THREE.Group();
        const torso = new THREE.Mesh(new THREE.BoxGeometry(0.76, 1.05, 0.45), new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.7 }));
        torso.position.y = 1.0;
        const vest = new THREE.Mesh(new THREE.BoxGeometry(0.82, 0.65, 0.5), new THREE.MeshStandardMaterial({ color: 0xef4444, roughness: 0.5 }));
        vest.position.y = 1.08;
        const head = new THREE.Mesh(new THREE.SphereGeometry(0.3, 10, 10), new THREE.MeshStandardMaterial({ color: 0x1e293b }));
        head.position.y = 1.76;
        const visor = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.14, 0.14), new THREE.MeshBasicMaterial({ color: 0x38bdf8 }));
        visor.position.set(0, 1.78, 0.24);
        mesh.add(torso, vest, head, visor);
      }
      const laneX = -13 + (i % 5) * 6.4 + (Math.random() - 0.5) * 2.0;
      const z = -22 - Math.floor(i / 5) * 14 - Math.random() * 8;
      mesh.position.set(laneX, 0, z);
      worldGroup.add(mesh);

      // Red 3D laser beam for Counter-Snipers
      let laserLine = null;
      const isCounter = !isGunner && !!cfg.counter_snipers && i % 3 === 0;
      if (isCounter) {
        const lGeo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 1.6, 0), new THREE.Vector3(0, 4.8, 28)]);
        laserLine = new THREE.Line(lGeo, new THREE.LineBasicMaterial({ color: 0xef4444, transparent: true, opacity: 0.75 }));
        laserLine.visible = false;
        mesh.add(laserLine);
      }

      const mk = document.createElement('div');
      mk.className = 'target-marker guard';
      mk.innerHTML = `<span>${isCounter ? '🎯' : '◈'}</span><div class="t-hp"><div style="width:100%"></div></div>`;
      markerLayer.appendChild(mk);

      const maxHp = isGunner ? 2 : 1;
      targets.push({
        type: 'enemy', mesh, marker: mk, laserLine, alive: true, hp: maxHp, maxHp,
        baseX: laneX, phase: Math.random() * 6.28,
        speed: (cfg.enemy_speed || 1.0) * (1.2 + Math.random() * 0.7),
        isCounter, charge: Math.random() * 2.5,
      });
    }

    for (let i = 0; i < totalBarrels; i++) {
      const b = new THREE.Mesh(
        new THREE.CylinderGeometry(0.65, 0.65, 1.55, 14),
        new THREE.MeshStandardMaterial({ color: 0xdc2626, emissive: 0x7f1d1d, roughness: 0.35 })
      );
      const band = new THREE.Mesh(new THREE.CylinderGeometry(0.68, 0.68, 0.25, 14), new THREE.MeshBasicMaterial({ color: 0xfbbf24 }));
      b.add(band);
      b.position.set(-10 + i * 6.2 + (Math.random() - 0.5) * 1.8, 0.8, -24 - (i % 2) * 11);
      worldGroup.add(b);
      const mk = document.createElement('div');
      mk.className = 'target-marker barrel'; mk.innerHTML = '<span>💥</span>';
      markerLayer.appendChild(mk);
      targets.push({ type: 'barrel', mesh: b, marker: mk, alive: true, hp: 1, maxHp: 1 });
    }

    const extraTime = ((flags.clean_hotwire || flags.scout_snipers) ? 10 : 0) + (jugaadActive ? 10 : 0);
    const scopeBonus = (garageStats.scope_lv || 1) - 1;
    const wStats = weaponSpec.stats;
    const maxHp = Math.round((100 + ((garageStats.armor_lv || 1) - 1) * 15) * (jugaadActive ? 1.3 : 1));

    shoot = {
      cfg, targets, isGunner, weaponName: weaponSpec.name, wStats,
      yaw: 0, pitch: -0.06, scoped: false,
      ammo: wStats.mag_size + Math.min(4, scopeBonus), maxAmmo: wStats.mag_size + Math.min(4, scopeBonus),
      reloading: false, hp: maxHp, maxHp,
      timeLeft: (cfg.time_limit || 48) + extraTime,
      kills: 0, totalEnemies: totalTargets, lockedTarget: null, slowMo: 0, finished: false,
    };

    camera.position.set(0, isGunner ? 2.6 : 5.2, 2);
    camera.fov = 58; camera.updateProjectionMatrix();
    weaponView = buildWeaponViewmodel(weaponSpec.weapon_id);
    camera.add(weaponView);
    resetTelemetry();
  }

  function flashHud(cls) {
    hitFlash.classList.remove('hit', 'dmg');
    void hitFlash.offsetWidth;
    hitFlash.classList.add(cls);
    setTimeout(() => hitFlash.classList.remove(cls), 140);
  }

  function toggleScope() {
    if (mode !== 'sniper' && mode !== 'gunner') return;
    shoot.scoped = !shoot.scoped;
    camera.fov = shoot.scoped ? (shoot.wStats.scope_fov || 24) : 58;
    camera.updateProjectionMatrix();
    scopeVig.classList.toggle('hidden', !shoot.scoped);
    if (weaponView) weaponView.visible = !shoot.scoped;
    noteInput();
    window.RRAudio.click();
  }

  function reloadWeapon() {
    if ((mode !== 'sniper' && mode !== 'gunner') || shoot.reloading || shoot.ammo === shoot.maxAmmo) return;
    shoot.reloading = true;
    window.RRAudio.reload();
    setTimeout(() => { if (shoot) { shoot.ammo = shoot.maxAmmo; shoot.reloading = false; } }, shoot.wStats.reload_ms || 850);
  }

  function fireShot() {
    if ((mode !== 'sniper' && mode !== 'gunner') || paused || shoot.finished || shoot.reloading) return;
    if (shoot.ammo <= 0) { reloadWeapon(); return; }
    noteInput();
    shoot.ammo -= 1;
    shoot.pitch += 0.018;
    weaponRecoil = 0.22;
    if (weaponView && weaponView.userData.muzzle) {
      weaponView.userData.muzzle.visible = true;
      setTimeout(() => { if (weaponView && weaponView.userData.muzzle) weaponView.userData.muzzle.visible = false; }, 65);
    }
    camShake = Math.max(camShake, 0.12);
    window.RRAudio.shot((shoot.wStats.damage || 1) >= 2);
    window.RRAdapter.haptic('medium');

    const hit = shoot.lockedTarget;
    const muzzleOrigin = camera.position.clone().add(new THREE.Vector3(0.35, -0.35, -0.8));
    if (hit && hit.alive) {
      spawnTracer(muzzleOrigin, hit.mesh.position.clone().add(new THREE.Vector3(0, 1.1, 0)));
      if (hit.type === 'barrel') {
        hit.alive = false; hit.mesh.visible = false; hit.marker.style.display = 'none';
        spawnExplosion(hit.mesh.position, 1.6);
        window.RRAudio.boom(); window.RRAdapter.haptic('heavy'); flashHud('hit');
        let blastKills = 0;
        shoot.targets.forEach(t => {
          if (t.type === 'enemy' && t.alive && t.mesh.position.distanceTo(hit.mesh.position) < 9.8) {
            t.hp = 0; t.alive = false; t.mesh.visible = false; t.marker.style.display = 'none';
            spawnExplosion(t.mesh.position, 0.85); shoot.kills += 1; blastKills += 1;
          }
        });
        if (onCallout && blastKills > 0) onCallout(`💥 BARREL BLAST! +${blastKills} KO!`);
      } else {
        hit.hp -= (shoot.wStats.damage || 1);
        window.RRAudio.hit(); flashHud('hit');
        if (hit.hp <= 0) {
          hit.alive = false; hit.mesh.visible = false; hit.marker.style.display = 'none';
          spawnExplosion(hit.mesh.position, 0.78); shoot.kills += 1;
        } else {
          const bar = hit.marker.querySelector('.t-hp > div');
          if (bar) bar.style.width = Math.round((hit.hp / hit.maxHp) * 100) + '%';
        }
      }
      if (shoot.kills >= shoot.totalEnemies && !shoot.finished) {
        shoot.finished = true; shoot.slowMo = 0.6;
        if (onCallout) onCallout('🎯 ALL TARGETS NEUTRALIZED!');
        setTimeout(() => { if (onMissionEnd) onMissionEnd({ won: true, score: Math.round(shoot.timeLeft * 25 + shoot.kills * 120), telemetry: getTelemetry() }); }, 650);
      }
    } else {
      const forward = new THREE.Vector3(0, 0, -45).applyEuler(camera.rotation).add(camera.position);
      spawnTracer(muzzleOrigin, forward);
    }
    if (shoot.ammo === 0) reloadWeapon();
  }

  // Pointer controls: Garage Orbit + Sniper/Gunner Aim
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
    lastX = e.clientX; lastY = e.clientY;
    dragDist += Math.hypot(dx, dy);
    if (mode === 'garage') {
      garageOrbitYaw += dx * 0.01;
    } else if (mode === 'sniper' || mode === 'gunner') {
      const sens = shoot.scoped ? 0.0013 : 0.0032;
      shoot.yaw = Math.max(-0.85, Math.min(0.85, shoot.yaw - dx * sens));
      shoot.pitch = Math.max(-0.42, Math.min(0.28, shoot.pitch - dy * sens));
    }
  });
  window.addEventListener('pointerup', e => {
    if (dragId !== e.pointerId) return;
    dragId = null;
    if (!paused && (mode === 'sniper' || mode === 'gunner') && dragDist < 10) fireShot();
  });

  window.addEventListener('keydown', e => {
    if (e.code === 'ArrowLeft' || e.code === 'KeyA') { if (!keys.left) noteInput(); keys.left = true; }
    if (e.code === 'ArrowRight' || e.code === 'KeyD') { if (!keys.right) noteInput(); keys.right = true; }
    if (e.code === 'Space') {
      if (mode === 'sniper' || mode === 'gunner') { e.preventDefault(); fireShot(); }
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
    if (e.code === 'Space') keys.nitro = false;
    if (e.code === 'ShiftLeft' || e.code === 'ShiftRight') keys.drift = false;
  });
  renderer.domElement.addEventListener('contextmenu', e => {
    if (mode === 'sniper' || mode === 'gunner') { e.preventDefault(); toggleScope(); }
  });

  function setPaused(val) {
    if (mode === 'garage') return;
    paused = val;
    if (paused) window.RRAudio.stopEngine();
    else if (mode === 'race' || mode === 'boss_race') window.RRAudio.startEngine();
    if (pauseOverlay) pauseOverlay.classList.toggle('hidden', !paused);
  }

  document.addEventListener('visibilitychange', () => { if (document.hidden && mode !== 'garage') setPaused(true); });
  window.addEventListener('blur', () => { if (mode !== 'garage') setPaused(true); });

  const projVec = new THREE.Vector3();
  function tick(now) {
    requestAnimationFrame(tick);
    let dt = Math.min(0.05, (now - lastT) / 1000);
    lastT = now;
    if (paused) return;

    fpsAccum += dt; fpsFrames += 1;
    if (fpsAccum >= 1.5) {
      const fps = fpsFrames / fpsAccum;
      if (fps < 36 && qualityLevel > 1) { qualityLevel -= 1; if (rainPoints && qualityLevel === 1) rainPoints.visible = false; }
      fpsAccum = 0; fpsFrames = 0;
    }

    updateVfx(dt);

    if (mode === 'garage' && garageCar) {
      if (dragId === null) garageOrbitYaw += dt * 0.42;
      garageCar.rotation.y = garageOrbitYaw;
      renderer.render(scene, camera);
      return;
    }

    if ((mode === 'race' || mode === 'boss_race') && !race.finished) {
      const r = race;
      r.timeLeft -= dt;
      r.hitCooldown = Math.max(0, r.hitCooldown - dt);
      const boosting = keys.nitro && !r.nitroDisabled && r.nitro > 2;
      if (boosting) r.nitro = Math.max(0, r.nitro - dt * 27);
      else r.nitro = Math.min(100, r.nitro + dt * r.nitroRegen);

      if (speedLinesEl) speedLinesEl.classList.toggle('hidden', !boosting);

      const targetSpeed = r.baseSpeed * (boosting ? 1.5 : (keys.drift ? 0.93 : 1.0));
      r.speed += (targetSpeed - r.speed) * Math.min(1, dt * 4);
      r.dist += r.speed * dt;
      window.RRAudio.setEngineRpm(r.speed / 58, boosting);

      const steerRate = (keys.drift ? 11.8 : 8.4) * r.driftMult;
      const dir = (keys.right ? 1 : 0) - (keys.left ? 1 : 0);
      r.player.position.x = Math.max(-6.4, Math.min(6.4, r.player.position.x + dir * steerRate * dt));
      r.player.rotation.y = -dir * (keys.drift ? 0.26 : 0.12);
      r.player.rotation.z = -dir * 0.055;
      if (r.player.userData.flames) {
        r.player.userData.flames.visible = boosting;
        if (boosting) r.player.userData.flames.scale.z = 0.85 + Math.random() * 0.45;
      }
      if (r.player.userData.wheels) r.player.userData.wheels.forEach(w => { w.rotation.x -= r.speed * dt * 0.35; });
      if (keys.drift && dir !== 0) spawnDriftPuff(r.player.position.x, r.player.position.z, false);
      if (Math.abs(r.player.position.x) > 6.25) spawnDriftPuff(r.player.position.x, r.player.position.z, true);

      const targetFov = boosting ? 80 : 64;
      camera.fov += (targetFov - camera.fov) * dt * 6;
      camera.updateProjectionMatrix();
      const sx = (Math.random() - 0.5) * camShake;
      const sy = (Math.random() - 0.5) * camShake;
      camera.position.set(r.player.position.x * 0.62 + sx, 3.45 + sy, 7.6);
      camera.lookAt(r.player.position.x * 0.5, 1.1, -18);
      r.camRoll += (-dir * 0.036 - r.camRoll) * dt * 6;
      camera.rotation.z = r.camRoll;

      asphaltTex.offset.y -= r.speed * dt * 0.045;
      r.props.forEach(p => { p.position.z += r.speed * dt; if (p.position.z > 16) p.position.z -= 408; });

      if (rainPoints && rainPoints.visible) {
        const arr = rainPoints.geometry.attributes.position.array;
        for (let i = 0; i < arr.length; i += 3) {
          arr[i + 1] -= 28 * dt; arr[i + 2] += r.speed * dt * 0.55;
          if (arr[i + 1] < 0) arr[i + 1] = 17;
          if (arr[i + 2] > 10) arr[i + 2] = -40;
        }
        rainPoints.geometry.attributes.position.needsUpdate = true;
      }
      if (r.cfg.weather === 'storm') {
        lightningTimer -= dt;
        if (lightningTimer <= 0) { lightningTimer = 5 + Math.random() * 6; lightningFlash = 0.22; window.RRAudio.thunder(); }
        if (lightningFlash > 0) { lightningFlash -= dt; scene.background.setHex(lightningFlash > 0.1 ? 0x384b68 : r.baseSky); }
      }

      r.sirenT += dt * 10;
      r.traffic.forEach(c => {
        c.position.z += (r.speed - c.userData.speed) * dt;
        if (c.userData.wheels) c.userData.wheels.forEach(w => { w.rotation.x -= c.userData.speed * dt * 0.35; });
        if (c.userData.siren) {
          c.userData.siren[0].visible = Math.floor(r.sirenT) % 2 === 0;
          c.userData.siren[1].visible = Math.floor(r.sirenT) % 2 === 1;
        }
        const dx = Math.abs(c.position.x - r.player.position.x);
        const dz = Math.abs(c.position.z - r.player.position.z);
        if (dx < 1.65 && dz < 3.6 && r.hitCooldown <= 0) {
          r.hp -= c.userData.isPolice ? 22 : 16;
          r.speed *= 0.58; r.hitCooldown = 0.85;
          spawnExplosion(r.player.position, 0.8);
          window.RRAudio.crash(); window.RRAdapter.haptic('heavy'); flashHud('dmg');
        } else if (!c.userData.nearMissed && dz < 3.8 && dx >= 1.65 && dx < 3.15) {
          c.userData.nearMissed = true; r.nearMisses += 1;
          r.nitro = Math.min(100, r.nitro + 14);
          window.RRAudio.hit();
          if (onCallout) onCallout(`⚡ NEAR MISS x${r.nearMisses}! +14% NITRO`);
        }
        if (c.position.z > 18) {
          const lanes = [-5.4, -1.8, 1.8, 5.4];
          c.position.z = -180 - Math.random() * 80;
          c.position.x = lanes[Math.floor(Math.random() * 4)];
          c.userData.nearMissed = false;
        }
      });

      if (r.boss) {
        r.bossDist += r.bossSpeed * dt;
        const relZ = -(r.bossDist - r.dist) * 0.55;
        r.boss.position.z = Math.max(-95, Math.min(18, relZ));
        r.boss.position.x = Math.sin(now * 0.0018) * 3.8;
        if (r.boss.userData.flames) r.boss.userData.flames.visible = true;
      }

      drawMiniRadar(r);
      if (onHudUpdate) {
        onHudUpdate({
          kind: 'race', kmh: Math.round(r.speed * 3.4),
          pct: Math.min(100, Math.round((r.dist / r.goal) * 100)),
          hpPct: Math.max(0, Math.round((r.hp / r.maxHp) * 100)),
          nitroPct: Math.round(r.nitro), timeLeft: Math.max(0, Math.ceil(r.timeLeft)),
          nearMisses: r.nearMisses, bossLead: r.boss ? Math.round(r.dist - r.bossDist) : null, q: qualityLevel,
        });
      }

      if (r.dist >= r.goal) {
        r.finished = true; window.RRAudio.stopEngine();
        const beatBoss = !r.boss || r.dist >= r.bossDist - 10;
        if (onMissionEnd) onMissionEnd({ won: beatBoss, score: Math.round(r.timeLeft * 30 + r.nearMisses * 60), telemetry: getTelemetry(), reason: beatBoss ? null : `${r.cfg.boss_name} crossed first!` });
      } else if (r.hp <= 0 || r.timeLeft <= 0) {
        r.finished = true; window.RRAudio.stopEngine();
        if (onMissionEnd) onMissionEnd({ won: false, reason: r.hp <= 0 ? 'Vehicle wrecked!' : 'Time expired!' });
      }
      renderer.render(scene, camera);
      return;
    }

    if (mode === 'sniper' || mode === 'gunner') {
      const s = shoot;
      const effDt = s.slowMo > 0 ? dt * 0.25 : dt;
      if (!s.finished) s.timeLeft -= dt;
      if (s.isGunner) asphaltTex.offset.y -= 1.8 * effDt;

      camera.rotation.order = 'YXZ';
      camera.rotation.y = s.yaw + (Math.random() - 0.5) * camShake * 0.05;
      camera.rotation.x = s.pitch + (Math.random() - 0.5) * camShake * 0.05;
      if (weaponView) {
        weaponRecoil = Math.max(0, weaponRecoil - dt * 1.4);
        weaponView.position.z = -0.82 + weaponRecoil;
        weaponView.position.y = -0.36 + Math.sin(now * 0.004) * 0.008;
      }
      camera.rotation.z = 0;

      const w = window.innerWidth, h = window.innerHeight;
      const cx = w / 2, cy = h / 2;
      let bestTarget = null, bestDist = s.wStats.aim_assist_px || 64;

      s.targets.forEach(t => {
        if (!t.alive) return;
        if (t.type === 'enemy') {
          t.phase += effDt * t.speed;
          t.mesh.position.x = t.baseX + Math.sin(t.phase) * (s.isGunner ? 3.5 : 2.2);
          if (s.cfg.peeking) t.mesh.position.y = Math.sin(t.phase * 1.4) > -0.35 ? 0 : -0.9;
          if (t.isCounter && !s.finished) {
            t.charge += effDt;
            const aiming = t.charge > 2.4;
            t.marker.classList.toggle('sniper-warn', aiming);
            if (t.laserLine) t.laserLine.visible = aiming;
            if (t.charge > 4.4) { t.charge = 0; s.hp -= 16; camShake = 0.25; flashHud('dmg'); window.RRAudio.crash(); }
          }
        }
        projVec.copy(t.mesh.position);
        projVec.y += t.type === 'barrel' ? 0.85 : (s.isGunner ? 0.8 : 1.35);
        projVec.project(camera);
        if (projVec.z < 1) {
          const sx = (projVec.x * 0.5 + 0.5) * w;
          const sy = (-projVec.y * 0.5 + 0.5) * h;
          t.marker.style.display = 'flex';
          t.marker.style.left = sx + 'px'; t.marker.style.top = sy + 'px';
          const d = Math.hypot(sx - cx, sy - cy);
          if (d < bestDist) { bestDist = d; bestTarget = t; }
        } else { t.marker.style.display = 'none'; }
      });

      s.lockedTarget = bestTarget;
      reticleEl.classList.toggle('locked', !!bestTarget);
      reticleLabel.textContent = bestTarget ? (bestTarget.type === 'barrel' ? 'EXPLOSIVE LOCKED' : 'TARGET LOCKED') : '';

      if (onHudUpdate) {
        onHudUpdate({
          kind: 'shoot', kills: s.kills, total: s.totalEnemies, weapon: s.weaponName,
          ammo: s.reloading ? 'RELOAD...' : `${s.ammo}/${s.maxAmmo}`,
          hpPct: Math.max(0, Math.round((s.hp / s.maxHp) * 100)),
          timeLeft: Math.max(0, Math.ceil(s.timeLeft)), q: qualityLevel,
        });
      }

      if (!s.finished && (s.hp <= 0 || s.timeLeft <= 0)) {
        s.finished = true;
        if (onMissionEnd) onMissionEnd({ won: false, reason: s.hp <= 0 ? 'Pinned down by enemy fire!' : 'Target escaped!' });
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
    enterGarage, setCarVisual, startRace, startShoot, fireShot, toggleScope, reloadWeapon, setPaused,
    setKey: (k, v) => { if (v && !keys[k]) noteInput(); keys[k] = v; },
    stopMission: () => enterGarage(carColorHex, carModelType),
  };
})();
