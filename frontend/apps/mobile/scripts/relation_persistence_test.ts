import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  buildRelationWriteCommands, relationMembershipPage, relationTextEditColumns, relationWriteColumns, relationWriteReadbackIds,
} from '../src/pages/contract/relationPersistence';
import { applyRelationRowReceipts, relationRowIdentity } from '../src/pages/contract/relationRowPatch';
import { stageNativeRelation } from '../src/pages/contract/relationNativeCommands';

const first = { id: 11, row_key: 'first', quantity: 1, label: 'First' };
const second = { id: 12, row_key: 'second', quantity: 2, label: 'Second' };
const binding = { fieldCode: 'line_ids', dataKey: 'details', fieldType: 'one2many',
  canWrite: true,
  editPolicy: { create: true, edit: true, remove: true },
  writeColumns: [{ name: 'quantity', type: 'float', label: '数量' }], patchFields: ['quantity'] };
const parent = { id: 7, line_ids: [11, 12, 13, 14] };
const original = { details: [first, second] };
const setup = { original, parent, bindings: [binding], creating: false, membership: new Map<string, Map<number, 2>>() };

test('a partial frame emits only explicitly staged commands and leaves unloaded members intact', () => {
  const draft = { details: [{ ...second, quantity: '2.5' }, { row_key: 'new', quantity: '3' }] };
  const commands = buildRelationWriteCommands({ ...setup, draft, membership: new Map([['details', new Map([[11, 2 as const]])]]) });
  assert.deepEqual(commands, { line_ids: [[2, 11], [1, 12, { quantity: 2.5 }], [0, 0, { quantity: 3 }]] });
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
  assert.deepEqual(buildRelationWriteCommands({ ...setup, draft: { details: [first, second, { row_key: 'empty' }] } }),
    { line_ids: [[0, 0, {}]] });
});

test('server row removal records a tombstone only after unique reply identity is matched', () => {
  const recorded = new Map<string, Map<number, 2>>();
  const draft = applyRelationRowReceipts(original, [
    { field: 'line_ids', row_id: 11, row_key: 'second', row_state: 'remove' },
    { field: 'line_ids', row_id: 12, row_key: 'second', row_state: 'remove' },
  ], [binding], (key, row) => recorded.set(key, new Map([[relationRowIdentity(row).id, 2]])));
  assert.deepEqual(buildRelationWriteCommands({ ...setup, draft, membership: recorded }), { line_ids: [[2, 12]] });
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

const native = {
  mode: 'onchange' as const, parentIds: parent.line_ids, draft: original.details, original: original.details,
  fields: ['quantity'], virtualPrefix: 'receipt',
};

test('create defaults expand snapshots and virtual rows and round-trip through both command transports', () => {
  const input = {
    ...native, mode: 'default' as const, parentIds: [], original: [], draft: [],
    value: [[6, 0, [11]], [0, 0, { quantity: 3 }], [0, 0, {}]],
  };
  assert.deepEqual(stageNativeRelation(input).readIds, [11]);
  const staged = stageNativeRelation({ ...input, hydrated: [first] });
  assert.deepEqual(staged.rows, [first, { row_key: 'receipt-1', quantity: 3 }, { row_key: 'receipt-2' }]);
  const params = { ...setup, creating: true, parent: { line_ids: [] }, original: { details: staged.original },
    draft: { details: staged.rows }, membership: new Map([['details', staged.membership]]) };
  assert.deepEqual(buildRelationWriteCommands(params), { line_ids: [[4, 11], [0, 0, { quantity: 3 }], [0, 0, {}]] });
  assert.deepEqual(buildRelationWriteCommands({ ...params, mode: 'onchange' }),
    { line_ids: [[4, 11], [0, 'receipt-1', { quantity: 3 }], [0, 'receipt-2', {}]] });
  assert.throws(() => buildRelationWriteCommands({ ...params, bindings: [{ ...binding, canWrite: false }] }), /未授权写入/);
});

test('default commands reject deltas, repeated snapshot ids and unknown fields', () => {
  const seed = { ...native, mode: 'default' as const, parentIds: [], draft: [], original: [] };
  assert.throws(() => stageNativeRelation({ ...seed, value: [[1, 11, { quantity: 2 }]] }), /明细命令/);
  assert.throws(() => stageNativeRelation({ ...seed, value: [[6, 0, [11, 11]]] }), /明细命令/);
  assert.throws(() => stageNativeRelation({ ...seed, value: [[0, 0, { rogue: 'unexpected' }]] }), /明细命令/);
});

test('a delta update reads only its unloaded owned target and writes no inferred deletions', () => {
  const input = { ...native, value: [[1, 14, { quantity: 7 }]] };
  assert.deepEqual(stageNativeRelation(input).readIds, [14]);
  const loaded = { id: 14, quantity: 4 };
  const staged = stageNativeRelation({ ...input, hydrated: [loaded] });
  assert.deepEqual(staged.readIds, []);
  assert.deepEqual(staged.original, [first, second, loaded]);
  assert.deepEqual(buildRelationWriteCommands({ ...setup, original: { details: staged.original }, draft: { details: staged.rows },
    membership: new Map([['details', staged.membership]]) }), { line_ids: [[1, 14, { quantity: 7 }]] });
});

test('explicit unlink and delete target owned ids even if the page has no loaded row', () => {
  const staged = stageNativeRelation({ ...native, value: [[3, 13, 0], [2, 14]] });
  assert.deepEqual(staged.readIds, []);
  assert.deepEqual(staged.rows, original.details);
  assert.deepEqual(buildRelationWriteCommands({ ...setup, draft: { details: staged.rows },
    membership: new Map([['details', staged.membership]]) }), { line_ids: [[3, 13], [2, 14]] });
});

test('an explicit full replacement retires omitted members and reads only the external link', () => {
  const input = { ...native, value: [[6, 0, [14, 12, 15]]] };
  assert.deepEqual(stageNativeRelation(input).readIds, [15]);
  const staged = stageNativeRelation({ ...input, hydrated: [{ id: 15, quantity: 3 }] });
  assert.deepEqual(staged.rows.map(row => row.id), [12, 15]);
  assert.deepEqual([...staged.membership], [[11, 3], [13, 3], [15, 4]]);
  assert.deepEqual(relationWriteReadbackIds(parent.line_ids, [14, 12, 15], original.details, [[3, 11], [3, 13], [4, 15]]), [12, 15]);
  assert.throws(() => relationWriteReadbackIds(parent.line_ids, [14, 12], original.details, [[4, 15]]), /已提交操作/);
});

test('linking an unlinked baseline row restores it and coalesces to no membership command', () => {
  const staged = stageNativeRelation({ ...native, draft: [second], membership: new Map([[11, 3]]), value: [[4, 11]] });
  assert.deepEqual(staged.membership, new Map());
  assert.deepEqual(staged.rows, [second, first]);
  const cancelled = stageNativeRelation({ ...native, value: [[4, 15], [3, 15]] });
  assert.deepEqual(cancelled.readIds, []);
  assert.deepEqual(cancelled.membership, new Map());
});

test('malformed later commands cannot publish earlier changes or probe an unowned update', () => {
  const draft = structuredClone(original.details);
  assert.throws(() => stageNativeRelation({ ...native, draft, value: [[1, 11, { quantity: 9 }], [1, 999, { quantity: 2 }]] }), /明细命令/);
  assert.deepEqual(draft, original.details);
  assert.throws(() => stageNativeRelation({ ...native, value: [[2, 13], [4, 13]] }), /明细命令/);
});

test('full-frame replay can recreate a virtual key while a deleted key remains retired', () => {
  const draft = [...original.details, { row_key: 'draft-5', quantity: 4 }];
  const staged = stageNativeRelation({ ...native, draft, value: [[6, 0, parent.line_ids], [0, 'draft-5', { quantity: 6 }]] });
  assert.deepEqual(staged.rows.at(-1), { row_key: 'draft-5', quantity: 6 });
  assert.throws(() => stageNativeRelation({ ...native, draft, value: [[2, 'draft-5'], [0, 'draft-5', { quantity: 6 }]] }), /明细命令/);
});
