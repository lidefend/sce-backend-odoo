import assert from 'node:assert/strict';
import { test } from 'node:test';
import { readOnchangeWidgetStatus } from '../../../packages/schema/src/onchangeWidgetStatus';
import { applyRelationRowReceipts, projectedRelationValues, readRelationRowReceipts, relationRowIdentity, resolveOnchangePagePatch,
  resolveRelationEditPolicy, uniqueRelationRow } from '../src/pages/contract/relationRowPatch';

const projection = { fieldCode: 'line_ids', dataKey: 'details', patchFields: ['amount'] };
const first = { id: 11, row_key: 'row-11', amount: 1 };
const second = { id: 12, row_key: 'row-12', amount: 2 };
const current = { details: [first, second], other: [{ id: 12 }] };

const apply = (receipts: unknown, bindings = [projection]) =>
  applyRelationRowReceipts(current, readRelationRowReceipts(receipts), bindings);

test('rejects mixed, missing, coerced and whitespace-padded identities', () => {
  const receipt = { field: 'line_ids', row_key: '', row_id: 12, row_state: 'remove' };
  for (const invalid of [{ ...receipt, row_key: 'row-12' }, { ...receipt, row_key: undefined },
    { ...receipt, row_id: 0 }, { ...receipt, row_id: '12' }, { ...receipt, row_id: 0, row_key: ' tmp' },
    { ...receipt, row_state: 'delete' }, { ...receipt, row_state: 'create' }]) {
    assert.throws(() => apply([receipt, invalid]), /有效的行身份/);
  }
  assert.throws(() => apply({}), /有效的行身份/);
});

test('an id-only remove targets one row in the declared collection', () => {
  const next = apply([
    { field: 'line_ids', row_id: 12, row_key: '', row_state: 'remove', dataKey: 'other', command_hint: [2, 3] },
  ]);
  assert.deepEqual(next.details, [first]);
  assert.equal(next.other, current.other);
  assert.equal((next.details as unknown[])[0], first);
});

test('unknown fields and ambiguous collection bindings are ignored', () => {
  const receipt = { field: 'line_ids', row_id: 12, row_key: '', row_state: 'remove' };
  assert.equal(apply([{ ...receipt, field: 'unknown' }]), current);
  assert.equal(apply([receipt], [projection, { ...projection, dataKey: 'other' }]), current);
});

test('only declared values of the uniquely matched row are updated', () => {
  const next = apply([{
    field: 'line_ids', row_id: 12, row_key: '', row_state: 'update',
    patch: { amount: 0, id: 88, row_key: 'other', unprojected: true },
  }]);
  assert.deepEqual(next.details, [first, { ...second, amount: 0 }]);
  assert.equal(uniqueRelationRow([first, { ...first }], relationRowIdentity(first)), undefined);
  assert.deepEqual(projectedRelationValues({ id: 88, amount: false }, ['id', 'amount']), { amount: false });
});

test('virtual keys never address persisted rows and missing updates do not create records', () => {
  assert.equal(apply([
    { field: 'line_ids', row_id: 13, row_key: '', row_state: 'update', patch: { amount: 3 } },
    { field: 'line_ids', row_id: 11, row_key: '', row_state: 'keep', command_hint: [2, 3, 'unlink'] },
    { field: 'line_ids', row_id: 0, row_key: 'row-12', row_state: 'remove' },
  ]), current);
});

test('rejects a duplicate identity within a relation field before applying any row', () => {
  const create = { field: 'line_ids', row_id: 0, row_key: 'virtual-1', row_state: 'create', patch: { amount: 3 } };
  assert.throws(() => apply([create, { ...create, row_state: 'remove' }]), /重复使用同一行身份/);
  assert.throws(() => apply([create, { ...create, row_id: 14 }]), /有效的行身份/);
  const result = apply([create, { ...create, field: 'other_ids' }], [projection, {
    ...projection, fieldCode: 'other_ids', dataKey: 'other',
  }]);
  assert.deepEqual(result.details, [first, second, { row_key: 'virtual-1', amount: 3 }]);
  assert.deepEqual(result.other, [{ id: 12 }, { row_key: 'virtual-1', amount: 3 }]);
});

test('a declared virtual create with no projected values remains an explicitly created row', () => {
  const result = apply([{ field: 'line_ids', row_id: 0, row_key: 'empty-draft', row_state: 'create' }]);
  assert.deepEqual(result.details, [first, second, { row_key: 'empty-draft' }]);
});

test('a V2 receipt wins over raw values and rows even when its line patch is empty', () => {
  const serverPatch = { dataPatch: { relationRows: { line_patches: [] } } };
  const data = { patch: { amount: 99 }, line_patches: [{ field: 'line_ids', row_id: 11, row_state: 'remove' }] };
  assert.deepEqual(resolveOnchangePagePatch({ unified_page_patch_v2: serverPatch, data }), {
    patch: serverPatch, domainsOnly: true,
  });
  assert.deepEqual(resolveOnchangePagePatch({ data }), {
    patch: { dataPatch: { mainData: data.patch, relationRows: { line_patches: data.line_patches } } }, domainsOnly: false,
  });
});

test('only complete and unique widget authorization rows can change a field occurrence', () => {
  const unlocked = { widgetId: 'field.note.occ.primary', auth: 'edit', readonly: false,
    visible: true, required: false, disabled: false, reasonCode: '' };
  const sibling = { ...unlocked, widgetId: 'field.note.occ.sibling', auth: 'read', readonly: true };
  assert.deepEqual(readOnchangeWidgetStatus([unlocked, sibling, { widgetId: 'field.note', readonly: false }]),
    [unlocked, sibling]);
  assert.deepEqual(readOnchangeWidgetStatus([unlocked, { widgetId: unlocked.widgetId, readonly: true }, sibling]), [sibling]);
  assert.deepEqual(readOnchangeWidgetStatus([unlocked, sibling], new Set([sibling.widgetId])), [sibling]);
  assert.deepEqual(readOnchangeWidgetStatus([unlocked, { ...unlocked, readonly: true }], new Set([unlocked.widgetId])), []);
});

test('local relation actions require their own permission, and input requires declared edit fields', () => {
  const subview = { policies: { can_create: true, inline_edit: false, can_unlink: true } };
  assert.deepEqual(resolveRelationEditPolicy(subview, ['amount']), { create: true, edit: false, remove: true });
  assert.deepEqual(resolveRelationEditPolicy(subview, []), { create: false, edit: false, remove: true });
  assert.deepEqual(resolveRelationEditPolicy(null, ['amount']), { create: false, edit: false, remove: false });
});
