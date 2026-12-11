(function(global) {
  'use strict';

  const CHUNK_SIZE = 250; // 250m x 250m spatial cells (24x24 across 6km world)

  const WorldStreamer = {
    chunkSize: CHUNK_SIZE,
    scene: null,
    chunks: new Map(),         // "cx,cz" -> { cx, cz, group, objects: [], colliders: [], active: true }
    instancedBatches: [],      // { name, mesh, count }
    lastPlayerChunkKey: null,
    lastQualityIdx: -1,
    activeChunks: 0,
    totalChunks: 0,
    totalInstancedObjects: 0,
    lastColliderQueryCount: 0,
    culledVehicles: 0,
    culledNpcs: 0,
    autoAdaptEnabled: true,
    lowFpsAccumSec: 0,
    adaptCooldownSec: 0,

    // Preset streaming & performance budgets: [FAST, HIGH, ULTRA]
    PRESETS: [
      { name: 'FAST',  chunkRadius: 3, entityDist: 230, shadowSpan: 80,  particleCap: 40,  maxActiveNpcs: 16 },
      { name: 'HIGH',  chunkRadius: 5, entityDist: 420, shadowSpan: 115, particleCap: 95,  maxActiveNpcs: 28 },
      { name: 'ULTRA', chunkRadius: 7, entityDist: 700, shadowSpan: 145, particleCap: 180, maxActiveNpcs: 48 }
    ],

    init(scene) {
      this.scene = scene;
      this.chunks.clear();
      this.instancedBatches = [];
      this.lastPlayerChunkKey = null;
      this.lastQualityIdx = -1;
      this.activeChunks = 0;
      this.totalChunks = 0;
      this.totalInstancedObjects = 0;
      this.lowFpsAccumSec = 0;
      this.adaptCooldownSec = 0;
    },

    coordToChunk(v) {
      return Math.floor(v / this.chunkSize);
    },

    chunkKey(cx, cz) {
      return `${cx},${cz}`;
    },

    getOrCreateChunk(cx, cz) {
      const key = this.chunkKey(cx, cz);
      let chunk = this.chunks.get(key);
      if (!chunk) {
        const group = new THREE.Group();
        group.name = `chunk_${cx}_${cz}`;
        if (this.scene) this.scene.add(group);
        chunk = { cx, cz, key, group, objects: [], colliders: [], active: true };
        this.chunks.set(key, chunk);
        this.totalChunks = this.chunks.size;
      }
      return chunk;
    },

    /**
     * Attach a static 3D object/group into its 250m x 250m spatial chunk container
     * so distant areas are cleanly streamed off when the player travels across the 6km map.
     */
    registerObject(x, z, obj) {
      if (!obj) return;
      const cx = this.coordToChunk(x);
      const cz = this.coordToChunk(z);
      const chunk = this.getOrCreateChunk(cx, cz);
      chunk.group.add(obj);
      chunk.objects.push(obj);
    },

    /**
     * Index a static AABB collider into every 250m chunk cell it overlaps
     * for O(1) neighborhood collision queries instead of full-world scans.
     */
    registerCollider(col) {
      if (!col) return;
      const minCx = this.coordToChunk(col.minX);
      const maxCx = this.coordToChunk(col.maxX);
      const minCz = this.coordToChunk(col.minZ);
      const maxCz = this.coordToChunk(col.maxZ);
      for (let cx = minCx; cx <= maxCx; cx++) {
        for (let cz = minCz; cz <= maxCz; cz++) {
          const chunk = this.getOrCreateChunk(cx, cz);
          chunk.colliders.push(col);
        }
      }
    },

    registerInstancedBatch(name, instMesh, count) {
      this.instancedBatches.push({ name, mesh: instMesh, count });
      this.totalInstancedObjects += count;
    },

    getPreset(qualityIdx) {
      const idx = Math.max(0, Math.min(2, qualityIdx || 0));
      return this.PRESETS[idx];
    },

    getParticleCap(qualityIdx) {
      return this.getPreset(qualityIdx).particleCap;
    },

    /**
     * Query only colliders in the spatial chunk(s) overlapping (x, z, radius).
     */
    queryColliders(x, z, radius) {
      const r = (radius || 1.0) + 1.5;
      const minCx = this.coordToChunk(x - r);
      const maxCx = this.coordToChunk(x + r);
      const minCz = this.coordToChunk(z - r);
      const maxCz = this.coordToChunk(z + r);
      const out = [];
      for (let cx = minCx; cx <= maxCx; cx++) {
        for (let cz = minCz; cz <= maxCz; cz++) {
          const ch = this.chunks.get(this.chunkKey(cx, cz));
          if (!ch || ch.colliders.length === 0) continue;
          for (let i = 0; i < ch.colliders.length; i++) {
            out.push(ch.colliders[i]);
          }
        }
      }
      this.lastColliderQueryCount = out.length;
      return out;
    },

    /**
     * Stream active chunks within preset radius around player & cull distant entities/LODs.
     */
    update(game, rawDt) {
      const p = game.player;
      const q = game.gfxQuality;
      const preset = this.getPreset(q);

      const pcx = this.coordToChunk(p.x);
      const pcz = this.coordToChunk(p.z);
      const pKey = this.chunkKey(pcx, pcz);

      if (pKey !== this.lastPlayerChunkKey || q !== this.lastQualityIdx) {
        this.lastPlayerChunkKey = pKey;
        this.lastQualityIdx = q;
        let active = 0;
        const rad = preset.chunkRadius;
        for (const ch of this.chunks.values()) {
          const inRange = (Math.abs(ch.cx - pcx) <= rad) && (Math.abs(ch.cz - pcz) <= rad);
          ch.active = inRange;
          ch.group.visible = inRange;
          if (inRange) active++;
        }
        this.activeChunks = active;

        // Scale directional shadow frustum tightly to quality preset
        if (game.world && game.world.sunLight) {
          const s = preset.shadowSpan;
          const sc = game.world.sunLight.shadow.camera;
          if (sc.right !== s) {
            sc.left = -s; sc.right = s; sc.top = s; sc.bottom = -s;
            sc.updateProjectionMatrix();
          }
        }
      }

      // Distance & LOD culling for parked vehicles and distant NPCs
      const maxEntDistSq = preset.entityDist * preset.entityDist;
      let cVeh = 0;
      for (let i = 0; i < game.vehicles.length; i++) {
        const v = game.vehicles[i];
        if (!v.alive) continue;
        if (v === p.vehicle || v.aiMode === 'racer' || v.aiMode === 'police' || v.aiMode === 'chopper_police') {
          v.mesh.visible = true;
          continue;
        }
        const dx = v.x - p.x, dz = v.z - p.z;
        const vis = (dx * dx + dz * dz) <= maxEntDistSq;
        v.mesh.visible = vis;
        if (!vis) cVeh++;
      }
      this.culledVehicles = cVeh;

      let cNpc = 0;
      let visibleNpcs = 0;
      for (let i = 0; i < game.npcs.length; i++) {
        const n = game.npcs[i];
        if (!n.alive) continue;
        const dx = n.x - p.x, dz = n.z - p.z;
        const distSq = dx * dx + dz * dz;
        const mustShow = !!n.missionTag || n.state === 'combat';
        const vis = mustShow || (distSq <= maxEntDistSq && visibleNpcs < preset.maxActiveNpcs);
        n.mesh.visible = vis;
        if (vis) visibleNpcs++; else cNpc++;
      }
      this.culledNpcs = cNpc;

      // Sustained Adaptive Quality Guard (steps down 1 preset if FPS stays < 24 for 6s straight)
      if (this.autoAdaptEnabled && game.started) {
        if (this.adaptCooldownSec > 0) {
          this.adaptCooldownSec -= rawDt;
        } else if (game.fpsSmooth < 24 && game.gfxQuality > 0) {
          this.lowFpsAccumSec += rawDt;
          if (this.lowFpsAccumSec >= 6.0) {
            this.lowFpsAccumSec = 0;
            this.adaptCooldownSec = 20.0;
            game.applyGraphicsPreset(game.gfxQuality - 1, false);
            game.toast('⚙️ Auto-Quality stepped down to maintain smooth FPS');
          }
        } else {
          this.lowFpsAccumSec = Math.max(0, this.lowFpsAccumSec - rawDt * 2);
        }
      }
    },

    // Phase 6.2: Geometry & Mesh Pooling for Projectiles and Dynamic NPCs
    _disposeObject3D(obj) {
      if (!obj) return;
      if (obj.parent) obj.parent.remove(obj);
      const visit = (node) => {
        if (!node) return;
        if (node.geometry && !(node.userData && node.userData.sharedGeo) && typeof node.geometry.dispose === 'function') {
          node.geometry.dispose();
        }
        if (node.material && !(node.userData && node.userData.sharedMat)) {
          if (Array.isArray(node.material)) {
            node.material.forEach(m => { if (m && typeof m.dispose === 'function') m.dispose(); });
          } else if (typeof node.material.dispose === 'function') {
            node.material.dispose();
          }
        }
        if (Array.isArray(node.children)) node.children.forEach(visit);
      };
      visit(obj);
    },

    projectilePool: {
      free: [],
      active: new Set(),
      maxSize: 96,
      hits: 0,
      misses: 0,
      allocs: 0,
      disposals: 0,
      sharedGeo: null,
      acquire(THREE, colorHex, opts) {
        if (!this.sharedGeo && THREE && THREE.SphereGeometry) {
          this.sharedGeo = new THREE.SphereGeometry(0.18, 8, 8);
        }
        let mesh = null;
        if (this.free.length > 0) {
          this.hits++;
          mesh = this.free.pop();
          mesh.visible = true;
          if (mesh.rotation && typeof mesh.rotation.set === 'function') mesh.rotation.set(0, 0, 0);
          if (mesh.scale && typeof mesh.scale.set === 'function') mesh.scale.set(1, 1, 1);
          if (mesh.material) {
            if (mesh.material.color && colorHex != null && typeof mesh.material.color.setHex === 'function') {
              mesh.material.color.setHex(colorHex);
            }
            if (mesh.material.emissive && typeof mesh.material.emissive.setHex === 'function') {
              mesh.material.emissive.setHex((opts && opts.emissive) || 0x000000);
              mesh.material.emissiveIntensity = (opts && opts.emissiveIntensity) || 0;
            }
          }
        } else {
          this.misses++;
          if (!THREE || !THREE.Mesh) return null;
          this.allocs++;
          const MatCtor = (opts && opts.emissive != null && THREE.MeshStandardMaterial)
            ? THREE.MeshStandardMaterial
            : THREE.MeshBasicMaterial;
          const matParams = { color: colorHex || 0xfacc15 };
          if (opts && opts.emissive != null) {
            matParams.emissive = opts.emissive;
            matParams.emissiveIntensity = opts.emissiveIntensity != null ? opts.emissiveIntensity : 0.7;
          }
          const mat = new MatCtor(matParams);
          mesh = new THREE.Mesh(this.sharedGeo, mat);
        }
        if (opts && opts.scale && mesh.scale && typeof mesh.scale.setScalar === 'function') {
          mesh.scale.setScalar(opts.scale);
        }
        this.active.add(mesh);
        return mesh;
      },
      release(mesh) {
        if (!mesh) return;
        if (!this.active.has(mesh) && this.free.indexOf(mesh) !== -1) return;
        this.active.delete(mesh);
        mesh.visible = false;
        if (mesh.parent) mesh.parent.remove(mesh);
        if (this.free.length < this.maxSize) {
          this.free.push(mesh);
        } else {
          this.disposals++;
          if (mesh.material && typeof mesh.material.dispose === 'function') mesh.material.dispose();
        }
      },
      disposeAll() {
        for (const m of this.active) {
          if (m && m.parent) m.parent.remove(m);
          if (m && m.material && typeof m.material.dispose === 'function') m.material.dispose();
          this.disposals++;
        }
        this.active.clear();
        while (this.free.length > 0) {
          const m = this.free.pop();
          if (m && m.material && typeof m.material.dispose === 'function') m.material.dispose();
          this.disposals++;
        }
        if (this.sharedGeo && typeof this.sharedGeo.dispose === 'function') {
          this.sharedGeo.dispose();
          this.sharedGeo = null;
        }
        this.hits = 0;
        this.misses = 0;
      }
    },

    npcPool: {
      free: [],
      active: new Set(),
      maxSize: 32,
      hits: 0,
      misses: 0,
      allocs: 0,
      disposals: 0,
      acquire(roleKey) {
        const idx = this.free.findIndex(n => (n.role || n.type) === roleKey);
        if (idx >= 0) {
          this.hits++;
          const npc = this.free.splice(idx, 1)[0];
          if (npc.mesh) npc.mesh.visible = true;
          this.active.add(npc);
          return npc;
        }
        this.misses++;
        return null;
      },
      registerActive(npc) {
        if (!npc) return;
        this.allocs++;
        this.active.add(npc);
      },
      release(npc) {
        if (!npc) return;
        if (!this.active.has(npc) && this.free.indexOf(npc) !== -1) return;
        this.active.delete(npc);
        npc.alive = false;
        if (npc.mesh) {
          npc.mesh.visible = false;
          if (npc.mesh.parent) npc.mesh.parent.remove(npc.mesh);
        }
        if (this.free.length < this.maxSize) {
          this.free.push(npc);
        } else {
          this.disposals++;
          WorldStreamer._disposeObject3D(npc.mesh);
        }
      },
      disposeAll() {
        for (const npc of this.active) {
          if (npc) {
            npc.alive = false;
            WorldStreamer._disposeObject3D(npc.mesh);
            this.disposals++;
          }
        }
        this.active.clear();
        while (this.free.length > 0) {
          const npc = this.free.pop();
          if (npc) WorldStreamer._disposeObject3D(npc.mesh);
          this.disposals++;
        }
        this.hits = 0;
        this.misses = 0;
      }
    },

    getDiagSummary() {
      const pPool = this.projectilePool;
      const nPool = this.npcPool;
      const pTotal = pPool.hits + pPool.misses;
      const pRate = pTotal > 0 ? Math.round((pPool.hits / pTotal) * 100) : 0;
      const nTotal = nPool.hits + nPool.misses;
      const nRate = nTotal > 0 ? Math.round((nPool.hits / nTotal) * 100) : 0;
      return `Chunks(250m): <b>${this.activeChunks}/${this.totalChunks}</b> | Instanced: <b>${this.totalInstancedObjects}</b> (${this.instancedBatches.length}b)<br>` +
             `Culled: <b>${this.culledVehicles}</b> veh / <b>${this.culledNpcs}</b> npc | ColQ: <b>${this.lastColliderQueryCount}</b><br>` +
             `ProjPool: <b>${pPool.active.size}</b>a/<b>${pPool.free.length}</b>f/${pPool.maxSize}c (${pPool.hits}h/${pPool.misses}m, ${pRate}%, alloc:${pPool.allocs}, disp:${pPool.disposals})<br>` +
             `NPCPool: <b>${nPool.active.size}</b>a/<b>${nPool.free.length}</b>f/${nPool.maxSize}c (${nPool.hits}h/${nPool.misses}m, ${nRate}%, alloc:${nPool.allocs}, disp:${nPool.disposals})`;
    }
  };

  global.WorldStreamer = WorldStreamer;
})(window);
