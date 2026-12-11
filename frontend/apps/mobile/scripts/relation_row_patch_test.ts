import assert from 'node:assert/strict';
import { test } from 'node:test';
import { applyRelationRowReceipts, projectedRelationValues, relationRowIdentity, resolveOnchangePagePatch,
  resolveRelationEditPolicy, uniqueRelationRow } from '../src/pages/contract/relationRowPatch';

const projection = { fieldCode: 'line_ids', dataKey: 'details', patchFields: ['amount'] };
const first = { id: 11, row_key: 'row-11', amount: 1 };
const second = { id: 12, row_key: 'row-12', amount: 2 };
const current = { details: [first, second], other: [{ id: 12 }] };

test('conflicting key and id do not remove or update either row', () => {
  const conflict = { field: 'line_ids', row_key: 'row-11', row_id: 12 };
  for (const row_state of ['remove', 'update']) {
    assert.equal(applyRelationRowReceipts(current, [{ ...conflict, row_state, patch: { amount: 99 } }], [projection]), current);
  }
});

test('an id-only remove targets one row in the declared collection', () => {
  const next = applyRelationRowReceipts(current, [
    { field: 'line_ids', row_id: 12, row_key: '', row_state: 'remove', dataKey: 'other', command_hint: [2, 3] },
  ], [projection]);
  assert.deepEqual(next.details, [first]);
  assert.equal(next.other, current.other);
  assert.equal(next.details[0], first);
});

test('unknown fields and ambiguous collection bindings are ignored', () => {
  const receipt = { field: 'line_ids', row_id: 12, row_state: 'remove' };
  assert.equal(applyRelationRowReceipts(current, [{ ...receipt, field: 'unknown' }], [projection]), current);
  assert.equal(applyRelationRowReceipts(current, [receipt], [projection, { ...projection, dataKey: 'other' }]), current);
  const malformed = { ...receipt, row_id: '12' };
  assert.equal(applyRelationRowReceipts(current, [malformed], [projection]), current);
});

test('only declared values of the uniquely matched row are updated', () => {
  const next = applyRelationRowReceipts(current, [{
    field: 'line_ids', row_id: 12, row_key: 'row-12', row_state: 'update',
    patch: { amount: 0, id: 88, row_key: 'other', unprojected: true },
  }], [projection]);
  assert.deepEqual(next.details, [first, { ...second, amount: 0 }]);
  assert.equal(uniqueRelationRow([first, { ...first }], relationRowIdentity(first)), undefined);
  assert.deepEqual(projectedRelationValues({ id: 88, amount: false }, ['id', 'amount']), { amount: false });
});

test('missing updates and command hints never insert or delete rows', () => {
  assert.equal(applyRelationRowReceipts(current, [
    { field: 'line_ids', row_id: 13, row_state: 'update', patch: { amount: 3 } },
    { field: 'line_ids', row_id: 11, row_state: 'keep', command_hint: [2, 3, 'unlink'] },
    { field: 'line_ids', row_id: 12, row_state: 'delete' },
  ], [projection]), current);
});

test('an identified virtual create is applied once and cannot reuse a persisted identity', () => {
  const create = { field: 'line_ids', row_id: 0, row_key: 'virtual-1', row_state: 'create', patch: { amount: 3 } };
  const result = applyRelationRowReceipts(current, [
    create, create, { ...create, row_key: '' }, { ...create, row_key: 'row-12' },
    { ...create, row_id: 14, row_key: 'virtual-2' },
  ], [projection]);
  assert.deepEqual(result.details, [first, second, { row_key: 'virtual-1', amount: 3 }]);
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

test('local relation actions require their own permission, and input requires declared edit fields', () => {
  const subview = { policies: { can_create: true, inline_edit: false, can_unlink: true } };
  assert.deepEqual(resolveRelationEditPolicy(subview, ['amount']), { create: true, edit: false, remove: true });
  assert.deepEqual(resolveRelationEditPolicy(subview, []), { create: false, edit: false, remove: true });
  assert.deepEqual(resolveRelationEditPolicy(null, ['amount']), { create: false, edit: false, remove: false });
});
