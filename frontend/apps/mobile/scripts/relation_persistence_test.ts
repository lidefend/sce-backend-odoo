import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  buildRelationWriteCommands, relationMembershipPage, relationTextEditColumns, relationWriteColumns, relationWriteReadbackIds,
} from '../src/pages/contract/relationPersistence';
import { applyRelationRowReceipts, relationRowIdentity } from '../src/pages/contract/relationRowPatch';

const first = { id: 11, row_key: 'first', quantity: 1, label: 'First' };
const second = { id: 12, row_key: 'second', quantity: 2, label: 'Second' };
const binding = { fieldCode: 'line_ids', dataKey: 'details', fieldType: 'one2many',
  editPolicy: { create: true, edit: true, remove: true },
  writeColumns: [{ name: 'quantity', type: 'float', label: '数量' }], patchFields: ['quantity'] };
const parent = { id: 7, line_ids: [11, 12, 13, 14] };
const original = { details: [first, second] };
const setup = { original, parent, bindings: [binding], creating: false, removals: new Map<string, Set<number>>() };

test('a partial frame emits only explicitly staged commands and leaves unloaded members intact', () => {
  const draft = { details: [{ ...second, quantity: '2.5' }, { row_key: 'new', quantity: '3' }] };
  const commands = buildRelationWriteCommands({ ...setup, draft, removals: new Map([['details', new Set([11])]]) });
  assert.deepEqual(commands, { line_ids: [[1, 12, { quantity: 2.5 }], [0, 0, { quantity: 3 }], [2, 11]] });
});

test('unrecorded removals, substituted keys and foreign parent members fail before dispatch', () => {
  assert.throws(() => buildRelationWriteCommands({ ...setup, draft: { details: [first] } }), /明确移除/);
  assert.throws(() => buildRelationWriteCommands({ ...setup, draft: { details: [{ ...first, row_key: 'changed' }, second] } }), /已替换/);
  assert.throws(() => buildRelationWriteCommands({ ...setup, draft: { details: [first, second, { id: 99, quantity: 3 }] } }), /身份/);
});

test('create uses only identified virtual rows and does not guess default command membership', () => {
  const draft = { details: [{ row_key: 'new', quantity: 0, extra: 'ignore' }] };
  assert.deepEqual(buildRelationWriteCommands({ ...setup, original: {}, draft, parent: {}, creating: true }),
    { line_ids: [[0, 0, { quantity: 0 }]] });
  assert.throws(() => buildRelationWriteCommands({ ...setup, original: {}, draft, parent: { line_ids: [[0, 0, {}]] }, creating: true }),
    /成员基线/);
});

test('only one binding and the individual operation authority can be used', () => {
  const draft = { details: [first, { ...second, quantity: 9 }] };
  assert.throws(() => buildRelationWriteCommands({ ...setup, draft, bindings: [binding, binding] }), /唯一/);
  assert.throws(() => buildRelationWriteCommands({ ...setup, draft, bindings: [{ ...binding, fieldType: 'many2many' }] }), /一对多/);
  assert.throws(() => buildRelationWriteCommands({ ...setup, draft,
    bindings: [{ ...binding, editPolicy: { ...binding.editPolicy, edit: false } }] }), /未授权/);
});

test('normalized no-op values, missing input placeholders and non-business fields emit no child write', () => {
  assert.deepEqual(buildRelationWriteCommands({ ...setup, draft: { details: [first, { ...second, quantity: '2', label: 'Summary' }] } }), {});
  assert.throws(() => buildRelationWriteCommands({ ...setup, draft: { details: [first, { ...second, quantity: '' }] } }), /类型声明/);
  assert.throws(() => buildRelationWriteCommands({ ...setup, draft: { details: [first, second, { row_key: 'empty' }] } }), /可保存字段/);
});

test('server row removal records a tombstone only after unique reply identity is matched', () => {
  const recorded = new Map<string, Set<number>>();
  const draft = applyRelationRowReceipts(original, [
    { field: 'line_ids', row_id: 11, row_key: 'second', row_state: 'remove' },
    { field: 'line_ids', row_id: 12, row_key: 'second', row_state: 'remove' },
  ], [binding], (key, row) => recorded.set(key, new Set([relationRowIdentity(row).id])));
  assert.deepEqual(buildRelationWriteCommands({ ...setup, draft, removals: recorded }), { line_ids: [[2, 12]] });
  assert.deepEqual(original.details, [first, second]);
});

test('the subview controls editing order and narrows static and dynamic column permissions', () => {
  const columns = relationWriteColumns({
    fields: { quantity: { type: 'float' }, owner: { type: 'many2one' }, hours: { type: 'float' }, readonly: { type: 'char', readonly: true } },
    tree: {
      columns: ['quantity', 'owner', 'hours', 'readonly', { name: 'display', ttype: 'char', surface_role: 'business_read' }],
      columns_schema: [{ name: 'hours', modifiers: { readonly: [['state', '!=', 'draft']] } }],
    },
  });
  assert.deepEqual(columns.map(column => column.name), ['quantity', 'owner']);
  assert.deepEqual(relationTextEditColumns(columns, []).map(column => column.name), ['quantity']);
  assert.deepEqual(relationTextEditColumns(columns, ['owner']), []);
});

test('pagination and readback select authoritative members without fetching every unseen row', () => {
  assert.deepEqual(relationMembershipPage(parent.line_ids, [first, second], 1), [13]);
  assert.deepEqual(relationMembershipPage(parent.line_ids, [first, second], 0), []);
  assert.deepEqual(relationWriteReadbackIds(parent.line_ids, [12, 13, 14, 15], [first, second],
    [[2, 11], [1, 12, { quantity: 3 }], [0, 0, { quantity: 4 }]]), [12, 15]);
  assert.throws(() => relationWriteReadbackIds(parent.line_ids, [11, 12], [first], [[2, 11]]), /已提交操作/);
  assert.throws(() => relationWriteReadbackIds(parent.line_ids, undefined, [first], [[2, 11]]), /成员投影/);
});
