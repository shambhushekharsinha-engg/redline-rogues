(function(global) {
  'use strict';

  function makeTextSign(text, bgHex, fgHex) {
    const c = document.createElement('canvas');
    c.width = 512; c.height = 128;
    const ctx = c.getContext('2d');
    ctx.fillStyle = bgHex || '#0b1222';
    ctx.fillRect(0, 0, 512, 128);
    ctx.strokeStyle = fgHex || '#38bdf8';
    ctx.lineWidth = 8;
    ctx.strokeRect(6, 6, 500, 116);
    ctx.fillStyle = fgHex || '#f8fafc';
    ctx.font = 'bold 34px Segoe UI, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(text, 256, 64);
    const tex = new THREE.CanvasTexture(c);
    tex.encoding = THREE.sRGBEncoding;
    return tex;
  }

  const WorldBuilder = {
    build(scene, renderer, tex) {
      if (global.WorldStreamer) WorldStreamer.init(scene);
      const addChunked = (x, z, obj) => {
        if (global.WorldStreamer) WorldStreamer.registerObject(x, z, obj);
        else scene.add(obj);
      };
      const addCollider = col => {
        world.colliders.push(col);
        if (global.WorldStreamer) WorldStreamer.registerCollider(col);
      };
      const world = {
        colliders: [],        // { minX, maxX, minZ, maxZ, maxY }
        walkables: [],        // Elevated ramps & watchtower platforms: { minX, maxX, minZ, maxZ, y0, y1, axis, dir }
        stuntRamps: [],       // { x, z, yaw, len, w, h }
        buildings: [],        // Enterable buildings metadata + trigger points
        pickups: [],          // Glowing loot/action pads inside & outside buildings
        barrels: [],          // Explosive red fuel barrels
        cctvs: [],            // Rotating IGI security cameras
        alarms: [],           // Sabotagable alarm panels
        nightEmissives: [],   // Materials whose emissiveIntensity scales at night
        streetLights: [],     // Emissive lamp bulbs
        skyMesh: null,
        sunOrb: null,
        sunLight: null,
        hemiLight: null,
        waterMesh: null,
        rainPoints: null,
        gpsBeacon: null,
        pmremGen: null,
        envTex: null,
        timePreset: 'day'
      };

      // Lighting
      const hemi = new THREE.HemisphereLight(0xcbe8ff, 0x2a3441, 0.85);
      scene.add(hemi);
      world.hemiLight = hemi;

      const sun = new THREE.DirectionalLight(0xfff5e4, 1.35);
      sun.position.set(160, 240, 120);
      sun.castShadow = true;
      sun.shadow.mapSize.width = 2048;
      sun.shadow.mapSize.height = 2048;
      sun.shadow.camera.near = 20;
      sun.shadow.camera.far = 700;
      const d = 140;
      sun.shadow.camera.left = -d;
      sun.shadow.camera.right = d;
      sun.shadow.camera.top = d;
      sun.shadow.camera.bottom = -d;
      sun.shadow.bias = -0.0005;
      scene.add(sun);
      scene.add(sun.target);
      world.sunLight = sun;

      // Sky Dome & Sun/Moon Orb
      const skyGeo = new THREE.SphereGeometry(5200, 32, 20);
      const skyMat = new THREE.MeshBasicMaterial({ map: TextureLab.buildSkyTexture('day'), side: THREE.BackSide, fog: false });
      world.skyMesh = new THREE.Mesh(skyGeo, skyMat);
      scene.add(world.skyMesh);

      const orbGeo = new THREE.SphereGeometry(110, 16, 16);
      const orbMat = new THREE.MeshBasicMaterial({ color: 0xfff3c4, fog: false });
      world.sunOrb = new THREE.Mesh(orbGeo, orbMat);
      world.sunOrb.position.set(1800, 2100, 1200);
      scene.add(world.sunOrb);

      // PMREM Generator for realistic metallic clearcoat reflections
      try {
        world.pmremGen = new THREE.PMREMGenerator(renderer);
        world.pmremGen.compileEquirectangularShader();
      } catch (e) {
        world.pmremGen = null;
      }

      // Ocean surrounding the 6km island continent
      const waterGeo = new THREE.PlaneGeometry(15000, 15000);
      const waterMat = new THREE.MeshPhysicalMaterial({
        map: tex.water,
        color: 0x0c6391,
        roughness: 0.16,
        metalness: 0.25,
        clearcoat: 0.9,
        clearcoatRoughness: 0.12
      });
      const water = new THREE.Mesh(waterGeo, waterMat);
      water.rotation.x = -Math.PI / 2;
      water.position.y = -2.2;
      scene.add(water);
      world.waterMesh = water;

      // Base Continent Island (6,000m x 6,000m)
      const baseGround = new THREE.Mesh(
        new THREE.PlaneGeometry(6000, 6000),
        new THREE.MeshStandardMaterial({
          map: tex.grass,
          bumpMap: tex.terrainBump,
          bumpScale: 0.35,
          roughness: 0.92,
          metalness: 0.02
        })
      );
      baseGround.rotation.x = -Math.PI / 2;
      baseGround.receiveShadow = true;
      scene.add(baseGround);

      // Biome Surface Quads (slightly elevated to avoid z-fighting)
      const biomeZones = [
        { x: -1650, z: -1350, w: 2500, d: 2400, map: tex.desert,  rough: 0.95 }, // Red Canyon
        { x: 1550,  z: -1550, w: 2500, d: 2400, map: tex.snow,    rough: 0.72 }, // Glacier Pass
        { x: 1500,  z: 1450,  w: 2500, d: 2400, map: tex.volcano, rough: 0.88 }, // Volcanic Caldera
        { x: -1500, z: 1450,  w: 2400, d: 2400, map: tex.concrete,rough: 0.85 }  // IGI Airfield / Citadel Zone
      ];
      biomeZones.forEach((bz, idx) => {
        const m = new THREE.Mesh(
          new THREE.PlaneGeometry(bz.w, bz.d),
          new THREE.MeshStandardMaterial({
            map: bz.map,
            bumpMap: tex.terrainBump,
            bumpScale: 0.28,
            roughness: bz.rough,
            metalness: 0.05
          })
        );
        m.rotation.x = -Math.PI / 2;
        m.position.set(bz.x, 0.04 + idx * 0.01, bz.z);
        m.receiveShadow = true;
        scene.add(m);
      });

      // Downtown Harbor Metro Paved Concrete Plaza
      const metroPad = new THREE.Mesh(
        new THREE.PlaneGeometry(780, 780),
        new THREE.MeshStandardMaterial({ map: tex.concrete, roughness: 0.82, metalness: 0.05 })
      );
      metroPad.rotation.x = -Math.PI / 2;
      metroPad.position.set(0, 0.06, 0);
      metroPad.receiveShadow = true;
      scene.add(metroPad);

      // -------------------------------------------------
      // Paved 3D Asphalt Highways for ALL 4 NFS Circuits + City Boulevards
      // -------------------------------------------------
      const roadMatBase = tex.asphalt;
      const curbMat = new THREE.MeshStandardMaterial({ map: tex.curb, roughness: 0.7 });
      const curbTransforms = [];
      const lampTransforms = [];
      const sharedPoleMat = new THREE.MeshStandardMaterial({ color: 0x334155, metalness: 0.6, roughness: 0.4 });
      const sharedBulbMat = new THREE.MeshStandardMaterial({ color: 0xfffbeb, emissive: 0xfde68a, emissiveIntensity: 0.35 });
      world.streetLights.push(sharedBulbMat);

      function buildRoadSegment(x1, z1, x2, z2, width, addLights) {
        const dx = x2 - x1, dz = z2 - z1;
        const len = Math.hypot(dx, dz);
        if (len < 4) return;
        const angle = Math.atan2(dx, dz);
        const segTex = roadMatBase.clone();
        segTex.needsUpdate = true;
        segTex.repeat.set(1, Math.max(1, len / 26));
        const mat = new THREE.MeshStandardMaterial({
          map: segTex,
          bumpMap: tex.asphaltBump,
          bumpScale: 0.14,
          roughness: 0.62,
          metalness: 0.08
        });
        const mesh = new THREE.Mesh(new THREE.BoxGeometry(width, 0.24, len + width * 0.45), mat);
        mesh.position.set((x1 + x2) / 2, 0.12, (z1 + z2) / 2);
        mesh.rotation.y = angle;
        mesh.receiveShadow = true;
        scene.add(mesh);

        // Queue Racing Apex Curbs for Phase 3 InstancedMesh batching (1 draw call for all curbs!)
        [-1, 1].forEach(side => {
          const off = (width * 0.5 + 0.45) * side;
          curbTransforms.push({
            x: (x1 + x2) / 2 + Math.cos(angle) * off,
            y: 0.14,
            z: (z1 + z2) / 2 - Math.sin(angle) * off,
            yaw: angle,
            len
          });
        });

        // Queue Streetlamps for Phase 3 InstancedMesh batching
        if (addLights && len > 60) {
          const steps = Math.min(8, Math.floor(len / 95));
          for (let s = 1; s <= steps; s++) {
            const t = s / (steps + 1);
            const px = x1 + dx * t;
            const pz = z1 + dz * t;
            const side = (s % 2 === 0 ? 1 : -1) * (width * 0.5 + 2.2);
            lampTransforms.push({
              x: px + Math.cos(angle) * side,
              z: pz - Math.sin(angle) * side,
              yaw: angle + (side > 0 ? Math.PI : 0),
              angle,
              side
            });
          }
        }
      }

      // Main Downtown Cross Boulevards
      buildRoadSegment(-380, 0, 380, 0, 22, true);
      buildRoadSegment(0, -380, 0, 380, 22, true);
      buildRoadSegment(-360, 180, 360, 180, 16, false);
      buildRoadSegment(-360, -180, 360, -180, 16, false);

      // Pave all 4 NFS Most Wanted Long Circuits
      GameData.RACE_TRACKS.forEach((tr, tIdx) => {
        for (let i = 0; i < tr.points.length - 1; i++) {
          const [x1, z1] = tr.points[i];
          const [x2, z2] = tr.points[i + 1];
          buildRoadSegment(x1, z1, x2, z2, tIdx === 3 ? 22 : 20, i % 2 === 0);
        }
      });

      // Phase 3 InstancedMesh Batch #1: All Highway Racing Apex Curbs (1 draw call)
      if (curbTransforms.length > 0) {
        const curbInst = new THREE.InstancedMesh(new THREE.BoxGeometry(0.9, 0.28, 1.0), curbMat, curbTransforms.length);
        const dummy = new THREE.Object3D();
        curbTransforms.forEach((ct, i) => {
          dummy.position.set(ct.x, ct.y, ct.z);
          dummy.rotation.set(0, ct.yaw, 0);
          dummy.scale.set(1, 1, ct.len);
          dummy.updateMatrix();
          curbInst.setMatrixAt(i, dummy.matrix);
        });
        curbInst.instanceMatrix.needsUpdate = true;
        curbInst.receiveShadow = true;
        scene.add(curbInst);
        if (global.WorldStreamer) WorldStreamer.registerInstancedBatch('highway_curbs', curbInst, curbTransforms.length);
      }

      // Phase 3 InstancedMesh Batch #2: All Highway Streetlamps (uses Phase 1 street_lamp.glb geometry when loaded!)
      if (lampTransforms.length > 0) {
        const dummy = new THREE.Object3D();
        const useLampGLB = !!(global.AssetManager && AssetManager.has('street_lamp'));
        let batchedGLB = false;
        if (useLampGLB) {
          const sample = AssetManager.instantiate('street_lamp', { disableShadows: true });
          if (sample && sample.group) {
            const parts = [];
            sample.group.updateMatrixWorld(true);
            sample.group.traverse(o => { if (o.isMesh && o.geometry) parts.push(o); });
            if (parts.length > 0) {
              parts.forEach((pm, pIdx) => {
                const im = new THREE.InstancedMesh(pm.geometry, pm.material, lampTransforms.length);
                const localMat = pm.matrixWorld.clone();
                const finalMat = new THREE.Matrix4();
                lampTransforms.forEach((lt, i) => {
                  dummy.position.set(lt.x, 0, lt.z);
                  dummy.rotation.set(0, lt.yaw, 0);
                  dummy.scale.set(1, 1, 1);
                  dummy.updateMatrix();
                  finalMat.multiplyMatrices(dummy.matrix, localMat);
                  im.setMatrixAt(i, finalMat);
                });
                im.instanceMatrix.needsUpdate = true;
                scene.add(im);
                if (global.WorldStreamer) WorldStreamer.registerInstancedBatch(`street_lamp_glb_${pIdx}`, im, lampTransforms.length);
              });
              batchedGLB = true;
            }
          }
        }
        if (!batchedGLB) {
          const poleInst = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.18, 0.24, 9.5, 6), sharedPoleMat, lampTransforms.length);
          const bulbInst = new THREE.InstancedMesh(new THREE.BoxGeometry(1.4, 0.35, 0.6), sharedBulbMat, lampTransforms.length);
          lampTransforms.forEach((lt, i) => {
            dummy.position.set(lt.x, 4.75, lt.z);
            dummy.rotation.set(0, lt.angle, 0);
            dummy.scale.set(1, 1, 1);
            dummy.updateMatrix();
            poleInst.setMatrixAt(i, dummy.matrix);

            dummy.position.set(lt.x - Math.cos(lt.angle) * Math.sign(lt.side) * 0.9, 9.4, lt.z + Math.sin(lt.angle) * Math.sign(lt.side) * 0.9);
            dummy.updateMatrix();
            bulbInst.setMatrixAt(i, dummy.matrix);
          });
          poleInst.instanceMatrix.needsUpdate = true;
          bulbInst.instanceMatrix.needsUpdate = true;
          scene.add(poleInst, bulbInst);
          if (global.WorldStreamer) {
            WorldStreamer.registerInstancedBatch('street_lamp_poles', poleInst, lampTransforms.length);
            WorldStreamer.registerInstancedBatch('street_lamp_bulbs', bulbInst, lampTransforms.length);
          }
        }
      }

      // Highway Overhead Gantry Sign at Harbor North Exit
      this.buildGantry(scene, 0, -165, 0, 'CANYON AUTOBAHN ↖  |  GLACIER TOUGE ↗');
      this.buildGantry(scene, 0, 165, Math.PI, 'IGI AIRFIELD ↙  |  VOLCANO RING ↘');

      // -------------------------------------------------
      // 8 Enterable Open-Door Buildings with Furnished Interiors & Loot Pads
      // -------------------------------------------------
      GameData.ENTERABLE_BUILDINGS.forEach(b => {
        this.buildEnterableBuilding(scene, world, b, tex);
      });

      // -------------------------------------------------
      // Downtown Harbor Bay Skyscrapers (with Night Emissive Windows)
      // -------------------------------------------------
      const glassMats = [tex.glass1, tex.glass2, tex.glass3].map(g => {
        const m = new THREE.MeshStandardMaterial({
          map: g,
          emissiveMap: tex.glassEmissive,
          emissive: new THREE.Color(0xfff4d2),
          emissiveIntensity: 0.08,
          roughness: 0.22,
          metalness: 0.65
        });
        world.nightEmissives.push(m);
        return m;
      });
      const roofMat = new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.75 });
      const beaconMat = new THREE.MeshBasicMaterial({ color: 0xef4444 });

      const cityBlocks = [
        [-120, -120], [-210, -120], [-300, -120], [120, -120], [210, -120], [300, -120],
        [-210, 45], [-300, 45], [210, 45], [300, 45],
        [-220, 260], [-110, 260], [110, 260], [220, 260],
        [-220, -260], [220, -260], [115, -260], [-115, -260]
      ];
      const crownInst = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 4, 1), roofMat, cityBlocks.length);
      const spireInst = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.18, 0.35, 10, 6), roofMat, cityBlocks.length);
      const beaconInst = new THREE.InstancedMesh(new THREE.SphereGeometry(0.65, 8, 8), beaconMat, cityBlocks.length);
      const skyDummy = new THREE.Object3D();
      cityBlocks.forEach(([bx, bz], i) => {
        const w = 34 + (i % 3) * 10;
        const d = 34 + ((i + 1) % 3) * 10;
        const h = 42 + ((i * 19) % 78);
        const tower = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), glassMats[i % 3]);
        tower.position.set(bx, h / 2, bz);
        tower.castShadow = true;
        tower.receiveShadow = true;
        addChunked(bx, bz, tower);

        skyDummy.position.set(bx, h + 2, bz);
        skyDummy.rotation.set(0, 0, 0);
        skyDummy.scale.set(w * 0.72, 1, d * 0.72);
        skyDummy.updateMatrix();
        crownInst.setMatrixAt(i, skyDummy.matrix);

        skyDummy.position.set(bx, h + 9, bz);
        skyDummy.scale.set(1, 1, 1);
        skyDummy.updateMatrix();
        spireInst.setMatrixAt(i, skyDummy.matrix);

        skyDummy.position.set(bx, h + 14.3, bz);
        skyDummy.updateMatrix();
        beaconInst.setMatrixAt(i, skyDummy.matrix);

        addCollider({
          minX: bx - w / 2, maxX: bx + w / 2,
          minZ: bz - d / 2, maxZ: bz + d / 2,
          maxY: h
        });
      });
      crownInst.instanceMatrix.needsUpdate = true;
      spireInst.instanceMatrix.needsUpdate = true;
      beaconInst.instanceMatrix.needsUpdate = true;
      scene.add(crownInst, spireInst, beaconInst);
      if (global.WorldStreamer) {
        WorldStreamer.registerInstancedBatch('sky_crowns', crownInst, cityBlocks.length);
        WorldStreamer.registerInstancedBatch('sky_spires', spireInst, cityBlocks.length);
        WorldStreamer.registerInstancedBatch('sky_beacons', beaconInst, cityBlocks.length);
      }

      // -------------------------------------------------
      // Project IGI 500m x 500m Fortified Military Airfield (-1500, 1450)
      // -------------------------------------------------
      this.buildIGIAirfield(scene, world, tex);

      // -------------------------------------------------
      // Biome Landmarks (Canyon Mesas, Glacier Peaks, Volcanic Lava Lakes, Trees)
      // -------------------------------------------------
      this.buildBiomeLandmarks(scene, world, tex);

      // -------------------------------------------------
      // 8 Stunt Mega-Ramps across the 6km World
      // -------------------------------------------------
      const rampSpecs = [
        { x: 0, z: 75, yaw: 0 },
        { x: -120, z: -260, yaw: -0.6 },
        { x: -1520, z: -1240, yaw: 0.4 },
        { x: -1820, z: -1350, yaw: -1.1 },
        { x: 1440, z: -1460, yaw: 0.8 },
        { x: 1580, z: 1320, yaw: -0.5 },
        { x: -1360, z: 1480, yaw: 0.0 },
        { x: 320, z: 0, yaw: Math.PI / 2 }
      ];
      rampSpecs.forEach(r => this.buildStuntRamp(scene, world, r.x, r.z, r.yaw));

      // 3D Sky-Beam GPS Waypoint Beacon (hidden until user drops a waypoint or mission sets target)
      const beamGroup = new THREE.Group();
      const beamMesh = new THREE.Mesh(
        new THREE.CylinderGeometry(1.4, 2.2, 260, 12, 1, true),
        new THREE.MeshBasicMaterial({ color: 0xfacc15, transparent: true, opacity: 0.34, side: THREE.DoubleSide })
      );
      beamMesh.position.y = 130;
      const ringMesh = new THREE.Mesh(
        new THREE.RingGeometry(4.5, 6.2, 24),
        new THREE.MeshBasicMaterial({ color: 0xfacc15, side: THREE.DoubleSide })
      );
      ringMesh.rotation.x = -Math.PI / 2;
      ringMesh.position.y = 0.4;
      beamGroup.add(beamMesh, ringMesh);
      beamGroup.visible = false;
      scene.add(beamGroup);
      world.gpsBeacon = beamGroup;

      // Storm Rain Particle System
      const rainCount = 900;
      const rainGeo = new THREE.BufferGeometry();
      const rainPos = new Float32Array(rainCount * 3);
      for (let i = 0; i < rainCount; i++) {
        rainPos[i * 3] = (Math.random() - 0.5) * 140;
        rainPos[i * 3 + 1] = Math.random() * 55;
        rainPos[i * 3 + 2] = (Math.random() - 0.5) * 140;
      }
      rainGeo.setAttribute('position', new THREE.BufferAttribute(rainPos, 3));
      const rainMat = new THREE.PointsMaterial({ color: 0xbae6fd, size: 0.45, transparent: true, opacity: 0.65 });
      const rain = new THREE.Points(rainGeo, rainMat);
      rain.visible = false;
      scene.add(rain);
      world.rainPoints = rain;

      // Initialize Day Lighting & Reflections
      this.applyTimeOfDay(scene, world, 'day');

      return world;
    },

    buildGantry(scene, x, z, yaw, label) {
      const g = new THREE.Group();
      const steel = new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.7, roughness: 0.35 });
      const pL = new THREE.Mesh(new THREE.BoxGeometry(0.9, 10.5, 0.9), steel); pL.position.set(-12.5, 5.25, 0);
      const pR = new THREE.Mesh(new THREE.BoxGeometry(0.9, 10.5, 0.9), steel); pR.position.set(12.5, 5.25, 0);
      const beam = new THREE.Mesh(new THREE.BoxGeometry(26, 0.9, 0.9), steel); beam.position.set(0, 10.2, 0);
      const sign = new THREE.Mesh(
        new THREE.BoxGeometry(16, 2.8, 0.4),
        new THREE.MeshBasicMaterial({ map: makeTextSign(label, '#064e3b', '#ecfdf5') })
      );
      sign.position.set(0, 9.9, 0.4);
      g.add(pL, pR, beam, sign);
      g.position.set(x, 0, z);
      g.rotation.y = yaw;
      scene.add(g);
    },

    buildEnterableBuilding(scene, world, b, tex) {
      const wallMat = new THREE.MeshStandardMaterial({
        map: b.biome === 'citadel' ? tex.military : tex.concrete,
        roughness: 0.72,
        metalness: 0.15
      });
      const floorMat = new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.45, metalness: 0.25 });
      const trimMat = new THREE.MeshStandardMaterial({ color: b.color, emissive: b.color, emissiveIntensity: 0.55, roughness: 0.3 });
      const t = 1.0; // wall thickness
      const doorW = 7.0;
      const bGroup = new THREE.Group();
      bGroup.name = 'building_' + b.id;
      const addB = m => bGroup.add(m);

      // Floor & Roof
      const fl = new THREE.Mesh(new THREE.BoxGeometry(b.w, 0.3, b.d), floorMat);
      fl.position.set(b.x, 0.22, b.z); fl.receiveShadow = true; addB(fl);
      const rf = new THREE.Mesh(new THREE.BoxGeometry(b.w + 0.8, 0.7, b.d + 0.8), wallMat);
      rf.position.set(b.x, b.h, b.z); rf.castShadow = true; addB(rf);

      // Back, Left, Right Solid Walls
      const back = new THREE.Mesh(new THREE.BoxGeometry(b.w, b.h, t), wallMat);
      back.position.set(b.x, b.h / 2, b.z - b.d / 2); back.castShadow = true; addB(back);
      const left = new THREE.Mesh(new THREE.BoxGeometry(t, b.h, b.d), wallMat);
      left.position.set(b.x - b.w / 2, b.h / 2, b.z); left.castShadow = true; addB(left);
      const right = new THREE.Mesh(new THREE.BoxGeometry(t, b.h, b.d), wallMat);
      right.position.set(b.x + b.w / 2, b.h / 2, b.z); right.castShadow = true; addB(right);

      // Front Walls flanking wide Open Doorway (+Z face)
      const sideW = (b.w - doorW) / 2;
      const fL = new THREE.Mesh(new THREE.BoxGeometry(sideW, b.h, t), wallMat);
      fL.position.set(b.x - b.w / 2 + sideW / 2, b.h / 2, b.z + b.d / 2); addB(fL);
      const fR = new THREE.Mesh(new THREE.BoxGeometry(sideW, b.h, t), wallMat);
      fR.position.set(b.x + b.w / 2 - sideW / 2, b.h / 2, b.z + b.d / 2); addB(fR);
      // Lintel above door
      const lintel = new THREE.Mesh(new THREE.BoxGeometry(doorW, b.h - 4.8, t), wallMat);
      lintel.position.set(b.x, b.h - (b.h - 4.8) / 2, b.z + b.d / 2); addB(lintel);

      // Neon Door Frame + Roof Signboard
      const frame = new THREE.Mesh(new THREE.BoxGeometry(doorW + 0.8, 0.45, 0.6), trimMat);
      frame.position.set(b.x, 4.9, b.z + b.d / 2 + 0.35); addB(frame);

      const sign = new THREE.Mesh(
        new THREE.BoxGeometry(Math.min(b.w, 18), 3.0, 0.5),
        new THREE.MeshBasicMaterial({ map: makeTextSign(b.name, '#0b1222', '#' + b.color.toString(16).padStart(6, '0')) })
      );
      sign.position.set(b.x, b.h + 2.0, b.z + b.d / 2);
      addB(sign);

      // Interior Furnishings (Counter, Gold Vault / Weapon Rack / Terminal)
      const counter = new THREE.Mesh(new THREE.BoxGeometry(b.w * 0.45, 1.3, 1.8), new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.4 }));
      counter.position.set(b.x, 0.9, b.z - b.d * 0.22);
      addB(counter);

      if (b.action === 'heist' || b.action === 'vault') {
        const goldMat = new THREE.MeshPhysicalMaterial({ color: 0xfacc15, metalness: 0.92, roughness: 0.15, clearcoat: 0.6 });
        for (let g = -1; g <= 1; g++) {
          const bar = new THREE.Mesh(new THREE.BoxGeometry(2.2, 1.2, 1.4), goldMat);
          bar.position.set(b.x + g * 2.8, 2.1, b.z - b.d * 0.22);
          addB(bar);
        }
      }

      // Glowing Interior Action Beacon Pedestal
      const pad = new THREE.Mesh(
        new THREE.CylinderGeometry(1.9, 2.2, 0.25, 18),
        new THREE.MeshBasicMaterial({ color: b.color, transparent: true, opacity: 0.72 })
      );
      pad.position.set(b.x, 0.48, b.z + 1.0);
      addB(pad);

      // Wall Colliders (leaving front doorway open so player can walk right inside!)
      world.colliders.push(
        { minX: b.x - b.w / 2, maxX: b.x + b.w / 2, minZ: b.z - b.d / 2 - 0.6, maxZ: b.z - b.d / 2 + 0.6, maxY: b.h },
        { minX: b.x - b.w / 2 - 0.6, maxX: b.x - b.w / 2 + 0.6, minZ: b.z - b.d / 2, maxZ: b.z + b.d / 2, maxY: b.h },
        { minX: b.x + b.w / 2 - 0.6, maxX: b.x + b.w / 2 + 0.6, minZ: b.z - b.d / 2, maxZ: b.z + b.d / 2, maxY: b.h },
        { minX: b.x - b.w / 2, maxX: b.x - doorW / 2, minZ: b.z + b.d / 2 - 0.6, maxZ: b.z + b.d / 2 + 0.6, maxY: b.h },
        { minX: b.x + doorW / 2, maxX: b.x + b.w / 2, minZ: b.z + b.d / 2 - 0.6, maxZ: b.z + b.d / 2 + 0.6, maxY: b.h }
      );

      if (global.WorldStreamer) {
        WorldStreamer.registerObject(b.x, b.z, bGroup);
        world.colliders.slice(-5).forEach(c => WorldStreamer.registerCollider(c));
      } else {
        scene.add(bGroup);
      }
      world.buildings.push(b);
      world.pickups.push({
        id: 'b_' + b.id,
        x: b.x, z: b.z + 1.0,
        radius: 3.6,
        action: b.action,
        label: b.name,
        desc: b.desc,
        mesh: pad,
        cooldown: 0
      });
    },

    buildIGIAirfield(scene, world, tex) {
      const cx = -1500, cz = 1450;
      // Marked 440m Airfield Runway
      const rw = new THREE.Mesh(
        new THREE.PlaneGeometry(52, 440),
        new THREE.MeshStandardMaterial({ map: tex.runway, roughness: 0.72, metalness: 0.08 })
      );
      rw.rotation.x = -Math.PI / 2;
      rw.position.set(cx - 80, 0.14, cz);
      rw.receiveShadow = true;
      scene.add(rw);

      // 2 Open-Front Military Hangars
      const hangarMat = new THREE.MeshStandardMaterial({ map: tex.military, roughness: 0.78 });
      [-90, 90].forEach(dz => {
        const hx = cx + 65, hz = cz + dz;
        const back = new THREE.Mesh(new THREE.BoxGeometry(36, 13, 1.5), hangarMat); back.position.set(hx, 6.5, hz - 22); scene.add(back);
        const sideL = new THREE.Mesh(new THREE.BoxGeometry(1.5, 13, 44), hangarMat); sideL.position.set(hx - 18, 6.5, hz); scene.add(sideL);
        const sideR = new THREE.Mesh(new THREE.BoxGeometry(1.5, 13, 44), hangarMat); sideR.position.set(hx + 18, 6.5, hz); scene.add(sideR);
        const roof = new THREE.Mesh(new THREE.CylinderGeometry(19, 19, 44, 12, 1, false, 0, Math.PI), hangarMat);
        roof.rotation.z = Math.PI / 2; roof.rotation.y = Math.PI / 2;
        roof.position.set(hx, 13, hz); scene.add(roof);
        const hCols = [
          { minX: hx - 18, maxX: hx + 18, minZ: hz - 23, maxZ: hz - 21, maxY: 14 },
          { minX: hx - 19, maxX: hx - 17, minZ: hz - 22, maxZ: hz + 22, maxY: 14 },
          { minX: hx + 17, maxX: hx + 19, minZ: hz - 22, maxZ: hz + 22, maxY: 14 }
        ];
        hCols.forEach(c => { world.colliders.push(c); if (global.WorldStreamer) WorldStreamer.registerCollider(c); });
      });

      // Radar Control Dome
      const domeBase = new THREE.Mesh(new THREE.CylinderGeometry(12, 14, 14, 14), hangarMat);
      domeBase.position.set(cx + 125, 7, cz); scene.add(domeBase);
      const domeTop = new THREE.Mesh(new THREE.SphereGeometry(12, 16, 12), new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.45 }));
      domeTop.position.set(cx + 125, 16, cz); scene.add(domeTop);
      const dCol = { minX: cx + 111, maxX: cx + 139, minZ: cz - 14, maxZ: cz + 14, maxY: 26 };
      world.colliders.push(dCol); if (global.WorldStreamer) WorldStreamer.registerCollider(dCol);

      // 3 Climbable Sniper Watchtowers (Walk right up the angled ramp to snipe the base!)
      const towerCoords = [
        [cx - 140, cz - 130],
        [cx - 140, cz + 130],
        [cx + 110, cz - 155]
      ];
      const steelMat = new THREE.MeshStandardMaterial({ color: 0x334155, metalness: 0.65, roughness: 0.4 });
      const deckMat = new THREE.MeshStandardMaterial({ color: 0x475569, roughness: 0.7 });
      towerCoords.forEach(([tx, tz]) => {
        const H = 10.5;
        // 4 Support Legs
        [[-3.2, -3.2], [3.2, -3.2], [-3.2, 3.2], [3.2, 3.2]].forEach(([lx, lz]) => {
          const leg = new THREE.Mesh(new THREE.BoxGeometry(0.55, H, 0.55), steelMat);
          leg.position.set(tx + lx, H / 2, tz + lz); leg.castShadow = true; scene.add(leg);
        });
        // Top Sniper Deck
        const deck = new THREE.Mesh(new THREE.BoxGeometry(8, 0.5, 8), deckMat);
        deck.position.set(tx, H, tz); deck.receiveShadow = true; scene.add(deck);
        // Waist-high Sniper Cover Railings (leaving ramp entrance open on +Z)
        const rN = new THREE.Mesh(new THREE.BoxGeometry(8, 1.1, 0.3), steelMat); rN.position.set(tx, H + 0.6, tz - 3.85); scene.add(rN);
        const rW = new THREE.Mesh(new THREE.BoxGeometry(0.3, 1.1, 8), steelMat); rW.position.set(tx - 3.85, H + 0.6, tz); scene.add(rW);
        const rE = new THREE.Mesh(new THREE.BoxGeometry(0.3, 1.1, 8), steelMat); rE.position.set(tx + 3.85, H + 0.6, tz); scene.add(rE);
        // Walkable Stair-Ramp leading up from +Z
        const rampLen = 22;
        const rampMesh = new THREE.Mesh(new THREE.BoxGeometry(3.6, 0.4, Math.hypot(rampLen, H)), deckMat);
        rampMesh.position.set(tx, H / 2, tz + 4 + rampLen / 2);
        rampMesh.rotation.x = Math.atan2(H, rampLen);
        scene.add(rampMesh);

        // Register walkable platform & ramp for physics elevation
        world.walkables.push({ minX: tx - 4.2, maxX: tx + 4.2, minZ: tz - 4.2, maxZ: tz + 4.2, y0: H + 0.25, y1: H + 0.25, axis: 'flat' });
        world.walkables.push({ minX: tx - 2.2, maxX: tx + 2.2, minZ: tz + 4, maxZ: tz + 4 + rampLen, y0: H + 0.25, y1: 0.1, axis: 'z' });
      });

      // 6 Rotating Project IGI CCTV Security Cameras (Shootable!)
      const cctvSpots = [
        [cx - 48, cz - 140], [cx - 48, cz + 140], [cx + 35, cz - 45],
        [cx + 35, cz + 45], [cx - 110, cz], [cx + 95, cz + 120]
      ];
      cctvSpots.forEach(([kx, kz], idx) => {
        const g = new THREE.Group();
        const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.2, 0.25, 6.5, 6), steelMat);
        pole.position.y = 3.25; g.add(pole);
        const head = new THREE.Group();
        head.position.y = 6.5;
        const camBox = new THREE.Mesh(new THREE.BoxGeometry(0.7, 0.5, 1.2), new THREE.MeshStandardMaterial({ color: 0xe2e8f0 }));
        const lens = new THREE.Mesh(new THREE.SphereGeometry(0.22, 8, 8), new THREE.MeshBasicMaterial({ color: 0xef4444 }));
        lens.position.z = 0.62;
        const cone = new THREE.Mesh(
          new THREE.ConeGeometry(8, 28, 12, 1, true),
          new THREE.MeshBasicMaterial({ color: 0xef4444, transparent: true, opacity: 0.14, side: THREE.DoubleSide })
        );
        cone.rotation.x = -Math.PI / 2.6;
        cone.position.set(0, -3.5, 13);
        head.add(camBox, lens, cone);
        g.add(head);
        g.position.set(kx, 0, kz);
        scene.add(g);
        world.cctvs.push({ id: idx, x: kx, y: 6.5, z: kz, head, group: g, alive: true, phase: idx * 1.1 });
      });

      // 2 Sabotagable Base Alarm Panels
      [[cx + 42, cz - 10], [cx - 35, cz + 85]].forEach(([ax, az], idx) => {
        const box = new THREE.Mesh(
          new THREE.BoxGeometry(1.4, 2.2, 0.8),
          new THREE.MeshStandardMaterial({ color: 0xef4444, emissive: 0xef4444, emissiveIntensity: 0.6 })
        );
        box.position.set(ax, 1.2, az);
        scene.add(box);
        world.alarms.push({ id: idx, x: ax, z: az, mesh: box, active: true });
      });

      // 14 Explosive Red Fuel Barrels (Airfield + Harbor + Canyon)
      const barrelCoords = [
        [cx - 25, cz - 60], [cx - 22, cz - 58], [cx + 25, cz - 75], [cx + 28, cz + 70],
        [cx - 45, cz + 40], [cx + 55, cz + 15], [cx - 10, cz + 115], [cx - 105, cz - 45],
        [52, 42], [-58, 56], [-1610, -1355], [-1645, -1310], [1540, -1480], [1490, 1465]
      ];
      const barrelMat = new THREE.MeshStandardMaterial({ color: 0xdc2626, roughness: 0.35, metalness: 0.45 });
      const bandMat = new THREE.MeshStandardMaterial({ color: 0xfacc15, roughness: 0.4 });
      const useBarrelGLB = !!(global.AssetManager && AssetManager.has('fuel_barrel'));
      barrelCoords.forEach(([bx, bz], idx) => {
        let bg = null;
        if (useBarrelGLB) {
          const inst = AssetManager.instantiate('fuel_barrel');
          if (inst) bg = inst.group;
        }
        if (!bg) {
          bg = new THREE.Group();
          const cyl = new THREE.Mesh(new THREE.CylinderGeometry(0.62, 0.62, 1.55, 10), barrelMat);
          cyl.position.y = 0.78; cyl.castShadow = true;
          const band = new THREE.Mesh(new THREE.CylinderGeometry(0.64, 0.64, 0.25, 10), bandMat);
          band.position.y = 0.8;
          bg.add(cyl, band);
        }
        bg.position.set(bx, 0, bz);
        scene.add(bg);
        world.barrels.push({ id: idx, x: bx, z: bz, mesh: bg, alive: true });
      });
    },

    buildBiomeLandmarks(scene, world, tex) {
      const addChunkObj = (x, z, obj) => {
        if (global.WorldStreamer) WorldStreamer.registerObject(x, z, obj);
        else scene.add(obj);
      };
      const pushCol = col => {
        world.colliders.push(col);
        if (global.WorldStreamer) WorldStreamer.registerCollider(col);
      };

      // Red Canyon Mesas (Chunked)
      const mesaMat = new THREE.MeshStandardMaterial({ map: tex.desert, color: 0xc26133, roughness: 0.92 });
      [[-1450, -1520, 95, 58], [-1920, -1180, 120, 74], [-1780, -1680, 88, 62], [-1250, -1180, 75, 48]].forEach(([x, z, r, h]) => {
        const m = new THREE.Mesh(new THREE.CylinderGeometry(r * 0.62, r, h, 7), mesaMat);
        m.position.set(x, h / 2, z); m.castShadow = true; m.receiveShadow = true; addChunkObj(x, z, m);
        pushCol({ minX: x - r * 0.72, maxX: x + r * 0.72, minZ: z - r * 0.72, maxZ: z + r * 0.72, maxY: h });
      });

      // Alpine Glacier Snow Peaks (Chunked)
      const peakMat = new THREE.MeshStandardMaterial({ map: tex.snow, color: 0xe2f1fb, roughness: 0.75 });
      [[1780, -1720, 120, 115], [1320, -1820, 100, 92], [1940, -1340, 110, 98]].forEach(([x, z, r, h]) => {
        const p = new THREE.Mesh(new THREE.ConeGeometry(r, h, 7), peakMat);
        p.position.set(x, h / 2, z); p.castShadow = true; addChunkObj(x, z, p);
        pushCol({ minX: x - r * 0.65, maxX: x + r * 0.65, minZ: z - r * 0.65, maxZ: z + r * 0.65, maxY: h });
      });

      // Volcanic Caldera Glowing Magma Lakes & Obsidian Rims (Chunked)
      const lavaMat = new THREE.MeshBasicMaterial({ color: 0xf97316 });
      const rockMat = new THREE.MeshStandardMaterial({ color: 0x1c1917, roughness: 0.9 });
      [[1680, 1620, 95], [1280, 1660, 68]].forEach(([x, z, r]) => {
        const g = new THREE.Group();
        const lake = new THREE.Mesh(new THREE.CircleGeometry(r, 18), lavaMat);
        lake.rotation.x = -Math.PI / 2; lake.position.set(x, 0.14, z);
        const rim = new THREE.Mesh(new THREE.TorusGeometry(r, 7, 8, 18), rockMat);
        rim.rotation.x = Math.PI / 2; rim.position.set(x, 2.5, z);
        g.add(lake, rim);
        addChunkObj(x, z, g);
      });

      // Phase 3 InstancedMesh Batch #3 & #4: 36 Harbor Palms + 42 Glacier Pines (5 draw calls instead of 342!)
      const trunkMat = new THREE.MeshStandardMaterial({ color: 0x5c4033, roughness: 0.95 });
      const pineMat = new THREE.MeshStandardMaterial({ color: 0x166534, roughness: 0.85 });
      const palmMat = new THREE.MeshStandardMaterial({ color: 0x22c55e, roughness: 0.8 });
      const dummy = new THREE.Object3D();

      const palms = [];
      for (let i = 0; i < 36; i++) {
        const ang = (i / 36) * Math.PI * 2;
        palms.push([Math.cos(ang) * 355, Math.sin(ang) * 355]);
      }
      const palmTrunks = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.32, 0.48, 7.5, 6), trunkMat, palms.length);
      const palmFronds = new THREE.InstancedMesh(new THREE.BoxGeometry(3.8, 0.22, 0.9), palmMat, palms.length * 5);
      palms.forEach(([x, z], i) => {
        dummy.position.set(x, 3.75, z);
        dummy.rotation.set(0, 0, 0);
        dummy.scale.set(1, 1, 1);
        dummy.updateMatrix();
        palmTrunks.setMatrixAt(i, dummy.matrix);
        for (let a = 0; a < 5; a++) {
          const ang = (a / 5) * Math.PI * 2;
          dummy.position.set(x + Math.cos(ang) * 1.8, 7.5, z + Math.sin(ang) * 1.8);
          dummy.rotation.set(0, -ang, -0.28);
          dummy.updateMatrix();
          palmFronds.setMatrixAt(i * 5 + a, dummy.matrix);
        }
      });
      palmTrunks.instanceMatrix.needsUpdate = true;
      palmFronds.instanceMatrix.needsUpdate = true;
      scene.add(palmTrunks, palmFronds);
      if (global.WorldStreamer) {
        WorldStreamer.registerInstancedBatch('harbor_palm_trunks', palmTrunks, palms.length);
        WorldStreamer.registerInstancedBatch('harbor_palm_fronds', palmFronds, palms.length * 5);
      }

      const pines = [];
      for (let i = 0; i < 42; i++) {
        const px = 1150 + ((i * 193) % 900);
        const pz = -1950 + ((i * 271) % 850);
        if (Math.hypot(px - 1560, pz + 1520) > 65) pines.push([px, pz]);
      }
      if (pines.length > 0) {
        const pineTrunks = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.32, 0.48, 5.5, 6), trunkMat, pines.length);
        const pineLow    = new THREE.InstancedMesh(new THREE.ConeGeometry(3.2, 6, 7), pineMat, pines.length);
        const pineTop    = new THREE.InstancedMesh(new THREE.ConeGeometry(2.3, 5, 7), pineMat, pines.length);
        pines.forEach(([x, z], i) => {
          dummy.rotation.set(0, 0, 0); dummy.scale.set(1, 1, 1);
          dummy.position.set(x, 2.75, z); dummy.updateMatrix(); pineTrunks.setMatrixAt(i, dummy.matrix);
          dummy.position.set(x, 6.2, z);  dummy.updateMatrix(); pineLow.setMatrixAt(i, dummy.matrix);
          dummy.position.set(x, 9.2, z);  dummy.updateMatrix(); pineTop.setMatrixAt(i, dummy.matrix);
        });
        pineTrunks.instanceMatrix.needsUpdate = true;
        pineLow.instanceMatrix.needsUpdate = true;
        pineTop.instanceMatrix.needsUpdate = true;
        scene.add(pineTrunks, pineLow, pineTop);
        if (global.WorldStreamer) {
          WorldStreamer.registerInstancedBatch('glacier_pine_trunks', pineTrunks, pines.length);
          WorldStreamer.registerInstancedBatch('glacier_pine_low', pineLow, pines.length);
          WorldStreamer.registerInstancedBatch('glacier_pine_top', pineTop, pines.length);
        }
      }
    },

    buildStuntRamp(scene, world, x, z, yaw) {
      const len = 18, w = 8.5, h = 4.2;
      const rampMat = new THREE.MeshStandardMaterial({ color: 0xf97316, roughness: 0.45, metalness: 0.25 });
      const stripeMat = new THREE.MeshBasicMaterial({ color: 0xfef08a });
      const g = new THREE.Group();
      const slab = new THREE.Mesh(new THREE.BoxGeometry(w, 0.5, Math.hypot(len, h)), rampMat);
      slab.position.set(0, h / 2, 0);
      slab.rotation.x = -Math.atan2(h, len);
      slab.castShadow = true; slab.receiveShadow = true;
      const stripe = new THREE.Mesh(new THREE.BoxGeometry(1.4, 0.55, Math.hypot(len, h) * 0.85), stripeMat);
      stripe.position.copy(slab.position); stripe.rotation.copy(slab.rotation);
      g.add(slab, stripe);
      g.position.set(x, 0, z);
      g.rotation.y = yaw;
      if (global.WorldStreamer) WorldStreamer.registerObject(x, z, g);
      else scene.add(g);
      world.stuntRamps.push({ x, z, yaw, len, w, h });
    },

    applyTimeOfDay(scene, world, preset) {
      world.timePreset = preset;
      const skyTex = TextureLab.buildSkyTexture(preset);
      if (world.skyMesh.material.map) world.skyMesh.material.map.dispose();
      world.skyMesh.material.map = skyTex;
      world.skyMesh.material.needsUpdate = true;

      if (preset === 'day') {
        world.sunLight.color.setHex(0xfff6e5);
        world.sunLight.intensity = 1.4;
        world.hemiLight.color.setHex(0xcbe8ff);
        world.hemiLight.groundColor.setHex(0x3a4a3f);
        world.hemiLight.intensity = 0.85;
        world.sunOrb.material.color.setHex(0xfff7cc);
        world.sunOrb.position.set(1700, 2200, 1200);
        scene.fog = new THREE.FogExp2(0xaad5f5, 0.00042);
        scene.background = new THREE.Color(0x5eb3e8);
      } else if (preset === 'sunset') {
        world.sunLight.color.setHex(0xff8c42);
        world.sunLight.intensity = 1.3;
        world.hemiLight.color.setHex(0xfdba74);
        world.hemiLight.groundColor.setHex(0x2d1e2f);
        world.hemiLight.intensity = 0.72;
        world.sunOrb.material.color.setHex(0xff6b2b);
        world.sunOrb.position.set(-2200, 720, -1400);
        scene.fog = new THREE.FogExp2(0xc26a4a, 0.00055);
        scene.background = new THREE.Color(0x8c3d2b);
      } else if (preset === 'night') {
        world.sunLight.color.setHex(0x7dd3fc);
        world.sunLight.intensity = 0.52;
        world.hemiLight.color.setHex(0x1e3a5f);
        world.hemiLight.groundColor.setHex(0x0a0f1c);
        world.hemiLight.intensity = 0.58;
        world.sunOrb.material.color.setHex(0xe2f1ff);
        world.sunOrb.position.set(1400, 2000, -1600);
        scene.fog = new THREE.FogExp2(0x070e1f, 0.00062);
        scene.background = new THREE.Color(0x071024);
      } else { // storm
        world.sunLight.color.setHex(0x94a3b8);
        world.sunLight.intensity = 0.65;
        world.hemiLight.color.setHex(0x475569);
        world.hemiLight.groundColor.setHex(0x1e293b);
        world.hemiLight.intensity = 0.68;
        world.sunOrb.material.color.setHex(0x64748b);
        world.sunOrb.position.set(600, 1800, 800);
        scene.fog = new THREE.FogExp2(0x283548, 0.00088);
        scene.background = new THREE.Color(0x283548);
      }

      const isDark = (preset === 'night' || preset === 'sunset' || preset === 'storm');
      world.nightEmissives.forEach(m => { m.emissiveIntensity = preset === 'night' ? 0.92 : (isDark ? 0.48 : 0.06); });
      world.streetLights.forEach(m => { m.emissiveIntensity = preset === 'night' ? 1.8 : (isDark ? 1.1 : 0.2); });
      if (world.rainPoints) world.rainPoints.visible = (preset === 'storm');

      // Regenerate PMREM Reflection Environment so metallic clearcoat cars reflect the live sky!
      if (world.pmremGen) {
        try {
          const envScene = new THREE.Scene();
          const envSphere = new THREE.Mesh(
            new THREE.SphereGeometry(50, 16, 12),
            new THREE.MeshBasicMaterial({ map: skyTex, side: THREE.BackSide })
          );
          envScene.add(envSphere);
          if (world.envTex) world.envTex.dispose();
          world.envTex = world.pmremGen.fromScene(envScene, 0.04).texture;
          scene.environment = world.envTex;
        } catch (e) {}
      }
    }
  };

  global.WorldBuilder = WorldBuilder;
})(window);
