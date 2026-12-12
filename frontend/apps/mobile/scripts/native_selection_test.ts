import assert from 'node:assert/strict';
import { test } from 'node:test';
import { fieldResultsPolicyFixture } from './record_field_results_fixture';
import {
  dictionarySelectionOptions, nativeSelectionOnchangeValue, nativeSelectionOptions, sameSelectionOptions,
  selectionOptionLabel, writeNativeSelection, type NativeSelectionPolicy,
} from '../src/pages/contract/fieldSelection';
import { buildMobilePersistence, captureRecordPersistence } from '../src/pages/contract/recordPersistence';

const options = nativeSelectionOptions([['out', '收入合同'], ['in', '支出合同'], ['0', '其他']])!;
const required = { label: '合同方向', required: true, options };
const optional = { ...required, required: false };

test('uses the exact declared native key for display and keeps the numeric-looking key a string', () => {
  assert.deepEqual(options, [
    { value: 'out', label: '收入合同' }, { value: 'in', label: '支出合同' }, { value: '0', label: '其他' },
  ]);
  assert.equal(selectionOptionLabel(options, '0'), '其他');
  assert.equal(selectionOptionLabel(options, 0), undefined);
  assert.equal(selectionOptionLabel(options, false), undefined);
  assert.equal(selectionOptionLabel(options, 'retired'), undefined);
});

test('rejects the entire invalid native declaration instead of substituting dictionary options', () => {
  for (const raw of [undefined, [], [{ value: 'out', label: '收入合同' }], [[0, '其他']],
    [['out', '收入合同'], ['in', '']], [['out', '收入合同'], ['out', '重复']]]) {
    assert.equal(nativeSelectionOptions(raw), null);
  }
  assert.throws(() => writeNativeSelection({ ...optional, options: null }, 'out', false, 'write'), /缺少有效选项声明/);
});

test('dictionary option keys retain their scalar types and stay independent of native selection', () => {
  const dictionary = dictionarySelectionOptions([
    { id: 0, display_name: '编号零' }, { key: '0', label: '字符串零' },
    { value: false, label: '清空' }, { value: { id: 1 }, label: '无效' },
  ]);
  assert.equal(selectionOptionLabel(dictionary, 0), '编号零');
  assert.equal(selectionOptionLabel(dictionary, '0'), '字符串零');
  assert.equal(selectionOptionLabel(dictionary, false), '清空');
  assert.equal(dictionary.length, 3);
});

test('invalidates the opened picker when choices, ordering or labels change', () => {
  const opened = options.map(option => ({ ...option }));
  assert.equal(sameSelectionOptions(opened, options), true);
  assert.equal(sameSelectionOptions(opened, [options[2], options[0], options[1]]), false);
  assert.equal(sameSelectionOptions(opened, options.slice(1)), false);
  assert.equal(sameSelectionOptions(opened, [options[0], { value: 'in', label: '已更新' }, options[2]]), false);
});

test('clears only optional fields and does not send untouched empty defaults', () => {
  assert.equal(writeNativeSelection(optional, false, 'out', 'write'), false);
  assert.equal(writeNativeSelection(optional, false, 'out', 'create'), false);
  assert.equal(writeNativeSelection(optional, false, false, 'create'), undefined);
  assert.equal(writeNativeSelection(optional, undefined, undefined, 'create'), undefined);
  assert.equal(writeNativeSelection(required, false, false, 'write'), undefined);
  assert.throws(() => writeNativeSelection(required, false, 'out', 'write'), /请选择合同方向/);
  assert.throws(() => writeNativeSelection(required, undefined, undefined, 'create'), /请选择合同方向/);
});

test('validates onchange selections against the active options and omits unchanged historical keys', () => {
  assert.equal(nativeSelectionOnchangeValue(required, '0', 'out'), '0');
  assert.equal(nativeSelectionOnchangeValue(required, false, 'out'), false);
  assert.equal(nativeSelectionOnchangeValue(required, 'retired', 'retired'), undefined);
  assert.throws(() => nativeSelectionOnchangeValue(required, 'retired', 'out'), /重新选择/);
  assert.throws(() => nativeSelectionOnchangeValue(required, 0, 'out'), /重新选择/);
});

test('versioned write validates the selected key with the latest field policy and keeps other drafts intact', () => {
  const version = 'row:before';
  const policy = { recordVersionPolicy: {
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
  const scope = { context: { allowed_company_ids: [10] }, current_project_id: 42 };
  const read = { op: 'read', model: 'construction.contract', ids: [5], fields: ['id', 'type', 'name'], ...scope };
  const baseline = captureRecordPersistence(read, policy, { id: 5, type: 'out', name: '合同', _sc_record_version: version });
  const fields = new Map([['type', 'selection'], ['name', 'char']]);
  const save = (draft: Record<string, unknown>, selection: NativeSelectionPolicy) => buildMobilePersistence(
    baseline, 'write', 'construction.contract', 5, draft, fields, {}, { selections: new Map([['type', selection]]) },
  );
  const draft = { ...baseline.row, type: 'in', name: '变更合同' };
  assert.deepEqual(save(draft, required), {
    ...scope, op: 'write', model: 'construction.contract', ids: [5], if_match: version,
    return_fields: ['id', 'type', 'name'], vals: { type: 'in', name: '变更合同' },
  });
  assert.throws(() => save(draft, { ...required, options: options.slice(0, 1) }), /重新选择/);
  assert.equal(draft.name, '变更合同');
  assert.equal(draft.type, 'in');
});

test('an untouched historical key does not block an independent save', () => {
  const read = { op: 'read', model: 'construction.contract', ids: [5], fields: ['id', 'type', 'name'] };
  const baseline = captureRecordPersistence(read, {}, { id: 5, type: 'retired', name: '历史合同' });
  const draft = { ...baseline.row, name: '变更名称' };
  const fields = new Map([['type', 'selection'], ['name', 'char']]);
  assert.deepEqual(buildMobilePersistence(baseline, 'write', 'construction.contract', 5, draft, fields, {},
    { selections: new Map([['type', required]]) })?.vals, { name: '变更名称' });
});

test('create forwards the declared default instead of selecting the first displayed option', () => {
  const baseline = captureRecordPersistence({ op: 'default_get', model: 'construction.contract', fields: ['type'] }, {}, { type: 'in' });
  const fields = new Map([['type', 'selection']]);
  assert.deepEqual(buildMobilePersistence(baseline, 'create', 'construction.contract', 0, baseline.row, fields, {},
    { selections: new Map([['type', required]]) })?.vals, { type: 'in' });
});
