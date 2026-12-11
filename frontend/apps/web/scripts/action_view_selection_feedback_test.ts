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
    capabilities: ref({ enabled: true, actions: [] }),
    allowedBatchActions: ref(['export']),
    batchPolicy: ref({ available_actions: ['export'] }),
    activeField: ref(''),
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
    reload: async () => undefined,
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
  const runtime = useActionViewSelectionActionRuntime({
    capabilities: ref({ enabled: true, actions: [] }),
    allowedBatchActions: ref(['delete']),
    batchPolicy: ref({ available_actions: ['delete'], delete_mode: 'unlink' }),
    activeField: ref('active'),
    selectedIds: ref([41]),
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
    reload: async () => { reloads += 1; },
    runDeclaredAction: () => {},
  });
  return {
    start: () => runtime.runBatchPolicyAction('delete'),
    confirm: () => confirmation.resolve(true),
    leave: () => { current = false; },
    batchBusy,
    batchMessage,
    get clears() { return clears; },
    get reloads() { return reloads; },
  };
}

type DeleteRequest = { dry_run: boolean; idempotency_key: string; context: Record<string, unknown> };
function unlinkResponse() {
  return new Response(JSON.stringify({ ok: true, data: { ids: [41] } }), {
    headers: { 'content-type': 'application/json' },
  });
}

test('batch deletion is not dispatched after its confirmation leaves the query', async (t) => {
  const fixture = deleteFixture();
  const fetch = t.mock.method(globalThis, 'fetch', async () => unlinkResponse());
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
      return unlinkResponse();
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
