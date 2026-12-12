(function(global) {
  'use strict';

  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  const dist2D = (ax, az, bx, bz) => Math.hypot(ax - bx, az - bz);
  const angleDiff = (a, b) => {
    let d = b - a;
    while (d > Math.PI) d -= Math.PI * 2;
    while (d < -Math.PI) d += Math.PI * 2;
    return d;
  };

  // =========================================================
  // POLICE AI & WANTED-LEVEL STATE MACHINE
  // States: CLEAR -> DETECTED -> PURSUIT -> SEARCH -> ESCAPED -> CLEAR
  // =========================================================
  const PoliceDirector = {
    state: 'CLEAR', // CLEAR | DETECTED | PURSUIT | SEARCH | ESCAPED
    searchTimer: 0,
    searchDuration: 15,
    evadedBannerTimer: 0,
    lastSeenX: 0,
    lastSeenZ: 0,
    closestDist: 9999,
    reinforceCd: 0,
    pursuitChopper: null,

    reset(game) {
      this.state = 'CLEAR';
      this.searchTimer = 0;
      this.evadedBannerTimer = 0;
      this.closestDist = 9999;
      this.reinforceCd = 0;
      if (this.pursuitChopper) {
        this.pursuitChopper.alive = false;
        if (this.pursuitChopper.mesh && this.pursuitChopper.mesh.parent) {
          game.scene.remove(this.pursuitChopper.mesh);
        }
        game.vehicles = game.vehicles.filter(v => v !== this.pursuitChopper);
        this.pursuitChopper = null;
      }
      for (const v of game.vehicles) {
        if (v.aiMode === 'police') v.aiMode = 'traffic';
      }
      this.updatePill(0);
    },

    onWantedAdded(game, stars) {
      const p = game.player;
      p.wanted = clamp(p.wanted + stars, 0, 5);
      this.lastSeenX = p.x;
      this.lastSeenZ = p.z;
      this.state = p.wanted >= 2 ? 'PURSUIT' : 'DETECTED';
      this.searchDuration = 10 + p.wanted * 3;
      this.searchTimer = this.searchDuration;
      this.dispatchUnits(game);
      this.updatePill(p.wanted);
    },

    onHeatCleared(game, reasonText) {
      const wasActive = game.player.wanted > 0 || this.state !== 'CLEAR';
      game.player.wanted = 0;
      game.player.wantedTimer = 0;
      this.reset(game);
      if (wasActive) {
        this.state = 'ESCAPED';
        this.evadedBannerTimer = 3.2;
        this.updatePill(0);
        if (reasonText) game.toast(reasonText);
        if (global.MissionDirector) MissionDirector.onPoliceEvaded(game);
      }
    },

    dispatchUnits(game) {
      const p = game.player;
      if (p.wanted <= 0) return;

      // Activate nearby patrol cars
      for (const v of game.vehicles) {
        if (v.spec.isPolice && v.alive && v !== p.vehicle && dist2D(v.x, v.z, p.x, p.z) < 520) {
          v.aiMode = 'police';
        }
      }

      // Spawn interceptor units up to wanted cap (max 4 cruisers)
      const desiredCops = Math.min(4, p.wanted);
      let activeCops = game.vehicles.filter(v => v.aiMode === 'police' && v.alive && !v.spec.isChopper).length;
      while (activeCops < desiredCops) {
        const ang = (activeCops / Math.max(1, desiredCops)) * Math.PI * 2 + 0.5;
        const sx = clamp(p.x + Math.cos(ang) * 95, -2850, 2850);
        const sz = clamp(p.z + Math.sin(ang) * 95, -2850, 2850);
        game.spawnVehicle('police', sx, sz, Math.atan2(p.x - sx, p.z - sz), 'police');
        activeCops++;
      }

      // 4★+ Escalation: Spawn Police Pursuit Apache Chopper!
      if (p.wanted >= 4 && (!this.pursuitChopper || !this.pursuitChopper.alive)) {
        const cx = clamp(p.x - 110, -2850, 2850);
        const cz = clamp(p.z - 110, -2850, 2850);
        const chop = game.spawnVehicle('chopper', cx, cz, 0, 'chopper_police');
        chop.y = 32;
        chop.mesh.position.y = 32;
        this.pursuitChopper = chop;
        game.toast('🚁 4★ AIR SUPPORT: Police Pursuit Chopper Deployed!');
      }
    },

    update(game, dt) {
      const p = game.player;
      if (this.evadedBannerTimer > 0) {
        this.evadedBannerTimer -= dt;
        if (this.evadedBannerTimer <= 0 && p.wanted <= 0) {
          this.state = 'CLEAR';
          this.updatePill(0);
        }
      }

      if (p.wanted <= 0) {
        this.closestDist = 9999;
        return;
      }

      if (this.reinforceCd > 0) this.reinforceCd -= dt;

      let minDist = 9999;
      let anyVisualContact = false;
      const sightRange = p.crouch && !p.vehicle ? 62 : 108;

      for (const v of game.vehicles) {
        if (!v.alive || v === p.vehicle) continue;
        if (v.aiMode !== 'police' && v.aiMode !== 'chopper_police') continue;

        const d = dist2D(p.x, p.z, v.x, v.z);
        if (d < minDist) minDist = d;

        const spotDist = v.aiMode === 'chopper_police' ? 135 : sightRange;
        if (d < spotDist) {
          anyVisualContact = true;
          this.lastSeenX = p.x;
          this.lastSeenZ = p.z;
        }

        // Pursuit & Search movement
        if (v.aiMode === 'chopper_police') {
          const targetX = this.state === 'SEARCH' ? this.lastSeenX : p.x;
          const targetZ = this.state === 'SEARCH' ? this.lastSeenZ : p.z;
          const orbitAng = game.elapsed * 0.75;
          const ox = targetX + Math.cos(orbitAng) * 42;
          const oz = targetZ + Math.sin(orbitAng) * 42;
          const desYaw = Math.atan2(ox - v.x, oz - v.z);
          v.yaw += angleDiff(v.yaw, desYaw) * Math.min(1, dt * 2.5);
          const spd = this.state === 'SEARCH' ? 28 : 46;
          v.x += Math.sin(v.yaw) * spd * dt;
          v.z += Math.cos(v.yaw) * spd * dt;
          v.y = 32 + Math.sin(game.elapsed * 1.4) * 3;
          v.mesh.position.set(v.x, v.y, v.z);
          v.mesh.rotation.y = v.yaw;
          v.refs.rotors.forEach(r => {
            if (r.name === 'rotor_tail') r.rotation.x += dt * 34;
            else r.rotation.y += dt * 24;
          });
        } else {
          // Ground Interceptor Cruiser: intercept ahead of player during PURSUIT, sweep last-seen during SEARCH
          const leadSec = this.state === 'PURSUIT' && p.vehicle ? 0.65 : 0;
          const tx = (this.state === 'SEARCH' ? this.lastSeenX + Math.cos(game.elapsed + v.x * 0.01) * 38 : p.x + Math.sin(p.vehicle ? p.vehicle.yaw : p.yaw) * (p.vehicle ? p.vehicle.speed : 0) * leadSec);
          const tz = (this.state === 'SEARCH' ? this.lastSeenZ + Math.sin(game.elapsed + v.z * 0.01) * 38 : p.z + Math.cos(p.vehicle ? p.vehicle.yaw : p.yaw) * (p.vehicle ? p.vehicle.speed : 0) * leadSec);
          const dx = tx - v.x, dz = tz - v.z;
          const td = Math.hypot(dx, dz);
          const des = Math.atan2(dx, dz);
          v.yaw += angleDiff(v.yaw, des) * Math.min(1, dt * 4.2);

          const baseSpd = this.state === 'SEARCH' ? 22 : (36 + p.wanted * 4.8);
          const spd = td > 14 ? baseSpd : 16;
          const nx = clamp(v.x + Math.sin(v.yaw) * spd * dt, -2920, 2920);
          const nz = clamp(v.z + Math.cos(v.yaw) * spd * dt, -2920, 2920);
          const res = game.resolveCollisions(v.x, v.z, nx, nz, 0, 1.9);
          if (res.hit) v.yaw += 0.9 * dt;
          v.x = res.x; v.z = res.z;
          v.mesh.position.set(v.x, 0, v.z);
          v.mesh.rotation.y = v.yaw;
          v.refs.wheels.forEach(w => { w.rotation.x += spd * dt * 0.7; });

          if (d < 5.2 && p.vehicle && !p.vehicle.spec.isChopper) {
            p.vehicle.hp = Math.max(15, p.vehicle.hp - (8 + p.wanted * 2) * dt);
            if (Math.random() < 0.08) game.spawnSparkBurst(new THREE.Vector3(v.x, 0.8, v.z), 0x38bdf8, 4);
          }
        }
      }

      // Also check SWAT foot units for sight contact
      for (const npc of game.npcs) {
        if (!npc.alive || npc.role !== 'swat') continue;
        const d = dist2D(p.x, p.z, npc.x, npc.z);
        if (d < minDist) minDist = d;
        if (d < 70) {
          anyVisualContact = true;
          this.lastSeenX = p.x;
          this.lastSeenZ = p.z;
        }
      }

      this.closestDist = minDist;

      // State transitions
      if (anyVisualContact) {
        if (this.state === 'SEARCH') {
          game.toast('🚨 SPOTTED! Police back in active PURSUIT!');
        }
        this.state = 'PURSUIT';
        this.searchDuration = 10 + p.wanted * 3;
        this.searchTimer = this.searchDuration;

        // Periodic SWAT reinforcement on 3★+ if player stays slow
        if (p.wanted >= 3 && this.reinforceCd <= 0) {
          this.dispatchUnits(game);
          this.reinforceCd = 16;
        }
      } else {
        if (this.state === 'DETECTED' || this.state === 'PURSUIT') {
          this.state = 'SEARCH';
          this.searchTimer = this.searchDuration;
          game.toast('🔍 Out of Police sight! Stay hidden to evade heat...');
        } else if (this.state === 'SEARCH') {
          this.searchTimer -= dt;
          if (this.searchTimer <= 0) {
            this.onHeatCleared(game, '✅ POLICE EVADED! Wanted heat cleared cleanly.');
            return;
          }
        }
      }

      this.updatePill(p.wanted);
    },

    updatePill(wanted) {
      const pill = document.getElementById('policeStatusPill');
      if (!pill) return;
      if (this.state === 'CLEAR' && wanted <= 0) {
        pill.classList.add('hidden');
        return;
      }
      pill.classList.remove('hidden');
      pill.classList.remove('ps-pursuit', 'ps-search', 'ps-evaded');
      if (this.state === 'ESCAPED') {
        pill.textContent = '✅ POLICE EVADED';
        pill.classList.add('ps-evaded');
      } else if (this.state === 'SEARCH') {
        pill.textContent = `🔍 POLICE SEARCHING • ${Math.max(1, Math.ceil(this.searchTimer))}s`;
        pill.classList.add('ps-search');
      } else {
        pill.textContent = `🚨 ${this.state} • ${wanted}★ (${Math.round(this.closestDist)}m)`;
        pill.classList.add('ps-pursuit');
      }
    }
  };

  // =========================================================
  // MISSION DIRECTOR — Multi-Stage State Machines + Idempotent Payouts
  // =========================================================
  const MissionDirector = {
    active: null,         // Active structured state-machine mission ('bank_heist' | 'igi_stealth_op')
    claimedRuns: new Set(),
    markers: [],          // 3D objective beacons spawned for current mission
    spawnedNpcs: [],      // Mission-owned NPCs cleaned up on fail/end
    lastLaunchedType: null,

    newRunId(prefix) {
      return `${prefix}_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
    },

    clearMarkers(game) {
      for (const m of this.markers) {
        if (m.parent) game.scene.remove(m);
        m.traverse(o => {
          if (o.isMesh) {
            if (o.geometry) o.geometry.dispose();
            if (o.material) o.material.dispose();
          }
        });
      }
      this.markers = [];
    },

    addObjectiveBeacon(game, x, z, colorHex, radius) {
      const g = new THREE.Group();
      const ring = new THREE.Mesh(
        new THREE.RingGeometry((radius || 2.0) * 0.72, radius || 2.0, 24),
        new THREE.MeshBasicMaterial({ color: colorHex, side: THREE.DoubleSide })
      );
      ring.rotation.x = -Math.PI / 2;
      ring.position.y = 0.32;
      const col = new THREE.Mesh(
        new THREE.CylinderGeometry(0.45, 0.7, 4.2, 12, 1, true),
        new THREE.MeshBasicMaterial({ color: colorHex, transparent: true, opacity: 0.42, side: THREE.DoubleSide })
      );
      col.position.y = 2.2;
      g.add(ring, col);
      g.position.set(x, 0, z);
      game.scene.add(g);
      this.markers.push(g);
      return g;
    },

    setProgressUI(visible, pct, label) {
      const wrap = document.getElementById('objectiveProgressWrap');
      if (!wrap) return;
      wrap.classList.toggle('hidden', !visible);
      if (visible) {
        const fill = document.getElementById('objectiveProgressFill');
        const lbl = document.getElementById('objectiveProgressLabel');
        if (fill) fill.style.width = clamp(pct, 0, 100) + '%';
        if (lbl) lbl.textContent = label || '';
      }
    },

    showResultBanner(passed, title, subtitle) {
      const box = document.getElementById('missionResultBanner');
      if (!box) return;
      box.classList.remove('hidden', 'mr-pass', 'mr-fail');
      box.classList.add(passed ? 'mr-pass' : 'mr-fail');
      document.getElementById('mrTitle').textContent = title;
      document.getElementById('mrSub').textContent = subtitle;
      const retryBtn = document.getElementById('mrRetryBtn');
      if (retryBtn) retryBtn.classList.toggle('hidden', passed);
    },

    dismissResultBanner() {
      const box = document.getElementById('missionResultBanner');
      if (box) box.classList.add('hidden');
    },

    retryLastMission(game) {
      this.dismissResultBanner();
      if (this.lastLaunchedType === 'bank_heist') {
        this.startBankHeist(game, false);
      } else if (this.lastLaunchedType === 'igi_stealth_op') {
        this.startIGIOperation(game, true);
      }
    },

    setLootCarryVisual(game, carrying, amount) {
      const pill = document.getElementById('lootCarryPill');
      if (pill) {
        pill.classList.toggle('hidden', !carrying);
        if (carrying) {
          pill.textContent = `💰 CARRYING GOLD LOOT • ${(amount || 4500).toLocaleString()} 🪙 (ESCAPE TO SECURE)`;
        }
      }
      if (game && game.playerMesh && game.playerMesh.rig) {
        let bag = game.playerMesh.rig.getObjectByName('heist_loot_bag');
        if (carrying && !bag) {
          bag = new THREE.Group();
          bag.name = 'heist_loot_bag';
          const duffel = new THREE.Mesh(
            new THREE.BoxGeometry(0.46, 0.38, 0.24),
            new THREE.MeshStandardMaterial({ color: 0x18181b, roughness: 0.72 })
          );
          const goldZip = new THREE.Mesh(
            new THREE.BoxGeometry(0.40, 0.08, 0.26),
            new THREE.MeshStandardMaterial({ color: 0xfacc15, metalness: 0.85, roughness: 0.2 })
          );
          goldZip.position.y = 0.08;
          bag.add(duffel, goldZip);
          bag.position.set(0, 1.18, -0.26);
          game.playerMesh.rig.add(bag);
        }
        if (bag) bag.visible = !!carrying;
      }
    },

    isCarryingLoot() {
      return !!(this.active && this.active.type === 'bank_heist' && this.active.carryingLoot);
    },

    isPickupBlocked(pk) {
      if (!this.active || !pk) return false;
      if (this.active.type === 'bank_heist' && pk.id === 'b_bank') return true;
      if (this.active.type === 'igi_stealth_op' && pk.id === 'b_igi_bunker') return true;
      return false;
    },

    abortActive(game) {
      this.clearMarkers(game);
      this.setProgressUI(false);
      this.setLootCarryVisual(game, false, 0);
      if (this.spawnedNpcs && this.spawnedNpcs.length > 0 && game) {
        const owned = new Set(this.spawnedNpcs);
        this.spawnedNpcs.forEach(npc => {
          npc.alive = false;
          if (npc.mesh && npc.mesh.parent) game.scene.remove(npc.mesh);
        });
        if (Array.isArray(game.npcs)) {
          game.npcs = game.npcs.filter(n => !owned.has(n));
        }
      }
      this.active = null;
      this.spawnedNpcs = [];
      if (game) game.clearWaypoint();
    },

    // ---------------------------------------------------------
    // 1. MULTI-STAGE CENTRAL GOLD BANK HEIST STATE MACHINE
    // REACH_BANK -> ENTER_BANK -> DISABLE_SECURITY -> ACCESS_VAULT -> COLLECT_LOOT -> ESCAPE_BANK -> EVADE_POLICE -> COMPLETE
    // ---------------------------------------------------------
    startBankHeist(game, triggeredFromInside) {
      game.closeModals();
      this.dismissResultBanner();
      if (this.active && this.active.type === 'bank_heist') {
        game.toast('🏦 Bank Heist is already in progress! Follow the yellow GPS objective.');
        return;
      }

      // Respect Bank cooldown (prevent rapid restart farming)
      const bankPk = game.world.pickups.find(pk => pk.id === 'b_bank');
      if (bankPk && bankPk.cooldown > 0) {
        game.toast(`⏳ Central Gold Bank on lockdown cooldown (${Math.ceil(bankPk.cooldown)}s left)`);
        return;
      }

      this.abortActive(game);
      game.mission = null;
      if (game.raceState) game.endRace();

      const bank = GameData.ENTERABLE_BUILDINGS.find(b => b.id === 'bank');
      const runId = this.newRunId('bank_heist');
      this.lastLaunchedType = 'bank_heist';

      // Spawn a getaway Apex GT-R outside the bank street if none is nearby
      const hasCarOutside = game.vehicles.some(v => v.alive && !v.spec.isPolice && dist2D(v.x, v.z, bank.x, bank.z + 24) < 35);
      if (!hasCarOutside) {
        const myPaint = (GameData.PAINTS.find(pt => pt.id === game.save.paintId) || GameData.PAINTS[0]).hex;
        game.spawnVehicle('hypercar', bank.x - 12, bank.z + 24, Math.PI / 2, 'parked', myPaint);
      }

      // Spawn 3 interior/door bank security guards
      this.spawnedNpcs = [];
      [[bank.x - 9, bank.z + 5], [bank.x + 9, bank.z + 5], [bank.x, bank.z + 18]].forEach(([gx, gz]) => {
        const g = game.spawnNPC('guard', gx, gz, 0);
        g.missionTag = true;
        this.spawnedNpcs.push(g);
      });

      const startStage = triggeredFromInside ? 'DISABLE_SECURITY' : 'REACH_BANK';
      this.active = {
        type: 'bank_heist',
        runId,
        stage: startStage,
        bank,
        securityPos: { x: bank.x - 10, z: bank.z - 1 },
        vaultPos:    { x: bank.x,      z: bank.z - 1 },
        lootPos:     { x: bank.x,      z: bank.z - 4.2 },
        channeling: false,
        channelTime: 0,
        channelTarget: 0,
        lootValue: 4500,
        repValue: 360,
        carryingLoot: false,
        swatSpawned: false
      };

      this.enterBankStage(game, startStage);
      game.toast('🏦 BANK HEIST STARTED — Complete all 7 stages & evade Police for +4,500 🪙!');
    },

    enterBankStage(game, stage) {
      const m = this.active;
      if (!m) return;
      m.stage = stage;
      m.channeling = false;
      m.channelTime = 0;
      this.clearMarkers(game);
      this.setProgressUI(false);

      const b = m.bank;
      if (stage === 'REACH_BANK') {
        game.setWaypoint(b.x, b.z + 18, 'CENTRAL GOLD BANK');
        this.addObjectiveBeacon(game, b.x, b.z + 16, 0xfacc15, 3.0);
        game.setMissionBanner('🏦 BANK HEIST [1/7]: REACH BANK', 'Drive or walk to Central Gold Bank in Harbor Bay Metro');
      } else if (stage === 'ENTER_BANK') {
        game.setWaypoint(b.x, b.z + 3, 'ENTER BANK');
        this.addObjectiveBeacon(game, b.x, b.z + 3, 0xfacc15, 2.5);
        game.setMissionBanner('🏦 BANK HEIST [2/7]: ENTER BANK', 'Walk through the front doorway into the bank lobby');
      } else if (stage === 'DISABLE_SECURITY') {
        game.setWaypoint(m.securityPos.x, m.securityPos.z, 'SECURITY TERMINAL');
        this.addObjectiveBeacon(game, m.securityPos.x, m.securityPos.z, 0x38bdf8, 2.2);
        game.setMissionBanner('🏦 BANK HEIST [3/7]: DISABLE SECURITY', 'Approach the blue Security Terminal & press [E] to hack (4s)');
      } else if (stage === 'ACCESS_VAULT') {
        game.setWaypoint(m.vaultPos.x, m.vaultPos.z, 'GOLD VAULT DOOR');
        this.addObjectiveBeacon(game, m.vaultPos.x, m.vaultPos.z, 0xf97316, 2.4);
        game.setMissionBanner('🏦 BANK HEIST [4/7]: ACCESS VAULT', 'Press [E] at the Vault Door to drill it open (5.5s)');
      } else if (stage === 'COLLECT_LOOT') {
        game.setWaypoint(m.lootPos.x, m.lootPos.z, 'GOLD LOOT');
        this.addObjectiveBeacon(game, m.lootPos.x, m.lootPos.z, 0xfacc15, 2.4);
        game.setMissionBanner('🏦 BANK HEIST [5/7]: COLLECT GOLD LOOT', 'Vault Breached! Press [E] to bag the Gold Bars (4,500 🪙 pending)');
        AudioFX.pickup();
      } else if (stage === 'ESCAPE_BANK') {
        m.carryingLoot = true;
        this.setLootCarryVisual(game, true, m.lootValue);
        if (!m.swatSpawned) {
          m.swatSpawned = true;
          PoliceDirector.onWantedAdded(game, 4);
          for (let i = 0; i < 5; i++) {
            const sw = game.spawnNPC('swat', b.x + (i - 2) * 5.5, b.z + 24 + (i % 2) * 6, 0);
            sw.state = 'combat';
            sw.missionTag = true;
            this.spawnedNpcs.push(sw);
          }
        }
        game.setWaypoint(b.x - 12, b.z + 34, 'ESCAPE TO STREET');
        this.addObjectiveBeacon(game, b.x - 12, b.z + 34, 0xef4444, 3.2);
        game.setMissionBanner('🏦 BANK HEIST [6/7]: ESCAPE BANK', 'Loot secured! Fight past SWAT & reach the street getaway car!');
        game.toast('🚨 VAULT ALARM TRIPPED! 4★ SWAT LOCKDOWN — Escape with the loot!');
      } else if (stage === 'EVADE_POLICE') {
        const sp = GameData.ENTERABLE_BUILDINGS.find(x => x.id === 'spraypay');
        game.setWaypoint(sp.x, sp.z, 'SPRAY-N-PAY (OR LOSE COPS)');
        this.addObjectiveBeacon(game, sp.x, sp.z, 0x22c55e, 4.5);
        game.setMissionBanner('🏦 BANK HEIST [7/7]: EVADE POLICE', 'Lose Police pursuit out of sight OR drive into Spray-n-Pay!');
      }
    },

    // ---------------------------------------------------------
    // 2. PROJECT IGI TACTICAL STEALTH-EXTRACTION OPERATION
    // INFILTRATE -> SABOTAGE_SECURITY -> HACK_MAINFRAME -> EXTRACT -> COMPLETE
    // ---------------------------------------------------------
    startIGIOperation(game, teleportToPerimeter) {
      game.closeModals();
      this.dismissResultBanner();
      this.abortActive(game);
      game.mission = null;
      if (game.raceState) game.endRace();

      const runId = this.newRunId('igi_op');
      this.lastLaunchedType = 'igi_stealth_op';

      // Reset Airfield CCTV cameras & alarm panels so every run is fresh & playable
      game.world.cctvs.forEach(c => { c.alive = true; c.group.visible = true; });
      game.world.alarms.forEach(al => {
        al.active = true;
        al.mesh.material.color.setHex(0xef4444);
        al.mesh.material.emissive.setHex(0xef4444);
      });
      game.player.alarmActive = false;

      // Ensure at least 6 fresh patrolling guards at IGI Airfield
      const cx = -1500, cz = 1450;
      const aliveAirfieldGuards = game.npcs.filter(n => n.alive && n.role === 'guard' && dist2D(n.x, n.z, cx, cz) < 220).length;
      if (aliveAirfieldGuards < 6) {
        [[cx - 35, cz - 75], [cx + 25, cz - 40], [cx + 30, cz + 60], [cx - 50, cz + 45], [cx - 1460 + 1500, cz - 125]].forEach(([gx, gz]) => {
          const g = game.spawnNPC('guard', gx, gz, 0);
          g.missionTag = true;
          this.spawnedNpcs.push(g);
        });
      }

      if (teleportToPerimeter) {
        if (game.player.vehicle) game.handleInteract();
        game.player.x = cx - 165;
        game.player.z = cz - 155;
        game.player.y = 0;
        game.player.hp = game.player.maxHp;
        game.player.armor = game.player.maxArmor;
        game.selectWeapon(4); // L96A1 6x Sniper ready
      }

      this.active = {
        type: 'igi_stealth_op',
        runId,
        stage: 'INFILTRATE',
        airfieldPos: { x: cx, z: cz },
        bunkerPos:   { x: -1460, z: 1321 },
        extractPos:  { x: -1540, z: 1520 },
        cctvDisabled: 0,
        alarmSabotaged: false,
        ghostIntact: true,
        channeling: false,
        channelTime: 0,
        channelTarget: 0,
        extractTimer: 0,
        baseReward: 3200,
        ghostBonus: 1200,
        repValue: 280
      };

      this.enterIGIStage(game, 'INFILTRATE');
      game.toast('🎯 OP SILENT RUNWAY STARTED — Stay stealthy for +1,200 🪙 Ghost Bonus!');
    },

    enterIGIStage(game, stage) {
      const m = this.active;
      if (!m) return;
      m.stage = stage;
      m.channeling = false;
      m.channelTime = 0;
      this.clearMarkers(game);
      this.setProgressUI(false);

      if (stage === 'INFILTRATE') {
        game.setWaypoint(m.airfieldPos.x, m.airfieldPos.z, 'IGI AIRFIELD PERIMETER');
        this.addObjectiveBeacon(game, m.airfieldPos.x - 45, m.airfieldPos.z - 45, 0x22c55e, 3.5);
        game.setMissionBanner('🎯 IGI OP [1/4]: INFILTRATE AIRFIELD', 'Move inside the Military Airfield perimeter (Use [C] Stealth & Silenced USP/Sniper)');
      } else if (stage === 'SABOTAGE_SECURITY') {
        const al = game.world.alarms.find(a => a.active) || { x: -1458, z: 1440 };
        game.setWaypoint(al.x, al.z, 'DISABLE CCTV / ALARM');
        this.addObjectiveBeacon(game, al.x, al.z, 0xf97316, 2.8);
        game.setMissionBanner('🎯 IGI OP [2/4]: SABOTAGE SECURITY', 'Shoot out 2 CCTV Cameras OR sabotage 1 Red Alarm Panel ([E] or shoot)');
      } else if (stage === 'HACK_MAINFRAME') {
        game.setWaypoint(m.bunkerPos.x, m.bunkerPos.z, 'IGI COMMAND BUNKER');
        this.addObjectiveBeacon(game, m.bunkerPos.x, m.bunkerPos.z, 0x38bdf8, 2.6);
        game.setMissionBanner('🎯 IGI OP [3/4]: HACK MAINFRAME', 'Enter IGI Command Bunker & press [E] to download Syndicate Intel (4.5s)');
      } else if (stage === 'EXTRACT') {
        game.setWaypoint(m.extractPos.x, m.extractPos.z, 'HELIPAD EXTRACTION');
        this.addObjectiveBeacon(game, m.extractPos.x, m.extractPos.z, 0x22c55e, 5.2);
        game.setMissionBanner('🎯 IGI OP [4/4]: EXTRACT AT HELIPAD', 'Intel secured! Reach the Green Helipad Extraction Zone & hold 3s (or fly Chopper!)');
        AudioFX.pickup();
      }
    },

    // ---------------------------------------------------------
    // MISSION CONTEXT INTERACTIONS, EVENTS & FRAME UPDATE
    // ---------------------------------------------------------
    findInteraction(game) {
      const m = this.active;
      if (!m || game.player.vehicle) return null;
      const p = game.player;

      if (m.type === 'bank_heist') {
        if (m.stage === 'DISABLE_SECURITY' && dist2D(p.x, p.z, m.securityPos.x, m.securityPos.z) < 4.8) {
          return { kind: 'mission_action', action: 'bank_hack', label: m.channeling ? 'HACKING SECURITY...' : 'HACK BANK SECURITY [4s]' };
        }
        if (m.stage === 'ACCESS_VAULT' && dist2D(p.x, p.z, m.vaultPos.x, m.vaultPos.z) < 5.0) {
          return { kind: 'mission_action', action: 'bank_drill', label: m.channeling ? 'DRILLING VAULT...' : 'DRILL GOLD VAULT [5.5s]' };
        }
        if (m.stage === 'COLLECT_LOOT' && dist2D(p.x, p.z, m.lootPos.x, m.lootPos.z) < 5.0) {
          return { kind: 'mission_action', action: 'bank_loot', label: 'COLLECT GOLD LOOT BAG (4,500 🪙)' };
        }
      } else if (m.type === 'igi_stealth_op') {
        if (m.stage === 'HACK_MAINFRAME' && dist2D(p.x, p.z, m.bunkerPos.x, m.bunkerPos.z) < 5.2) {
          return { kind: 'mission_action', action: 'igi_hack', label: m.channeling ? 'DOWNLOADING INTEL...' : 'HACK BUNKER MAINFRAME [4.5s]' };
        }
      }
      return null;
    },

    handleInteraction(game, act) {
      const m = this.active;
      if (!m || !act) return false;
      if (act.action === 'bank_hack' && !m.channeling) {
        m.channeling = true; m.channelTime = 0; m.channelTarget = 4.0;
        AudioFX.pickup();
        game.toast('💻 Bypassing Bank Security Grid — stay near terminal!');
        return true;
      }
      if (act.action === 'bank_drill' && !m.channeling) {
        m.channeling = true; m.channelTime = 0; m.channelTarget = 5.5;
        AudioFX.pickup();
        game.toast('🔧 Thermal Vault Drill active — hold position & watch the door!');
        game.alertGuardsInRadius(m.bank.x, m.bank.z, 45);
        return true;
      }
      if (act.action === 'bank_loot') {
        this.enterBankStage(game, 'ESCAPE_BANK');
        return true;
      }
      if (act.action === 'igi_hack' && !m.channeling) {
        m.channeling = true; m.channelTime = 0; m.channelTarget = 4.5;
        AudioFX.pickup();
        game.toast('💻 Downloading Syndicate Airfield Intel — hold inside bunker!');
        return true;
      }
      return false;
    },

    onCCTVDisabled(game) {
      const m = this.active;
      if (!m || m.type !== 'igi_stealth_op' || m.stage !== 'SABOTAGE_SECURITY') return;
      m.cctvDisabled++;
      if (m.cctvDisabled >= 2) {
        game.toast('✅ Airfield CCTV Blindspot Created! Proceed to IGI Command Bunker.');
        this.enterIGIStage(game, 'HACK_MAINFRAME');
      } else {
        game.toast(`📹 CCTV Disabled (${m.cctvDisabled}/2) — Disable 1 more or sabotage Alarm Panel`);
      }
    },

    onAlarmSabotaged(game) {
      const m = this.active;
      if (!m || m.type !== 'igi_stealth_op' || m.stage !== 'SABOTAGE_SECURITY') return;
      m.alarmSabotaged = true;
      game.toast('✅ Base Alarm Sabotaged! Proceed to IGI Command Bunker.');
      this.enterIGIStage(game, 'HACK_MAINFRAME');
    },

    onAlarmTripped() {
      const m = this.active;
      if (m && m.type === 'igi_stealth_op') {
        m.ghostIntact = false;
      }
    },

    onPoliceEvaded(game) {
      const m = this.active;
      if (m && m.type === 'bank_heist' && m.stage === 'EVADE_POLICE' && m.carryingLoot) {
        this.completeActiveMission(game);
      }
    },

    completeActiveMission(game) {
      const m = this.active;
      if (!m) return;
      // Idempotent reward protection: never allow duplicate claim for the same runId
      if (this.claimedRuns.has(m.runId)) {
        this.abortActive(game);
        return;
      }
      if (m.type === 'bank_heist' && (!m.carryingLoot || m.stage !== 'EVADE_POLICE')) {
        return; // Strict completion gate: must carry loot & reach EVADE_POLICE
      }
      this.claimedRuns.add(m.runId);

      if (m.type === 'bank_heist') {
        const bankPk = game.world.pickups.find(pk => pk.id === 'b_bank');
        if (bankPk) bankPk.cooldown = 90;
        game.reward(m.lootValue, m.repValue);
        game.progressDaily('d_convoy', 1);
        this.showResultBanner(
          true,
          '🏆 BANK HEIST COMPLETE!',
          `Vault Loot Secured & Police Evaded • +${m.lootValue.toLocaleString()} 🪙  +${m.repValue} REP`
        );
        game.toast(`🏆 HEIST PASSED! +${m.lootValue.toLocaleString()} 🪙`);
      } else if (m.type === 'igi_stealth_op') {
        const bonus = m.ghostIntact ? m.ghostBonus : 0;
        const total = m.baseReward + bonus;
        game.reward(total, m.repValue + (bonus > 0 ? 120 : 0));
        this.showResultBanner(
          true,
          '🏆 IGI OPERATION COMPLETE!',
          `Intel Extracted • +${total.toLocaleString()} 🪙 ${bonus > 0 ? '(Includes +1,200 Ghost Stealth Bonus!)' : '(Alarm Tripped — Base Payout)'}`
        );
        game.toast(`🏆 OP SILENT RUNWAY PASSED! +${total.toLocaleString()} 🪙`);
      }

      this.abortActive(game);
      game.setMissionBanner('OPEN WORLD SANDBOX', 'Mission Complete! Explore 5 Biomes or launch your next operation.');
      setTimeout(() => this.dismissResultBanner(), 6500);
    },

    onPlayerDeath(game) {
      if (this.active) {
        if (this.active.type === 'syndicate_contract') {
          const c = this.active.contract;
          this.active.deaths = (this.active.deaths || 0) + 1;
          if (!this.failedContracts) this.failedContracts = new Set();
          this.failedContracts.add(c.id);
          this.abortActive(game);
          game.setMissionBanner('OPEN WORLD SANDBOX', 'Contract Failed — Respawned at Safehouse.');
          this.showResultBanner(false, `💀 ${c.title} FAILED`, 'Operative eliminated. 0 🪙 awarded.');
          if (game.showContractResult) {
            game.showContractResult({
              won: false,
              contract: c,
              kills: 0,
              headshots: 0,
              silencedKills: 0,
              reward: 0,
              bonus: 0
            });
          }
          return;
        }
        const failedType = this.active.type === 'bank_heist' ? 'BANK HEIST FAILED' : 'IGI OPERATION FAILED';
        const reason = this.active.type === 'bank_heist'
          ? 'You were eliminated before escaping with the gold. 0 🪙 awarded.'
          : 'Operative KIA before extraction. 0 🪙 awarded.';
        this.abortActive(game);
        game.setMissionBanner('OPEN WORLD SANDBOX', 'Mission Failed — Respawned at Downtown Safehouse.');
        this.showResultBanner(false, `💀 ${failedType}`, reason);
      } else if (game.mission) {
        const label = game.mission.type === 'endless' ? `ENDLESS SIEGE ENDED (WAVE ${game.mission.wave})` : 'OPERATION FAILED';
        game.mission = null;
        game.clearWaypoint();
        game.setMissionBanner('OPEN WORLD SANDBOX', 'Respawned at Rogue Downtown Safehouse.');
        this.showResultBanner(false, `💀 ${label}`, 'Eliminated in combat. Regroup & redeploy anytime.');
      }
    },

    update(game, dt) {
      const m = this.active;
      if (!m) return;
      const p = game.player;

      if (m.type === 'bank_heist') {
        const b = m.bank;
        if (m.stage === 'REACH_BANK' && dist2D(p.x, p.z, b.x, b.z) < 32) {
          this.enterBankStage(game, 'ENTER_BANK');
        } else if (m.stage === 'ENTER_BANK' && dist2D(p.x, p.z, b.x, b.z) < 13.5) {
          this.enterBankStage(game, 'DISABLE_SECURITY');
        } else if (m.stage === 'DISABLE_SECURITY' && m.channeling) {
          if (dist2D(p.x, p.z, m.securityPos.x, m.securityPos.z) > 6.5 || p.vehicle) {
            m.channeling = false; m.channelTime = 0; this.setProgressUI(false);
            game.toast('⚠️ Hack interrupted — stay inside the blue terminal zone!');
          } else {
            m.channelTime += dt;
            this.setProgressUI(true, (m.channelTime / m.channelTarget) * 100, `HACKING BANK SECURITY... ${Math.ceil(m.channelTarget - m.channelTime)}s`);
            if (m.channelTime >= m.channelTarget) {
              game.toast('🔓 Bank Security Lasers Disabled! Proceed to Gold Vault Door.');
              this.enterBankStage(game, 'ACCESS_VAULT');
            }
          }
        } else if (m.stage === 'ACCESS_VAULT' && m.channeling) {
          if (dist2D(p.x, p.z, m.vaultPos.x, m.vaultPos.z) > 6.5 || p.vehicle) {
            m.channeling = false; m.channelTime = 0; this.setProgressUI(false);
            game.toast('⚠️ Vault drill paused — return to Vault Door!');
          } else {
            m.channelTime += dt;
            this.setProgressUI(true, (m.channelTime / m.channelTarget) * 100, `DRILLING GOLD VAULT... ${Math.ceil(m.channelTarget - m.channelTime)}s`);
            if (m.channelTime >= m.channelTarget) {
              this.enterBankStage(game, 'COLLECT_LOOT');
            }
          }
        } else if (m.stage === 'ESCAPE_BANK') {
          if (dist2D(p.x, p.z, b.x, b.z) > 36) {
            this.enterBankStage(game, 'EVADE_POLICE');
          }
        } else if (m.stage === 'EVADE_POLICE') {
          if (p.wanted <= 0 && PoliceDirector.state === 'CLEAR') {
            this.completeActiveMission(game);
          }
        }
      } else if (m.type === 'igi_stealth_op') {
        if (p.alarmActive) m.ghostIntact = false;
        if (m.stage === 'INFILTRATE' && dist2D(p.x, p.z, m.airfieldPos.x, m.airfieldPos.z) < 130) {
          this.enterIGIStage(game, 'SABOTAGE_SECURITY');
        } else if (m.stage === 'HACK_MAINFRAME' && m.channeling) {
          if (dist2D(p.x, p.z, m.bunkerPos.x, m.bunkerPos.z) > 7.0 || p.vehicle) {
            m.channeling = false; m.channelTime = 0; this.setProgressUI(false);
            game.toast('⚠️ Intel download interrupted — stay near Mainframe!');
          } else {
            m.channelTime += dt;
            this.setProgressUI(true, (m.channelTime / m.channelTarget) * 100, `DOWNLOADING SYNDICATE INTEL... ${Math.ceil(m.channelTarget - m.channelTime)}s`);
            if (m.channelTime >= m.channelTarget) {
              this.enterIGIStage(game, 'EXTRACT');
            }
          }
        } else if (m.stage === 'EXTRACT') {
          const nearPad = dist2D(p.x, p.z, m.extractPos.x, m.extractPos.z) < 12;
          const airborneChopper = !!(p.vehicle && p.vehicle.spec.isChopper && p.y > 14);
          if (airborneChopper) {
            this.completeActiveMission(game);
            return;
          }
          if (nearPad) {
            m.extractTimer += dt;
            this.setProgressUI(true, (m.extractTimer / 3.0) * 100, `EXTRACTING FROM AIRFIELD... ${Math.max(1, Math.ceil(3.0 - m.extractTimer))}s`);
            if (m.extractTimer >= 3.0) {
              this.completeActiveMission(game);
            }
          } else {
            m.extractTimer = Math.max(0, m.extractTimer - dt);
            this.setProgressUI(false);
          }
        }
      }
    },

    completedContracts: new Set(),
    failedContracts: new Set(),
    lastContractId: null,

    startContract(game, contractId) {
      if (this._startingContract) return false;
      const list = (global.GameData && global.GameData.SYNDICATE_CONTRACTS) || [];
      const contract = list.find(c => c.id === contractId);
      if (!contract) return false;
      this._startingContract = true;
      try {
        this.abortActive(game);
        const runId = 'contract_' + contract.id + '_' + Date.now();
        this.lastContractId = contract.id;
        this.active = {
          type: 'syndicate_contract',
          contract,
          stage: 'ELIMINATE',
          kills: 0,
          headshots: 0,
          silencedKills: 0,
          deaths: 0,
          checkpoint: contract.checkpoint,
          runId
        };
        if (game && typeof game.spawnNPC === 'function') {
          for (let i = 0; i < contract.targetKills; i++) {
            const ang = (i / contract.targetKills) * Math.PI * 2;
            const rad = 18 + (i % 3) * 10;
            const sx = contract.spawn.x + Math.cos(ang) * rad;
            const sz = contract.spawn.z + Math.sin(ang) * rad;
            game.spawnNPC(i === 0 ? 'boss' : 'guard', sx, sz, true);
          }
        }
        this.saveCheckpoint(game);
        if (game && game.toast) game.toast(`🎯 CONTRACT: ${contract.title} (${contract.targetKills} hostiles)`);
        if (game && game.setObjective) {
          game.setObjective(`${contract.title}: 0/${contract.targetKills} (${contract.secondary.label})`, contract.spawn.x, contract.spawn.z);
        }
        this.setProgressUI(true, 0, `${contract.title}: 0/${contract.targetKills}`);
        return true;
      } finally {
        this._startingContract = false;
      }
    },

    onContractKill(game, isHeadshot, isSilenced) {
      const m = this.active;
      if (!m || m.type !== 'syndicate_contract') return;
      const c = m.contract;
      if (m.kills >= c.targetKills) return;
      m.kills = Math.min(c.targetKills, m.kills + 1);
      if (isHeadshot) m.headshots++;
      if (isSilenced) m.silencedKills++;
      const pct = Math.min(100, (m.kills / c.targetKills) * 100);
      this.setProgressUI(true, pct, `${c.title}: ${m.kills}/${c.targetKills}`);
      if (game && game.setObjective) {
        game.setObjective(`${c.title}: ${m.kills}/${c.targetKills} (${c.secondary.label})`, c.spawn.x, c.spawn.z);
      }
      this.saveCheckpoint(game);
      if (m.kills >= c.targetKills) {
        let bonus = 0;
        const sec = c.secondary;
        if (sec) {
          if (sec.type === 'headshots' && m.headshots >= sec.target) bonus = sec.bonus;
          else if (sec.type === 'silenced_kills' && m.silencedKills >= sec.target) bonus = sec.bonus;
          else if (sec.type === 'no_death' && m.deaths === 0) bonus = sec.bonus;
        }
        const total = c.reward + bonus;
        if (!this.claimedRuns.has(m.runId)) {
          this.claimedRuns.add(m.runId);
          this.completedContracts.add(c.id);
          if (game && game.save) {
            game.save.cash = (game.save.cash || 0) + total;
            if (!Array.isArray(game.save.completedContracts)) game.save.completedContracts = [];
            if (!game.save.completedContracts.includes(c.id)) game.save.completedContracts.push(c.id);
            if (game.persistSave) game.persistSave();
          }
        }
        if (game && game.toast) {
          game.toast(`✅ CONTRACT COMPLETE: +$${total}${bonus > 0 ? ' (Secondary Bonus!)' : ''}`);
        }
        if (game && game.showContractResult) {
          game.showContractResult({
            won: true,
            contract: c,
            kills: m.kills,
            headshots: m.headshots,
            silencedKills: m.silencedKills,
            reward: c.reward,
            bonus
          });
        }
        this.setProgressUI(false);
        this.active = null;
      }
    },

    saveCheckpoint(game) {
      if (!this.active || !this.active.checkpoint) return false;
      try {
        const payload = {
          v: 1,
          type: this.active.type,
          contractId: this.active.contract ? this.active.contract.id : null,
          stage: this.active.stage,
          kills: this.active.kills || 0,
          headshots: this.active.headshots || 0,
          silencedKills: this.active.silencedKills || 0,
          x: this.active.checkpoint.x,
          z: this.active.checkpoint.z,
          ts: Date.now()
        };
        localStorage.setItem('rr_checkpoint_v1', JSON.stringify(payload));
        return true;
      } catch (e) {
        return false;
      }
    },

    loadCheckpoint() {
      try {
        const raw = localStorage.getItem('rr_checkpoint_v1');
        if (!raw) return null;
        const parsed = JSON.parse(raw);
        if (
          !parsed ||
          parsed.v !== 1 ||
          typeof parsed.x !== 'number' || !Number.isFinite(parsed.x) ||
          typeof parsed.z !== 'number' || !Number.isFinite(parsed.z)
        ) {
          return null;
        }
        return parsed;
      } catch (e) {
        return null;
      }
    },

    restoreCheckpoint(game) {
      const cp = this.loadCheckpoint();
      if (!cp || !game || !game.player) return false;
      game.player.x = cp.x;
      game.player.z = cp.z;
      if (cp.contractId && (!this.active || this.active.type !== 'syndicate_contract')) {
        this.startContract(game, cp.contractId);
      }
      return true;
    },

    getDiagSummary() {
      const m = this.active;
      const mTxt = m ? `${m.type}:${m.stage}` : 'sandbox';
      return `Loop: <b>${mTxt}</b> | Police: <b>${PoliceDirector.state}</b>`;
    }
  };

  global.PoliceDirector = PoliceDirector;
  global.MissionDirector = MissionDirector;
})(window);
