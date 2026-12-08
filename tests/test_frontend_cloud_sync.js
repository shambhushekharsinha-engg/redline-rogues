const assert = require('assert');
const CloudSync = require('../frontend/js/cloud_sync.js');

function mkRes(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  };
}

function defaultSave() {
  return {
    schemaVersion: 1,
    cash: 3500,
    rep: 0,
    paintId: 'crimson',
    upgrades: { engine: 1, nitro: 1, handling: 1, armor: 1, weapons: 1 },
    completedParts: {},
    dailyProgress: {},
    dailyClaimed: {},
    passXP: 0,
    endlessBest: 0,
  };
}

async function run() {
  // 1. Exact 10-field payload strips server metadata
  const noisy = Object.assign(defaultSave(), { version: 9, catalogVersion: 2, trustStatus: 'unverified_browser', updatedAt: '2026-01-01' });
  const payload = CloudSync.toCloudPayload(noisy);
  assert.deepStrictEqual(Object.keys(payload).sort(), CloudSync.SAVE_FIELDS.slice().sort());

  // 2. Refresh-cookie session recovery
  {
    const calls = [];
    let local = defaultSave();
    const cs = CloudSync.createCloudSync({
      fetch: async (url, init) => {
        calls.push({ url, init });
        if (url === '/api/auth/refresh') return mkRes(200, { access_token: 'tok1' });
        if (url === '/api/v15/profile') return mkRes(200, { profile: { user_id: 'u1', runner_name: 'R1' }, browser_save: Object.assign(defaultSave(), { cash: 9000, version: 3 }) });
        throw new Error('unexpected ' + url);
      },
      getLocalSave: () => local,
      applyCloudSave: (s) => { local = s; },
    });
    const ok = await cs.recoverSession();
    assert.strictEqual(ok, true);
    assert.strictEqual(cs.getState().status, 'Cloud Synced');
    assert.strictEqual(cs.getState().serverVersion, 3);
    assert.strictEqual(local.cash, 9000);
    assert.strictEqual(calls[0].init.credentials, 'same-origin');
  }

  // 3. Refresh failure does NOT silently create a guest account
  {
    const calls = [];
    const cs = CloudSync.createCloudSync({
      fetch: async (url) => {
        calls.push(url);
        if (url === '/api/auth/refresh') return mkRes(401, { detail: 'expired' });
        throw new Error('should not call ' + url);
      },
      getLocalSave: () => defaultSave(),
    });
    const ok = await cs.recoverSession();
    assert.strictEqual(ok, false);
    assert.strictEqual(cs.getState().status, 'Local Only');
    assert.deepStrictEqual(calls, ['/api/auth/refresh']);
  }

  // 4. Expired access token -> 401 -> refresh -> single retry
  {
    let putCount = 0;
    let local = Object.assign(defaultSave(), { cash: 5000 });
    const cs = CloudSync.createCloudSync({
      fetch: async (url, init) => {
        if (url === '/api/auth/guest') return mkRes(200, { access_token: 'expired_tok', profile: { user: { user_id: 'u2', runner_name: 'G2' } } });
        if (url === '/api/v15/profile') return mkRes(200, { profile: { user_id: 'u2', runner_name: 'G2' }, browser_save: null });
        if (url === '/api/v15/profile/import-legacy') return mkRes(200, { accepted_version: 1, browser_save: Object.assign(local, { version: 1 }) });
        if (url === '/api/v15/profile/browser-save') {
          putCount++;
          if (init.headers.Authorization === 'Bearer expired_tok') return mkRes(401, {});
          return mkRes(200, { accepted_version: 2, browser_save: Object.assign(local, { version: 2 }) });
        }
        throw new Error('unexpected ' + url);
      },
      getLocalSave: () => local,
    });
    await cs.loginGuest();
    // Simulate refresh endpoint for the 401 retry
    let sawRefresh = false;
    const origFetch = cs;
    // Test via direct 401 on flushSync by mocking fetch on a fresh instance with refresh:
    let authHeaderUsed = [];
    const cs2 = CloudSync.createCloudSync({
      fetch: async (url, init) => {
        if (url === '/api/auth/login') return mkRes(200, { access_token: 'old_tok', profile: { user_id: 'u2' } });
        if (url === '/api/v15/profile') return mkRes(200, { profile: { user_id: 'u2' }, browser_save: Object.assign(defaultSave(), { version: 1 }) });
        if (url === '/api/auth/refresh') { sawRefresh = true; return mkRes(200, { access_token: 'new_tok' }); }
        if (url === '/api/v15/profile/browser-save') {
          authHeaderUsed.push(init.headers.Authorization);
          if (init.headers.Authorization === 'Bearer old_tok') return mkRes(401, {});
          return mkRes(200, { accepted_version: 2 });
        }
        throw new Error('unexpected ' + url);
      },
      getLocalSave: () => defaultSave(),
    });
    await cs2.loginEmail('a@b.com', 'secret123');
    const synced = await cs2.flushSync();
    assert.strictEqual(synced, true);
    assert.strictEqual(sawRefresh, true);
    assert.deepStrictEqual(authHeaderUsed, ['Bearer old_tok', 'Bearer new_tok']);
    assert.strictEqual(cs2.getState().serverVersion, 2);
  }

  // 5. Existing cloud save + non-default local save -> Conflict (explicit choice)
  {
    let local = Object.assign(defaultSave(), { cash: 7777 });
    const cloud = Object.assign(defaultSave(), { cash: 8888, version: 4 });
    const cs = CloudSync.createCloudSync({
      fetch: async (url) => {
        if (url === '/api/auth/register') return mkRes(200, { access_token: 'tok_reg', profile: { user_id: 'u3' } });
        if (url === '/api/v15/profile') return mkRes(200, { profile: { user_id: 'u3' }, browser_save: cloud });
        if (url === '/api/v15/profile/browser-save') return mkRes(200, { accepted_version: 5 });
        throw new Error('unexpected ' + url);
      },
      getLocalSave: () => local,
      applyCloudSave: (s) => { local = s; },
    });
    await cs.registerEmail('r@b.com', 'pass123', 'Rogue');
    assert.strictEqual(cs.getState().status, 'Conflict');
    // User explicitly chooses to upload local over cloud
    const upOk = await cs.resolveConflictUploadLocal();
    assert.strictEqual(upOk, true);
    assert.strictEqual(cs.getState().status, 'Cloud Synced');
    assert.strictEqual(cs.getState().serverVersion, 5);
  }

  // 6. Stale-version 409 pauses auto-sync and enters Conflict without overwriting
  {
    const cs = CloudSync.createCloudSync({
      fetch: async (url, init) => {
        if (url === '/api/auth/guest') return mkRes(200, { access_token: 'tok4', profile: { user_id: 'u4' } });
        if (url === '/api/v15/profile') return mkRes(200, { profile: { user_id: 'u4' }, browser_save: Object.assign(defaultSave(), { cash: 9999, version: 3 }) });
        if (url === '/api/v15/profile/browser-save') return mkRes(409, { detail: { code: 'STALE_VERSION' } });
        throw new Error('unexpected ' + url);
      },
      getLocalSave: () => defaultSave(),
    });
    await cs.loginGuest();
    const ok = await cs.flushSync();
    assert.strictEqual(ok, false);
    assert.strictEqual(cs.getState().status, 'Conflict');
  }

  // 7. Debounce coalesces multiple scheduleSync calls + Offline + Logout
  {
    let puts = 0;
    let failNet = false;
    const cs = CloudSync.createCloudSync({
      debounceMs: 25,
      fetch: async (url) => {
        if (url === '/api/auth/guest') return mkRes(200, { access_token: 'tok5', profile: { user_id: 'u5' } });
        if (url === '/api/v15/profile') return mkRes(200, { profile: { user_id: 'u5' }, browser_save: Object.assign(defaultSave(), { version: 1 }) });
        if (url === '/api/v15/profile/browser-save') {
          if (failNet) throw new Error('offline');
          puts++;
          return mkRes(200, { accepted_version: 2 });
        }
        if (url === '/api/auth/logout') return mkRes(200, { ok: true });
        throw new Error('unexpected ' + url);
      },
      getLocalSave: () => defaultSave(),
    });
    await cs.loginGuest();
    cs.scheduleSync();
    cs.scheduleSync();
    cs.scheduleSync();
    await new Promise(r => setTimeout(r, 60));
    assert.strictEqual(puts, 1);

    failNet = true;
    await cs.flushSync();
    assert.strictEqual(cs.getState().status, 'Offline Pending');

    await cs.logout();
    assert.strictEqual(cs.getState().status, 'Local Only');
    assert.strictEqual(cs.getState().accessToken, null);
  }

  console.log('ALL 7 FRONTEND CLOUD-SYNC TEST SUITES PASSED');
}

run().catch((err) => {
  console.error(err);
  process.exit(1);
});
