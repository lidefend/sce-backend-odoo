import assert from 'node:assert/strict';
import { test } from 'node:test';
import { fieldResultsPolicyFixture } from './record_field_results_fixture';
import { buildMobilePersistence, captureRecordPersistence, inspectRecordWriteReceipt,
  persistenceOperation, recordPersistenceReadParams } from '../src/pages/contract/recordPersistence';

import { hasRecordFormOperation } from '../../../packages/schema/src/recordFormCapabilities';

test('effective form capabilities are explicit and bound to the requested operation', () => {
  assert.equal(hasRecordFormOperation({ write: true, create: false }, 'write'), true);
  assert.equal(hasRecordFormOperation({ write: false, create: true }, 'write'), false);
  assert.equal(hasRecordFormOperation({ write: false, create: true }, 'create'), true);
  assert.equal(hasRecordFormOperation({ write: 'true' }, 'write'), false);
  assert.equal(hasRecordFormOperation(undefined, 'create'), false);
});
const runtime = { recordVersionPolicy: {
  enabled: true, strategy: 'row_version_if_match', token_field: '_sc_record_version',
  request_param: 'if_match', request_required: true, scope: 'same_as_record_read',
  write_intent: 'api.data', write_operation: 'write', atomic_compare_and_write: true,
  conflict_reason_code: 'RECORD_VERSION_CONFLICT', reload_action: 'reload_record', conflict_message: '请重新加载',
  receipt: {
    version_field: 'record_version', version_required: true, fields_param: 'return_fields', fields_required: true,
    record_field: 'record', status_field: 'record_status', available_status: 'available', unavailable_status: 'unavailable',
    field_results: fieldResultsPolicyFixture,
  },
} };
const readParams = { model: 'x.record', op: 'read', ids: [7],
  fields: ['id', 'name', 'partner_id', 'line_ids', 'readonly_info'], context: { allowed_company_ids: [10] }, project_id: 42 };
const version = 'row:before';
const readRow = { id: 7, name: 'before', partner_id: [4, 'Before'], line_ids: [12], _sc_record_version: version };
const fields = new Map([['name', 'char'], ['partner_id', 'many2one'], ['line_ids', 'one2many']]);

test('formal api.data save dispatch matches declared persistence and operation', () => {
  const action = { intent: 'api.data', target: { model: 'x.record', operation: 'write' },
    semantics: { kind: 'persistence', executor: 'record.save', operation: 'write' } };
  assert.equal(persistenceOperation(action, 'x.record'), 'write');
  assert.equal(persistenceOperation({ ...action, target: { ...action.target, operation: 'create' } }, 'x.record'), null);
  assert.equal(persistenceOperation({ ...action, intent: 'form.save' }, 'x.record'), null);
  assert.equal(persistenceOperation(action, 'other.model'), null);
});

test('formal read requests the version field with the declared projection', () => {
  assert.deepEqual(recordPersistenceReadParams(readParams, runtime).fields, [...readParams.fields, '_sc_record_version']);
  assert.equal(recordPersistenceReadParams(readParams, {}), readParams);
  assert.throws(() => recordPersistenceReadParams(readParams, { recordVersionPolicy: {} }), /契约无效/);
});

test('write uses the read scope, sends dirty writable values, and keeps the token out of business data', () => {
  const baseline = captureRecordPersistence(readParams, runtime, readRow);
  assert.equal(Object.prototype.hasOwnProperty.call(baseline.row, '_sc_record_version'), false);
  assert.deepEqual(buildMobilePersistence(baseline, 'write', 'x.record', 7,
    { ...readRow, name: 'changed', partner_id: [9, 'New'], readonly_info: 'extra' }, fields, {}), {
    context: { allowed_company_ids: [10] }, project_id: 42, current_project_id: 42,
    op: 'write', model: 'x.record', ids: [7], vals: { name: 'changed', partner_id: 9 },
    if_match: version, return_fields: ['id', 'name', 'partner_id', 'line_ids'],
  });
});

test('a different record, operation or missing token cannot use the read baseline', () => {
  assert.throws(() => captureRecordPersistence(readParams, runtime, { ...readRow, id: 8 }), /读取契约不一致/);
  const baseline = captureRecordPersistence(readParams, runtime, readRow);
  assert.throws(() => buildMobilePersistence(baseline, 'write', 'x.record', 8, readRow, fields, {}), /动作与当前记录不一致/);
  assert.throws(() => buildMobilePersistence(baseline, 'create', 'x.record', 7, readRow, fields, {}), /动作与当前记录不一致/);
  assert.throws(() => buildMobilePersistence({ ...baseline, token: null }, 'write', 'x.record', 7, readRow, fields, {}), /缺少有效/);
});

test('a parent relation value cannot bypass the declared row commands', () => {
  const baseline = captureRecordPersistence(readParams, runtime, readRow);
  assert.equal(buildMobilePersistence(baseline, 'write', 'x.record', 7, readRow, fields, {}), null);
  assert.throws(() => buildMobilePersistence(baseline, 'write', 'x.record', 7,
    { ...readRow, line_ids: [31] }, fields, {}), /明细值有独立变更/);
  assert.deepEqual(buildMobilePersistence(baseline, 'write', 'x.record', 7,
    { ...readRow, name: 'changed' }, fields, { line_ids: [[1, 12, { quantity: 2 }]] })?.vals,
    { name: 'changed', line_ids: [[1, 12, { quantity: 2 }]] });
});

test('create uses the declared default source context and excludes version and id', () => {
  const baseline = captureRecordPersistence({ op: 'default_get', model: 'x.record', fields: readParams.fields,
    context: { default_project_id: 42 } }, runtime, { line_ids: [] });
  assert.deepEqual(buildMobilePersistence(baseline, 'create', 'x.record', 0,
    { name: 'new', id: 7, line_ids: [] }, fields, {}), {
    op: 'create', model: 'x.record', vals: { name: 'new' }, context: { default_project_id: 42 },
  });
});

test('ordinary unversioned writes do not send conditional-write parameters', () => {
  const baseline = captureRecordPersistence({ ...readParams, context: {} }, {}, { ...readRow });
  const request = buildMobilePersistence(baseline, 'write', 'x.record', 7, { ...readRow, name: 'new' }, fields, {});
  assert.equal(request?.op, 'write');
  assert.equal(Object.prototype.hasOwnProperty.call(request, 'if_match'), false);
  assert.equal(Object.prototype.hasOwnProperty.call(request, 'return_fields'), false);
});

test('versioned receipts require the owned id, a new revision and a usable projection', () => {
  const requested = ['id', 'name'];
  const receipt = { ids: [7], record_status: 'available', record_version: 'row:after',
    record: { id: 7, name: 'normalized' }, field_results: [{ status: 'available' }, { status: 'available' }] };
  assert.deepEqual(inspectRecordWriteReceipt(receipt, 7, version, requested), { kind: 'available', row: receipt.record, token: 'row:after' });
  assert.deepEqual(inspectRecordWriteReceipt({ ...receipt, record_version: version }, 7, version, requested), { kind: 'invalid' });
  assert.deepEqual(inspectRecordWriteReceipt({ ...receipt, record: { id: 8 } }, 7, version, requested), { kind: 'invalid' });
  assert.deepEqual(inspectRecordWriteReceipt({ ...receipt, record_status: 'unavailable', record: undefined, field_results: undefined }, 7, version, requested), { kind: 'unavailable' });
});

test('versioned field results align with requested positions and distinguish absent readable values', () => {
  const requested = ['restricted', 'name', 'missing', 'name', 'note'];
  const result = { ids: [7], record_version: 'row:after', record_status: 'available',
    record: { id: 7, name: false, note: null },
    field_results: [
      { status: 'omitted', reason: 'unavailable' }, { status: 'available' },
      { status: 'omitted', reason: 'not_projected' }, { status: 'available' }, { status: 'available' },
    ],
  };
  assert.deepEqual(inspectRecordWriteReceipt(result, 7, version, requested), {
    kind: 'available', row: result.record, token: 'row:after', readbackFields: ['missing'],
  });
  for (const invalid of [
    { ...result, field_results: undefined },
    { ...result, field_results: result.field_results.slice(1) },
    { ...result, field_results: [...result.field_results].reverse() },
    { ...result, field_results: [{ status: 'omitted', reason: 'unavailable', field: 'restricted' }, ...result.field_results.slice(1)] },
    { ...result, record: { ...result.record, private: 'outside projection' } },
    { ...result, record: { ...result.record, restricted: 'hidden' } },
    { ...result, record_status: 'unavailable', record: undefined },
  ]) {
    assert.equal(inspectRecordWriteReceipt(invalid, 7, version, requested).kind, 'invalid');
  }
  assert.equal(inspectRecordWriteReceipt({ ...result, record_status: 'unavailable', record: undefined,
    field_results: undefined }, 7, version, requested).kind, 'unavailable');
});
