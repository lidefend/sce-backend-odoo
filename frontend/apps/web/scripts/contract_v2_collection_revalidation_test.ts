import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';

import './browser_globals_shim.ts';
import { createPinia, setActivePinia } from 'pinia';

setActivePinia(createPinia());

const { useSessionStore } = await import('../src/stores/session.ts');
const { beginContextTransition } = await import('../src/app/contextEpoch.ts');
const { loadActionContractV2, loadModelContractV2, loadSceneContractV2 } = await import(
  '../src/app/contracts/v2/client.ts'
);
const { supportsContractV2CollectionEtagRevalidation } = await import(
  '../src/app/contracts/v2/runtime.ts'
);
const {
  readConfigurationPreviewToken,
  hasConfigurationPreviewContext,
} = await import('../src/api/configurationPreview.ts');

const session = useSessionStore();
Object.assign(session, {
  token: 'collection-revalidation-token',
  sessionDb: 'sc_test',
  initStatus: 'ready',
});

const fixture = JSON.parse(fs.readFileSync(
  'docs/architecture/unified_page_contract_v2/examples/list_project.json',
  'utf8',
)) as Record<string, unknown>;

function collectionSnapshot(actionId: number, etag: string, pageName = 'Project List') {
  const snapshot = structuredClone(fixture) as {
    pageInfo: { pageName: string; model: string; viewType: string };
    meta: { etag: string; traceId: string };
    layoutContract: { listProfile?: Record<string, unknown> };
    nativeActionContract?: Record<string, unknown>;
  };
  snapshot.pageInfo.pageName = pageName;
  snapshot.meta.etag = etag;
  snapshot.meta.traceId = `sealed-${etag}`;
  snapshot.layoutContract.listProfile = {
    ...snapshot.layoutContract.listProfile,
    columns: [],
    columnLabels: {},
  };
  snapshot.nativeActionContract = {
    schemaVersion: '1.0.0',
    identity: {
      actionType: 'ir.actions.act_window',
      actionId,
      actionXmlId: 'test.project_list',
      model: snapshot.pageInfo.model,
    },
    entryRefs: [],
    actionScope: {
      domainRaw: '',
      domain: [],
      contextRaw: '',
      context: {},
      sourceAuthority: { kind: 'ir.actions.act_window' },
    },
    projectionAvailability: {
      status: 'available',
      reasonCode: '',
      authorityRef: 'existing_action_access_projection',
    },
    viewSet: {
      orderAuthority: 'ir.actions.act_window.views',
      defaultViewType: 'tree',
      activeViewType: 'tree',
      orderedViews: [{
        viewType: 'tree',
        viewId: 1510,
        viewXmlId: 'test.project_list_tree',
        actionViewSequence: 1,
        surfaceRole: 'collection',
        selectable: true,
        projectionStatus: 'ready',
        rendererStatus: 'ready',
        reasonCode: '',
        profile: 'tree',
      }],
    },
    readiness: {
      backendContract: { status: 'ready', reasonCodes: [] },
      clientRenderer: { status: 'ready', reasonCodes: [] },
      businessExecution: { status: 'ready', reasonCodes: [] },
    },
    capabilities: ['action_view_set.v1', 'search_identity.v1'],
    sourceAuthority: {
      kind: 'native_action_contract_projection',
      projectionOnly: true,
      noBusinessFactAuthority: true,
    },
  };
  return snapshot;
}

function response(snapshot: unknown, status = 200, etag = '', trace = `trace-${status}`) {
  const headers = new Headers({
    'content-type': 'application/json',
    'x-trace-id': trace,
    ...(etag ? { etag } : {}),
  });
  if (status === 304) {
    return { status, headers, ok: false } as Response;
  }
  return new Response(JSON.stringify({
    ok: true,
    data: snapshot,
    meta: {},
  }), {
    status,
    headers,
  });
}

function requestRecord(url: string, init: RequestInit) {
  return {
    url: String(url),
    body: JSON.parse(String(init.body || '{}')) as {
      intent: string;
      params: Record<string, unknown>;
    },
    ifNoneMatch: new Headers(init.headers).get('if-none-match') || '',
    previewHeader: new Headers(init.headers).get('x-configuration-preview') || '',
  };
}

function setFetch(
  handler: (request: ReturnType<typeof requestRecord>, index: number) => Response | Promise<Response>,
) {
  const calls: Array<ReturnType<typeof requestRecord>> = [];
  globalThis.fetch = (async (url: string, init: RequestInit) => {
    const record = requestRecord(url, init);
    calls.push(record);
    return handler(record, calls.length - 1);
  }) as typeof fetch;
  return calls;
}

function sceneCollectionSnapshot(actionId: number, sceneKey: string, etag: string) {
  const snapshot = collectionSnapshot(actionId, etag);
  return {
    ...snapshot,
    pageInfo: { ...snapshot.pageInfo, sceneKey },
    sceneEnvelope: {
      schemaVersion: '1.0.0',
      admission: { mode: 'scene', reasonCode: 'NATIVE_DELEGATE_VALID' },
      identity: {
        key: sceneKey,
        organization: 'atomic',
        definitionSha256: 'a'.repeat(64),
        sourceAuthority: 'scene_shell_final_contract_projection',
      },
      nativeTarget: {
        actionId, menuId: 41, model: snapshot.pageInfo.model, viewType: 'tree', route: `/s/${sceneKey}`,
      },
      context: { companyId: 10, allowedCompanyIds: [10] },
      composition: { fingerprint: 'b'.repeat(64), providerRefs: [] },
    },
  };
}

test('Scene create revalidation retains same-scope structure and asks again after scope changes', async () => {
  const sceneKey = 'entry.test.project_intake';
  const etag = 'scene-create-etag';
  const form = JSON.parse(fs.readFileSync(
    'docs/architecture/unified_page_contract_v2/examples/form_project.json', 'utf8',
  ));
  const scene = sceneCollectionSnapshot(7, sceneKey, etag);
  form.meta.etag = etag;
  form.pageInfo.sceneKey = sceneKey;
  form.statusContract.globalStatus.effectiveRenderProfile = 'create';
  form.dataContract.mainData = {};
  form.sceneEnvelope = scene.sceneEnvelope;
  form.sceneEnvelope.nativeTarget.viewType = 'form';
  const calls = setFetch(req => req.ifNoneMatch
    ? response(undefined, 304, etag, 'form-revalidated')
    : response(form));
  const first = await loadSceneContractV2(sceneKey);
  const second = await loadSceneContractV2(sceneKey);
  assert.equal(second.traceId, 'form-revalidated');
  assert.equal(calls[1]!.ifNoneMatch, etag);
  assert.notEqual(first.store, second.store, 'each returned contract keeps its own runtime indexes');
  beginContextTransition();
  await loadSceneContractV2(sceneKey);
  assert.equal(calls[2]!.ifNoneMatch, '');
  await loadSceneContractV2(sceneKey, { previewRoleKey: 'other-role' });
  await loadSceneContractV2(sceneKey, { previewRoleKey: 'other-role' });
  assert.deepEqual(calls.slice(3).map(call => call.ifNoneMatch), ['', '']);
});

test('Scene collection revalidation keeps the exact Scene request identity and fresh trace', async () => {
  const actionId = 9021;
  const firstScene = 'entry.test.first_menu';
  const secondScene = 'entry.test.second_menu';
  const etag = 'scene-collection-etag';
  const calls = setFetch((request) => {
    const key = String(request.body.params.scene_key || '');
    if (request.ifNoneMatch) return response(undefined, 304, etag, 'scene-revalidated');
    return response(key ? sceneCollectionSnapshot(actionId, key, etag) : collectionSnapshot(actionId, etag));
  });
  const first = await loadSceneContractV2(firstScene, { sceneKey: secondScene });
  assert.equal(first.snapshot.sceneEnvelope?.identity.key, firstScene);
  await loadSceneContractV2(secondScene);
  await loadActionContractV2(actionId);
  const restored = await loadSceneContractV2(firstScene);
  assert.equal(restored.snapshot.sceneEnvelope?.identity.key, firstScene);
  assert.equal(restored.traceId, 'scene-revalidated');
  assert.deepEqual(calls.map((call) => call.ifNoneMatch), ['', '', '', etag]);
  assert.equal(calls[3]!.body.params.source_type, 'scene_contract');
  assert.equal(calls[3]!.body.params.scene_key, firstScene);
  assert.equal(calls[3]!.body.params.action_id, undefined);
});

test('Scene collection revalidation rejects an unrelated Scene and evicts its candidate', async () => {
  const actionId = 9022;
  const key = 'entry.test.valid_menu';
  const etag = 'scene-mismatch-etag';
  const calls = setFetch((_request, index) => response(
    sceneCollectionSnapshot(actionId, index === 1 ? 'entry.test.invalid_menu' : key, etag),
  ));
  await loadSceneContractV2(key);
  await assert.rejects(loadSceneContractV2(key), /different Scene identity/);
  await loadSceneContractV2(key);
  await loadSceneContractV2(key, { previewToken: 'preview-only' });
  await loadSceneContractV2(key, { previewToken: 'preview-only' });
  assert.deepEqual(calls.map((call) => call.ifNoneMatch), ['', etag, '', '', '']);
});

test('200 -> 304 -> changed 200 performs real conditional requests and keeps the current trace', async () => {
  const actionId = 9101;
  const etag1 = 'upc-v2-sha256-list-1';
  const etag2 = 'upc-v2-sha256-list-2';
  const calls = setFetch((_request, index) => {
    if (index === 0) return response(collectionSnapshot(actionId, etag1), 200, etag1, 'trace-first');
    if (index === 1) return response(undefined, 304, etag1, 'trace-not-modified');
    if (index === 2) return response(collectionSnapshot(actionId, etag2, 'Project List Updated'), 200, etag2, 'trace-changed');
    return response(undefined, 304, etag2, 'trace-final-not-modified');
  });

  const first = await loadActionContractV2(actionId, { viewType: 'list', viewId: 1510 });
  assert.equal(first.snapshot.meta.etag, etag1);
  assert.equal(first.traceId, 'trace-first');
  assert.equal(calls[0]!.ifNoneMatch, '');

  const unchanged = await loadActionContractV2(actionId, { viewType: 'list', viewId: 1510 });
  assert.equal(calls[1]!.ifNoneMatch, etag1, 'the second request must carry the decoded contract ETag');
  assert.equal(unchanged.traceId, 'trace-not-modified', '304 processing uses the current request trace');
  assert.equal(unchanged.snapshot.meta.traceId, first.snapshot.meta.traceId, 'the sealed snapshot trace is not rewritten');

  const changed = await loadActionContractV2(actionId, { viewType: 'list', viewId: 1510 });
  assert.equal(calls[2]!.ifNoneMatch, etag1);
  assert.equal(changed.snapshot.meta.etag, etag2);
  assert.equal(changed.snapshot.pageInfo.pageName, 'Project List Updated');

  const finalUnchanged = await loadActionContractV2(actionId, { viewType: 'list', viewId: 1510 });
  assert.equal(calls[3]!.ifNoneMatch, etag2, 'a changed 200 replaces the candidate ETag');
  assert.equal(finalUnchanged.traceId, 'trace-final-not-modified');
});

test('the existing record-free create ETag path also reports the current 304 trace', async () => {
  const formSnapshot = JSON.parse(fs.readFileSync(
    'docs/architecture/unified_page_contract_v2/examples/form_project.json',
    'utf8',
  )) as { meta: { etag: string } };
  const etag = 'upc-v2-sha256-create-trace';
  formSnapshot.meta.etag = etag;
  const calls = setFetch((_request, index) => index === 0
    ? response(formSnapshot, 200, etag, 'trace-create-full')
    : response(undefined, 304, etag, 'trace-create-not-modified'));

  const first = await loadModelContractV2('project.project', {
    viewType: 'form',
    renderProfile: 'create',
  });
  const unchanged = await loadModelContractV2('project.project', {
    viewType: 'form',
    renderProfile: 'create',
  });
  assert.equal(first.traceId, 'trace-create-full');
  assert.equal(calls[1]!.ifNoneMatch, etag);
  assert.equal(unchanged.traceId, 'trace-create-not-modified');
  assert.equal(unchanged.snapshot.meta.traceId, first.snapshot.meta.traceId);
});

test('only a matching declared collection contract enters conditional revalidation', async () => {
  const actionId = 9201;
  const etag = 'upc-v2-sha256-scope';
  const calls = setFetch((_request, index) => {
    return response(collectionSnapshot(actionId, etag), 200, etag, `trace-${index}`);
  });

  await loadActionContractV2(actionId, { viewType: 'list', viewId: 1510 });
  await loadActionContractV2(actionId, { viewType: 'list', viewId: 1510 });
  assert.equal(calls[1]!.ifNoneMatch, etag);

  await loadActionContractV2(actionId, { viewType: 'list', viewId: 9999 });
  assert.equal(calls[2]!.ifNoneMatch, '', 'a different requested view cannot borrow the candidate');

  await loadActionContractV2(actionId, { viewType: 'kanban', viewId: 1510 });
  assert.equal(calls[3]!.ifNoneMatch, '', 'a non-list active view bypasses the list cache');

  await loadActionContractV2(actionId, { viewType: 'list', viewId: 1510, recordId: 7 });
  assert.equal(calls[4]!.ifNoneMatch, '', 'a record identity cannot use the collection candidate');
});

test('record-free form and action identity mismatch stay outside the collection cache', async () => {
  const mismatchActionId = 9251;
  const mismatch = collectionSnapshot(9999, 'upc-v2-sha256-mismatch');
  const mismatchCalls = setFetch(() => response(mismatch, 200, mismatch.meta.etag));
  await loadActionContractV2(mismatchActionId, { viewType: 'list', viewId: 1510 });
  await loadActionContractV2(mismatchActionId, { viewType: 'list', viewId: 1510 });
  assert.deepEqual(mismatchCalls.map((call) => call.ifNoneMatch), ['', '']);

  const formOnly = collectionSnapshot(9252, 'upc-v2-sha256-form');
  formOnly.pageInfo.viewType = 'form';
  formOnly.nativeActionContract.viewSet.activeViewType = 'form';
  formOnly.nativeActionContract.viewSet.defaultViewType = 'form';
  formOnly.nativeActionContract.viewSet.orderedViews[0].viewType = 'form';
  formOnly.nativeActionContract.viewSet.orderedViews[0].surfaceRole = 'record_detail';
  assert.equal(
    supportsContractV2CollectionEtagRevalidation(formOnly, {
      actionId: 9252,
      viewType: 'list',
      hasConfigurationPreview: false,
    }),
    false,
    'a record-free form contract is not admitted merely because recordId is absent',
  );
  assert.equal(
    supportsContractV2CollectionEtagRevalidation(collectionSnapshot(9253, 'upc-v2-sha256-no-policy'), {
      actionId: 9253,
      viewType: 'list',
      hasConfigurationPreview: false,
    }),
    true,
  );
});

test('explicit and URL preview contexts bypass both cache admission and restoration', async () => {
  assert.equal(readConfigurationPreviewToken('?preview_token=url-token'), 'url-token');
  assert.equal(hasConfigurationPreviewContext('', '?preview_token=url-token'), true);
  assert.equal(hasConfigurationPreviewContext('option-token', ''), true);

  const actionId = 9301;
  const etag = 'upc-v2-sha256-preview';
  const calls = setFetch(() => response(collectionSnapshot(actionId, etag), 200, etag));
  await loadActionContractV2(actionId, { viewType: 'list', previewToken: 'option-token' });
  await loadActionContractV2(actionId, { viewType: 'list', previewToken: 'option-token' });
  assert.deepEqual(calls.map((call) => call.ifNoneMatch), ['', '']);
  assert.equal(calls[0]!.previewHeader, '');

  const windowLocation = (globalThis as unknown as { window: { location: { search: string } } }).window.location;
  const originalSearch = windowLocation.search;
  windowLocation.search = '?preview_token=url-token';
  try {
    const urlActionId = 9302;
    const urlCalls = setFetch(() => response(collectionSnapshot(urlActionId, 'upc-v2-sha256-url-preview'), 200));
    await loadActionContractV2(urlActionId, { viewType: 'list' });
    await loadActionContractV2(urlActionId, { viewType: 'list' });
    assert.deepEqual(urlCalls.map((call) => call.ifNoneMatch), ['', '']);
    assert.deepEqual(urlCalls.map((call) => call.previewHeader), ['url-token', 'url-token']);
  } finally {
    windowLocation.search = originalSearch;
  }
});

test('session scope changes prevent same-parameter candidate reuse', async () => {
  const originalDb = session.sessionDb;
  const originalToken = session.token;
  const scenarios = [
    {
      name: 'database',
      actionId: 9351,
      mutate: () => { session.sessionDb = `scope-db-${Date.now()}`; },
    },
    {
      name: 'token',
      actionId: 9352,
      mutate: () => { session.token = `scope-token-${Date.now()}`; },
    },
    {
      name: 'context epoch',
      actionId: 9353,
      mutate: () => { beginContextTransition(); },
    },
  ];
  try {
    for (const scenario of scenarios) {
      const etag = `upc-v2-sha256-scope-${scenario.name}`;
      const calls = setFetch((request) => request.ifNoneMatch
        ? response(undefined, 304, request.ifNoneMatch)
        : response(collectionSnapshot(scenario.actionId, etag), 200, etag));
      await loadActionContractV2(scenario.actionId, { viewType: 'list' });
      scenario.mutate();
      await loadActionContractV2(scenario.actionId, { viewType: 'list' });
      assert.deepEqual(
        calls.map((call) => call.ifNoneMatch),
        ['', ''],
        `${scenario.name} isolation must prevent the old candidate ETag`,
      );

      session.sessionDb = originalDb;
      session.token = originalToken;
    }
  } finally {
    session.sessionDb = originalDb;
    session.token = originalToken;
  }
});

test('a late create response cannot grow the shared cache beyond its capacity', async () => {
  const formSnapshot = JSON.parse(fs.readFileSync(
    'docs/architecture/unified_page_contract_v2/examples/form_project.json',
    'utf8',
  )) as { meta: { etag: string } };
  const createEtag = 'upc-v2-sha256-concurrent-create';
  formSnapshot.meta.etag = createEtag;
  let resolveCreate!: (value: Response) => void;
  setFetch((request) => {
    if (request.body.params.op === 'model' && request.body.params.render_profile === 'create') {
      return new Promise<Response>((resolve) => { resolveCreate = resolve; });
    }
    const actionId = Number(request.body.params.action_id || 0);
    const etag = `upc-v2-sha256-capacity-${actionId}`;
    return response(collectionSnapshot(actionId, etag), 200, etag);
  });

  const slowCreate = loadModelContractV2('project.project', {
    actionId: 9711,
    viewType: 'form',
    renderProfile: 'create',
  });
  await Promise.resolve();
  const collectionActionIds = Array.from({ length: 16 }, (_, index) => 9820 + index);
  for (const actionId of collectionActionIds) {
    await loadActionContractV2(actionId, { viewType: 'list' });
  }
  resolveCreate(response(formSnapshot, 200, createEtag));
  await slowCreate;

  const oldestCollection = collectionActionIds[0]!;
  const probeCalls = setFetch((request) => request.ifNoneMatch
    ? response(undefined, 304, request.ifNoneMatch)
    : response(collectionSnapshot(oldestCollection, 'upc-v2-sha256-capacity-probe'), 200));
  await loadActionContractV2(oldestCollection, { viewType: 'list' });
  assert.equal(
    probeCalls[0]!.ifNoneMatch,
    '',
    'the late create write must evict an entry before exceeding the shared cap',
  );
});

test('304 restores an isolated store and never falls back to another candidate', async () => {
  const actionId = 9401;
  const etag = 'upc-v2-sha256-isolated';
  setFetch((_request, index) => index === 0
    ? response(collectionSnapshot(actionId, etag), 200, etag)
    : response(undefined, 304, etag, `trace-304-${index}`));

  const first = await loadActionContractV2(actionId, { viewType: 'list' });
  const firstBytes = Buffer.byteLength(JSON.stringify(first.snapshot), 'utf8');
  const restoreStarted = performance.now();
  const restoredA = await loadActionContractV2(actionId, { viewType: 'list' });
  const restoreMs = performance.now() - restoreStarted;
  const restoredB = await loadActionContractV2(actionId, { viewType: 'list' });
  assert.notEqual(restoredA.snapshot, restoredB.snapshot);
  assert.notEqual(restoredA.store, restoredB.store);
  restoredA.snapshot.pageInfo.pageName = 'mutated by caller';
  assert.equal(restoredB.snapshot.pageInfo.pageName, first.snapshot.pageInfo.pageName);
  assert.equal(restoredB.traceId, 'trace-304-2');
  console.log(
    `[contract_v2_collection_revalidation_test] metrics full_bytes=${firstBytes} restore_ms=${restoreMs.toFixed(3)} unchanged_response_bytes=0`,
  );

  const missingActionId = 9402;
  setFetch(() => response(undefined, 304, 'upc-v2-never-seen'));
  await assert.rejects(
    loadActionContractV2(missingActionId, { viewType: 'list' }),
    /unexpected 304 without a conditional request/,
  );
});

test('authorization, transport and decode failures never resolve through an old candidate', async () => {
  const actionId = 9501;
  const etag = 'upc-v2-sha256-failure';
  let call = 0;
  setFetch(() => {
    call += 1;
    if (call === 1) return response(collectionSnapshot(actionId, etag), 200, etag);
    if (call === 2) {
      return new Response(JSON.stringify({
        ok: false,
        error: { message: 'forbidden', code: 'ACCESS_DENIED' },
      }), {
        status: 403,
        headers: { 'content-type': 'application/json', 'x-trace-id': 'trace-denied' },
      });
    }
    if (call === 3) throw new TypeError('network down');
    return response({ invalid: 'contract' }, 200, 'upc-v2-invalid');
  });

  await loadActionContractV2(actionId, { viewType: 'list' });
  await assert.rejects(loadActionContractV2(actionId, { viewType: 'list' }), /forbidden/);
  await assert.rejects(loadActionContractV2(actionId, { viewType: 'list' }), /network down/);
  await assert.rejects(loadActionContractV2(actionId, { viewType: 'list' }), /invalid contract v2 snapshot/);
});

test('late 200 and late 304 completions are rejected after a context transition', async () => {
  const cancelledReceipt = { reasonCode: 'REQUEST_CONTEXT_CHANGED', kind: 'cancelled', retryable: false };
  const successActionId = 9601;
  const successEtag = 'upc-v2-sha256-late-success';
  let resolveSuccess!: (value: Response) => void;
  setFetch(() => new Promise<Response>((resolve) => { resolveSuccess = resolve; }));
  const lateSuccess = loadActionContractV2(successActionId, { viewType: 'list' });
  beginContextTransition();
  resolveSuccess(response(collectionSnapshot(successActionId, successEtag), 200, successEtag));
  await assert.rejects(lateSuccess, cancelledReceipt);

  const notModifiedActionId = 9602;
  const notModifiedEtag = 'upc-v2-sha256-late-304';
  let resolveNotModified!: (value: Response) => void;
  setFetch((_request, index) => index === 0
    ? response(collectionSnapshot(notModifiedActionId, notModifiedEtag), 200, notModifiedEtag)
    : new Promise<Response>((resolve) => { resolveNotModified = resolve; }));
  await loadActionContractV2(notModifiedActionId, { viewType: 'list' });
  const lateNotModified = loadActionContractV2(notModifiedActionId, { viewType: 'list' });
  beginContextTransition();
  resolveNotModified(response(undefined, 304, notModifiedEtag));
  await assert.rejects(lateNotModified, cancelledReceipt);

  const formSnapshot = JSON.parse(fs.readFileSync(
    'docs/architecture/unified_page_contract_v2/examples/form_project.json',
    'utf8',
  )) as { meta: { etag: string } };
  const createEtag = 'upc-v2-sha256-late-create';
  formSnapshot.meta.etag = createEtag;
  let resolveCreate!: (value: Response) => void;
  setFetch(() => new Promise<Response>((resolve) => { resolveCreate = resolve; }));
  const lateCreate = loadModelContractV2('project.project', {
    actionId: 9611,
    viewType: 'form',
    renderProfile: 'create',
  });
  beginContextTransition();
  resolveCreate(response(formSnapshot, 200, createEtag));
  await assert.rejects(lateCreate, cancelledReceipt);

  let resolveCreateNotModified!: (value: Response) => void;
  setFetch((_request, index) => index === 0
    ? response(formSnapshot, 200, createEtag)
    : new Promise<Response>((resolve) => { resolveCreateNotModified = resolve; }));
  await loadModelContractV2('project.project', {
    actionId: 9612,
    viewType: 'form',
    renderProfile: 'create',
  });
  const lateCreateNotModified = loadModelContractV2('project.project', {
    actionId: 9612,
    viewType: 'form',
    renderProfile: 'create',
  });
  beginContextTransition();
  resolveCreateNotModified(response(undefined, 304, createEtag));
  await assert.rejects(lateCreateNotModified, cancelledReceipt);
});

console.log('[contract_v2_collection_revalidation_test] PASS');

test('negotiated create initialization only accepts a fresh complete form', async () => {
  const sceneKey = 'entry.test.initialized_create';
  const form = JSON.parse(fs.readFileSync('docs/architecture/unified_page_contract_v2/examples/form_project.json', 'utf8'));
  form.pageInfo.sceneKey = sceneKey;
  form.sceneEnvelope = sceneCollectionSnapshot(7, sceneKey, 'create-init').sceneEnvelope;
  form.sceneEnvelope.nativeTarget.viewType = 'form';
  const full = (amount: number) => ({
    ...form,
    createInitialization: {
      status: 'complete',
      changedFields: [],
      values: { amount, active: false, partner_id: null },
      onchange: {
        ok: true,
        data: { schema_version: 'v1', patch: {}, modifiers_patch: {}, line_patches: [], warnings: [], applied_fields: [] },
        unified_page_patch_v2: { statusPatch: { widgetStatus: [] } },
      },
    },
  });
  const options = { renderProfile: 'create', initializeCreate: true } as const;
  const calls = setFetch((_request, index) => {
    if (index === 2) return response(undefined, 304, 'create-init-etag');
    if (index === 3) return response(form);
    if (index === 4) {
      const incomplete = full(4);
      Object.assign(incomplete.createInitialization.onchange.data, { warnings: null });
      return response(incomplete);
    }
    return response(full(index), 200, 'create-init-etag');
  });
  const [first, second] = await Promise.all([
    loadSceneContractV2(sceneKey, options),
    loadSceneContractV2(sceneKey, options),
  ]);
  assert.deepEqual(first.snapshot.createInitialization?.values, { amount: 0, active: false, partner_id: null });
  assert.equal(second.snapshot.createInitialization?.values.amount, 1);
  await assert.rejects(loadSceneContractV2(sceneKey, options), /unexpected 304/);
  await assert.rejects(loadSceneContractV2(sceneKey, options), /does not match the request/);
  await assert.rejects(loadSceneContractV2(sceneKey, options), /complete successful initialization/);
  await assert.rejects(loadSceneContractV2(sceneKey, { renderProfile: 'create' }), /does not match the request/);
  assert.ok(calls.every(call => call.ifNoneMatch === ''));
  assert.ok(calls.slice(0, 5).every(call => call.body.params.create_initialization === true));
  assert.equal(calls[5]?.body.params.create_initialization, undefined);
});
