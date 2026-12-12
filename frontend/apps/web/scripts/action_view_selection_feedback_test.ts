import './browser_globals_shim';
import assert from 'node:assert/strict';
import { effectScope, ref } from 'vue';
import { createPinia, setActivePinia } from 'pinia';
import { ApiError } from '../src/api/client';
import { useActionViewSelectionActionRuntime } from '../src/app/action_runtime/useActionViewSelectionActionRuntime';

import test from 'node:test';

setActivePinia(createPinia());
const { useSessionStore } = await import('../src/stores/session');
Object.assign(useSessionStore(), { token: 'synthetic-test-session', sessionDb: 'sc_test', initStatus: 'ready' });

test('action_view_selection_feedback_test', async () => {
  const failure = new ApiError('导出服务暂时不可用，请稍后重试', 500, 'trace-export-500', {
    reasonCode: 'EXPORT_SERVICE_UNAVAILABLE',
    retryable: true,
  });
  const batchBusy = ref(false);
  const batchMessage = ref('');
  let exportCalls = 0;
  let releaseExport!: () => void;
  const released = new Promise<void>((resolve) => { releaseExport = resolve; });

  const scope = effectScope();
  const runtime = scope.run(() => useActionViewSelectionActionRuntime({
    capabilities: ref({ enabled: true, actions: [{ action: 'export', scope: 'selection', intent: 'api.data', available: true }] }),
    selectionEnabled: ref(true),
    batchPolicy: ref({ available_actions: ['export'] }),
    selectedIds: ref([1]),
    batchBusy,
    batchMessage,
    batchConfirmationRef: ref(null),
    columns: ref(['name']),
    listColumnOptions: ref([{ name: 'name', label: '名称', defaultVisible: true }]),
    listColumnVisibility: ref({}),
    contractColumnLabels: ref({ name: '名称' }),
    contractActions: ref([]),
    text: (_key, fallback) => fallback,
    resolveTargetModel: () => 'project.project',
    resolveEffectiveRequestContext: () => ({}),
    buildIfMatchMap: () => ({}),
    buildIdempotencyKey: () => 'export-key',
    clearSelection: () => {},
    captureOperation: () => () => true,
    reload: async () => true,
    runDeclaredAction: () => {},
    executeExport: async (options) => {
      exportCalls += 1;
      options.setBusy(true);
      await released;
      options.onFailure(failure);
      options.setBusy(false);
    },
  }));
  assert.ok(runtime);

  runtime.handleSelectionAction('batch:export');
  runtime.handleSelectionAction('batch:export');
  assert.equal(exportCalls, 1, 'an in-flight export cannot be submitted twice');
  releaseExport();
  await released;
  await Promise.resolve();
  await Promise.resolve();

  assert.equal(batchBusy.value, false, 'export failure releases the busy state for retry');
  assert.match(batchMessage.value, /导出服务暂时不可用/);
  assert.match(batchMessage.value, /EXPORT_SERVICE_UNAVAILABLE/);
  assert.match(batchMessage.value, /trace-export-500/);
  assert.match(batchMessage.value, /原因：EXPORT_SERVICE_UNAVAILABLE/);
  assert.match(batchMessage.value, /追踪 ID：trace-export-500/);
});


function deleteFixture() {
  const confirmation = Promise.withResolvers<boolean>();
  const batchBusy = ref(false);
  const batchMessage = ref('');
  let current = true;
  let contextReads = 0;
  let clears = 0;
  let reloads = 0;
  const capabilities = ref({
    enabled: true, actions: [{ action: 'delete', scope: 'selection', intent: 'api.data.unlink', available: true }],
  });
  const selectedIds = ref([41]);
  const runtime = useActionViewSelectionActionRuntime({
    capabilities,
    selectionEnabled: ref(true),
    batchPolicy: ref({ available_actions: ['delete'], delete_mode: 'unlink' }),
    selectedIds,
    batchBusy,
    batchMessage,
    batchConfirmationRef: ref({ confirm: () => confirmation.promise }),
    columns: ref([]),
    listColumnOptions: ref([]),
    listColumnVisibility: ref({}),
    contractColumnLabels: ref({}),
    contractActions: ref([]),
    text: (_key, fallback) => fallback,
    resolveTargetModel: () => 'project.project',
    resolveEffectiveRequestContext: () => ({ project_id: ++contextReads === 1 ? 501 : 502 }),
    buildIfMatchMap: () => ({}),
    buildIdempotencyKey: (action) => action,
    clearSelection: () => { clears += 1; },
    captureOperation: () => () => current,
    reload: async () => { reloads += 1; return true; },
    runDeclaredAction: () => {},
  });
  return {
    start: () => runtime.runBatchPolicyAction('delete'),
    confirm: () => confirmation.resolve(true),
    leave: () => { current = false; },
    replaceSelection: () => { selectedIds.value = [42]; },
    revokeCapability: () => { capabilities.value = { enabled: false, actions: [] }; },
    batchBusy,
    batchMessage,
    get clears() { return clears; },
    get reloads() { return reloads; },
  };
}

type DeleteRequest = { dry_run: boolean; idempotency_key: string; context: Record<string, unknown> };
function unlinkResponse(dryRun: boolean, ids = [41]) {
  return new Response(JSON.stringify({ ok: true, data: {
    ids, model: 'project.project', dry_run: dryRun, deleted_count: dryRun ? 0 : ids.length,
  } }), {
    headers: { 'content-type': 'application/json' },
  });
}

test('batch deletion is not dispatched after its confirmation leaves the query', async (t) => {
  const fixture = deleteFixture();
  const fetch = t.mock.method(globalThis, 'fetch', async () => unlinkResponse(true));
  const pending = fixture.start();
  assert.equal(fixture.batchBusy.value, true);
  fixture.leave();
  fixture.confirm();
  await pending;
  assert.equal(fetch.mock.callCount(), 0);
  assert.equal(fixture.batchBusy.value, false);
  assert.equal(fixture.batchMessage.value, '');
});

for (const leaveDuring of ['preflight', 'write', null] as const) {
  test(`batch delete settlement during ${leaveDuring ?? 'the current query'}`, async (t) => {
    const fixture = deleteFixture();
    const reached = Promise.withResolvers<void>();
    const release = Promise.withResolvers<void>();
    const requests: DeleteRequest[] = [];
    t.mock.method(globalThis, 'fetch', async (_url: string, init: RequestInit) => {
      const payload = JSON.parse(String(init.body));
      assert.equal(payload.intent, 'api.data.unlink');
      requests.push(payload.params);
      if ((payload.params.dry_run ? 'preflight' : 'write') === leaveDuring) {
        reached.resolve();
        await release.promise;
      }
      return unlinkResponse(payload.params.dry_run);
    });

    const pending = fixture.start();
    await fixture.start(); // The in-flight confirmation already owns this operation.
    fixture.confirm();
    if (leaveDuring) {
      await Promise.race([reached.promise, pending.then(() => { assert.fail(fixture.batchMessage.value || 'expected the request to be in flight'); })]);
      fixture.leave();
      release.resolve();
    }
    await pending;

    assert.deepEqual(requests.map(({ dry_run, idempotency_key, context }) => [dry_run, idempotency_key, context]), [
      [true, 'delete.dry_run', { project_id: 501 }],
      ...(leaveDuring === 'preflight' ? [] : [[false, 'delete', { project_id: 501 }]]),
    ]);
    assert.equal(fixture.clears, leaveDuring ? 0 : 1);
    assert.equal(fixture.reloads, leaveDuring ? 0 : 1);
    assert.equal(fixture.batchBusy.value, false);
    if (leaveDuring) assert.equal(fixture.batchMessage.value, '');
    else assert.match(fixture.batchMessage.value, /1/);
  });
}

for (const change of ['replaceSelection', 'revokeCapability'] as const) {
  test(`delete confirmation rejects changed ${change}`, async (t) => {
    const fixture = deleteFixture();
    const fetch = t.mock.method(globalThis, 'fetch', async () => unlinkResponse(true));
    const pending = fixture.start();
    fixture[change]();
    fixture.confirm();
    await pending;
    assert.equal(fetch.mock.callCount(), 0);
    assert.equal(fixture.batchBusy.value, false);
  });
}

test('delete write requires a matching preflight result', async (t) => {
  const fixture = deleteFixture();
  const fetch = t.mock.method(globalThis, 'fetch', async () => unlinkResponse(true, [42]));
  const pending = fixture.start();
  fixture.confirm();
  await pending;
  assert.equal(fetch.mock.callCount(), 1);
  assert.match(fixture.batchMessage.value, /预检/);
  assert.equal(fixture.clears, 0);
  assert.equal(fixture.reloads, 0);
});

function archiveFixture(options: { reload?: () => Promise<boolean>; selected?: number[]; ownsOperation?: () => boolean } = {}) {
  const selectedIds = ref(options.selected ?? [1, 2]);
  const batchBusy = ref(false);
  const batchMessage = ref('');
  let reloads = 0;
  const retained: unknown[] = [];
  const capabilities = ref({
    enabled: true, actions: [{ action: 'archive', scope: 'selection', intent: 'api.data.batch', available: true }],
  });
  const resultPolicy = ref<{ limit: number } | null>({ limit: 40 });
  const batchPolicy = ref({ active_field: 'active', archive_value: false });
  const runtime = useActionViewSelectionActionRuntime({
    capabilities, selectionEnabled: ref(true),
    batchPolicy, resultPolicy,
    resolveBatchWriteContext: () => ({ project_id: 17 }),
    retainBatchResult: result => { retained.push(result); },
    selectedIds, batchBusy, batchMessage,
    batchConfirmationRef: ref(null), columns: ref(['name']), listColumnOptions: ref([]),
    listColumnVisibility: ref({}), contractColumnLabels: ref({}), contractActions: ref([]),
    text: (_key, fallback) => fallback,
    resolveTargetModel: () => 'x.document',
    resolveEffectiveRequestContext: () => ({ project_id: 17 }),
    buildIfMatchMap: () => ({ 1: '2026-12-11 00:00:00' }), buildIdempotencyKey: () => 'batch:key',
    clearSelection: () => { selectedIds.value = []; },
    captureOperation: () => options.ownsOperation ?? (() => true),
    reload: async () => { reloads += 1; return options.reload ? options.reload() : true; },
    runDeclaredAction: () => {},
  });
  return { ...runtime, capabilities, retained, resultPolicy, batchPolicy, selectedIds, batchMessage, batchBusy, get reloads() { return reloads; } };
}

function archiveResponse(successful: number[]) {
  return new Response(JSON.stringify({ ok: true, data: {
    model: 'x.document', action: 'archive', batch_id: 'a'.repeat(32), expires_at: '2030-01-01T00:00:00Z',
    succeeded: successful.length, failed: 2 - successful.length,
    idempotent_replay: false,
  } }), { headers: { 'content-type': 'application/json' } });
}

test('selection export with no selected record makes no request', async (t) => {
  const fixture = archiveFixture({ selected: [] });
  fixture.capabilities.value.actions = [{ action: 'export', scope: 'selection', intent: 'api.data', available: true }];
  const fetch = t.mock.method(globalThis, 'fetch', async () => archiveResponse([]));
  await fixture.handleSelectionAction('batch:export');
  assert.equal(fetch.mock.callCount(), 0);
});

test('the batch endpoint cannot be chosen by an action name alone', async (t) => {
  const fixture = archiveFixture();
  fixture.capabilities.value.actions = [{ action: 'archive', scope: 'selection', intent: 'api.data.unlink', available: true }];
  const fetch = t.mock.method(globalThis, 'fetch', async () => archiveResponse([]));
  await fixture.handleSelectionAction('batch:archive');
  await fixture.runBatchPolicyAction('archive');
  assert.equal(fetch.mock.callCount(), 0);
  assert.equal(fixture.selectionActions.value[0].enabled, false);
});

test('a partially completed batch clears the original selection, retains the failure receipt and reports a refresh failure separately', async (t) => {
  const fixture = archiveFixture({ reload: async () => { throw new Error('offline'); } });
  t.mock.method(globalThis, 'fetch', async (_url: string, init: RequestInit) => {
    const { intent, params } = JSON.parse(String(init.body));
    assert.equal(intent, 'api.data.batch');
    assert.deepEqual(params.ids, [1, 2]);
    assert.deepEqual(params.context, { project_id: 17 });
    assert.deepEqual(params.if_match_map, { 1: '2026-12-11 00:00:00' });
    for (const obsolete of ['failed_preview_limit', 'failed_offset', 'failed_limit', 'export_failed_csv']) {
      assert.equal(Object.hasOwn(params, obsolete), false);
    }
    return archiveResponse([1]);
  });
  await fixture.handleSelectionAction('batch:archive');
  assert.deepEqual(fixture.selectedIds.value, []);
  assert.equal(fixture.retained.length, 2);
  assert.equal(fixture.retained[0], null);
  assert.equal((fixture.retained[1] as { receipt: { failed: number } }).receipt.failed, 1);
  assert.equal(fixture.reloads, 1);
  assert.match(fixture.batchMessage.value, /成功 1.*失败 1.*列表刷新失败/);
});

test('batch failure on every row leaves the selection and skips a redundant reload', async (t) => {
  const fixture = archiveFixture();
  t.mock.method(globalThis, 'fetch', async () => archiveResponse([]));
  await fixture.handleSelectionAction('batch:archive');
  assert.deepEqual(fixture.selectedIds.value, [1, 2]);
  assert.equal(fixture.reloads, 0);
  assert.match(fixture.batchMessage.value, /成功 0.*失败 2/);
});

test('a completed batch never clears a newer selection', async (t) => {
  const fixture = archiveFixture();
  t.mock.method(globalThis, 'fetch', async () => {
    fixture.selectedIds.value = [3];
    return archiveResponse([1, 2]);
  });
  await fixture.handleSelectionAction('batch:archive');
  assert.deepEqual(fixture.selectedIds.value, [3]);
  assert.equal(fixture.reloads, 1);
});

test('a collection without the published snapshot protocol cannot dispatch a batch write', async (t) => {
  const fixture = archiveFixture();
  fixture.resultPolicy.value = null;
  const fetch = t.mock.method(globalThis, 'fetch', async () => archiveResponse([1, 2]));
  await fixture.handleSelectionAction('batch:archive');
  assert.equal(fetch.mock.callCount(), 0);
  assert.match(fixture.batchMessage.value, /缺少批量结果协议/);
});

test('unsupported status field declaration stays unavailable', async (t) => {
  const fixture = archiveFixture();
  fixture.batchPolicy.value.active_field = 'custom_active';
  const fetch = t.mock.method(globalThis, 'fetch', async () => archiveResponse([1, 2]));
  await fixture.handleSelectionAction('batch:archive');
  assert.equal(fetch.mock.callCount(), 0);
  assert.equal(fixture.selectionActions.value[0].enabled, false);
});

test('a result for a different model cannot settle the current batch', async (t) => {
  const fixture = archiveFixture();
  t.mock.method(globalThis, 'fetch', async () => {
    const response = await archiveResponse([1, 2]).json();
    response.data.model = 'other.document';
    return new Response(JSON.stringify(response), { headers: { 'content-type': 'application/json' } });
  });
  await fixture.handleSelectionAction('batch:archive');
  assert.match(fixture.batchMessage.value, /无法核对/);
  assert.equal(fixture.reloads, 0);
});

test('a stale selected export does not download the response', async (t) => {
  let current = true;
  const fixture = archiveFixture({ ownsOperation: () => current });
  fixture.capabilities.value.actions = [{ action: 'export', scope: 'selection', intent: 'api.data', available: true }];
  const download = t.mock.method(URL, 'createObjectURL', () => 'blob:unexpected');
  t.mock.method(globalThis, 'fetch', async (_url: string, init: RequestInit) => {
    const { params } = JSON.parse(String(init.body));
    assert.deepEqual(params.ids, [1, 2]);
    current = false;
    return new Response(JSON.stringify({
      ok: true, data: { file_name: 'export.csv', mime_type: 'text/csv', content_b64: 'YWJj', count: 2 },
    }), { headers: { 'content-type': 'application/json' } });
  });
  await fixture.handleSelectionAction('batch:export');
  assert.equal(download.mock.callCount(), 0);
  assert.deepEqual(fixture.selectedIds.value, [1, 2]);
  assert.equal(fixture.batchBusy.value, false);
});

test('an uncertain write reuses its key and a later settled execution starts a new key', async (t) => {
  const fixture = archiveFixture();
  const keys: string[] = [];
  t.mock.method(globalThis, 'fetch', async (_url: string, init: RequestInit) => {
    const { params } = JSON.parse(String(init.body));
    keys.push(params.idempotency_key);
    if (keys.length === 1) return new Response('{}', {
      status: 503, headers: { 'content-type': 'application/json' },
    });
    return archiveResponse([1, 2]);
  });
  await fixture.handleSelectionAction('batch:archive');
  await fixture.handleSelectionAction('batch:archive');
  fixture.selectedIds.value = [1, 2];
  await fixture.handleSelectionAction('batch:archive');
  assert.equal(keys.length, 3);
  assert.match(keys[0], /^batch:/);
  assert.equal(keys[1], keys[0]);
  assert.notEqual(keys[2], keys[0]);
});
