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

  // 8. Semantic save comparison: different nested key ordering must NOT trigger Conflict
  {
    const local = Object.assign(defaultSave(), {
      cash: 6000,
      upgrades: { engine: 2, nitro: 1, handling: 1, armor: 1, weapons: 1 },
      completedParts: { '1_2': 3, '1_1': 2 },
    });
    const cloud = Object.assign(defaultSave(), {
      cash: 6000,
      version: 2,
      upgrades: { armor: 1, engine: 2, handling: 1, nitro: 1, weapons: 1 },
      completedParts: { '1_1': 2, '1_2': 3 },
    });
    const cs = CloudSync.createCloudSync({
      fetch: async (url) => {
        if (url === '/api/auth/guest') return mkRes(200, { access_token: 'tok8', profile: { user_id: 'u8' } });
        if (url === '/api/v15/profile') return mkRes(200, { profile: { user_id: 'u8' }, browser_save: cloud });
        throw new Error('unexpected ' + url);
      },
      getLocalSave: () => local,
    });
    await cs.loginGuest();
    assert.strictEqual(cs.getState().status, 'Cloud Synced');
  }

  // 9. Bootstrap race (initialize & import-legacy): local progress made while pending is preserved & synced
  for (const mode of ['initialize', 'import-legacy']) {
    let local = mode === 'initialize' ? defaultSave() : Object.assign(defaultSave(), { cash: 4100 });
    let appliedCloud = false;
    let uploadedCash = null;
    let releaseBootstrap;
    const gate = new Promise(r => { releaseBootstrap = r; });

    const cs = CloudSync.createCloudSync({
      fetch: async (url, init) => {
        if (url === '/api/auth/guest') return mkRes(200, { access_token: 'tok9', profile: { user_id: 'u9' } });
        if (url === '/api/v15/profile') return mkRes(200, { profile: { user_id: 'u9' }, browser_save: null });
        if (url === `/api/v15/profile/${mode}`) {
          await gate;
          return mkRes(200, { accepted_version: 1, browser_save: Object.assign(defaultSave(), { version: 1 }) });
        }
        if (url === '/api/v15/profile/browser-save') {
          uploadedCash = JSON.parse(init.body).browser_save.cash;
          return mkRes(200, { accepted_version: 2 });
        }
        throw new Error('unexpected ' + url);
      },
      getLocalSave: () => local,
      applyCloudSave: () => { appliedCloud = true; },
    });

    const loginPromise = cs.loginGuest();
    await new Promise(r => setTimeout(r, 15));
    // Player earns cash while initialize/import-legacy is in flight
    local = Object.assign({}, local, { cash: 9500 });
    cs.scheduleSync();
    releaseBootstrap();
    await loginPromise;

    assert.strictEqual(appliedCloud, false);
    assert.strictEqual(local.cash, 9500);
    assert.strictEqual(uploadedCash, 9500);
    assert.strictEqual(cs.getState().serverVersion, 2);
  }

  // 10. Logout confirmation: network/HTTP failure keeps session unconfirmed; retry succeeds
  {
    let failLogout = true;
    const cs = CloudSync.createCloudSync({
      fetch: async (url) => {
        if (url === '/api/auth/guest') return mkRes(200, { access_token: 'tok10', profile: { user_id: 'u10' } });
        if (url === '/api/v15/profile') return mkRes(200, { profile: { user_id: 'u10' }, browser_save: Object.assign(defaultSave(), { version: 1 }) });
        if (url === '/api/auth/logout') {
          if (failLogout) return mkRes(503, {});
          return mkRes(200, { ok: true });
        }
        throw new Error('unexpected ' + url);
      },
      getLocalSave: () => defaultSave(),
    });
    await cs.loginGuest();
    const ok1 = await cs.logout();
    assert.strictEqual(ok1, false);
    assert.strictEqual(cs.getState().accessToken, 'tok10');
    assert.strictEqual(cs.getState().status, 'Offline Pending');

    failLogout = false;
    const ok2 = await cs.logout();
    assert.strictEqual(ok2, true);
    assert.strictEqual(cs.getState().accessToken, null);
    assert.strictEqual(cs.getState().status, 'Local Only');
  }

  // 11. Idempotent retry after lost network response retains exact request_id, expected_version & payload
  {
    let local = defaultSave();
    const sent = [];
    let dropFirstPut = true;
    const cs = CloudSync.createCloudSync({
      fetch: async (url, init) => {
        if (url === '/api/auth/guest') return mkRes(200, { access_token: 'tok11', profile: { user_id: 'u11' } });
        if (url === '/api/v15/profile') return mkRes(200, { profile: { user_id: 'u11' }, browser_save: Object.assign(defaultSave(), { version: 1 }) });
        if (url === '/api/v15/profile/browser-save') {
          const body = JSON.parse(init.body);
          sent.push(body);
          if (dropFirstPut) {
            dropFirstPut = false;
            throw new Error('response lost after commit');
          }
          const ver = body.expected_version + 1;
          return mkRes(200, { accepted_version: ver });
        }
        throw new Error('unexpected ' + url);
      },
      getLocalSave: () => local,
    });
    await cs.loginGuest();
    local = Object.assign(defaultSave(), { cash: 5500 });
    assert.strictEqual(await cs.flushSync(), false);
    assert.strictEqual(cs.getState().status, 'Offline Pending');

    // Local state changes while retained op is waiting to retry
    local = Object.assign({}, local, { cash: 7200 });
    assert.strictEqual(await cs.flushSync(), true);
    await new Promise(r => setTimeout(r, 10));

    assert.strictEqual(sent.length, 3);
    // Retry #1 must use the exact same request_id, expected_version=1, and cash=5500
    assert.strictEqual(sent[1].request_id, sent[0].request_id);
    assert.strictEqual(sent[1].expected_version, 1);
    assert.strictEqual(sent[1].browser_save.cash, 5500);
    // Subsequent flush sends the newer local snapshot (cash=7200) at expected_version=2
    assert.strictEqual(sent[2].expected_version, 2);
    assert.strictEqual(sent[2].browser_save.cash, 7200);
    assert.strictEqual(cs.getState().serverVersion, 3);
  }

  console.log('ALL 11 FRONTEND CLOUD-SYNC TEST SUITES PASSED');
}

run().catch((err) => {
  console.error(err);
  process.exit(1);
});
