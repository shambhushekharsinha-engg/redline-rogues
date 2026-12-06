window.RRGraphics = (() => {
  // ---------------- 1. Procedural Additive Glow / Lens-Flare Sprite Texture ----------------
  const glowTexCache = {};
  function getGlowTex(colorHex) {
    if (glowTexCache[colorHex]) return glowTexCache[colorHex];
    const c = document.createElement('canvas'); c.width = 128; c.height = 128;
    const g = c.getContext('2d');
    const col = new THREE.Color(colorHex);
    const r = Math.round(col.r * 255), gr = Math.round(col.g * 255), b = Math.round(col.b * 255);
    const grad = g.createRadialGradient(64, 64, 2, 64, 64, 62);
    grad.addColorStop(0.0, `rgba(255,255,255,0.98)`);
    grad.addColorStop(0.22, `rgba(${r},${gr},${b},0.85)`);
    grad.addColorStop(0.55, `rgba(${r},${gr},${b},0.28)`);
    grad.addColorStop(1.0, `rgba(${r},${gr},${b},0.0)`);
    g.fillStyle = grad; g.fillRect(0, 0, 128, 128);
    const tex = new THREE.CanvasTexture(c);
    glowTexCache[colorHex] = tex;
    return tex;
  }

  function makeGlowSprite(colorHex, size = 1.6, opacity = 0.85) {
    const mat = new THREE.SpriteMaterial({
      map: getGlowTex(colorHex),
      transparent: true,
      opacity,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    const sp = new THREE.Sprite(mat);
    sp.scale.set(size, size, 1);
    return sp;
  }

  // ---------------- 2. Procedural PMREM Environment Reflections (NFS Clearcoat Gloss) ----------------
  function createUltraEnvMap(renderer, preset = 'sunset') {
    try {
      const pmrem = new THREE.PMREMGenerator(renderer);
      pmrem.compileEquirectangularShader();
      const envScene = new THREE.Scene();
      const cols = {
        sunset: [0x1c0f13, 0xb45309, 0xfef08a, 0x38bdf8],
        neon_night: [0x040712, 0x2e1065, 0xa855f7, 0x38bdf8],
        monsoon: [0x060f1c, 0x1e293b, 0xbae6fd, 0xf59e0b],
        volcanic: [0x1c0705, 0x7c2d12, 0xf97316, 0xfef08a],
        glacier: [0x06192b, 0x0e7490, 0xbae6fd, 0x38bdf8],
        golden: [0x1e1406, 0x92400e, 0xfde68a, 0xfbbf24],
      }[preset] || [0x09111f, 0x1e293b, 0xf59e0b, 0x38bdf8];

      envScene.background = new THREE.Color(cols[0]);
      const stripGeo = new THREE.PlaneGeometry(26, 4.5);
      const s1 = new THREE.Mesh(stripGeo, new THREE.MeshBasicMaterial({ color: cols[2], side: THREE.DoubleSide }));
      s1.position.set(0, 12, -8); s1.rotation.x = Math.PI / 2.4; envScene.add(s1);
      const s2 = new THREE.Mesh(stripGeo, new THREE.MeshBasicMaterial({ color: cols[3], side: THREE.DoubleSide }));
      s2.position.set(0, 10, 10); s2.rotation.x = -Math.PI / 2.4; envScene.add(s2);
      const s3 = new THREE.Mesh(new THREE.PlaneGeometry(38, 14), new THREE.MeshBasicMaterial({ color: cols[1], side: THREE.DoubleSide }));
      s3.position.set(-16, 4, 0); s3.rotation.y = Math.PI / 2; envScene.add(s3);
      const s4 = new THREE.Mesh(new THREE.PlaneGeometry(38, 14), new THREE.MeshBasicMaterial({ color: cols[2], side: THREE.DoubleSide }));
      s4.position.set(16, 4, 0); s4.rotation.y = -Math.PI / 2; envScene.add(s4);

      const rt = pmrem.fromScene(envScene, 0.04);
      pmrem.dispose();
      return rt.texture;
    } catch { return null; }
  }

  // ---------------- 3. Procedural PBR Asphalt (Albedo + Bump + Roughness) ----------------
  function makeUltraAsphaltSet(repeatY = 24) {
    const W = 512, H = 512;
    const cCol = document.createElement('canvas'); cCol.width = W; cCol.height = H;
    const g = cCol.getContext('2d');
    const cBump = document.createElement('canvas'); cBump.width = W; cBump.height = H;
    const gb = cBump.getContext('2d');
    const cRough = document.createElement('canvas'); cRough.width = W; cRough.height = H;
    const gr = cRough.getContext('2d');

    g.fillStyle = '#131822'; g.fillRect(0, 0, W, H);
    gb.fillStyle = '#808080'; gb.fillRect(0, 0, W, H);
    gr.fillStyle = '#b6b6b6'; gr.fillRect(0, 0, W, H);

    [82, 198, 314, 430].forEach(lx => {
      const grad = g.createLinearGradient(lx - 38, 0, lx + 38, 0);
      grad.addColorStop(0, 'rgba(0,0,0,0)'); grad.addColorStop(0.5, 'rgba(3,6,11,0.46)'); grad.addColorStop(1, 'rgba(0,0,0,0)');
      g.fillStyle = grad; g.fillRect(lx - 38, 0, 76, H);
      gr.fillStyle = 'rgba(38,38,38,0.6)'; gr.fillRect(lx - 24, 0, 48, H);
    });

    for (let i = 0; i < 5200; i++) {
      const x = Math.random() * W, y = Math.random() * H;
      const hi = Math.random() > 0.5;
      g.fillStyle = hi ? 'rgba(148,163,184,0.065)' : 'rgba(0,0,0,0.24)';
      g.fillRect(x, y, 2, 4);
      gb.fillStyle = hi ? '#c0c0c0' : '#424242';
      gb.fillRect(x, y, 2, 2);
    }
    g.strokeStyle = 'rgba(2,4,9,0.6)'; g.lineWidth = 2;
    gb.strokeStyle = '#181818'; gb.lineWidth = 2;
    for (let k = 0; k < 7; k++) {
      let cx = 60 + Math.random() * 390, cy = Math.random() * 512;
      g.beginPath(); gb.beginPath(); g.moveTo(cx, cy); gb.moveTo(cx, cy);
      for (let s = 0; s < 5; s++) { cx += (Math.random() - 0.5) * 44; cy += 18 + Math.random() * 28; g.lineTo(cx, cy); gb.lineTo(cx, cy); }
      g.stroke(); gb.stroke();
    }

    for (let y = 0; y < H; y += 64) {
      g.fillStyle = (y / 64) % 2 === 0 ? '#e11d48' : '#f1f5f9';
      g.fillRect(0, y, 16, 64); g.fillRect(W - 16, y, 16, 64);
    }
    g.fillStyle = 'rgba(241,245,249,0.92)';
    for (let y = 0; y < H; y += 64) { g.fillRect(136, y, 6, 38); g.fillRect(370, y, 6, 38); }
    g.fillStyle = '#f59e0b';
    g.fillRect(250, 0, 4, H); g.fillRect(258, 0, 4, H);

    const map = new THREE.CanvasTexture(cCol);
    const bumpMap = new THREE.CanvasTexture(cBump);
    const roughnessMap = new THREE.CanvasTexture(cRough);
    [map, bumpMap, roughnessMap].forEach(t => {
      t.wrapS = THREE.RepeatWrapping; t.wrapT = THREE.RepeatWrapping;
      t.repeat.set(1, repeatY);
    });
    return { map, bumpMap, roughnessMap };
  }

  // ---------------- 4. Emissive Glass & Concrete Skyscraper PBR Facade + Neon Billboards ----------------
  function makeUltraBuildingMat(tint = '#162033', winWarm = '#fbbf24', winCool = '#38bdf8') {
    const W = 128, H = 256;
    const cDiff = document.createElement('canvas'); cDiff.width = W; cDiff.height = H;
    const gd = cDiff.getContext('2d');
    const cEmis = document.createElement('canvas'); cEmis.width = W; cEmis.height = H;
    const ge = cEmis.getContext('2d');

    gd.fillStyle = tint; gd.fillRect(0, 0, W, H);
    ge.fillStyle = '#000000'; ge.fillRect(0, 0, W, H);
    gd.fillStyle = 'rgba(0,0,0,0.42)';
    for (let y = 0; y < H; y += 16) gd.fillRect(0, y, W, 3);

    for (let row = 0; row < 15; row++) {
      for (let col = 0; col < 6; col++) {
        const r = Math.random();
        const wx = 10 + col * 19, wy = 6 + row * 16;
        if (r > 0.65) {
          gd.fillStyle = winWarm; gd.fillRect(wx, wy, 12, 8);
          ge.fillStyle = winWarm; ge.fillRect(wx, wy, 12, 8);
        } else if (r > 0.44) {
          gd.fillStyle = winCool; gd.fillRect(wx, wy, 12, 8);
          ge.fillStyle = winCool; ge.fillRect(wx, wy, 12, 8);
        } else {
          gd.fillStyle = '#09101d'; gd.fillRect(wx, wy, 12, 8);
        }
      }
    }
    const map = new THREE.CanvasTexture(cDiff);
    const emissiveMap = new THREE.CanvasTexture(cEmis);
    map.wrapS = map.wrapT = THREE.RepeatWrapping;
    emissiveMap.wrapS = emissiveMap.wrapT = THREE.RepeatWrapping;
    return new THREE.MeshStandardMaterial({
      map, emissive: new THREE.Color(0xffffff), emissiveMap, emissiveIntensity: 0.9,
      roughness: 0.48, metalness: 0.42,
    });
  }

  function makeNeonBillboardTex(text, bg = '#0f172a', accent = '#f43f5e') {
    const c = document.createElement('canvas'); c.width = 512; c.height = 128;
    const g = c.getContext('2d');
    g.fillStyle = bg; g.fillRect(0, 0, 512, 128);
    g.strokeStyle = accent; g.lineWidth = 10; g.strokeRect(8, 8, 496, 112);
    g.fillStyle = accent; g.font = '900 46px sans-serif'; g.textAlign = 'center';
    g.fillText(text, 256, 78);
    return new THREE.CanvasTexture(c);
  }

  const billboardCache = [
    ['REDLINE TURBO', '#160918', '#f43f5e'],
    ['NITRO CLUB 24/7', '#081226', '#38bdf8'],
    ['CHACHA SPRAY', '#071c12', '#22c55e'],
    ['HARBOR SYNDICATE', '#1f1207', '#f59e0b'],
    ['APEX TUNING', '#180929', '#a855f7'],
  ].map(([t, b, a]) => new THREE.MeshBasicMaterial({ map: makeNeonBillboardTex(t, b, a) }));

  function buildUltraSkyscraper(bw, h, bd, mat, withBillboard = false, idx = 0) {
    const g = new THREE.Group();
    // Main tower
    const main = new THREE.Mesh(new THREE.BoxGeometry(bw, h, bd), mat);
    main.position.y = h / 2; main.castShadow = true; main.receiveShadow = true;
    g.add(main);

    // Ground-floor illuminated urban storefront trim
    const trimCol = [0xf59e0b, 0x38bdf8, 0xe11d48, 0xa855f7][idx % 4];
    const lobby = new THREE.Mesh(
      new THREE.BoxGeometry(bw + 0.4, 3.2, bd + 0.4),
      new THREE.MeshStandardMaterial({ color: 0x0f172a, emissive: trimCol, emissiveIntensity: 0.25, roughness: 0.3 })
    );
    lobby.position.y = 1.6; g.add(lobby);

    // Upper architectural setback + rooftop HVAC units
    if (h > 18) {
      const topH = 4 + (idx % 4) * 1.8;
      const crown = new THREE.Mesh(new THREE.BoxGeometry(bw * 0.68, topH, bd * 0.68), mat);
      crown.position.y = h + topH / 2; g.add(crown);
      const ant = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.22, 6, 6), new THREE.MeshStandardMaterial({ color: 0x64748b }));
      ant.position.y = h + topH + 3; g.add(ant);
      const beacon = makeGlowSprite(0xef4444, 2.4, 0.9);
      beacon.position.y = h + topH + 6; g.add(beacon);
    }

    // Glowing GTA Neon Billboard on building face
    if (withBillboard) {
      const bb = new THREE.Mesh(new THREE.PlaneGeometry(bw * 0.84, 3.8), billboardCache[idx % billboardCache.length]);
      bb.position.set(0, Math.min(h - 3, 12), bd / 2 + 0.2);
      g.add(bb);
      const bbBack = bb.clone(); bbBack.rotation.y = Math.PI; bbBack.position.z = -bd / 2 - 0.2;
      g.add(bbBack);
    }
    return g;
  }

  function makeGantrySignTex(label, bg = '#065f46') {
    const c = document.createElement('canvas'); c.width = 512; c.height = 96;
    const g = c.getContext('2d');
    g.fillStyle = bg; g.fillRect(0, 0, 512, 96);
    g.strokeStyle = '#f8fafc'; g.lineWidth = 6; g.strokeRect(5, 5, 502, 86);
    g.fillStyle = '#ffffff'; g.font = 'bold 34px sans-serif'; g.textAlign = 'center';
    g.fillText(label, 256, 60);
    return new THREE.CanvasTexture(c);
  }

  function makeContainerMat(baseCol = '#991b1b') {
    const c = document.createElement('canvas'); c.width = 128; c.height = 64;
    const g = c.getContext('2d');
    g.fillStyle = baseCol; g.fillRect(0, 0, 128, 64);
    for (let x = 0; x < 128; x += 8) {
      g.fillStyle = 'rgba(0,0,0,0.28)'; g.fillRect(x, 0, 3, 64);
      g.fillStyle = 'rgba(255,255,255,0.1)'; g.fillRect(x + 3, 0, 2, 64);
    }
    return new THREE.MeshStandardMaterial({ map: new THREE.CanvasTexture(c), roughness: 0.56, metalness: 0.44 });
  }

  // ---------------- 5. GTA Landmark Setpieces (Harbor Cranes, Cargo Ship, Silos, Citadel Helipad) ----------------
  function buildHarborCrane() {
    const g = new THREE.Group();
    const steel = new THREE.MeshStandardMaterial({ color: 0xb91c1c, metalness: 0.55, roughness: 0.45 });
    [[-4, -4], [4, -4], [-4, 4], [4, 4]].forEach(([x, z]) => {
      const leg = new THREE.Mesh(new THREE.BoxGeometry(0.9, 24, 0.9), steel);
      leg.position.set(x, 12, z); g.add(leg);
    });
    const boom = new THREE.Mesh(new THREE.BoxGeometry(34, 1.8, 3.2), steel);
    boom.position.set(-4, 24.5, 0); g.add(boom);
    const cab = new THREE.Mesh(new THREE.BoxGeometry(3.4, 2.8, 3.4), new THREE.MeshStandardMaterial({ color: 0xf59e0b }));
    cab.position.set(-8, 22, 0); g.add(cab);
    const light = makeGlowSprite(0xfef08a, 4.5, 0.75);
    light.position.set(-12, 23.5, 0); g.add(light);
    return g;
  }

  function buildCargoShip() {
    const g = new THREE.Group();
    const hull = new THREE.Mesh(new THREE.BoxGeometry(20, 8, 72), new THREE.MeshStandardMaterial({ color: 0x7f1d1d, roughness: 0.7 }));
    hull.position.y = 4; g.add(hull);
    const deck = new THREE.Mesh(new THREE.BoxGeometry(19, 1, 70), new THREE.MeshStandardMaterial({ color: 0x334155 }));
    deck.position.y = 8.4; g.add(deck);
    const bridge = new THREE.Mesh(new THREE.BoxGeometry(16, 14, 10), new THREE.MeshStandardMaterial({ color: 0xe2e8f0 }));
    bridge.position.set(0, 15.5, 24); g.add(bridge);
    const cols = [0x1e3a8a, 0x065f46, 0xd97706, 0x991b1b];
    for (let i = 0; i < 12; i++) {
      const cr = new THREE.Mesh(new THREE.BoxGeometry(4.2, 3.4, 8.5), new THREE.MeshStandardMaterial({ color: cols[i % 4] }));
      cr.position.set(((i % 3) - 1) * 5, 10.6 + (i > 5 ? 3.5 : 0), -22 + Math.floor(i / 3) * 11);
      g.add(cr);
    }
    return g;
  }

  function buildRefinerySilo() {
    const g = new THREE.Group();
    const tank = new THREE.Mesh(new THREE.CylinderGeometry(6.5, 6.5, 14, 18), new THREE.MeshStandardMaterial({ color: 0x64748b, metalness: 0.72, roughness: 0.35 }));
    tank.position.y = 7; g.add(tank);
    const dome = new THREE.Mesh(new THREE.SphereGeometry(6.5, 18, 8, 0, Math.PI * 2, 0, Math.PI / 2), new THREE.MeshStandardMaterial({ color: 0x94a3b8, metalness: 0.7 }));
    dome.position.y = 14; g.add(dome);
    const band = new THREE.Mesh(new THREE.CylinderGeometry(6.65, 6.65, 1.4, 18), new THREE.MeshBasicMaterial({ color: 0xea580c }));
    band.position.y = 11; g.add(band);
    return g;
  }

  function buildCitadelHelipad() {
    const g = new THREE.Group();
    const pad = new THREE.Mesh(new THREE.CylinderGeometry(16, 17, 1.2, 24), new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.6 }));
    pad.position.y = 0.6; g.add(pad);
    const ring = new THREE.Mesh(new THREE.RingGeometry(12.2, 13.4, 32), new THREE.MeshBasicMaterial({ color: 0xf59e0b, side: THREE.DoubleSide }));
    ring.rotation.x = -Math.PI / 2; ring.position.y = 1.24; g.add(ring);
    const hMat = new THREE.MeshBasicMaterial({ color: 0xfef08a });
    const l1 = new THREE.Mesh(new THREE.BoxGeometry(1.4, 0.1, 10), hMat); l1.position.set(-3.5, 1.25, 0);
    const l2 = new THREE.Mesh(new THREE.BoxGeometry(1.4, 0.1, 10), hMat); l2.position.set(3.5, 1.25, 0);
    const mid = new THREE.Mesh(new THREE.BoxGeometry(8, 0.1, 1.4), hMat); mid.position.set(0, 1.25, 0);
    g.add(l1, l2, mid);
    // 4 Red perimeter corner strobe flares
    [[11, 11], [-11, 11], [11, -11], [-11, -11]].forEach(([cx, cz]) => {
      const fl = makeGlowSprite(0xef4444, 3.2, 0.9); fl.position.set(cx, 1.8, cz); g.add(fl);
    });
    return g;
  }

  // ---------------- 6. Project IGI 3D Hackable Security Terminal + Watchtower ----------------
  function buildHackTerminal() {
    const g = new THREE.Group();
    const base = new THREE.Mesh(new THREE.BoxGeometry(1.4, 2.2, 0.9), new THREE.MeshStandardMaterial({ color: 0x1e293b, metalness: 0.75, roughness: 0.3 }));
    base.position.y = 1.1; g.add(base);
    const scrMat = new THREE.MeshBasicMaterial({ color: 0x38bdf8 });
    const screen = new THREE.Mesh(new THREE.BoxGeometry(1.1, 0.85, 0.12), scrMat);
    screen.position.set(0, 1.55, 0.46); g.add(screen);
    const halo = new THREE.Mesh(new THREE.RingGeometry(2.6, 3.2, 28), new THREE.MeshBasicMaterial({ color: 0x38bdf8, side: THREE.DoubleSide }));
    halo.rotation.x = -Math.PI / 2; halo.position.y = 0.12; g.add(halo);
    const beam = new THREE.Mesh(new THREE.CylinderGeometry(0.25, 0.65, 18, 10, 1, true), new THREE.MeshBasicMaterial({ color: 0x38bdf8, transparent: true, opacity: 0.22, side: THREE.DoubleSide, depthWrite: false }));
    beam.position.y = 9; g.add(beam);
    g.userData.screenMat = scrMat;
    g.userData.halo = halo;
    g.userData.beam = beam;
    return g;
  }

  function buildWatchtower() {
    const g = new THREE.Group();
    const mat = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.8 });
    [[-1.8, -1.8], [1.8, -1.8], [-1.8, 1.8], [1.8, 1.8]].forEach(([x, z]) => {
      const p = new THREE.Mesh(new THREE.BoxGeometry(0.35, 9, 0.35), mat); p.position.set(x, 4.5, z); g.add(p);
    });
    const deck = new THREE.Mesh(new THREE.BoxGeometry(4.8, 0.5, 4.8), mat); deck.position.y = 8.8; g.add(deck);
    const roof = new THREE.Mesh(new THREE.BoxGeometry(5.2, 0.4, 5.2), mat); roof.position.y = 11.8; g.add(roof);
    const beacon = makeGlowSprite(0xef4444, 3.8, 0.9); beacon.position.y = 12.6; beacon.visible = false; g.add(beacon);
    g.userData.alarmBeacon = beacon;
    return g;
  }

  // ---------------- 7. Ultra Sky Dome ----------------
  function addUltraSkyDome(worldGroup, biome) {
    const pal = {
      sunset: ['#1a0b10', '#8c2f14', '#f59e0b', 0xfef08a],
      harbor_night: ['#040712', '#0f1c38', '#1e293b', 0xfef08a],
      coastal_highway: ['#0a1226', '#283655', '#9a3412', 0xfbbf24],
      neon_city: ['#090418', '#24104a', '#701a75', 0xf472b6],
      harbor_dusk: ['#1a0d22', '#9a3412', '#f97316', 0xfef08a],
      mountain_fog: ['#0f172a', '#334155', '#64748b', 0xe2e8f0],
      volcanic_caldera: ['#140504', '#7c1d0c', '#ea580c', 0xfb923c],
      glacier_pass: ['#041322', '#0e4a6b', '#38bdf8', 0xe0f2fe],
      crystal_desert: ['#1e1005', '#b45309', '#f59e0b', 0xfef08a],
      sky_jungle: ['#031510', '#065f46', '#10b981', 0x6ee7b7],
      orbital_ring: ['#02030a', '#0c102e', '#312e81', 0x818cf8],
      void_rift: ['#090214', '#3b0764', '#9333ea', 0xe879f9],
      golden_spire: ['#1c1104', '#92400e', '#fbbf24', 0xfef9c3],
    }[biome] || ['#070b18', '#15223d', '#334155', 0xfef08a];

    const c = document.createElement('canvas'); c.width = 512; c.height = 256;
    const g = c.getContext('2d');
    const gr = g.createLinearGradient(0, 0, 0, 256);
    gr.addColorStop(0, pal[0]); gr.addColorStop(0.52, pal[1]); gr.addColorStop(1, pal[2]);
    g.fillStyle = gr; g.fillRect(0, 0, 512, 256);

    if (biome !== 'mountain_fog') {
      g.fillStyle = 'rgba(255,255,255,0.78)';
      for (let i = 0; i < 120; i++) g.fillRect(Math.random() * 512, Math.random() * 105, 1.5, 1.5);
    }
    g.fillStyle = 'rgba(6,10,18,0.88)';
    for (let x = 0; x < 512; x += 16) {
      const bh = 18 + ((x * 41) % 48);
      g.fillRect(x, 212 - bh, 14, bh + 50);
    }
    const dome = new THREE.Mesh(
      new THREE.SphereGeometry(430, 24, 16),
      new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(c), side: THREE.BackSide, fog: false })
    );
    worldGroup.add(dome);
    const orb = new THREE.Mesh(new THREE.CircleGeometry(18, 28), new THREE.MeshBasicMaterial({ color: pal[3], fog: false }));
    orb.position.set(42, 66, -320); worldGroup.add(orb);
    const halo = makeGlowSprite(pal[3], 95, 0.55);
    halo.position.set(42, 66, -318); worldGroup.add(halo);
  }

  // ---------------- 8. Sculpted Beveled Fastback 3D Car Builder (NFS Most Wanted Silhouette) ----------------
  function buildUltraCar(colorHex, modelType = 'coupe', isPolice = false, isPlayer = false) {
    const g = new THREE.Group();
    const col = new THREE.Color(colorHex);
    const bodyMat = new THREE.MeshPhysicalMaterial({
      color: col,
      metalness: modelType === 'hypercar' ? 0.88 : 0.74,
      roughness: modelType === 'hypercar' ? 0.12 : 0.2,
      clearcoat: 1.0,
      clearcoatRoughness: 0.06,
    });
    const carbonMat = new THREE.MeshStandardMaterial({ color: 0x0b1120, roughness: 0.34, metalness: 0.68 });
    const glassMat = new THREE.MeshPhysicalMaterial({ color: 0x0e2439, metalness: 0.92, roughness: 0.04, clearcoat: 1.0 });
    const wheelMat = new THREE.MeshStandardMaterial({ color: 0x0c1017, roughness: 0.9 });
    const rimMat = new THREE.MeshStandardMaterial({ color: 0xf8fafc, metalness: 0.96, roughness: 0.12 });
    const caliperMat = new THREE.MeshBasicMaterial({ color: 0xef4444 });

    const isAether = modelType === 'aether_hyper';
    const isDragon = modelType === 'dragon_rig';
    const isSuv = modelType === 'suv' || isDragon;
    const isHyper = modelType === 'hypercar' || isAether;
    const isInter = modelType === 'interceptor';

    const w = isHyper ? 2.24 : (isInter ? 2.1 : 1.96);
    const l = isHyper ? 4.65 : 4.32;

    // Aerodynamic Beveled Side-Profile Extrusion!
    const sh = new THREE.Shape();
    if (isSuv) {
      sh.moveTo(-2.15, 0.32); sh.lineTo(2.15, 0.32); sh.lineTo(2.12, 1.02); sh.lineTo(1.2, 1.08);
      sh.lineTo(0.85, 1.62); sh.lineTo(-1.65, 1.62); sh.lineTo(-2.05, 1.08); sh.lineTo(-2.15, 0.92);
    } else if (isHyper) {
      sh.moveTo(-2.3, 0.26); sh.lineTo(2.3, 0.26); sh.lineTo(2.26, 0.56); sh.lineTo(1.15, 0.74);
      sh.lineTo(0.35, 1.06); sh.lineTo(-0.85, 1.06); sh.lineTo(-2.05, 0.78); sh.lineTo(-2.28, 0.68);
    } else {
      sh.moveTo(-2.16, 0.28); sh.lineTo(2.16, 0.28); sh.lineTo(2.14, 0.68); sh.lineTo(1.12, 0.84);
      sh.lineTo(0.45, 1.28); sh.lineTo(-0.85, 1.26); sh.lineTo(-1.72, 0.88); sh.lineTo(-2.16, 0.82);
    }
    sh.closePath();

    const bodyGeo = new THREE.ExtrudeGeometry(sh, { depth: w - 0.16, bevelEnabled: true, bevelThickness: 0.08, bevelSize: 0.06, bevelSegments: 2 });
    bodyGeo.rotateY(Math.PI / 2);
    bodyGeo.translate(-(w - 0.16) / 2, 0, 0);
    const sculpted = new THREE.Mesh(bodyGeo, bodyMat);
    sculpted.castShadow = isPlayer || isPolice; sculpted.receiveShadow = true;
    g.add(sculpted);

    // Carbon aero lower splitter + rear diffuser
    const skirt = new THREE.Mesh(new THREE.BoxGeometry(w + 0.1, 0.12, l + 0.16), carbonMat);
    skirt.position.y = 0.26; g.add(skirt);

    // Sleek recessed wrap-around windshield & side glass
    const glass = new THREE.Mesh(new THREE.BoxGeometry(w * 0.82, isSuv ? 0.46 : (isHyper ? 0.26 : 0.36), isSuv ? 2.3 : 1.78), glassMat);
    glass.position.set(0, isSuv ? 1.32 : (isHyper ? 0.84 : 1.04), 0.18);
    g.add(glass);

    // Widebody wheel arch flares
    [-w / 2 - 0.03, w / 2 + 0.03].forEach(fx => {
      [-1.34, 1.34].forEach(fz => {
        const arch = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.34, 0.94), bodyMat);
        arch.position.set(fx, 0.52, fz); g.add(arch);
      });
    });

    if (isInter) {
      [-0.42, 0.42].forEach(x => {
        const scoop = new THREE.Mesh(new THREE.BoxGeometry(0.32, 0.11, 0.82), carbonMat);
        scoop.position.set(x, 0.88, -1.12); g.add(scoop);
      });
    }
    if (isAether) {
      // High-fantasy cyan plasma trim rails & floating halo fin
      const railMat = new THREE.MeshBasicMaterial({ color: 0x22d3ee });
      [-w / 2 - 0.06, w / 2 + 0.06].forEach(rx => {
        const rail = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.08, l * 0.86), railMat);
        rail.position.set(rx, 0.42, 0); g.add(rail);
      });
      const haloFin = new THREE.Mesh(new THREE.TorusGeometry(0.68, 0.06, 8, 20), new THREE.MeshBasicMaterial({ color: 0xa855f7 }));
      haloFin.rotation.x = Math.PI / 2; haloFin.position.set(0, 1.18, 1.35); g.add(haloFin);
    }
    if (isDragon) {
      // Molten amber armored ram-prow & dorsal plasma vents
      const magmaMat = new THREE.MeshBasicMaterial({ color: 0xf97316 });
      const prow = new THREE.Mesh(new THREE.ConeGeometry(1.1, 0.85, 4).rotateX(-Math.PI / 2), magmaMat);
      prow.position.set(0, 0.65, -2.45); g.add(prow);
      [-0.6, 0.6].forEach(vx => {
        const vent = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.14, 1.6), magmaMat);
        vent.position.set(vx, 1.68, 0.1); g.add(vent);
      });
    }
    if (isSuv) {
      const bar = new THREE.Mesh(new THREE.BoxGeometry(1.82, 0.44, 0.24), carbonMat);
      bar.position.set(0, 0.66, -2.28); g.add(bar);
    } else {
      const wing = new THREE.Mesh(new THREE.BoxGeometry(w * 1.08, 0.08, isHyper ? 0.48 : 0.36), carbonMat);
      wing.position.set(0, isHyper ? 1.0 : 1.15, l / 2 - 0.18); g.add(wing);
      [-0.64, 0.64].forEach(sx => {
        const strut = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.28, 0.24), carbonMat);
        strut.position.set(sx, isHyper ? 0.84 : 0.98, l / 2 - 0.24); g.add(strut);
      });
    }

    // Twin chrome exhausts
    [-0.5, 0.5].forEach(ex => {
      const tip = new THREE.Mesh(new THREE.CylinderGeometry(0.09, 0.09, 0.24, 10).rotateX(Math.PI / 2), rimMat);
      tip.position.set(ex, 0.31, l / 2 + 0.1); g.add(tip);
    });

    // LED Headlights + Additive Xenon Lens Flares & Crimson Tail-Light Bloom!
    const hlCol = isHyper ? 0x38bdf8 : 0xfef08a;
    const hlMat = new THREE.MeshBasicMaterial({ color: hlCol });
    const tlMat = new THREE.MeshBasicMaterial({ color: 0xff1e42 });
    const tailRibbon = new THREE.Mesh(new THREE.BoxGeometry(w * 0.9, 0.12, 0.08), tlMat);
    tailRibbon.position.set(0, isSuv ? 0.86 : 0.64, l / 2 + 0.04); g.add(tailRibbon);
    g.userData.tailRibbon = tailRibbon;

    const brakeFlares = [];
    [-0.68, 0.68].forEach(x => {
      const hl = new THREE.Mesh(new THREE.BoxGeometry(0.44, 0.13, 0.08), hlMat);
      hl.position.set(x, isSuv ? 0.78 : 0.56, -l / 2 - 0.03); g.add(hl);
      if (isPlayer || isPolice) {
        const hf = makeGlowSprite(hlCol, 1.5, 0.65); hf.position.set(x, isSuv ? 0.78 : 0.56, -l / 2 - 0.16); g.add(hf);
      }
      const bf = makeGlowSprite(0xff1e42, 1.4, 0.68); bf.position.set(x, isSuv ? 0.86 : 0.64, l / 2 + 0.18); g.add(bf);
      brakeFlares.push(bf);
    });
    g.userData.brakeFlares = brakeFlares;

    // Player Volumetric Headlight Cones + Real Dynamic Road PointLight + Underglow
    if (isPlayer) {
      const beamMat = new THREE.MeshBasicMaterial({ color: 0xfef9c3, transparent: true, opacity: 0.15, depthWrite: false, side: THREE.DoubleSide });
      [-0.68, 0.68].forEach(x => {
        const beam = new THREE.Mesh(new THREE.PlaneGeometry(2.1, 14.5), beamMat);
        beam.rotation.x = -Math.PI / 2; beam.position.set(x * 1.15, 0.06, -l / 2 - 7.1); g.add(beam);
      });
      const roadLight = new THREE.PointLight(0xfef08a, 1.9, 26);
      roadLight.position.set(0, 1.2, -l / 2 - 3.5); g.add(roadLight);
      const glow = new THREE.Mesh(
        new THREE.PlaneGeometry(w * 1.28, l * 1.1),
        new THREE.MeshBasicMaterial({ color: col, transparent: true, opacity: 0.28, depthWrite: false, side: THREE.DoubleSide })
      );
      glow.rotation.x = -Math.PI / 2; glow.position.y = 0.03; g.add(glow);
      g.userData.underglow = glow;
    }

    // Twin layered Nitro flames + Exhaust bloom
    const flameOuter = new THREE.MeshBasicMaterial({ color: isHyper ? 0xa855f7 : 0x38bdf8, transparent: true, opacity: 0.92 });
    const flameCore = new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.98 });
    const flames = new THREE.Group();
    [-0.5, 0.5].forEach(x => {
      const fl = new THREE.Mesh(new THREE.ConeGeometry(0.18, 1.65, 8), flameOuter);
      fl.rotation.x = Math.PI / 2; fl.position.set(x, 0.34, l / 2 + 0.82);
      const fc = new THREE.Mesh(new THREE.ConeGeometry(0.09, 0.95, 6), flameCore);
      fc.rotation.x = Math.PI / 2; fc.position.set(x, 0.34, l / 2 + 0.52);
      const fg = makeGlowSprite(isHyper ? 0xa855f7 : 0x38bdf8, 1.6, 0.85);
      fg.position.set(x, 0.34, l / 2 + 0.65);
      flames.add(fl, fc, fg);
    });
    flames.visible = false; g.add(flames);
    g.userData.flames = flames;

    if (isPolice) {
      const barR = new THREE.Mesh(new THREE.BoxGeometry(0.6, 0.16, 0.24), new THREE.MeshBasicMaterial({ color: 0xef4444 }));
      const barB = new THREE.Mesh(new THREE.BoxGeometry(0.6, 0.16, 0.24), new THREE.MeshBasicMaterial({ color: 0x3b82f6 }));
      barR.position.set(-0.34, 1.38, 0.15); barB.position.set(0.34, 1.38, 0.15);
      const flR = makeGlowSprite(0xef4444, 2.5, 0.9); flR.position.copy(barR.position);
      const flB = makeGlowSprite(0x3b82f6, 2.5, 0.9); flB.position.copy(barB.position);
      barR.add(flR); barB.add(flB);
      g.add(barR, barB);
      g.userData.siren = [barR, barB];
    }

    const r = isSuv ? 0.46 : 0.38;
    const wheelGeo = new THREE.CylinderGeometry(r, r, 0.32, 16); wheelGeo.rotateZ(Math.PI / 2);
    const wx = w / 2 + 0.04;
    const wheels = [];
    [[-wx, r, -1.34], [wx, r, -1.34], [-wx, r, 1.34], [wx, r, 1.34]].forEach(([x, y, z]) => {
      const wh = new THREE.Mesh(wheelGeo, wheelMat); wh.position.set(x, y, z);
      const hub = new THREE.Mesh(new THREE.CylinderGeometry(r * 0.58, r * 0.58, 0.34, 10).rotateZ(Math.PI / 2), rimMat);
      const spoke = new THREE.Mesh(new THREE.BoxGeometry(0.35, r * 0.92, 0.09), caliperMat);
      wh.add(hub, spoke); g.add(wh); wheels.push(wh);
    });
    g.userData.wheels = wheels;
    return g;
  }

  // ---------------- 9. Project IGI Tactical Guard, CCTV & On-Foot Avatar ----------------
  function buildTacticalGuard(isHeavy = false, isSniper = false) {
    const g = new THREE.Group();
    const uniformCol = isHeavy ? 0x1e293b : (isSniper ? 0x14532d : 0x334155);
    const armorCol = isHeavy ? 0xf59e0b : (isSniper ? 0xef4444 : 0xdc2626);
    const uniMat = new THREE.MeshStandardMaterial({ color: uniformCol, roughness: 0.7 });
    const armorMat = new THREE.MeshStandardMaterial({ color: armorCol, metalness: 0.55, roughness: 0.35 });
    const gunMat = new THREE.MeshStandardMaterial({ color: 0x0f172a, metalness: 0.85, roughness: 0.3 });

    [-0.18, 0.18].forEach(lx => {
      const leg = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.78, 0.26), uniMat);
      leg.position.set(lx, 0.39, 0); leg.castShadow = true; g.add(leg);
    });
    const torso = new THREE.Mesh(new THREE.BoxGeometry(isHeavy ? 0.92 : 0.74, 0.88, isHeavy ? 0.54 : 0.42), uniMat);
    torso.position.y = 1.18; torso.castShadow = true; g.add(torso);
    const vest = new THREE.Mesh(new THREE.BoxGeometry(isHeavy ? 0.98 : 0.80, 0.62, isHeavy ? 0.60 : 0.48), armorMat);
    vest.position.y = 1.22; g.add(vest);

    const rifle = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.16, 1.15), gunMat);
    rifle.position.set(0.38, 1.28, 0.42); g.add(rifle);

    const head = new THREE.Mesh(new THREE.SphereGeometry(isHeavy ? 0.30 : 0.27, 12, 12), new THREE.MeshStandardMaterial({ color: 0xd6b593, roughness: 0.6 }));
    head.position.y = 1.88; head.castShadow = true; g.add(head);
    const helmet = new THREE.Mesh(new THREE.SphereGeometry(isHeavy ? 0.33 : 0.29, 12, 8, 0, Math.PI * 2, 0, Math.PI * 0.58), gunMat);
    helmet.position.y = 1.92; g.add(helmet);
    const visorCol = isSniper ? 0xef4444 : (isHeavy ? 0xfbbf24 : 0x38bdf8);
    const visor = new THREE.Mesh(new THREE.BoxGeometry(0.36, 0.11, 0.14), new THREE.MeshBasicMaterial({ color: visorCol }));
    visor.position.set(0, 1.89, 0.22); g.add(visor);
    const vGlow = makeGlowSprite(visorCol, 0.7, 0.65); vGlow.position.set(0, 1.89, 0.28); g.add(vGlow);
    return g;
  }

  function buildSecurityCamera() {
    const g = new THREE.Group();
    const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.14, 0.16, 4.6, 8), new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.7 }));
    pole.position.y = 2.3; g.add(pole);
    const headPivot = new THREE.Group(); headPivot.position.set(0, 4.5, 0);
    const housing = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.34, 0.72), new THREE.MeshStandardMaterial({ color: 0xe2e8f0, metalness: 0.5 }));
    const lens = makeGlowSprite(0xef4444, 0.9, 0.9); lens.position.set(0, 0, 0.44);
    const cone = new THREE.Mesh(
      new THREE.ConeGeometry(3.4, 12.0, 16, 1, true),
      new THREE.MeshBasicMaterial({ color: 0xf59e0b, transparent: true, opacity: 0.18, side: THREE.DoubleSide, depthWrite: false })
    );
    cone.rotation.x = -Math.PI / 2.6; cone.position.set(0, -2.4, 5.4);
    headPivot.add(housing, lens, cone); g.add(headPivot);
    g.userData.headPivot = headPivot; g.userData.cone = cone;
    return g;
  }

  function buildPlayerAvatar() {
    const g = new THREE.Group();
    const jacket = new THREE.MeshStandardMaterial({ color: 0xe11d48, roughness: 0.45 });
    const pants = new THREE.MeshStandardMaterial({ color: 0x0f172a, roughness: 0.8 });
    [-0.14, 0.14].forEach(lx => {
      const leg = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.78, 0.2), pants);
      leg.position.set(lx, 0.39, 0); leg.castShadow = true; g.add(leg);
    });
    const torso = new THREE.Mesh(new THREE.BoxGeometry(0.56, 0.76, 0.34), jacket);
    torso.position.y = 1.15; torso.castShadow = true; g.add(torso);
    const head = new THREE.Mesh(new THREE.SphereGeometry(0.22, 12, 12), new THREE.MeshStandardMaterial({ color: 0xf1c27d }));
    head.position.y = 1.72; head.castShadow = true; g.add(head);
    const shades = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.08, 0.1), new THREE.MeshBasicMaterial({ color: 0x111827 }));
    shades.position.set(0, 1.74, -0.18); g.add(shades);
    const gun = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.12, 0.82), new THREE.MeshStandardMaterial({ color: 0x334155, metalness: 0.85 }));
    gun.position.set(0.32, 1.2, -0.35); g.add(gun);
    return g;
  }

  
  // ---------------- 10. HIGH-FANTASY AETHER-HARBOR SETPIECES (v7.0) ----------------
  function buildAetherMonolith(colorHex = 0x38bdf8) {
    const g = new THREE.Group();
    const obsMat = new THREE.MeshPhysicalMaterial({ color: 0x0b1120, metalness: 0.9, roughness: 0.14, clearcoat: 1.0 });
    const crystal = new THREE.Mesh(new THREE.OctahedronGeometry(4.2, 0), obsMat);
    crystal.scale.set(0.85, 2.6, 0.85);
    crystal.position.y = 26;
    const coreMat = new THREE.MeshBasicMaterial({ color: colorHex });
    const ring1 = new THREE.Mesh(new THREE.TorusGeometry(6.8, 0.24, 8, 32), coreMat);
    ring1.position.y = 26; ring1.rotation.x = Math.PI / 2.6;
    const ring2 = new THREE.Mesh(new THREE.TorusGeometry(9.2, 0.16, 8, 32), new THREE.MeshBasicMaterial({ color: 0xa855f7 }));
    ring2.position.y = 26; ring2.rotation.y = Math.PI / 3; ring2.rotation.x = Math.PI / 3;
    const glow = makeGlowSprite(colorHex, 22, 0.62);
    glow.position.y = 26;
    const pillar = new THREE.Mesh(
      new THREE.CylinderGeometry(0.4, 2.2, 24, 10, 1, true),
      new THREE.MeshBasicMaterial({ color: colorHex, transparent: true, opacity: 0.18, side: THREE.DoubleSide, depthWrite: false })
    );
    pillar.position.y = 12;
    g.add(crystal, ring1, ring2, glow, pillar);
    g.userData.crystal = crystal;
    g.userData.ring1 = ring1;
    g.userData.ring2 = ring2;
    return g;
  }

  function buildArcaneBoostGate(colorHex = 0x06b6d4) {
    const g = new THREE.Group();
    const arch = new THREE.Mesh(
      new THREE.TorusGeometry(6.8, 0.34, 8, 28, Math.PI),
      new THREE.MeshBasicMaterial({ color: colorHex })
    );
    arch.position.y = 0.2;
    const inner = new THREE.Mesh(
      new THREE.TorusGeometry(5.8, 0.16, 8, 24, Math.PI),
      new THREE.MeshBasicMaterial({ color: 0xa855f7 })
    );
    inner.position.y = 0.2;
    const veil = new THREE.Mesh(
      new THREE.CircleGeometry(5.7, 22, 0, Math.PI),
      new THREE.MeshBasicMaterial({ color: colorHex, transparent: true, opacity: 0.16, side: THREE.DoubleSide, depthWrite: false })
    );
    veil.position.y = 0.2;
    const lGlow = makeGlowSprite(colorHex, 4.5, 0.8); lGlow.position.set(-6.8, 1.4, 0);
    const rGlow = makeGlowSprite(colorHex, 4.5, 0.8); rGlow.position.set(6.8, 1.4, 0);
    g.add(arch, inner, veil, lGlow, rGlow);
    return g;
  }

  function buildAetherRiftPortal() {
    const g = new THREE.Group();
    const outer = new THREE.Mesh(new THREE.TorusGeometry(4.2, 0.38, 10, 32), new THREE.MeshBasicMaterial({ color: 0xa855f7 }));
    outer.position.y = 4.6;
    const inner = new THREE.Mesh(new THREE.TorusGeometry(2.9, 0.25, 10, 28), new THREE.MeshBasicMaterial({ color: 0x38bdf8 }));
    inner.position.y = 4.6;
    const vortex = new THREE.Mesh(
      new THREE.CircleGeometry(3.8, 24),
      new THREE.MeshBasicMaterial({ color: 0x7c3aed, transparent: true, opacity: 0.45, side: THREE.DoubleSide })
    );
    vortex.position.y = 4.6;
    const flare = makeGlowSprite(0xc084fc, 15, 0.85); flare.position.y = 4.6;
    const beam = new THREE.Mesh(
      new THREE.CylinderGeometry(0.9, 2.4, 65, 12, 1, true),
      new THREE.MeshBasicMaterial({ color: 0xa855f7, transparent: true, opacity: 0.22, side: THREE.DoubleSide, depthWrite: false })
    );
    beam.position.y = 32;
    g.add(outer, inner, vortex, flare, beam);
    g.userData.outer = outer; g.userData.inner = inner;
    return g;
  }

  function buildSkyAurora() {
    const g = new THREE.Group();
    const cols = [0x06b6d4, 0xa855f7, 0x10b981];
    cols.forEach((c, idx) => {
      const arc = new THREE.Mesh(
        new THREE.TorusGeometry(260 + idx * 18, 4.5, 6, 48, Math.PI * 0.85),
        new THREE.MeshBasicMaterial({ color: c, transparent: true, opacity: 0.16, side: THREE.DoubleSide, depthWrite: false, fog: false })
      );
      arc.position.set(0, 22 + idx * 14, -80 + idx * 35);
      arc.rotation.y = idx * 0.25 - 0.25;
      g.add(arc);
    });
    return g;
  }

  
  // ---------------- 11. v8.0 50-CHAPTER BIOME SETPIECES ----------------
  function buildVolcanicSpire() {
    const g = new THREE.Group();
    const obs = new THREE.MeshStandardMaterial({ color: 0x1c1917, roughness: 0.78, metalness: 0.35 });
    const spire = new THREE.Mesh(new THREE.ConeGeometry(4.5, 22, 6), obs);
    spire.position.y = 11; g.add(spire);
    const vein = new THREE.Mesh(new THREE.BoxGeometry(0.65, 16, 0.65), new THREE.MeshBasicMaterial({ color: 0xf97316 }));
    vein.position.set(0, 8, 2.2); g.add(vein);
    const glow = makeGlowSprite(0xf97316, 8, 0.65); glow.position.set(0, 12, 2.5); g.add(glow);
    return g;
  }

  function buildGlacierCrystal() {
    const g = new THREE.Group();
    const iceMat = new THREE.MeshPhysicalMaterial({ color: 0x38bdf8, metalness: 0.15, roughness: 0.08, clearcoat: 1.0, transparent: true, opacity: 0.85 });
    const shard = new THREE.Mesh(new THREE.OctahedronGeometry(4.2, 0), iceMat);
    shard.scale.set(0.85, 3.2, 0.85); shard.position.y = 10; g.add(shard);
    const glow = makeGlowSprite(0xbae6fd, 7.5, 0.45); glow.position.y = 12; g.add(glow);
    return g;
  }

  function buildDesertCrystalMesa() {
    const g = new THREE.Group();
    const sand = new THREE.MeshStandardMaterial({ color: 0x92400e, roughness: 0.88 });
    const base = new THREE.Mesh(new THREE.CylinderGeometry(3.8, 6.2, 12, 7), sand);
    base.position.y = 6; g.add(base);
    const crys = new THREE.Mesh(new THREE.OctahedronGeometry(2.4, 0), new THREE.MeshBasicMaterial({ color: 0xfbbf24 }));
    crys.scale.set(0.7, 2.2, 0.7); crys.position.y = 15; g.add(crys);
    return g;
  }

  function buildBiolumeTree() {
    const g = new THREE.Group();
    const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.9, 1.5, 15, 7), new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.9 }));
    trunk.position.y = 7.5; g.add(trunk);
    const crown = new THREE.Mesh(new THREE.DodecahedronGeometry(4.6, 0), new THREE.MeshStandardMaterial({ color: 0x059669, emissive: 0x10b981, emissiveIntensity: 0.55, roughness: 0.5 }));
    crown.position.y = 15.5; g.add(crown);
    const glow = makeGlowSprite(0x34d399, 9, 0.45); glow.position.y = 15.5; g.add(glow);
    return g;
  }

  function buildGoldenPillar() {
    const g = new THREE.Group();
    const marb = new THREE.MeshStandardMaterial({ color: 0xe2e8f0, metalness: 0.4, roughness: 0.25 });
    const gold = new THREE.MeshStandardMaterial({ color: 0xfbbf24, metalness: 0.9, roughness: 0.15 });
    const col = new THREE.Mesh(new THREE.CylinderGeometry(1.4, 1.8, 22, 10), marb);
    col.position.y = 11; g.add(col);
    const cap = new THREE.Mesh(new THREE.BoxGeometry(4.2, 1.6, 4.2), gold);
    cap.position.y = 22.5; g.add(cap);
    const flame = makeGlowSprite(0xfef08a, 9, 0.78); flame.position.y = 24.5; g.add(flame);
    return g;
  }

  return {
    buildVolcanicSpire, buildGlacierCrystal, buildDesertCrystalMesa, buildBiolumeTree, buildGoldenPillar,
    buildAetherMonolith, buildArcaneBoostGate, buildAetherRiftPortal, buildSkyAurora,
    makeGlowSprite, createUltraEnvMap, makeUltraAsphaltSet, makeUltraBuildingMat,
    buildUltraSkyscraper, makeGantrySignTex, makeContainerMat,
    buildHarborCrane, buildCargoShip, buildRefinerySilo, buildCitadelHelipad,
    buildHackTerminal, buildWatchtower, addUltraSkyDome,
    buildUltraCar, buildTacticalGuard, buildSecurityCamera, buildPlayerAvatar,
  };
})();
