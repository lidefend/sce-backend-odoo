import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  changeRelationChild, childModifierAllows, initializeRelationChild,
  mergeChildModifiers, relationChildFieldNames,
} from '../src/pages/contract/relationChildInteraction';
import { createRelationRequestOwner } from '../src/pages/contract/relationRowPatch';
import { buildRelationWriteCommands, relationTextEditColumns, relationWriteColumns } from '../src/pages/contract/relationPersistence';

type Dict = Record<string, unknown>;
const projection = {
  field: 'line_ids', model: 'x.line', fields: ['qty', 'price', 'total'], fieldContext: { default_kind: 'normal' },
};
const parent = { model: 'x.parent', res_id: 7, view_id: 17, values: { name: 'Draft', line_ids: [[6, 0, [12]]] } };
const scope = { current_project_id: 3, context: { allowed_company_ids: [10] } };
const appliedScope = { ...scope, context: { ...scope.context, default_kind: 'normal' } };

function receipt(patch: Dict, extra: Dict = {}) {
  return { data: { patch, modifiers_patch: {}, warnings: [], line_patches: [], ...extra } };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>(done => { resolve = done; });
  return { promise, resolve };
}

test('child projection uses subview occurrences and declared currency dependencies', () => {
  const subview = {
    fields: { total: { currency_field: 'currency_id' }, unrendered: { type: 'char' } },
    tree: { columns: [{ name: 'total' }, { name: 'id' }, { name: 'parent_id' }], columns_schema: [{ name: 'qty' }] },
    form: { layout: [{ type: 'group', children: [
      { type: 'field', name: 'price', children: [{ type: 'field', name: 'grandchild' }] },
      { type: 'field', name: 'qty' },
    ] }] },
  };
  assert.deepEqual(relationChildFieldNames(subview, 'parent_id'), ['total', 'currency_id', 'qty', 'price']);
});

test('initialization uses the native first-call response in one request and snapshots the draft', async () => {
  const requests: Dict[] = [];
  const liveParent = structuredClone(parent);
  const liveScope = structuredClone(scope);
  const liveProjection = structuredClone(projection);
  const initialized = await initializeRelationChild(async payload => {
    requests.push(payload);
    liveParent.values.name = 'Changed after dispatch';
    liveScope.context.allowed_company_ids.push(18);
    liveProjection.fields.push('ignored');
    return receipt({ qty: 2, total: 14 }, { modifiers_patch: { total: { readonly: true } }, warnings: [{ message: '核对合计' }] });
  }, liveProjection, liveParent, liveScope, () => true);
  assert.deepEqual(requests, [
    { intent: 'api.onchange', params: { ...appliedScope, ...parent, changed_fields: [],
      child_initialization: { field: 'line_ids', fields: projection.fields, values: {} } } },
  ]);
  assert.deepEqual(initialized, { patch: { qty: 2, total: 14 }, modifiers: { total: { readonly: true } }, warnings: ['核对合计'] });
});

const reference = { model: parent.model, record_id: parent.res_id, view_id: parent.view_id,
  field: projection.field, locator: '/form[1]/sheet[1]/field[2]' };

test('bound child initialization and edits carry the exact occurrence and unmodified parent scope', async () => {
  const requests: Dict[] = [];
  const bound = { ...projection, contextSource: reference, fieldContext: "{'default_contract_id': contract_id}" };
  const send = async (payload: Dict) => { requests.push(payload); return receipt({ qty: 4, total: 0 }); };
  assert.deepEqual((await initializeRelationChild(send, bound, { model: parent.model, res_id: 7, values: parent.values },
    scope, () => true))?.patch, { qty: 4, total: 0 });
  await changeRelationChild(send, bound, parent, scope, { id: 12, values: { qty: 4 }, changed: ['qty'] }, () => true);
  assert.deepEqual(requests, [
    { intent: 'api.onchange', params: { ...scope, ...parent, changed_fields: [],
      child_initialization: { field: 'line_ids', fields: projection.fields, locator: reference.locator, values: {} } } },
    { intent: 'api.onchange', params: { ...scope, ...parent, changed_fields: [],
      child_onchange: { field: 'line_ids', fields: projection.fields, locator: reference.locator,
        values: { qty: 4 }, changed_fields: ['qty'], record_id: 12 } } },
  ]);
});

test('an authoritative field occurrence without a context expression still selects the correct child node', async () => {
  const occurrence = { authoritative: true, kind: 'field', viewType: 'form', name: projection.field,
    model: parent.model, viewId: parent.view_id, nativeLocator: '/form[1]/sheet[1]/field[3]' };
  const bound = { ...projection, nativeOccurrence: occurrence, fieldContext: { allowed_company_ids: [99] } };
  const send = async (payload: Dict) => {
    assert.deepEqual(payload.params, { ...scope, ...parent, changed_fields: [], child_initialization: {
      field: 'line_ids', fields: projection.fields, locator: occurrence.nativeLocator, values: {},
    } });
    return receipt({ qty: false });
  };
  assert.deepEqual((await initializeRelationChild(send, bound, parent, scope, () => true))?.patch, { qty: false });
  await assert.rejects(initializeRelationChild(async () => assert.fail('conflicting occurrence dispatched'),
    { ...bound, contextSource: reference }, parent, scope, () => true), /当前表单不一致/);
});

test('child locator for a create draft is distinct from a stale parent, view or sibling field', async () => {
  const send = async () => receipt({ qty: 0 });
  const newParent = { model: parent.model, view_id: parent.view_id, values: {} };
  const bound = { ...projection, contextSource: { ...reference, record_id: 0 } };
  assert.deepEqual((await initializeRelationChild(send, bound, newParent, scope, () => true))?.patch, { qty: 0 });
  for (const source of [null, reference, { ...bound.contextSource, field: 'other_ids' },
    { ...bound.contextSource, view_id: 18 }]) {
    await assert.rejects(initializeRelationChild(async () => assert.fail('stale binding dispatched'),
      { ...bound, contextSource: source }, newParent, scope, () => true), /当前表单不一致/);
  }
});

test('an initial receipt resolving after the draft changes never publishes', async () => {
  const init = deferred<Dict>();
  const began = deferred<void>();
  let ownsDraft = true;
  const running = initializeRelationChild(async () => {
    began.resolve();
    return init.promise;
  }, projection, parent, scope, () => ownsDraft);
  await began.promise;
  ownsDraft = false;
  init.resolve(receipt({ total: 900 }));
  assert.equal(await running, null);
});

test('a newer row edit keeps unresolved fields and rejects an older receipt', async () => {
  const owner = createRelationRequestOwner();
  const responses = [deferred<Dict>(), deferred<Dict>()];
  const params: Dict[] = [];
  const send = async (payload: Dict) => {
    params.push(payload);
    return responses[params.length - 1]!.promise;
  };
  const first = changeRelationChild(send, projection, parent, scope, { id: 12, values: { qty: 2, price: 5 }, changed: ['qty'] },
    owner.begin(() => true));
  const second = changeRelationChild(send, projection, parent, scope,
    { id: 12, values: { qty: 2, price: 7 }, changed: ['qty', 'price', 'qty'] }, owner.begin(() => true));
  responses[1]!.resolve(receipt({ total: 14 }));
  responses[0]!.resolve(receipt({ total: 900 }));
  assert.equal(await first, null);
  assert.equal((await second)?.patch.total, 14);
  assert.deepEqual(params[1], { intent: 'api.onchange', params: {
    ...appliedScope, ...parent, changed_fields: [], child_onchange: {
      field: 'line_ids', fields: projection.fields, values: { qty: 2, price: 7 }, changed_fields: ['qty', 'price'], record_id: 12,
    },
  } });
});

test('native child dispatch rejects wrong identity and unresolved view context before transport', async () => {
  let calls = 0;
  const send = async () => { calls += 1; return receipt({}); };
  const noParent = { model: parent.model, values: parent.values };
  await assert.rejects(changeRelationChild(send, projection, noParent, scope,
    { id: 12, values: { qty: 3 }, changed: ['qty'] }, () => true), /明细身份/);
  await assert.rejects(changeRelationChild(send, projection, parent, scope,
    { id: 0, values: { qty: 3 }, changed: ['unknown'] }, () => true), /修改字段/);
  await assert.rejects(initializeRelationChild(send, { ...projection, fieldContext: "{'default_contract_id': contract_id}" },
    parent, scope, () => true), /上下文尚未解析/);
  assert.equal(calls, 0);
  const encoded = { ...projection, fieldContext: '{"default_kind":"normal"}' };
  assert.ok(await initializeRelationChild(async () => receipt({}),
    encoded, parent, scope, () => true));
});

test('malformed values and nested or undeclared patches cannot overwrite the editor', async () => {
  for (const unsupported of [receipt({ unknown: 1 }), receipt({}, { modifiers_patch: { total: true } }),
    receipt({}, { line_patches: [{ field: 'grandchildren' }] }), { data: { patch: [] } }]) {
    await assert.rejects(changeRelationChild(async () => unsupported, projection, parent, scope,
      { id: 0, values: { qty: 3 }, changed: ['qty'] }, () => true), /字段声明不一致/);
  }
});

test('runtime modifiers preserve locked controls and only explicitly forced values can bypass readonly on write', () => {
  const modifiers = mergeChildModifiers({ qty: { invisible: true, readonly: false } }, {
    qty: { readonly: true }, total: { readonly: true }, price: { readonly: { kind: 'expression' } },
  });
  assert.equal(childModifierAllows(modifiers, 'qty', 'invisible'), false);
  assert.equal(childModifierAllows(modifiers, 'qty', 'readonly'), false);
  assert.equal(childModifierAllows(modifiers, 'price', 'readonly'), false);
  const columns = relationWriteColumns({ tree: { columns: [
    { name: 'qty', ttype: 'float' }, { name: 'price', ttype: 'float' },
    { name: 'total', ttype: 'float', readonly: true, force_save: '1' },
  ] } });
  assert.deepEqual(relationTextEditColumns(columns, []).map(column => column.name), ['qty', 'price']);
  const originalRow = { id: 12, qty: 1, price: 10, total: 10 };
  assert.deepEqual(buildRelationWriteCommands({
    original: { lines: [originalRow] }, draft: { lines: [{ ...originalRow, qty: 2, price: 20, total: 40, __child_modifiers: modifiers }] },
    parent: { line_ids: [12] }, creating: false, membership: new Map(),
    bindings: [{ fieldCode: 'line_ids', dataKey: 'lines', fieldType: 'one2many', canWrite: true,
      editPolicy: { create: true, edit: true, remove: true }, writeColumns: columns }],
  }), { line_ids: [[1, 12, { total: 40 }]] });
});
