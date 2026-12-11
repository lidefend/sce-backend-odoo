import { strict as assert } from 'node:assert';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { ref } from 'vue';
import type { ApiDataImportContract } from '../src/api/data';
import { useActionViewCollectionActionRuntime } from '../src/app/action_runtime/useActionViewCollectionActionRuntime';
import {
  createNativeImportExecutions,
  createNativeImportRequestOwner,
  matchesNativeImportResponse,
  resolveNativeImportExecution,
  resolveNativeImportPolicy,
  type NativeImportCompletion,
  type NativeImportOpenRequest,
} from '../src/app/action_runtime/nativeImportLifecycle';

let epoch = 3;
const controllers: AbortController[] = [];
const owner = createNativeImportRequestOwner({
  currentEpoch: () => epoch,
  isCurrentEpoch: (candidate) => candidate === epoch,
  createAbortController: () => {
    const controller = new AbortController();
    controllers.push(controller);
    return controller;
  },
});

const first = owner.begin(() => true);
assert.equal(owner.isCurrent(first), true);
assert.equal(first.epoch, 3);

const second = owner.begin(() => true);
assert.equal(owner.isCurrent(first), false, 'a superseded request ticket must be stale');
assert.equal(controllers[0]?.signal.aborted, true, 'a superseded request must abort');
assert.equal(controllers[0]?.signal.reason, 'superseded');
assert.equal(owner.isCurrent(second), true);

owner.invalidate('closed');
assert.equal(owner.isCurrent(second), false, 'closing must invalidate the active ticket');
assert.equal(controllers[1]?.signal.aborted, true);
assert.equal(controllers[1]?.signal.reason, 'closed');

let lateMutation = '';
const lateTicket = owner.begin(() => true);
const lateResult = Promise.resolve('stale inspect result').then((value) => {
  if (owner.isCurrent(lateTicket)) lateMutation = value;
});
owner.invalidate('closed');
await lateResult;
assert.equal(lateMutation, '', 'a late result from an invalidated import chain must not mutate UI state');

const third = owner.begin(() => true);
epoch += 1;
assert.equal(
  owner.isCurrent(third),
  false,
  'a company/context epoch change must make an old callback stale even before its late promise settles',
);

const fourth = owner.begin(() => true);
owner.dispose();
assert.equal(owner.isCurrent(fourth), false, 'unmount must invalidate the active ticket');
assert.equal(controllers.at(-1)?.signal.aborted, true);
assert.equal(controllers.at(-1)?.signal.reason, 'unmounted');
assert.throws(() => owner.begin(() => true), /disposed/);

const wizard = readFileSync(
  resolve(process.cwd(), 'frontend/apps/web/src/components/business/NativeImportWizard.vue'),
  'utf8',
);
for (const expected of [
  'createNativeImportRequestOwner',
  'onBeforeUnmount',
  'onContextEpochChange',
  'lifecycle.isCurrent(token)',
  'signal: token.signal',
  'executing.value',
]) {
  assert.ok(wizard.includes(expected), `wizard lifecycle wiring must retain ${expected}`);
}

const dataApi = readFileSync(resolve(process.cwd(), 'frontend/apps/web/src/api/data.ts'), 'utf8');
assert.ok(
  dataApi.includes('signal?: AbortSignal') && dataApi.includes('{ signal: params.signal }'),
  'record import/export requests must forward the lifecycle abort signal',
);
const capabilityRuntime = readFileSync(
  resolve(process.cwd(), 'frontend/apps/web/src/app/runtime/actionViewCollectionCapabilityRuntime.ts'),
  'utf8',
);
for (const removedFlow of ['pickImportFile', 'executeActionViewCollectionImport', 'CollectionImportSummary']) {
  assert.equal(
    capabilityRuntime.includes(removedFlow),
    false,
    `the obsolete direct import flow must not remain: ${removedFlow}`,
  );
}

{
  let current = true;
  const routeOwner = createNativeImportRequestOwner();
  const ticket = routeOwner.begin(() => current);
  current = false;
  assert.equal(routeOwner.isCurrent(ticket), false, 'a route change within the same business epoch also revokes the ticket');
  routeOwner.invalidate('closed');
  assert.equal(ticket.signal.aborted, true);
}

const schema = JSON.parse(readFileSync('docs/architecture/unified_page_contract_v2/unified_page_contract_v2.schema.json', 'utf8'));
const constants = (props: Record<string, { const?: unknown }>) => Object.fromEntries(
  Object.entries(props).filter(([, entry]) => 'const' in entry).map(([key, entry]) => [key, entry.const]),
);
const policyFields = schema.$defs.importIdempotencyPolicy.properties;
const declaration = { ...constants(policyFields), receipt: constants(policyFields.receipt.properties) };
const policy = resolveNativeImportPolicy(declaration);
assert.ok(policy);
assert.equal(resolveNativeImportPolicy({ ...declaration, key_prefix: 'import:' }), null);
assert.equal(resolveNativeImportPolicy({ ...declaration, receipt: { ...declaration.receipt, restricted_status: 'available' } }), null);
assert.equal(resolveNativeImportPolicy(undefined), null);

let importEpoch = 1;
const executions = createNativeImportExecutions(() => importEpoch);
const importIdentity = { model: 'x.document', context: { project_id: 17, allowed_company_ids: [10] },
  fileDigest: 'candidate-digest', fileName: 'documents.csv', fileType: 'text/csv',
  fields: ['name'], columns: ['Name'], options: { has_headers: true, separator: ',' } };
const attempt = executions.begin(importIdentity, policy);
assert.match(attempt.key, /^import:v2:.+/);
assert.equal(executions.begin({ ...importIdentity, options: { separator: ',', has_headers: true } }, policy).key, attempt.key);
for (const changed of [
  { context: { project_id: 18, allowed_company_ids: [10] } },
  { context: { project_id: 17, allowed_company_ids: [11] } },
  { fileDigest: 'changed-file' },
  { fields: ['other'] },
  { options: { has_headers: false, separator: ',' } },
  { fileType: 'application/vnd.ms-excel' },
]) {
  assert.notEqual(executions.begin({ ...importIdentity, ...changed }, policy).key, attempt.key);
}
attempt.settle();
const next = executions.begin(importIdentity, policy);
assert.notEqual(next.key, attempt.key);
attempt.settle();
assert.equal(executions.begin(importIdentity, policy).key, next.key);
importEpoch += 1;
assert.notEqual(executions.begin(importIdentity, policy).key, next.key);

const receipt: ApiDataImportContract = {
  model: 'x.document', phase: 'execute', file_name: 'documents.csv', file_digest: 'candidate-digest',
  headers: ['Name'], mapping: ['name'], preview: [], file_length: 1, advanced_mode: false,
  dry_run: false, ids: [7], imported_count: 1, messages: [], error_count: 0, valid: true,
  idempotency_key: attempt.key, idempotent_replay: false, receipt_status: 'available',
};
assert.deepEqual(resolveNativeImportExecution(receipt, receipt.model, receipt.file_digest, attempt.key), {
  kind: 'committed', importedCount: 1, ids: [7], deduplicated: false, restricted: false,
});
for (const mismatch of [
  { phase: 'validate' as const, dry_run: true },
  { model: 'x.other' },
  { file_digest: 'other-file' },
  { imported_count: 2 },
  { idempotency_key: 'wrong' },
  { idempotent_replay: undefined },
  { receipt_status: 'restricted' as const },
  { valid: false, error_count: 1 },
]) {
  assert.deepEqual(resolveNativeImportExecution({ ...receipt, ...mismatch }, receipt.model, receipt.file_digest, attempt.key), { kind: 'unverified' });
}
assert.deepEqual(resolveNativeImportExecution({
  ...receipt, valid: false, error_count: 1, ids: [], imported_count: 0,
}, receipt.model, receipt.file_digest, attempt.key), { kind: 'rejected' });
assert.equal(matchesNativeImportResponse({ ...receipt, phase: 'validate', dry_run: false }, receipt.model, 'validate'), false);
assert.deepEqual(resolveNativeImportExecution({
  ...receipt, imported_count: 3, ids: [7], idempotent_replay: true, receipt_status: 'restricted',
}, receipt.model, receipt.file_digest, attempt.key), {
  kind: 'committed', importedCount: 3, ids: [7], deduplicated: true, restricted: true,
});
assert.deepEqual(resolveNativeImportExecution({
  ...receipt, ids: [], idempotent_replay: true, receipt_status: 'restricted',
}, receipt.model, receipt.file_digest, attempt.key), {
  kind: 'committed', importedCount: 1, ids: [], deduplicated: true, restricted: true,
});

function collectionFixture(options: {
  open: (input: NativeImportOpenRequest) => Promise<NativeImportCompletion | null>;
  reload: () => Promise<boolean>;
}) {
  const current = ref(true);
  const model = ref('x.document');
  const context = ref({ active: [41] });
  const capabilities = ref({
    enabled: true,
    actions: [{ action: 'import', intent: 'api.data.import', scope: 'collection', available: true }],
  });
  const busy = ref(false);
  const message = ref('');
  const wizard = ref({ open: options.open });
  const importPolicy = ref(resolveNativeImportPolicy(declaration));
  const runtime = useActionViewCollectionActionRuntime({
    capabilities, busy, message, importWizardRef: wizard,
    text: (_key, fallback) => fallback,
    resolveTargetModel: () => model.value,
    resolveImportContext: () => context.value,
    importPolicy,
    captureOperation: () => () => current.value,
    reload: options.reload,
  });
  return {
    ...runtime, capabilities, importPolicy, current, model, context, busy, message,
    revoke: () => {
      capabilities.value.actions[0].available = false;
    },
  };
}

{
  const completion = Promise.withResolvers<NativeImportCompletion>();
  let captured: NativeImportOpenRequest | undefined;
  let reloads = 0;
  const fixture = collectionFixture({
    open: async (input) => { captured = input; return completion.promise; },
    reload: async () => { reloads += 1; throw new Error('list source offline'); },
  });
  const pending = fixture.handleCollectionAction('collection:import');
  await fixture.handleCollectionAction('collection:import');
  assert.ok(captured);
  assert.equal(captured.canRequest(), true);
  fixture.context.value.active.push(42);
  assert.deepEqual(captured.context, { active: [41] });
  fixture.revoke();
  assert.equal(captured.canRequest(), false);
  assert.equal(captured.ownsOperation(), true, 'a dispatched import may still publish its result to the same surface');
  completion.resolve({ kind: 'committed', importedCount: 1, ids: [7], deduplicated: false, restricted: false });
  await pending;
  assert.equal(reloads, 1);
  assert.match(fixture.message.value, /已导入 1 条记录.*列表刷新失败/);
  assert.equal(fixture.busy.value, false);
}

for (const outcome of [
  { kind: 'unverified' },
  { kind: 'committed', importedCount: 0, ids: [], deduplicated: false, restricted: false },
] satisfies NativeImportCompletion[]) {
  const fixture = collectionFixture({
    open: async () => outcome,
    reload: async () => { assert.fail('an unverified result or an empty import does not refresh the collection'); },
  });
  await fixture.handleCollectionAction('collection:import');
  assert.match(fixture.message.value, outcome.kind === 'unverified' ? /无法核对/ : /已导入 0/);
}

{
  const completion = Promise.withResolvers<NativeImportCompletion>();
  const fixture = collectionFixture({
    open: async () => completion.promise,
    reload: async () => { assert.fail('a late completion must not reload the current list'); },
  });
  const pending = fixture.handleCollectionAction('collection:import');
  fixture.model.value = 'x.other';
  completion.resolve({ kind: 'committed', importedCount: 1, ids: [7], deduplicated: false, restricted: false });
  await pending;
  assert.equal(fixture.message.value, '');
  assert.equal(fixture.busy.value, false);
}

{
  const deduplicated = resolveNativeImportExecution({ ...receipt, idempotent_replay: true, restricted: false }, receipt.model, receipt.file_digest, attempt.key);
  assert.equal(deduplicated.kind === 'committed' && deduplicated.deduplicated, true);
  const fixture = collectionFixture({
    open: async () => ({ kind: 'committed', importedCount: 1, ids: [7], deduplicated: true, restricted: false }),
    reload: async () => true,
  });
  await fixture.handleCollectionAction('collection:import');
  assert.match(fixture.message.value, /相同导入请求已处理/);
}

{
  const completion = Promise.withResolvers<NativeImportCompletion | null>();
  const fixture = collectionFixture({
    open: async () => completion.promise,
    reload: async () => { assert.fail('a revoked action must not refresh the list'); },
  });
  const pending = fixture.handleCollectionAction('collection:import');
  fixture.revoke();
  completion.resolve(null);
  await pending;
  assert.match(fixture.message.value, /导入授权已变化/);
  assert.equal(fixture.busy.value, false);
}

{
  const fixture = collectionFixture({
    open: async () => { assert.fail('a list without the import policy must not invoke the wizard'); },
    reload: async () => { assert.fail('a blocked import must not refresh'); },
  });
  fixture.importPolicy.value = null;
  await fixture.handleCollectionAction('collection:import');
  assert.equal(fixture.collectionActions.value[0].enabled, false);
  assert.match(fixture.message.value, /缺少导入执行协议/);
}

console.info('[native-import-lifecycle-test] PASS lifecycle, execution identity, scoped receipts and collection settlement');
