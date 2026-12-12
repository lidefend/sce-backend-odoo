import assert from 'node:assert/strict';
import { test } from 'node:test';
import { fieldResultsPolicyFixture } from './record_field_results_fixture';
import {
  canInspectStructuredValue, isReadableStructuredField, isReadonlyStructuredType, referenceDisplay,
  structuredFieldText, structuredValuePages,
} from '../src/pages/contract/structuredField';
import { buildMobilePersistence, captureRecordPersistence } from '../src/pages/contract/recordPersistence';
import { relationWriteColumns } from '../src/pages/contract/relationPersistence';

test('renders only readable structured field occurrences and never a property definition', () => {
  const field = { fieldType: 'json', visible: true, technical: false, widgetAuth: 'read' };
  assert.equal(isReadableStructuredField(field), true);
  assert.equal(isReadableStructuredField({ ...field, widgetAuth: '' }), true);
  assert.equal(isReadableStructuredField({ ...field, widgetAuth: 'none' }), false);
  assert.equal(isReadableStructuredField({ ...field, visible: false }), false);
  assert.equal(isReadableStructuredField({ ...field, fieldType: 'properties', technical: true }), false);
  assert.equal(isReadableStructuredField({ ...field, fieldType: 'properties_definition' }), false);
  assert.equal(isReadableStructuredField({ ...field, fieldType: 'char' }), false);
});

test('keeps JSON null, false, zero and empty containers distinct from a missing projection', () => {
  const summary = (record: Record<string, unknown>) => structuredFieldText('json', 'payload', '', record);
  assert.equal(summary({}), '未提供');
  assert.equal(summary({ payload: undefined }), '未提供');
  assert.equal(summary({ payload: null }), 'null');
  assert.equal(summary({ payload: false }), 'false');
  assert.equal(summary({ payload: 0 }), '0');
  assert.equal(summary({ payload: [] }), '0 项');
  assert.equal(summary({ payload: {} }), '对象');
  assert.equal(summary({ payload: '' }), '字符串');
  assert.equal(canInspectStructuredValue('json', { payload: null }, 'payload'), true);
  assert.equal(canInspectStructuredValue('json', Object.create({ payload: 7 }), 'payload'), false);
  assert.equal(canInspectStructuredValue('reference', { payload: 'x.record,9' }, 'payload'), false);
});

test('keeps property labels, selection facts and nesting without guessing their semantic meaning', () => {
  const raw = [{ name: 'field_a', string: '分类', type: 'selection', value: 'a', selection: [['a', '已核对']] },
    { name: 'empty', value: false }];
  assert.deepEqual(JSON.parse(structuredValuePages(raw).join('')), raw);
  assert.equal(canInspectStructuredValue('properties', { attrs: raw }, 'attrs'), true);
  assert.equal(structuredFieldText('properties', 'attrs', '', { attrs: raw }), '2 项');
});

test('keeps every character across pages and leaves markup inert as text', () => {
  const raw = { label: '配置📐🧪', payload: ['<b>原文</b>', '🧪'.repeat(32), { link: 'https://example.test/a' }] };
  const pages = structuredValuePages(raw, 19);
  assert.ok(pages.length > 2);
  assert.ok(pages.every(page => page.length <= 19 && !/[\uD800-\uDBFF]$/.test(page) && !/^[\uDC00-\uDFFF]/.test(page)));
  const text = pages.join('');
  assert.ok(text.includes('<b>原文</b>'));
  assert.equal(text, JSON.stringify(raw, null, 2));
  assert.deepEqual(JSON.parse(text), raw);
  assert.deepEqual(structuredValuePages(undefined), []);
});

test('renders native references using the embedded identity only', () => {
  assert.equal(referenceDisplay('reference', 'target', '', { target: 'project.project,17' }), 'project.project #17');
  assert.equal(referenceDisplay('reference', 'target', 'model', { target: 'project.project,17', model: 'res.users' }), 'project.project #17');
  for (const target of ['https://example.test,17', 'project.project,-1', 'project.project,9007199254740993', 17, { id: 17 }]) {
    assert.equal(referenceDisplay('reference', 'target', '', { target }), '引用值无效');
  }
  assert.equal(referenceDisplay('reference', 'target', '', { target: false }), '—');
});

test('requires the exact declared model companion in the same returned record', () => {
  const display = (record: Record<string, unknown>, field = 'source_model') => referenceDisplay('many2one_reference', 'source_id', field, record);
  assert.equal(display({ source_id: 8, source_model: 'project.project' }), 'project.project #8');
  assert.equal(display({ source_id: 8, model: 'project.project' }), '#8（缺少目标模型）');
  assert.equal(display({ source_id: 8, source_model: ['project.project'] }), '#8（缺少目标模型）');
  assert.equal(display({ source_id: 8, source_model: 'project.project' }, ''), '#8（缺少目标模型）');
  assert.equal(display({ source_id: 8, source_model: 'project.project' }, 'source_id'), '#8（缺少目标模型）');
  assert.equal(display({ source_id: 0, source_model: 'project.project' }), '—');
  assert.equal(display({ source_model: 'project.project' }), '未提供');
});

test('refuses structured writes while preserving other editable values and structured receipt fields', () => {
  const types = new Map([
    ['name', 'char'], ['payload', 'json'], ['attrs', 'properties'], ['definition', 'properties_definition'],
    ['target', 'reference'], ['source', 'many2one_reference'],
  ]);
  assert.equal([...types.values()].filter(isReadonlyStructuredType).length, 5);
  const fields = ['id', ...types.keys()];
  const row = { id: 7, name: '旧名称', payload: { initial: 1 }, attrs: [], definition: [],
    target: 'project.project,1', source: 1 };
  const draft = { ...row, name: '新名称', payload: { initial: 2 }, attrs: [{ altered: true }], definition: ['x'],
    target: 'project.project,2', source: 2 };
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
  const read = { op: 'read', model: 'x.record', ids: [7], fields };
  const baseline = captureRecordPersistence(read, policy, { ...row, _sc_record_version: 'row:before' });
  assert.deepEqual(buildMobilePersistence(baseline, 'write', 'x.record', 7, draft, types, {}), {
    op: 'write', model: 'x.record', ids: [7], if_match: 'row:before', return_fields: fields, vals: { name: '新名称' },
  });
  const defaults = captureRecordPersistence({ op: 'default_get', model: 'x.record', fields }, {}, row);
  assert.deepEqual(buildMobilePersistence(defaults, 'create', 'x.record', 0, draft, types, {})?.vals, { name: '新名称' });
});

test('does not let subview scalar widgets or force_save override a declared structured field type', () => {
  const declared = relationWriteColumns({
    tree: { columns: [{ name: 'payload', ttype: 'char', force_save: true }, 'attrs', 'name'] },
    fields: { payload: { type: 'json' }, attrs: { type: 'properties' }, name: { type: 'char' } },
  });
  assert.deepEqual(declared.map(field => field.name), ['name']);
});
