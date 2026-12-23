import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { ApiError } from '../src/api/client';
import {
  collectionFieldReadScope, resolveCollectionFieldAction, useActionViewCollectionFieldRuntime,
} from '../src/app/action_runtime/useActionViewCollectionFieldRuntime';

const schema = JSON.parse(readFileSync('docs/architecture/unified_page_contract_v2/unified_page_contract_v2.schema.json', 'utf8'));
const props = schema.$defs.recordVersionPolicy.properties;
const constants = (entries: Record<string, { const?: unknown }>) => Object.fromEntries(
  Object.entries(entries).flatMap(([key, value]) => 'const' in value ? [[key, value.const]] : []),
);
const fieldRules = props.receipt.properties.field_results.properties;
const versionPolicy = { ...constants(props), conflict_message: '请刷新', receipt: {
  ...constants(props.receipt.properties),
  field_results: { ...constants(fieldRules), reasons: constants(fieldRules.reasons.properties) },
} };
const field = 'is_favorite';
const model = 'project.project';
const declaration = { type: 'field_toggle', field, value_type: 'boolean', action_param: 'field_action', return_fields: [field],
  version_policy: versionPolicy, read: { intent: 'api.data', operation: 'read', fields: ['id', field, '_sc_record_version'], records_field: 'records' } };
const scope = { model, context: { current_project_id: 31, allowed_company_ids: [10], operation_strategy: 'direct' } };

test('requires the exact field action and version policy from the collection surface', () => {
  const resolve = (row: Record<string, unknown>) => resolveCollectionFieldAction({ collection_field_actions: { [field]: row } }, field);
  assert.equal(resolve(declaration)?.field, field);
  assert.equal(resolve({ ...declaration, field: 'name' }), null);
  assert.equal(resolve({ ...declaration, action_param: 'field' }), null);
  assert.equal(resolve({ ...declaration, return_fields: ['id', field] }), null);
  assert.equal(resolve({ ...declaration, read: { ...declaration.read, fields: [field, 'id', '_sc_record_version'] } }), null);
  assert.equal(resolve({ ...declaration, version_policy: { ...versionPolicy, receipt: {} } }), null);
  assert.equal(resolveCollectionFieldAction({ mutation: declaration }, field), null);
});

test('records the actual structured collection scope and rejects unresolved context expressions', () => {
  const payload = { model, context: { ...scope.context, allowed_company_ids: [10] }, context_raw: '{}' };
  const saved = collectionFieldReadScope(payload);
  payload.context.allowed_company_ids.push(11);
  assert.deepEqual(saved, scope);
  assert.equal(collectionFieldReadScope({ ...payload, context_raw: "{'allowed_company_ids': context.get('company_ids')}" }), null);
  assert.equal(collectionFieldReadScope({ ...payload, context: [] }), null);
  assert.deepEqual(collectionFieldReadScope({
    model: 'example.record',
    context: { origin: 'route', route_only: true },
    filter_context: [{ origin: 'preset' }, { origin: 'saved', saved_only: true }],
  }), {
    model: 'example.record',
    context: { origin: 'saved', route_only: true, saved_only: true },
  });
  assert.equal(collectionFieldReadScope({
    model: 'example.record',
    context: { route_only: true },
    filter_context: ["{'active_test': user.active}"],
  }), null);
});

const visible = { id: 7, [field]: false };
const available = { ids: [7], record_status: 'available', record_version: 'row:after',
  record: { id: 7, [field]: true }, field_results: [{ status: 'available' }] };
const scopedReceipt = { records: [{ id: 7, [field]: false, _sc_record_version: 'row:before' }] };

function harness(options: {
  read?: () => Promise<{ records?: unknown }>;
  write?: () => Promise<Record<string, unknown>>;
  refresh?: () => Promise<boolean>;
} = {}) {
  let current = true;
  const calls: unknown[] = [];
  const action = resolveCollectionFieldAction({ collection_field_actions: { [field]: declaration } }, field)!;
  const runtime = useActionViewCollectionFieldRuntime({
    bind: () => ({ scope, action, id: 7, value: false, ownsDispatch: () => current, ownsSurface: () => current }),
    read: async input => { calls.push(['read', input]); return options.read ? options.read() : scopedReceipt; },
    write: async input => { calls.push(['write', input]); return options.write ? options.write() : available; },
    refresh: async () => { calls.push(['refresh']); return options.refresh ? options.refresh() : true; },
  });
  return { runtime, calls, leave: () => { current = false; } };
}

test('loads a fresh baseline, writes one Boolean under that version and refreshes once', async () => {
  const { runtime, calls } = harness();
  await runtime.toggle(visible, field);
  const request = { model, ids: [7], fieldAction: field, context: scope.context };
  assert.deepEqual(calls, [
    ['read', { ...request, fields: declaration.read.fields }],
    ['write', { ...request, vals: { [field]: true }, ifMatch: 'row:before', returnFields: [field] }],
    ['refresh'],
  ]);
  assert.equal(runtime.message.value, '已收藏。');
  assert.equal(visible[field], false);
});

test('does not write if the server state has already changed or the baseline identity is invalid', async () => {
  const alreadyChanged = harness({ read: async () => ({ records: [{ ...scopedReceipt.records[0], [field]: true }] }) });
  await alreadyChanged.runtime.toggle(visible, field);
  assert.deepEqual(alreadyChanged.calls.map(call => (call as unknown[])[0]), ['read', 'refresh']);
  const rejected = harness({ read: async () => ({ records: [{ ...scopedReceipt.records[0], id: 8 }] }) });
  await rejected.runtime.toggle(visible, field);
  assert.equal(rejected.calls.length, 1);
  assert.match(rejected.runtime.message.value, /缺少可用/);
});

test('does not repeat a conflicted write or treat an incomplete receipt as confirmed', async () => {
  const conflict = harness({ write: async () => { throw new ApiError('冲突', 409); } });
  await conflict.runtime.toggle(visible, field);
  assert.deepEqual(conflict.calls.map(call => (call as unknown[])[0]), ['read', 'write', 'refresh']);
  assert.match(conflict.runtime.message.value, /核对后重试/);
  const malformed = harness({ write: async () => ({ ...available, field_results: [] }) });
  await malformed.runtime.toggle(visible, field);
  assert.match(malformed.runtime.message.value, /已重新读取/);
});

test('does not emit a write or refresh after the issuing list is gone', async () => {
  let release!: (receipt: typeof scopedReceipt) => void;
  const deferred = new Promise<typeof scopedReceipt>(resolve => { release = resolve; });
  const testCase = harness({ read: () => deferred });
  const pending = testCase.runtime.toggle(visible, field);
  await testCase.runtime.toggle(visible, field);
  assert.equal(testCase.calls.length, 1);
  testCase.leave();
  release(scopedReceipt);
  await pending;
  assert.equal(testCase.calls.length, 1);
  assert.equal(testCase.runtime.message.value, '');
});

test('does not let a late successful write refresh a different collection', async () => {
  let release!: (receipt: typeof available) => void;
  let entered!: () => void;
  const written = new Promise<typeof available>(resolve => { release = resolve; });
  const dispatched = new Promise<void>(resolve => { entered = resolve; });
  const testCase = harness({ write: () => { entered(); return written; } });
  const pending = testCase.runtime.toggle(visible, field);
  await dispatched;
  testCase.leave();
  release(available);
  await pending;
  assert.deepEqual(testCase.calls.map(call => (call as unknown[])[0]), ['read', 'write']);
  assert.equal(testCase.runtime.message.value, '');
});
