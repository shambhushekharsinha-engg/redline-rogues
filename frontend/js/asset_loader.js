(function(global) {
  'use strict';

  const AssetManager = {
    manifest: null,
    templates: {},     // id -> { scene, meta, bounds, warnings }
    failed: {},        // id -> error string
    stats: {
      total: 0,
      loaded: 0,
      fallbacks: 0,
      mode: 'pending'
    },

    isAvailable() {
      return (typeof window.THREE !== 'undefined') &&
             (typeof THREE.GLTFLoader === 'function') &&
             (location.protocol !== 'file:');
    },

    async preloadAll(onProgress) {
      const report = (pct, msg) => {
        if (typeof onProgress === 'function') onProgress(pct, msg);
      };

      if (location.protocol === 'file:') {
        this.stats.mode = 'file:// procedural fallback';
        report(100, 'Offline file:// mode — using procedural fallback models (use HTTP server for GLB)');
        return this.stats;
      }

      if (typeof THREE === 'undefined' || typeof THREE.GLTFLoader !== 'function') {
        this.stats.mode = 'no-gltfloader fallback';
        report(100, 'GLTFLoader unavailable — using procedural fallback models');
        return this.stats;
      }

      report(5, 'Loading Phase 1 asset manifest...');
      try {
        const res = await this.fetchWithTimeout('assets/manifest.json', 6000);
        if (!res.ok) throw new Error('HTTP ' + res.status);
        this.manifest = await res.json();
      } catch (err) {
        this.stats.mode = 'manifest-error fallback';
        this.failed['manifest'] = String(err && err.message ? err.message : err);
        report(100, 'Asset manifest unavailable — continuing with procedural fallback');
        return this.stats;
      }

      const entries = Object.entries((this.manifest && this.manifest.assets) || {});
      this.stats.total = entries.length;
      this.stats.loaded = 0;
      this.stats.fallbacks = 0;

      if (entries.length === 0) {
        this.stats.mode = 'empty-manifest';
        report(100, 'No GLB assets listed in manifest');
        return this.stats;
      }

      const loader = new THREE.GLTFLoader();
      let done = 0;

      // Load assets with bounded concurrency (3 at a time) for smooth Android WebView startup
      const queue = entries.slice();
      const worker = async () => {
        while (queue.length > 0) {
          const [id, meta] = queue.shift();
          try {
            const gltf = await this.loadGLBWithTimeout(loader, meta.url, 8000);
            const normalized = this.normalizeTemplate(id, gltf.scene, meta);
            this.templates[id] = normalized;
            this.stats.loaded++;
          } catch (err) {
            this.failed[id] = String(err && err.message ? err.message : err);
            this.stats.fallbacks++;
          }
          done++;
          const pct = 10 + Math.round((done / entries.length) * 90);
          report(pct, `Loaded GLB assets (${done}/${entries.length}): ${id}`);
        }
      };

      await Promise.all([worker(), worker(), worker()]);
      this.stats.mode = this.stats.fallbacks === 0 ? 'glb-full' : 'glb-partial';
      report(100, `Phase 1 GLB pipeline ready (${this.stats.loaded}/${this.stats.total} models cached)`);
      return this.stats;
    },

    fetchWithTimeout(url, timeoutMs) {
      return new Promise((resolve, reject) => {
        const timer = setTimeout(() => reject(new Error('Timeout fetching ' + url)), timeoutMs);
        fetch(url, { cache: 'default' })
          .then(res => { clearTimeout(timer); resolve(res); })
          .catch(err => { clearTimeout(timer); reject(err); });
      });
    },

    loadGLBWithTimeout(loader, url, timeoutMs) {
      return new Promise((resolve, reject) => {
        let settled = false;
        const timer = setTimeout(() => {
          if (!settled) { settled = true; reject(new Error('GLB timeout: ' + url)); }
        }, timeoutMs);
        loader.load(
          url,
          gltf => { if (!settled) { settled = true; clearTimeout(timer); resolve(gltf); } },
          undefined,
          err => { if (!settled) { settled = true; clearTimeout(timer); reject(err || new Error('Load error')); } }
        );
      });
    },

    normalizeTemplate(id, root, meta) {
      const scale = (meta && typeof meta.scale === 'number' && meta.scale > 0) ? meta.scale : 1.0;
      if (scale !== 1.0) root.scale.setScalar(scale);
      root.updateMatrixWorld(true);

      const box = new THREE.Box3().setFromObject(root);
      const size = new THREE.Vector3();
      box.getSize(size);
      const warnings = [];
      if (meta && meta.category !== 'weapons' && Math.abs(box.min.y) > 0.15) {
        warnings.push(`Pivot Y offset ${box.min.y.toFixed(2)}m (expected ~0.00m)`);
      }

      root.traverse(obj => {
        if (!obj.isMesh) return;
        obj.castShadow = true;
        obj.receiveShadow = true;
        if (obj.material) {
          const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
          mats.forEach(m => {
            if ('envMapIntensity' in m) m.envMapIntensity = 1.2;
          });
        }
      });

      return {
        id,
        scene: root,
        meta: meta || {},
        bounds: {
          minY: box.min.y,
          maxY: box.max.y,
          width: size.x,
          height: size.y,
          depth: size.z
        },
        warnings
      };
    },

    has(id) {
      return !!this.templates[id];
    },

    /**
     * Clone a cached GLB template while sharing BufferGeometries across instances
     * to keep mobile VRAM low. Optionally clones & recolors only the `body_paint` material.
     */
    instantiate(id, opts) {
      const entry = this.templates[id];
      if (!entry) return null;
      const options = opts || {};
      const clone = entry.scene.clone(true);
      let paintMat = null;

      clone.traverse(obj => {
        if (!obj.isMesh || !obj.material) return;
        obj.userData = obj.userData || {};
        if (obj.geometry) obj.userData.sharedGeo = true;
        const isPaintNode = (obj.name === 'body_paint') ||
                            (obj.parent && obj.parent.name === 'body_paint') ||
                            (obj.material && obj.material.name === 'body_paint');
        if (options.paintHex !== undefined && isPaintNode) {
          if (!paintMat) {
            paintMat = obj.material.clone();
            paintMat.color.setHex(options.paintHex);
            paintMat.metalness = 0.78;
            paintMat.roughness = 0.18;
            if ('envMapIntensity' in paintMat) paintMat.envMapIntensity = 1.35;
          }
          obj.material = paintMat;
          obj.userData.sharedMat = false;
        } else {
          obj.userData.sharedMat = true;
        }
        if (options.disableShadows) {
          obj.castShadow = false;
          obj.receiveShadow = false;
        }
      });

      return { group: clone, paintMat, bounds: entry.bounds, meta: entry.meta };
    },

    getStats() {
      return Object.assign({}, this.stats, { failedIds: Object.keys(this.failed) });
    }
  };

  global.AssetManager = AssetManager;
})(window);
