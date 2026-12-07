(function(global) {
  'use strict';

  const EntityFactory = {
    createVehicleMesh(spec, tex, paintHex) {
      // Phase 1: Prefer cached GLB model when available (with automatic procedural fallback)
      const glbMap = {
        hypercar: 'apex_gtr',
        interceptor: 'vortex_muscle',
        police: 'metro_police',
        chopper: 'apache_chopper'
      };
      const glbId = glbMap[spec.type];
      if (glbId && global.AssetManager && AssetManager.has(glbId)) {
        const inst = AssetManager.instantiate(glbId, {
          paintHex: (spec.isPolice || spec.isChopper) ? undefined : (paintHex !== undefined ? paintHex : spec.color)
        });
        if (inst) {
          const group = new THREE.Group();
          group.add(inst.group);

          // Grounded Contact Shadow
          const shadowPlane = new THREE.Mesh(
            new THREE.PlaneGeometry(spec.isChopper ? 9.5 : 3.2, spec.isChopper ? 11.5 : 6.0),
            new THREE.MeshBasicMaterial({ map: tex.contactShadow, transparent: true, depthWrite: false })
          );
          shadowPlane.rotation.x = -Math.PI / 2;
          shadowPlane.position.y = 0.05;
          group.add(shadowPlane);

          const refs = {
            bodyMat: inst.paintMat,
            tailMat: null,
            wheels: [],
            flames: [],
            headBeams: [],
            rotors: [],
            sirenL: null,
            sirenR: null,
            assetSource: 'glb:' + glbId
          };

          const wheelNames = ['wheel_fl', 'wheel_fr', 'wheel_rl', 'wheel_rr'];
          wheelNames.forEach(wn => {
            const node = inst.group.getObjectByName(wn);
            if (node) refs.wheels.push(node);
          });

          const rm = inst.group.getObjectByName('rotor_main');
          const rt = inst.group.getObjectByName('rotor_tail');
          if (rm) refs.rotors.push(rm);
          if (rt) refs.rotors.push(rt);

          refs.sirenL = inst.group.getObjectByName('siren_l') || null;
          refs.sirenR = inst.group.getObjectByName('siren_r') || null;

          const tlNode = inst.group.getObjectByName('taillight');
          if (tlNode) {
            tlNode.traverse(o => { if (o.isMesh && o.material && !refs.tailMat) refs.tailMat = o.material; });
          }

          // Attach volumetric night headlight cones to GLB headlight nodes
          ['headlight_l', 'headlight_r'].forEach(hn => {
            const hNode = inst.group.getObjectByName(hn);
            if (hNode) {
              const beam = new THREE.Mesh(
                new THREE.ConeGeometry(2.6, 18, 10, 1, true),
                new THREE.MeshBasicMaterial({ color: 0xbae6fd, transparent: true, opacity: 0.12, depthWrite: false, side: THREE.DoubleSide })
              );
              beam.rotation.x = -Math.PI / 2;
              beam.position.set(0, -0.05, 9.0);
              beam.visible = false;
              hNode.add(beam);
              refs.headBeams.push(beam);
            }
          });

          // Attach plasma nitro flames to GLB exhaust nodes
          ['exhaust_l', 'exhaust_r'].forEach(en => {
            const eNode = inst.group.getObjectByName(en);
            if (eNode) {
              const flame = new THREE.Mesh(
                new THREE.ConeGeometry(0.16, 1.5, 8),
                new THREE.MeshBasicMaterial({ color: 0x38bdf8, transparent: true, opacity: 0.88 })
              );
              flame.rotation.x = -Math.PI / 2;
              flame.position.set(0, 0, -0.82);
              flame.visible = false;
              eNode.add(flame);
              refs.flames.push(flame);
            }
          });

          return { group, refs };
        }
      }

      const group = new THREE.Group();
      const bodyColor = paintHex !== undefined ? paintHex : spec.color;

      const bodyMat = new THREE.MeshPhysicalMaterial({
        color: bodyColor,
        metalness: 0.72,
        roughness: 0.18,
        clearcoat: 1.0,
        clearcoatRoughness: 0.07,
        envMapIntensity: 1.35
      });
      const darkTrim = new THREE.MeshStandardMaterial({ color: 0x111827, roughness: 0.45, metalness: 0.4 });
      const glassMat = new THREE.MeshPhysicalMaterial({ color: 0x091322, metalness: 0.85, roughness: 0.08, clearcoat: 1.0 });
      const chromeMat = new THREE.MeshStandardMaterial({ color: 0xe2e8f0, metalness: 0.95, roughness: 0.1 });
      const headMat = new THREE.MeshBasicMaterial({ color: 0xe0f2fe });
      const tailMat = new THREE.MeshStandardMaterial({ color: 0xdc2626, emissive: 0xef4444, emissiveIntensity: 0.7 });
      const tireMat = new THREE.MeshStandardMaterial({ color: 0x171717, roughness: 0.85 });
      const rimMat = new THREE.MeshStandardMaterial({ color: 0xcbd5e1, metalness: 0.85, roughness: 0.2 });
      const caliperMat = new THREE.MeshBasicMaterial({ color: 0xef4444 });

      const refs = {
        bodyMat,
        tailMat,
        wheels: [],
        flames: [],
        headBeams: [],
        rotors: [],
        sirenL: null,
        sirenR: null
      };

      // Grounded Contact Shadow
      const shadowPlane = new THREE.Mesh(
        new THREE.PlaneGeometry(spec.isChopper ? 9.5 : 3.2, spec.isChopper ? 11.5 : 6.0),
        new THREE.MeshBasicMaterial({ map: tex.contactShadow, transparent: true, depthWrite: false })
      );
      shadowPlane.rotation.x = -Math.PI / 2;
      shadowPlane.position.y = 0.05;
      group.add(shadowPlane);

      if (spec.isChopper) {
        // Apache Strike Chopper
        const fuse = new THREE.Mesh(new THREE.BoxGeometry(2.3, 1.9, 6.8), bodyMat);
        fuse.position.y = 2.1; fuse.castShadow = true; group.add(fuse);
        const nose = new THREE.Mesh(new THREE.ConeGeometry(1.3, 2.8, 6), glassMat);
        nose.rotation.x = Math.PI / 2; nose.position.set(0, 2.0, 4.4); group.add(nose);
        const boom = new THREE.Mesh(new THREE.BoxGeometry(0.65, 0.75, 6.2), bodyMat);
        boom.position.set(0, 2.35, -5.8); group.add(boom);
        const fin = new THREE.Mesh(new THREE.BoxGeometry(0.25, 2.2, 1.2), bodyMat);
        fin.position.set(0, 3.1, -8.6); group.add(fin);
        // Stub wings + rocket pods
        const wings = new THREE.Mesh(new THREE.BoxGeometry(6.2, 0.28, 1.3), darkTrim);
        wings.position.set(0, 1.85, 0.6); group.add(wings);
        [-2.7, 2.7].forEach(wx => {
          const pod = new THREE.Mesh(new THREE.CylinderGeometry(0.35, 0.35, 1.8, 8), darkTrim);
          pod.rotation.x = Math.PI / 2; pod.position.set(wx, 1.55, 0.8); group.add(pod);
        });
        // Skids
        [-1.3, 1.3].forEach(sx => {
          const skid = new THREE.Mesh(new THREE.CylinderGeometry(0.1, 0.1, 5.2, 6), darkTrim);
          skid.rotation.x = Math.PI / 2; skid.position.set(sx, 0.4, 0.3); group.add(skid);
        });
        // Main Rotor
        const rotorHub = new THREE.Group();
        rotorHub.position.set(0, 3.45, 0.2);
        const b1 = new THREE.Mesh(new THREE.BoxGeometry(11.5, 0.08, 0.42), darkTrim);
        const b2 = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.08, 11.5), darkTrim);
        rotorHub.add(b1, b2);
        group.add(rotorHub);
        refs.rotors.push(rotorHub);
        return { group, refs };
      }

      if (spec.type === 'superbike') {
        const frame = new THREE.Mesh(new THREE.BoxGeometry(0.75, 0.72, 2.35), bodyMat);
        frame.position.y = 0.78; frame.castShadow = true; group.add(frame);
        const cowl = new THREE.Mesh(new THREE.BoxGeometry(0.62, 0.48, 0.9), glassMat);
        cowl.position.set(0, 1.18, 0.62); cowl.rotation.x = -0.35; group.add(cowl);
        [0.95, -0.95].forEach(wz => {
          const w = new THREE.Mesh(new THREE.CylinderGeometry(0.38, 0.38, 0.24, 14), tireMat);
          w.rotation.z = Math.PI / 2; w.position.set(0, 0.38, wz); group.add(w);
          refs.wheels.push(w);
        });
        const hl = new THREE.Mesh(new THREE.BoxGeometry(0.45, 0.22, 0.12), headMat);
        hl.position.set(0, 0.95, 1.2); group.add(hl);
        const tl = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.16, 0.12), tailMat);
        tl.position.set(0, 0.92, -1.2); group.add(tl);
        return { group, refs };
      }

      // Sculpted Sports / Police / Armored SUV Chassis
      const isTall = (spec.type === 'suv' || spec.type === 'convoy');
      const len = isTall ? 5.2 : 4.65;
      const wid = isTall ? 2.28 : 2.08;
      const baseH = isTall ? 0.98 : 0.66;

      // Lower chassis + sculpted hood
      const lower = new THREE.Mesh(new THREE.BoxGeometry(wid, baseH, len), bodyMat);
      lower.position.y = 0.42 + baseH / 2;
      lower.castShadow = true; lower.receiveShadow = true;
      group.add(lower);

      // Front aerodynamic splitter & side skirts
      const splitter = new THREE.Mesh(new THREE.BoxGeometry(wid + 0.08, 0.14, 0.55), darkTrim);
      splitter.position.set(0, 0.34, len / 2 - 0.12);
      group.add(splitter);

      // Greenhouse / Cabin
      const cabH = isTall ? 0.85 : 0.58;
      const cabLen = isTall ? 3.2 : 2.15;
      const cabin = new THREE.Mesh(new THREE.BoxGeometry(wid * 0.84, cabH, cabLen), glassMat);
      cabin.position.set(0, 0.42 + baseH + cabH / 2 - 0.05, isTall ? -0.35 : -0.22);
      cabin.castShadow = true;
      group.add(cabin);

      // Painted roof cap
      const roof = new THREE.Mesh(new THREE.BoxGeometry(wid * 0.8, 0.12, cabLen * 0.78), bodyMat);
      roof.position.set(0, 0.42 + baseH + cabH - 0.03, isTall ? -0.35 : -0.24);
      group.add(roof);

      // Side Mirrors
      [-1, 1].forEach(s => {
        const mir = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.14, 0.22), bodyMat);
        mir.position.set(s * (wid * 0.52), 0.42 + baseH + 0.14, 0.52);
        group.add(mir);
      });

      // Carbon GT Wing Spoiler (Hypercar / Interceptor)
      if (!isTall && !spec.isPolice) {
        const wing = new THREE.Mesh(new THREE.BoxGeometry(wid * 0.96, 0.08, 0.42), darkTrim);
        wing.position.set(0, 0.42 + baseH + 0.34, -len / 2 + 0.22);
        const sL = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.34, 0.24), darkTrim);
        sL.position.set(-0.62, 0.42 + baseH + 0.17, -len / 2 + 0.22);
        const sR = sL.clone(); sR.position.x = 0.62;
        group.add(wing, sL, sR);
      }

      // Police Flashing Lightbar
      if (spec.isPolice) {
        const barBase = new THREE.Mesh(new THREE.BoxGeometry(1.3, 0.12, 0.35), darkTrim);
        barBase.position.set(0, 0.42 + baseH + cabH + 0.06, -0.15);
        const sL = new THREE.Mesh(new THREE.BoxGeometry(0.56, 0.18, 0.32), new THREE.MeshBasicMaterial({ color: 0xef4444 }));
        sL.position.set(-0.34, 0.42 + baseH + cabH + 0.14, -0.15);
        const sR = new THREE.Mesh(new THREE.BoxGeometry(0.56, 0.18, 0.32), new THREE.MeshBasicMaterial({ color: 0x3b82f6 }));
        sR.position.set(0.34, 0.42 + baseH + cabH + 0.14, -0.15);
        group.add(barBase, sL, sR);
        refs.sirenL = sL; refs.sirenR = sR;
      }

      // LED Headlights + Volumetric Night Beams
      [-0.68, 0.68].forEach(hx => {
        const hl = new THREE.Mesh(new THREE.BoxGeometry(0.46, 0.18, 0.12), headMat);
        hl.position.set(hx, 0.42 + baseH * 0.58, len / 2 + 0.02);
        group.add(hl);

        const beam = new THREE.Mesh(
          new THREE.ConeGeometry(2.6, 18, 10, 1, true),
          new THREE.MeshBasicMaterial({ color: 0xbae6fd, transparent: true, opacity: 0.12, depthWrite: false, side: THREE.DoubleSide })
        );
        beam.rotation.x = -Math.PI / 2;
        beam.position.set(hx, 0.65, len / 2 + 9.0);
        beam.visible = false;
        group.add(beam);
        refs.headBeams.push(beam);
      });

      // Full-Width Rear LED Tail Lights
      const tl = new THREE.Mesh(new THREE.BoxGeometry(wid * 0.88, 0.18, 0.12), tailMat);
      tl.position.set(0, 0.42 + baseH * 0.62, -len / 2 - 0.02);
      group.add(tl);

      // Twin Chrome Exhausts + Plasma Nitro Flames
      [-0.52, 0.52].forEach(ex => {
        const pipe = new THREE.Mesh(new THREE.CylinderGeometry(0.09, 0.09, 0.35, 8), chromeMat);
        pipe.rotation.x = Math.PI / 2;
        pipe.position.set(ex, 0.38, -len / 2 - 0.08);
        group.add(pipe);
        const flame = new THREE.Mesh(
          new THREE.ConeGeometry(0.16, 1.5, 8),
          new THREE.MeshBasicMaterial({ color: 0x38bdf8, transparent: true, opacity: 0.88 })
        );
        flame.rotation.x = -Math.PI / 2;
        flame.position.set(ex, 0.38, -len / 2 - 0.9);
        flame.visible = false;
        group.add(flame);
        refs.flames.push(flame);
      });

      // 4 Alloy Wheels + Red Brake Calipers
      const wheelZ = len * 0.31;
      const wheelX = wid * 0.51;
      [[-wheelX, wheelZ], [wheelX, wheelZ], [-wheelX, -wheelZ], [wheelX, -wheelZ]].forEach(([wx, wz]) => {
        const wg = new THREE.Group();
        const tire = new THREE.Mesh(new THREE.CylinderGeometry(0.4, 0.4, 0.3, 14), tireMat);
        tire.rotation.z = Math.PI / 2;
        const rim = new THREE.Mesh(new THREE.CylinderGeometry(0.25, 0.25, 0.32, 8), rimMat);
        rim.rotation.z = Math.PI / 2;
        const cal = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.16, 0.16), caliperMat);
        cal.position.set(0, 0.08, 0.14);
        wg.add(tire, rim, cal);
        wg.position.set(wx, 0.4, wz);
        group.add(wg);
        refs.wheels.push(wg);
      });

      return { group, refs };
    },

    createHumanMesh(role, tex) {
      // Phase 1: Prefer cached GLB character template for player, guard & SWAT
      const charMap = {
        player: 'rogue_player',
        guard: 'igi_guard',
        swat: 'swat_operator'
      };
      const charId = charMap[role];
      if (charId && global.AssetManager && AssetManager.has(charId)) {
        const inst = AssetManager.instantiate(charId);
        if (inst) {
          const group = new THREE.Group();
          const shadow = new THREE.Mesh(
            new THREE.PlaneGeometry(1.4, 1.4),
            new THREE.MeshBasicMaterial({ map: tex.contactShadow, transparent: true, depthWrite: false })
          );
          shadow.rotation.x = -Math.PI / 2;
          shadow.position.y = 0.04;
          group.add(shadow);
          group.add(inst.group);

          const rig  = inst.group.getObjectByName('rig')   || inst.group;
          const legL = inst.group.getObjectByName('leg_l') || new THREE.Object3D();
          const legR = inst.group.getObjectByName('leg_r') || new THREE.Object3D();
          const armL = inst.group.getObjectByName('arm_l') || new THREE.Object3D();
          const armR = inst.group.getObjectByName('arm_r') || new THREE.Object3D();
          const head = inst.group.getObjectByName('head')  || new THREE.Object3D();
          head.traverse(o => { if (o.isMesh) o.userData.isHead = true; });

          let visionCone = null;
          if (role === 'guard' || role === 'swat' || role === 'boss') {
            visionCone = new THREE.Mesh(
              new THREE.CircleGeometry(22, 18, -0.45 + Math.PI / 2, 0.9),
              new THREE.MeshBasicMaterial({ color: 0xfacc15, transparent: true, opacity: 0.16, depthWrite: false, side: THREE.DoubleSide })
            );
            visionCone.rotation.x = -Math.PI / 2;
            visionCone.position.y = 0.09;
            group.add(visionCone);
          }
          return { group, rig, legL, legR, armL, armR, head, visionCone, assetSource: 'glb:' + charId };
        }
      }

      const group = new THREE.Group();
      const colors = {
        player: { shirt: 0x0f172a, accent: 0xf97316, pants: 0x1e293b, skin: 0xe5b894 },
        guard:  { shirt: 0x365314, accent: 0xef4444, pants: 0x1f2937, skin: 0xdcb08a },
        swat:   { shirt: 0x1e293b, accent: 0x38bdf8, pants: 0x0f172a, skin: 0x111827 },
        boss:   { shirt: 0x7f1d1d, accent: 0xfacc15, pants: 0x18181b, skin: 0xe0b28c },
        civ:    { shirt: [0x2563eb, 0x059669, 0xd97706, 0x7c3aed][Math.floor(Math.random() * 4)], accent: 0xf8fafc, pants: 0x334155, skin: 0xe2b48e }
      }[role] || { shirt: 0x475569, accent: 0x94a3b8, pants: 0x1e293b, skin: 0xe5b894 };

      const shirtMat = new THREE.MeshStandardMaterial({ color: colors.shirt, roughness: 0.72 });
      const vestMat  = new THREE.MeshStandardMaterial({ color: colors.accent, roughness: 0.5 });
      const pantsMat = new THREE.MeshStandardMaterial({ color: colors.pants, roughness: 0.85 });
      const skinMat  = new THREE.MeshStandardMaterial({ color: colors.skin, roughness: 0.65 });
      const gunMat   = new THREE.MeshStandardMaterial({ color: 0x111827, metalness: 0.75, roughness: 0.3 });

      const shadow = new THREE.Mesh(
        new THREE.PlaneGeometry(1.4, 1.4),
        new THREE.MeshBasicMaterial({ map: tex.contactShadow, transparent: true, depthWrite: false })
      );
      shadow.rotation.x = -Math.PI / 2; shadow.position.y = 0.04; group.add(shadow);

      const rig = new THREE.Group();
      group.add(rig);

      // Legs
      const legL = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.82, 0.26), pantsMat);
      legL.position.set(-0.16, 0.42, 0); legL.castShadow = true;
      const legR = legL.clone(); legR.position.x = 0.16;

      // Torso + Tactical Vest
      const torso = new THREE.Mesh(new THREE.BoxGeometry(0.62, 0.74, 0.34), shirtMat);
      torso.position.set(0, 1.18, 0); torso.castShadow = true;
      const vest = new THREE.Mesh(new THREE.BoxGeometry(0.66, 0.46, 0.38), vestMat);
      vest.position.set(0, 1.24, 0);

      // Head (tagged for exact 2.5x-3.0x headshot raycast!)
      const head = new THREE.Mesh(new THREE.SphereGeometry(0.22, 12, 10), skinMat);
      head.position.set(0, 1.74, 0); head.castShadow = true;
      head.userData.isHead = true;
      const helmet = new THREE.Mesh(new THREE.BoxGeometry(0.46, 0.18, 0.48), vestMat);
      helmet.position.set(0, 1.84, 0);
      helmet.userData.isHead = true;

      // Arms + Held Weapon
      const armL = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.68, 0.2), shirtMat);
      armL.position.set(-0.42, 1.18, 0.04);
      const armR = new THREE.Group();
      armR.position.set(0.42, 1.38, 0.04);
      const armRMesh = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.68, 0.2), shirtMat);
      armRMesh.position.y = -0.22;
      armR.add(armRMesh);

      if (role !== 'civ') {
        const rifle = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.14, 0.88), gunMat);
        rifle.position.set(0, -0.35, 0.42);
        armR.add(rifle);
      }

      rig.add(legL, legR, torso, vest, head, helmet, armL, armR);

      // Enemy Ground Vision Cone (Project IGI Stealth Indicator)
      let visionCone = null;
      if (role === 'guard' || role === 'swat' || role === 'boss') {
        visionCone = new THREE.Mesh(
          new THREE.CircleGeometry(22, 18, -0.45 + Math.PI / 2, 0.9),
          new THREE.MeshBasicMaterial({ color: 0xfacc15, transparent: true, opacity: 0.16, depthWrite: false, side: THREE.DoubleSide })
        );
        visionCone.rotation.x = -Math.PI / 2;
        visionCone.position.y = 0.09;
        group.add(visionCone);
      }

      return { group, rig, legL, legR, armL, armR, head, visionCone };
    },

    createFPWeaponGroup() {
      if (global.AssetManager && AssetManager.has('vortex47_fp')) {
        const inst = AssetManager.instantiate('vortex47_fp', { disableShadows: true });
        if (inst) {
          const g = new THREE.Group();
          g.add(inst.group);
          const flash = new THREE.Mesh(
            new THREE.SphereGeometry(0.14, 8, 8),
            new THREE.MeshBasicMaterial({ color: 0xfef08a, transparent: true, opacity: 0.9 })
          );
          const muzzle = inst.group.getObjectByName('muzzle_point');
          if (muzzle) {
            flash.position.copy(muzzle.position);
          } else {
            flash.position.set(0, 0.02, -0.80);
          }
          flash.visible = false;
          g.add(flash);
          g.position.set(0.28, -0.24, -0.52);
          g.userData.flash = flash;
          g.userData.assetSource = 'glb:vortex47_fp';
          return g;
        }
      }

      const g = new THREE.Group();
      const bodyMat = new THREE.MeshStandardMaterial({ color: 0x18181b, metalness: 0.78, roughness: 0.28 });
      const railMat = new THREE.MeshStandardMaterial({ color: 0x334155, metalness: 0.65, roughness: 0.4 });
      const glowMat = new THREE.MeshBasicMaterial({ color: 0xef4444 });

      const rec = new THREE.Mesh(new THREE.BoxGeometry(0.11, 0.15, 0.62), bodyMat);
      const barrel = new THREE.Mesh(new THREE.CylinderGeometry(0.025, 0.025, 0.45, 8), railMat);
      barrel.rotation.x = Math.PI / 2; barrel.position.set(0, 0.03, -0.46);
      const sightFrame = new THREE.Mesh(new THREE.BoxGeometry(0.07, 0.06, 0.09), railMat);
      sightFrame.position.set(0, 0.105, -0.06);
      const redDot = new THREE.Mesh(new THREE.SphereGeometry(0.008, 6, 6), glowMat);
      redDot.position.set(0, 0.11, -0.06);
      const mag = new THREE.Mesh(new THREE.BoxGeometry(0.07, 0.2, 0.12), railMat);
      mag.position.set(0, -0.14, -0.04); mag.rotation.x = 0.2;
      const flash = new THREE.Mesh(
        new THREE.SphereGeometry(0.14, 8, 8),
        new THREE.MeshBasicMaterial({ color: 0xfef08a, transparent: true, opacity: 0.9 })
      );
      flash.position.set(0, 0.03, -0.72);
      flash.visible = false;

      g.add(rec, barrel, sightFrame, redDot, mag, flash);
      g.position.set(0.28, -0.24, -0.52);
      g.userData.flash = flash;
      return g;
    }
  };

  global.EntityFactory = EntityFactory;
})(window);
