/* Redline Rogues — Stage 4A Cloud-Save & Refresh-Token Client */
(function (root) {
  'use strict';

  const SAVE_FIELDS = [
    'schemaVersion', 'cash', 'rep', 'paintId', 'upgrades',
    'completedParts', 'dailyProgress', 'dailyClaimed', 'passXP', 'endlessBest',
  ];

  function toCloudPayload(save) {
    const src = save || {};
    return {
      schemaVersion: Number(src.schemaVersion || 1),
      cash: Number(src.cash || 0),
      rep: Number(src.rep || 0),
      paintId: String(src.paintId || 'crimson'),
      upgrades: Object.assign({}, src.upgrades || { engine: 1, nitro: 1, handling: 1, armor: 1, weapons: 1 }),
      completedParts: Object.assign({}, src.completedParts || {}),
      dailyProgress: Object.assign({}, src.dailyProgress || {}),
      dailyClaimed: Object.assign({}, src.dailyClaimed || {}),
      passXP: Number(src.passXP || 0),
      endlessBest: Number(src.endlessBest || 0),
    };
  }

  function canonicalize(val) {
    if (Array.isArray(val)) return val.map(canonicalize);
    if (val && typeof val === 'object') {
      const out = {};
      for (const k of Object.keys(val).sort()) {
        out[k] = canonicalize(val[k]);
      }
      return out;
    }
    return val;
  }

  function newRequestId(cryptoObj) {
    const c = cryptoObj || (typeof crypto !== 'undefined' ? crypto : null);
    if (c && typeof c.randomUUID === 'function') return c.randomUUID();
    if (c && typeof c.getRandomValues === 'function') {
      const b = new Uint8Array(16);
      c.getRandomValues(b);
      b[6] = (b[6] & 0x0f) | 0x40;
      b[8] = (b[8] & 0x3f) | 0x80;
      const h = Array.from(b, x => x.toString(16).padStart(2, '0')).join('');
      return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
    }
    throw new Error('Cryptographic UUID generator unavailable');
  }

  function isDefaultSave(save) {
    const s = toCloudPayload(save);
    const up = s.upgrades;
    const allOne = up.engine === 1 && up.nitro === 1 && up.handling === 1 && up.armor === 1 && up.weapons === 1;
    return (
      s.cash === 3500 &&
      s.rep === 0 &&
      s.paintId === 'crimson' &&
      allOne &&
      Object.keys(s.completedParts).length === 0 &&
      Object.keys(s.dailyProgress).length === 0 &&
      Object.keys(s.dailyClaimed).length === 0 &&
      s.passXP === 0 &&
      s.endlessBest === 0
    );
  }

  function savesEqual(a, b) {
    return JSON.stringify(canonicalize(toCloudPayload(a))) === JSON.stringify(canonicalize(toCloudPayload(b)));
  }

  function createCloudSync(opts) {
    const o = opts || {};
    const fetchFn = o.fetch || (typeof fetch !== 'undefined' ? fetch.bind(root) : null);
    const getLocalSave = o.getLocalSave || (() => null);
    const applyCloudSave = o.applyCloudSave || (() => {});
    const onStateChange = o.onStateChange || (() => {});
    const debounceMs = typeof o.debounceMs === 'number' ? o.debounceMs : 1200;

    const state = {
      status: 'Local Only', // Local Only | Connecting | Signed In | Cloud Synced | Offline Pending | Conflict
      accessToken: null,    // In-memory only; never stored in localStorage
      profile: null,
      serverVersion: null,
      conflictData: null,   // { serverSave, serverVersion }
      pendingDirty: false,
      inFlight: null,       // { requestId, expectedVersion, payload }
      retainedOp: null,     // Retained operation after uncertain network outcome
      lastError: '',
    };

    let refreshPromise = null;
    let debounceTimer = null;

    function emit() {
      onStateChange(Object.assign({}, state));
    }

    function setStatus(status, errMsg) {
      state.status = status;
      state.lastError = errMsg || '';
      emit();
    }

    async function tryRefresh() {
      if (refreshPromise) return refreshPromise;
      refreshPromise = (async () => {
        try {
          const r = await fetchFn('/api/auth/refresh', {
            method: 'POST',
            credentials: 'same-origin',
          });
          if (!r.ok) {
            state.accessToken = null;
            state.profile = null;
            state.serverVersion = null;
            setStatus('Local Only', 'Session expired. Sign in again to sync.');
            return false;
          }
          const d = await r.json();
          state.accessToken = d.access_token || null;
          if (!state.accessToken) {
            setStatus('Local Only');
            return false;
          }
          return true;
        } catch (_) {
          setStatus('Offline Pending', 'Network unavailable during refresh.');
          return false;
        } finally {
          refreshPromise = null;
        }
      })();
      return refreshPromise;
    }

    async function authFetch(url, init, retried) {
      const headers = Object.assign({}, (init && init.headers) || {});
      if (state.accessToken) headers['Authorization'] = `Bearer ${state.accessToken}`;
      const res = await fetchFn(url, Object.assign({}, init, {
        headers,
        credentials: 'same-origin',
      }));
      if (res.status === 401 && !retried) {
        const ok = await tryRefresh();
        if (ok) return authFetch(url, init, true);
      }
      return res;
    }

    async function bootstrapAfterAuth() {
      setStatus('Connecting');
      let r;
      try {
        r = await authFetch('/api/v15/profile', { method: 'GET' }, false);
      } catch (_) {
        setStatus('Offline Pending', 'Backend unreachable; playing locally.');
        return false;
      }
      if (!r.ok) {
        if (r.status === 401) {
          state.accessToken = null;
          state.profile = null;
          setStatus('Local Only', 'Session expired.');
        } else {
          setStatus('Offline Pending', `Profile error (${r.status}).`);
        }
        return false;
      }
      const data = await r.json();
      state.profile = data.profile || null;
      const cloudSave = data.browser_save;
      const initialLocal = toCloudPayload(getLocalSave());

      if (!cloudSave) {
        const reqId = newRequestId(o.crypto);
        const useImport = !isDefaultSave(initialLocal);
        const url = useImport ? '/api/v15/profile/import-legacy' : '/api/v15/profile/initialize';
        const body = useImport
          ? { request_id: reqId, browser_save: initialLocal }
          : { request_id: reqId };
        const res = await authFetch(url, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        }, false);
        if (!res.ok) {
          setStatus('Offline Pending', `Bootstrap failed (${res.status}).`);
          return false;
        }
        const out = await res.json();
        state.serverVersion = out.accepted_version || (out.browser_save && out.browser_save.version) || 1;
        state.conflictData = null;

        // If player made local progress while bootstrap was pending, do NOT overwrite it; sync it next.
        const currentLocal = toCloudPayload(getLocalSave());
        if (state.pendingDirty || !savesEqual(currentLocal, initialLocal)) {
          state.pendingDirty = false;
          setStatus('Signed In');
          return flushSync();
        }
        if (!useImport && out.browser_save) applyCloudSave(out.browser_save);
        setStatus('Cloud Synced');
        return true;
      }

      // Cloud save already exists
      if (isDefaultSave(initialLocal) || savesEqual(initialLocal, cloudSave)) {
        const currentLocal = toCloudPayload(getLocalSave());
        if (state.pendingDirty || !savesEqual(currentLocal, initialLocal)) {
          state.serverVersion = cloudSave.version;
          state.conflictData = null;
          state.pendingDirty = false;
          setStatus('Signed In');
          return flushSync();
        }
        applyCloudSave(cloudSave);
        state.serverVersion = cloudSave.version;
        state.conflictData = null;
        setStatus('Cloud Synced');
        return true;
      }

      // Both cloud and non-default local progress exist -> require explicit user choice
      state.serverVersion = cloudSave.version;
      state.conflictData = { serverSave: cloudSave, serverVersion: cloudSave.version };
      setStatus('Conflict', 'Local progress differs from existing cloud save.');
      return true;
    }

    async function recoverSession() {
      if (!fetchFn) return false;
      setStatus('Connecting');
      const ok = await tryRefresh();
      if (!ok) return false;
      return bootstrapAfterAuth();
    }

    async function _authPost(url, payload) {
      if (!fetchFn) return false;
      setStatus('Connecting');
      try {
        const r = await fetchFn(url, {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: payload ? JSON.stringify(payload) : undefined,
        });
        const d = await r.json().catch(() => ({}));
        if (!r.ok || !d.access_token) {
          setStatus('Local Only', d.detail || `Auth failed (${r.status}).`);
          return false;
        }
        state.accessToken = d.access_token;
        state.profile = (d.profile && d.profile.user) || d.profile || null;
        setStatus('Signed In');
        return bootstrapAfterAuth();
      } catch (_) {
        setStatus('Offline Pending', 'Backend unreachable.');
        return false;
      }
    }

    function loginGuest() { return _authPost('/api/auth/guest'); }
    function registerEmail(email, password, runnerName) {
      return _authPost('/api/auth/register', { email, password, runner_name: runnerName || 'Rogue' });
    }
    function loginEmail(email, password) {
      return _authPost('/api/auth/login', { email, password });
    }

    async function logout() {
      if (debounceTimer) { clearTimeout(debounceTimer); debounceTimer = null; }
      if (fetchFn) {
        try {
          const r = await fetchFn('/api/auth/logout', { method: 'POST', credentials: 'same-origin' });
          if (!r.ok) {
            setStatus('Offline Pending', `Sign-out unconfirmed (${r.status}); retry Sign Out.`);
            return false;
          }
        } catch (_) {
          setStatus('Offline Pending', 'Sign-out unconfirmed (offline); retry Sign Out.');
          return false;
        }
      }
      state.pendingDirty = false;
      state.inFlight = null;
      state.retainedOp = null;
      state.accessToken = null;
      state.profile = null;
      state.serverVersion = null;
      state.conflictData = null;
      setStatus('Local Only');
      return true;
    }

    async function flushSync() {
      if (!fetchFn || !state.accessToken || state.status === 'Conflict' || state.serverVersion == null) return false;
      if (state.inFlight) {
        state.pendingDirty = true;
        return false;
      }
      // If we have a retained operation from an uncertain network outcome, retry it unchanged first.
      const op = state.retainedOp || {
        requestId: newRequestId(o.crypto),
        expectedVersion: state.serverVersion,
        payload: toCloudPayload(getLocalSave()),
      };
      if (!state.retainedOp) {
        state.pendingDirty = false;
      } else if (!savesEqual(getLocalSave(), state.retainedOp.payload)) {
        state.pendingDirty = true;
      }
      state.inFlight = op;
      try {
        const res = await authFetch('/api/v15/profile/browser-save', {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            request_id: op.requestId,
            expected_version: op.expectedVersion,
            browser_save: op.payload,
          }),
        }, false);
        if (res.status === 409) {
          state.retainedOp = null;
          state.pendingDirty = false;
          let latest = state.conflictData;
          try {
            const pr = await authFetch('/api/v15/profile', { method: 'GET' }, false);
            if (pr.ok) {
              const pd = await pr.json();
              if (pd.browser_save) {
                latest = { serverSave: pd.browser_save, serverVersion: pd.browser_save.version };
              }
            }
          } catch (_) {}
          state.conflictData = latest;
          setStatus('Conflict', 'Newer cloud save detected (409). Choose Cloud or Local.');
          return false;
        }
        if (!res.ok) {
          if (res.status >= 500) state.retainedOp = op;
          if (res.status !== 401) setStatus('Offline Pending', `Sync paused (${res.status}).`);
          return false;
        }
        const out = await res.json();
        state.retainedOp = null;
        state.serverVersion = out.accepted_version || (out.browser_save && out.browser_save.version) || (op.expectedVersion + 1);
        setStatus('Cloud Synced');
        return true;
      } catch (_) {
        // Uncertain network outcome: retain exact requestId, expectedVersion, and payload for idempotent retry.
        state.retainedOp = op;
        setStatus('Offline Pending', 'Offline — saved locally.');
        return false;
      } finally {
        state.inFlight = null;
        if (!state.retainedOp && state.pendingDirty && state.status !== 'Conflict' && state.accessToken) {
          flushSync();
        }
      }
    }

    function scheduleSync() {
      if (!state.accessToken || state.status === 'Conflict') return;
      state.pendingDirty = true;
      if (state.serverVersion == null) return; // Bootstrap will flush pendingDirty once version is known
      if (debounceTimer) clearTimeout(debounceTimer);
      debounceTimer = setTimeout(() => {
        debounceTimer = null;
        flushSync();
      }, debounceMs);
    }

    function getConflictDiffPreview() {
      if (!state.conflictData || !state.conflictData.serverSave) return null;
      const localSave = loadLocalSave() || {};
      const serverSave = state.conflictData.serverSave || {};
      const lp = localSave.player || localSave;
      const sp = serverSave.player || serverSave;
      const localParts = Array.isArray(localSave.completedParts) ? localSave.completedParts.length : 0;
      const serverParts = Array.isArray(serverSave.completedParts) ? serverSave.completedParts.length : 0;
      return {
        local: {
          cash: Number(lp.cash || 0),
          level: Number(lp.level || 1),
          completedParts: localParts,
          garageLevel: Number(localSave.garageLevel || lp.garageLevel || 1),
          updatedAt: localSave.savedAt || localSave.updatedAt || 'Local'
        },
        cloud: {
          cash: Number(sp.cash || 0),
          level: Number(sp.level || 1),
          completedParts: serverParts,
          garageLevel: Number(serverSave.garageLevel || sp.garageLevel || 1),
          updatedAt: serverSave.updated_at || serverSave.savedAt || `v${state.conflictData.serverVersion || '?'}`
        }
      };
    }

    function resolveConflictUseCloud() {
      if (!state.conflictData || !state.conflictData.serverSave) return false;
      applyCloudSave(state.conflictData.serverSave);
      state.serverVersion = state.conflictData.serverVersion;
      state.conflictData = null;
      state.retainedOp = null;
      state.pendingDirty = false;
      setStatus('Cloud Synced');
      return true;
    }

    async function resolveConflictUploadLocal() {
      if (!state.conflictData || !state.accessToken) return false;
      state.serverVersion = state.conflictData.serverVersion;
      state.conflictData = null;
      state.retainedOp = null;
      setStatus('Signed In');
      return flushSync();
    }

    return {
      SAVE_FIELDS,
      toCloudPayload,
      canonicalize,
      savesEqual,
      newRequestId,
      isDefaultSave,
      getState: () => Object.assign({}, state),
      recoverSession,
      loginGuest,
      registerEmail,
      loginEmail,
      logout,
      scheduleSync,
      flushSync,
      resolveConflictUseCloud,
      getConflictDiffPreview,
      resolveConflictUploadLocal,
    };
  }

  const exported = { createCloudSync, toCloudPayload, canonicalize, savesEqual, newRequestId, isDefaultSave, SAVE_FIELDS };
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = exported;
  } else {
    root.CloudSync = exported;
  }
})(typeof window !== 'undefined' ? window : globalThis);
