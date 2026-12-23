import assert from 'node:assert/strict';
import {
  detailCollectionAggregateColumn,
  detailCollectionAuthority,
  isProfessionalDetailCollectionField,
  optionalDetailCollectionPresentation,
} from '../src/components/professional-fields/professionalDetailCollectionModel';
import {
  createOne2manyRelationPopupAuthority,
  createOne2manyRelationRequestAuthority,
  isExplicitOne2manyRelationPopupClose,
  isExplicitOne2manyRelationPopupOpen,
  one2manyRelationDependencyKey,
  preserveSelectedOne2manyRelationOption,
  selectedOne2manyRelationOption,
} from '../src/components/template/one2manyRelationQuery';
import {
  analyzeDynamicRelationDomain,
  dynamicRelationDomainFromDescriptor,
  resolveRelationDomainDependencyValue,
} from '../src/pages/contractForm/relationDescriptor';
import {
  ratioSettlementApplyAmounts,
  ratioSettlementApplyTotal,
  roundSettlementCurrencyAmount,
} from '../src/components/professional-fields/paymentSettlementIntroduceModel';
import {
  buildOne2ManyInlineCommands,
  buildX2ManyCommands,
} from '../src/app/x2manyCommands';
import { one2manyRemovalLabelsFromPolicies, one2manyTagCommandValue } from '../src/pages/contractForm/one2manyUtils';
import { nativeNodeFieldDescriptor } from '../src/pages/contractForm/nativeLayoutUtils';

const aggregateRows = [
  { key: 'a', id: 1, values: { amount: 10, currency_id: [1, 'CNY'] } },
  { key: 'b', id: 2, values: { amount: 20, currency_id: [1, 'CNY'] } },
];
const amountColumn = {
  name: 'amount',
  label: '金额',
  ttype: 'monetary',
  required: false,
  currencyField: 'currency_id',
  currencyLabel: 'CNY',
};
const effectiveAmountColumn = (row: typeof aggregateRows[number], column: typeof amountColumn) => {
  const currency = row.values.currency_id as unknown[];
  return { ...column, currencyLabel: String(currency[1] || '') };
};
assert.equal(
  detailCollectionAggregateColumn(amountColumn, aggregateRows, effectiveAmountColumn)?.currencyLabel,
  'CNY',
  'a homogeneous currency set may expose one aggregate currency',
);
assert.equal(
  detailCollectionAggregateColumn(
    amountColumn,
    [...aggregateRows.slice(0, 1), { key: 'c', id: 3, values: { amount: 30, currency_id: [2, 'CNY'] } }],
    effectiveAmountColumn,
  ),
  null,
  'different currency record ids cannot be merged by a shared display name',
);
assert.equal(
  detailCollectionAggregateColumn(
    amountColumn,
    aggregateRows.map((row) => ({ ...row, values: { ...row.values, currency_id: [0, 'CNY'] } })),
    effectiveAmountColumn,
  ),
  null,
  'missing positive currency record ids fail closed instead of inheriting a column label',
);
assert.equal(
  detailCollectionAggregateColumn(
    amountColumn,
    [...aggregateRows.slice(0, 1), { key: 'c', id: 3, values: { amount: 30, currency_id: [] } }],
    effectiveAmountColumn,
  ),
  null,
  'one missing row currency identity fails the whole aggregate closed',
);
assert.equal(
  detailCollectionAggregateColumn(
    { ...amountColumn, currencyLabel: 'CNY' },
    aggregateRows.map((row) => ({ ...row, values: { ...row.values, currency_id: [] } })),
    () => ({ ...amountColumn, currencyLabel: 'CNY' }),
  ),
  null,
  'a column-level label never replaces missing row currency identity',
);

const modes = ['task', 'workspace'] as const;
const profiles = ['create', 'edit', 'readonly'] as const;
let matrix = 0;
for (const presentationMode of modes) {
  for (const renderProfile of profiles) {
    const field = {
      componentKey: 'sc.relation.table', type: 'one2many', name: 'line_ids',
      presentationMode, renderProfile, descriptor: { relation: 'x.line' },
    } as never;
    const adapter = {
      visibleOne2manyRows: () => [{ key: '1', values: {} }],
      one2manyColumns: () => [{ name: 'name', label: 'Name', ttype: 'char', required: true }],
      one2manyCanCreate: () => renderProfile !== 'readonly',
      one2manyCanInlineEdit: () => renderProfile === 'edit',
      removedOne2manyRows: () => [],
      showOne2manyErrors: renderProfile !== 'readonly',
      one2manySummary: () => '1 line',
    } as never;
    assert.equal(isProfessionalDetailCollectionField(field), true);
    const authority = detailCollectionAuthority(field, adapter);
    assert.equal(authority.relationModel, 'x.line');
    assert.equal(authority.rowCount, 1);
    assert.equal(authority.columnCount, 1);
    assert.equal(authority.canCreate, renderProfile !== 'readonly');
    assert.equal(authority.canInlineEdit, renderProfile === 'edit');
    matrix += 1;
  }
}
assert.equal(matrix, 6);
assert.equal(isProfessionalDetailCollectionField({ componentKey: 'sc.relation.table', type: 'many2many' } as never), false);
assert.throws(() => detailCollectionAuthority({ componentKey: 'sc.table.data', type: 'one2many' } as never, {} as never), /PROFESSIONAL_DETAIL_COLLECTION_UNSUPPORTED/);
assert.equal(optionalDetailCollectionPresentation({ componentKey: 'sc.table.data', type: 'one2many' } as never, 0), null);

assert.equal(roundSettlementCurrencyAmount(1.234, 0.01), 1.23);
assert.equal(roundSettlementCurrencyAmount(1.005, 0.01), 1.01);
assert.equal(roundSettlementCurrencyAmount(2.675, 0.01), 2.68);
assert.equal(roundSettlementCurrencyAmount(-1.005, 0.01), -1.01);
assert.equal(ratioSettlementApplyTotal([
  { remaining: 0.01 },
  { remaining: 0.01 },
  { remaining: 0.01 },
], 50, 0.01), 0.03);
assert.equal(ratioSettlementApplyTotal([{ remaining: 12.34 }], 0, 0.01), 0);
assert.equal(ratioSettlementApplyTotal([{ remaining: 12.34 }], 120, 0.01), 12.34);
assert.deepEqual(
  ratioSettlementApplyAmounts([{ remaining: 0.004 }, { remaining: 1 }], 50, 0.01),
  [0, 0.5],
);
assert.deepEqual(
  ratioSettlementApplyAmounts([{ remaining: 0.04 }, { remaining: 0.04 }], 50, 0.05),
  [0, 0],
);

const requestAuthority = createOne2manyRelationRequestAuthority();
const firstRequest = requestAuthority.begin('line:1:partner_id');
const secondRequest = requestAuthority.begin('line:1:partner_id');
assert.equal(requestAuthority.isCurrent('line:1:partner_id', firstRequest), false);
assert.equal(requestAuthority.isCurrent('line:1:partner_id', secondRequest), true);
requestAuthority.invalidate('line:1:partner_id');
assert.equal(requestAuthority.isCurrent('line:1:partner_id', secondRequest), false);
const pendingSearchRequest = requestAuthority.begin('line:2:partner_id');
const clearSearchRequest = requestAuthority.begin('line:2:partner_id');
assert.equal(requestAuthority.isCurrent('line:2:partner_id', pendingSearchRequest), false);
assert.equal(requestAuthority.isCurrent('line:2:partner_id', clearSearchRequest), true);
const pendingClosedRequest = requestAuthority.begin('line:3:partner_id');
requestAuthority.invalidate('line:3:partner_id');
const reopenedRequest = requestAuthority.begin('line:3:partner_id');
assert.equal(requestAuthority.isCurrent('line:3:partner_id', pendingClosedRequest), false);
assert.equal(requestAuthority.isCurrent('line:3:partner_id', reopenedRequest), true);

const popupAuthority = createOne2manyRelationPopupAuthority();
assert.equal(popupAuthority.update('line:1:partner_id', 'desktop-primary', true), 'opened');
assert.equal(popupAuthority.update('line:1:partner_id', 'desktop-primary', true), 'unchanged');
assert.equal(popupAuthority.update('line:1:partner_id', 'desktop-clone', false), 'unchanged');
assert.equal(popupAuthority.update('line:1:partner_id', 'desktop-clone', true), 'unchanged');
assert.equal(popupAuthority.update('line:1:partner_id', 'desktop-primary', false), 'unchanged');
assert.equal(popupAuthority.update('line:1:partner_id', 'desktop-clone', false), 'closed');
assert.equal(popupAuthority.isOpen('line:1:partner_id'), false);
assert.equal(popupAuthority.update('line:1:partner_id', 'desktop-replacement', true), 'opened');
assert.equal(popupAuthority.isOpen('line:1:partner_id'), true);
assert.equal(isExplicitOne2manyRelationPopupClose('keydown-esc'), true);
assert.equal(isExplicitOne2manyRelationPopupClose('document'), false);
assert.equal(isExplicitOne2manyRelationPopupClose('trigger-element-click'), false);
assert.equal(isExplicitOne2manyRelationPopupClose('trigger-element-blur'), false);
assert.equal(isExplicitOne2manyRelationPopupClose('owner-unmount'), false);
assert.equal(isExplicitOne2manyRelationPopupClose('component-sync'), false);
assert.equal(isExplicitOne2manyRelationPopupOpen('trigger-element-click'), true);
assert.equal(isExplicitOne2manyRelationPopupOpen('component-sync'), false);
popupAuthority.clear();
assert.equal(popupAuthority.update('line:1:partner_id', 'mobile', true), 'opened');
assert.equal(popupAuthority.isOpen('line:1:partner_id'), true);

assert.deepEqual(preserveSelectedOne2manyRelationOption({
  incoming: [],
  previous: [{ value: 7, label: '已选择记录' }],
  currentValue: 7,
}), [{ value: 7, label: '已选择记录' }]);
assert.deepEqual(selectedOne2manyRelationOption([7, '已选择记录']), {
  value: 7,
  label: '已选择记录',
});
assert.deepEqual(selectedOne2manyRelationOption({ id: 8, display_name: '权威名称' }), {
  value: 8,
  label: '权威名称',
});
assert.equal(selectedOne2manyRelationOption(7), null);
assert.equal(selectedOne2manyRelationOption([7, '']), null);

const values = { project_id: 9, note: '初始备注' };
const dependencyKey = () => one2manyRelationDependencyKey({
  relation: 'x.catalog',
  canRead: true,
  domainSupported: true,
  dependencies: ['parent.project_id'],
  resolveValue: (dependency) => values[dependency.replace('parent.', '') as keyof typeof values],
});
const initialDependencyKey = dependencyKey();
values.note = '修改备注';
assert.equal(dependencyKey(), initialDependencyKey);
values.project_id = 10;
assert.notEqual(dependencyKey(), initialDependencyKey);

const supportedDomain = { type: 'many2one', domain: "[('project_id', '=', parent.project_id)]" } as never;
for (const domain of [[], [['project_id', '=', 9]], ['|', ['state', '=', 'confirmed'], ['id', 'in', [2, 3]]]]) {
  const descriptor = { type: 'many2one', domain } as never;
  assert.deepEqual(analyzeDynamicRelationDomain(descriptor), { supported: true, dependencies: [] });
  assert.deepEqual(dynamicRelationDomainFromDescriptor({
    descriptor,
    resolveDependencyValue: () => { throw new Error('structured domains have no expression dependencies'); },
    normalizeDependencyValue: (_field, value) => value,
    currentFieldValue: () => false,
  }), domain, 'structured relation domains must retain empty, conjunctive and prefix forms');
}
console.log('[professional_detail_collection] structured relation domains PASS count=6');
assert.deepEqual(analyzeDynamicRelationDomain(supportedDomain), {
  supported: true,
  dependencies: ['parent.project_id'],
});
const unsupportedDomain = { type: 'many2one', domain: "['|', ('project_id', '=', parent.project_id)]" } as never;
assert.equal(analyzeDynamicRelationDomain(unsupportedDomain).supported, false);
assert.throws(() => dynamicRelationDomainFromDescriptor({
  descriptor: unsupportedDomain,
  resolveDependencyValue: () => 9,
  normalizeDependencyValue: (_field, value) => value,
  currentFieldValue: () => false,
}), { name: 'ContractGapError' });
const mixedDomain = {
  name: 'award_opening_id',
  type: 'many2one',
  domain: "[('bid_id', '=', id), ('result', '=', 'won')]",
} as never;
assert.deepEqual(analyzeDynamicRelationDomain(mixedDomain), {
  supported: true,
  dependencies: ['id'],
});
assert.deepEqual(dynamicRelationDomainFromDescriptor({
  descriptor: mixedDomain,
  resolveDependencyValue: (field) => field === 'id' ? 98 : undefined,
  normalizeDependencyValue: (_field, value) => value,
  currentFieldValue: () => false,
}), [['bid_id', '=', 98], ['result', '=', 'won']]);
assert.deepEqual(dynamicRelationDomainFromDescriptor({
  descriptor: mixedDomain,
  resolveDependencyValue: () => undefined,
  normalizeDependencyValue: (_field, value) => value,
  currentFieldValue: () => false,
}), [['id', '=', -1]], 'an unresolved parent record identity remains fail-closed');
assert.equal((nativeNodeFieldDescriptor({
  name: 'award_opening_id',
  fieldDescriptor: {
    fieldCode: 'award_opening_id',
    label: 'award_opening_id',
    fieldType: 'many2one',
    domain: "[('bid_id','=',id),('result','=','won')]",
  },
} as never, undefined, (name) => name) as Record<string, unknown>).domain,
"[('bid_id','=',id),('result','=','won')]",
'the native field occurrence domain must come from fieldDescriptor');
assert.equal(resolveRelationDomainDependencyValue({
  dependency: 'id',
  recordId: 98,
  formValue: undefined,
  routeDefaultValue: undefined,
  routeValue: undefined,
}), 98, 'a native form domain may bind its current record through reserved id');
assert.equal(resolveRelationDomainDependencyValue({
  dependency: 'project_id',
  recordId: 98,
  formValue: undefined,
  routeDefaultValue: undefined,
  routeValue: undefined,
}), undefined, 'a relation domain cannot infer a record ID from an uncommitted search');

assert.deepEqual(one2manyRemovalLabelsFromPolicies({}, 2), {
  remove: '删除',
  cancelCreate: '取消新增',
  restore: '撤销删除',
  removedSummary: '已标记删除 2 行，提交前可撤销',
  pendingRemoval: '待删除',
});
assert.deepEqual(one2manyRemovalLabelsFromPolicies({
  ui_labels: {
    remove: '停用',
    cancel_create: '取消录入',
    restore: '恢复启用',
    removed_summary: '已停用 {count} 项',
    pending_removal: '待停用',
  },
}, 1), {
  remove: '停用',
  cancelCreate: '取消录入',
  restore: '恢复启用',
  removedSummary: '已停用 1 项',
  pendingRemoval: '待停用',
});
assert.deepEqual(buildOne2ManyInlineCommands({
  original: [41],
  draftRows: [{ id: 41, removed: true, values: {} }],
  mode: 'write',
}), [[2, 41]]);
assert.deepEqual(buildOne2ManyInlineCommands({
  original: [],
  draftRows: [{ id: null, isNew: true, removed: true, values: { name: '未保存新行' } }],
  mode: 'write',
}), [], 'cancelling an unsaved row must not emit a database delete command');
assert.deepEqual(buildX2ManyCommands({
  kind: 'many2many',
  current: [7],
  original: [7, 8],
  mode: 'write',
}), [[3, 8]]);
assert.deepEqual(one2manyTagCommandValue([[4, 'Existing'], 8]), [[6, 0, [4, 8]]]);
assert.deepEqual(one2manyTagCommandValue([]), [[6, 0, []]]);

console.log(`[professional_detail_collection_model_test] PASS matrix=${matrix} relation_domain_cases=7`);

// The actual inline query runtime must refuse before any transport/cache fetch.
const { createOne2manyColumnOptionsRuntime } = await import('../src/pages/contractForm/one2manyColumnOptionsRuntime');
const { currentContextEpoch, invalidateContextRequests } = await import('../src/app/contextEpoch');
const relationFunctions = await import('../src/pages/contractForm/relationDescriptor');
let networkCalls = 0;
const queryRuntime = createOne2manyColumnOptionsRuntime({
  ...relationFunctions,
  relationModelFromDescriptor: relationFunctions.relationModel,
  ensureRelationFieldDescriptors: async () => {},
  one2manyRelationFieldDescriptor: () => ({ type: 'many2one', relation: 'x.account',
    domain: "[('id', 'in', unknown_function())]", relationEntry: { can_read: true } }) as never,
  one2manyFieldRows: () => [{ key: 'draft-1', values: {} }] as never,
  formData: {}, route: { query: {} }, pickContractNavQuery: () => ({}),
  fetchRelationOptionsFromRuntime: async () => { networkCalls++; return []; },
  listContractFormRecords: async () => { networkCalls++; return { records: [] }; },
} as never);
await assert.rejects(queryRuntime.queryOne2manyColumnOptions('lines', 'draft-1', { name: 'account_id' }), { name: 'ContractGapError' });
assert.equal(networkCalls, 0, 'unsupported field domains must not become unfiltered queries');
console.log('[professional_detail_collection] unsupported domain transport refusal PASS');

const nativeFixture = (await import('./fixtures/native_relation_domain.json')).default;
const { evaluateRelationDomainExpression } = await import('../src/pages/contractForm/nativeRelationDomain');
const expectedDomain = (company: number | false) => ['|', ['company_id', '=', false], ['company_id', 'parent_of', [company || '']], ['deprecated', '=', false], ['account_type', '!=', 'off_balance']];
for (const company of [1, 7, false] as const) {
  assert.deepEqual(evaluateRelationDomainExpression(nativeFixture.expression, nativeFixture.raw, () => company), expectedDomain(company));
}
assert.throws(() => evaluateRelationDomainExpression(nativeFixture.expression, '[]', () => 1), { name: 'ContractGapError' });
assert.throws(() => evaluateRelationDomainExpression(nativeFixture.expression, nativeFixture.raw, () => undefined), { name: 'ContractGapError' });
const badTree = structuredClone(nativeFixture.expression);
(badTree.tree as Record<string, unknown>).kind = 'execute';
assert.throws(() => evaluateRelationDomainExpression(badTree, nativeFixture.raw, () => 1), { name: 'ContractGapError' });
assert.deepEqual(analyzeDynamicRelationDomain({ domain: nativeFixture.raw, domain_expression: nativeFixture.expression } as never).dependencies, ['company_id']);
console.log('[professional_detail_collection] native domain expression PASS cases=7');

const fieldUtils = await import('../src/pages/contractForm/fieldUtils');
let queriedDomain: unknown;
let queriedContext: unknown;
let queryCount = 0;
let searchMode: unknown;
let inlineValues: Record<string, unknown> = { company_id: [7, 'Synthetic company'] };
let compiledRaw = nativeFixture.raw;
let compiledExpression: unknown = nativeFixture.expression;
const positiveRuntime = createOne2manyColumnOptionsRuntime({
  ...relationFunctions, ...fieldUtils,
  relationModelFromDescriptor: relationFunctions.relationModel,
  ensureRelationFieldDescriptors: async () => {},
  one2manyRelationFieldDescriptor: (_field: string, column: string) => column === 'company_id'
    ? { type: 'many2one', relation: 'res.company' }
    : { type: 'many2one', relation: 'x.account', domain: compiledRaw, domain_expression: compiledExpression,
      relationEntry: { can_read: true, options_limit: 80, options_search_limit: 20 } },
  one2manyFieldRows: () => [{ key: 'draft-1', values: inlineValues }],
  parentFieldDescriptor: () => ({ type: 'many2one', relation: 'res.company' }),
  formData: { company_id: [1, 'Synthetic parent company'] }, route: { query: {} }, pickContractNavQuery: () => ({}),
  fetchRelationOptionsFromRuntime: async (request: { keyword: string; fetchOptions: (search: string, limit: number) => Promise<unknown> }) => request.fetchOptions(request.keyword, 80),
  listContractFormRecords: async (request: { domain: unknown; context: unknown; search_mode?: string }) => { queryCount++; queriedDomain = request.domain; queriedContext = request.context; searchMode = request.search_mode; return { records: [{ id: 11, display_name: 'Synthetic account' }] }; },
} as never);
assert.deepEqual(await positiveRuntime.queryOne2manyColumnOptions('lines', 'draft-1', { name: 'account_id' }), [{ id: 11, label: 'Synthetic account' }]);
assert.deepEqual(queriedDomain, expectedDomain(7), 'row company must win and tuple label must not enter domain');
assert.equal(searchMode, undefined);
const barcodeColumn = { name: 'account_id', widget: 'many2one_barcode' };
await positiveRuntime.queryOne2manyColumnOptions('lines', 'draft-1', barcodeColumn, '012345');
assert.equal(searchMode, 'native_name');
assert.deepEqual(queriedDomain, expectedDomain(7));
for (const [context, expected] of [
  [{ default_move_type: 'out_refund' }, 'sale_ok'],
  [{ default_move_type: 'in_invoice' }, 'purchase_ok'],
  [{}, 'purchase_ok'],
] as const) {
  await positiveRuntime.queryOne2manyColumnOptions('lines', 'draft-1', {
    ...barcodeColumn,
    nativeFieldDescriptor: {
      type: 'many2one', relation: 'product.product', context,
      domain: nativeFixture.barcodeRaw, domain_expression: nativeFixture.barcodeExpression,
      relationEntry: { can_read: true, options_limit: 80, options_search_limit: 20 },
    } as never,
  }, '012345');
  assert.equal(searchMode, 'native_name');
  assert.deepEqual(queriedDomain, [[expected, '=', true]]);
  assert.deepEqual(queriedContext, context);
}
console.log('[professional_detail_collection] compiled domain actual query PASS');
await positiveRuntime.queryOne2manyColumnOptions('lines', 'draft-1', {
  name: 'account_id', key: 'account-second', nativeFieldDescriptor: {
    type: 'many2one', relation: 'x.account', context: { embedded_scope: 'second' },
    domain: compiledRaw, domain_expression: compiledExpression,
    relationEntry: { can_read: true, options_limit: 80, options_search_limit: 20 },
  } as never,
});
assert.deepEqual(queriedContext, { embedded_scope: 'second' });
const contextExpression = { version: 1, raw: "{'default_company_id': parent.company_id}",
  dependencies: ['parent.company_id'], tree: { kind: 'mapping', entries: [
    {key: 'default_company_id', value: {kind: 'field', name: 'parent.company_id'}},
  ] } };
await positiveRuntime.queryOne2manyColumnOptions('lines', 'draft-1', {
  name: 'account_id', nativeFieldDescriptor: {type: 'many2one', relation: 'x.account',
    context: {static_value: true}, nativeContextStages: [{scope: 'row', expression: contextExpression}, {values: {default_company_id: 99}}],
    relationEntry: {can_read: true, options_limit: 80, options_search_limit: 20},
  } as never,
});
assert.deepEqual(queriedContext, {static_value: true, default_company_id: 99}, 'later static occurrence context overrides earlier deferred host context');



let normalizedMissing = false;
assert.throws(() => dynamicRelationDomainFromDescriptor({
  descriptor: { domain: nativeFixture.raw, domain_expression: nativeFixture.expression } as never,
  resolveDependencyValue: () => undefined,
  normalizeDependencyValue: () => { normalizedMissing = true; return false; }, currentFieldValue: () => false,
}), { name: 'ContractGapError' });
assert.equal(normalizedMissing, false, 'missing raw fact must not normalize to false/empty');

const tupleMixed = { version: 1, raw: 'mixed', dependencies: [], tree: { kind: 'concat', items: [{ kind: 'tuple', items: [] }, { kind: 'sequence', items: [] }] } };
assert.throws(() => evaluateRelationDomainExpression(tupleMixed, 'mixed', () => false), { name: 'ContractGapError' });
for (const value of [[undefined], [{}], [Number.POSITIVE_INFINITY]]) {
  assert.throws(() => evaluateRelationDomainExpression(nativeFixture.expression, nativeFixture.raw, () => value), { name: 'ContractGapError' });
}

inlineValues = {};
await assert.rejects(positiveRuntime.queryOne2manyColumnOptions('lines', 'draft-1', { name: 'account_id' }), { name: 'ContractGapError' });
assert.equal(queryCount, 7, 'missing row company cannot inherit parent or issue another query');
compiledRaw = nativeFixture.parentRaw; compiledExpression = nativeFixture.parentExpression;
await positiveRuntime.queryOne2manyColumnOptions('lines', 'draft-1', { name: 'account_id' });
assert.deepEqual(queriedDomain, expectedDomain(1), 'explicit parent.company_id consumes the parent field type');
console.log('[professional_detail_collection] row/parent missingness and type PASS');

{
  let contextDomain: unknown;
  const contextRuntime = createOne2manyColumnOptionsRuntime({
    ...relationFunctions, ...fieldUtils,
    relationModelFromDescriptor: relationFunctions.relationModel,
    ensureRelationFieldDescriptors: async () => {},
    one2manyRelationFieldDescriptor: () => ({
      type: 'many2one', relation: 'x.account', context: { company_id: 1 },
      domain: nativeFixture.parentRaw, domain_expression: nativeFixture.parentExpression,
      relationEntry: { can_read: true, options_limit: 80, options_search_limit: 20 },
    } as never),
    one2manyFieldRows: () => [{ key: 'draft-1', values: {} }],
    parentFieldDescriptor: () => ({ type: 'many2one', relation: 'res.company' }),
    formData: { company_id: false }, route: { query: {} }, pickContractNavQuery: () => ({}),
    fetchRelationOptionsFromRuntime: async (request: { fetchOptions: (search: string, limit: number) => Promise<unknown> }) => request.fetchOptions('', 80),
    listContractFormRecords: async (request: { domain: unknown; context: unknown }) => {
      contextDomain = request.domain;
      return { records: [{ id: 11, display_name: 'Synthetic account' }] };
    },
  } as never);
  await contextRuntime.queryOne2manyColumnOptions('lines', 'draft-1', { name: 'account_id' });
  assert.deepEqual(
    contextDomain, expectedDomain(1),
    'a declared parent domain may consume the contract-projected read context before the parent field is materialized',
  );
}

// A retained row/cell cannot publish candidates after its shared page owner or
// company context has changed.
{
  const recordResolvers: Array<(value: { records: Array<Record<string, unknown>> }) => void> = [];
  let sharedGeneration = 0;
  const guardedRuntime = createOne2manyColumnOptionsRuntime({
    ...relationFunctions,
    relationModelFromDescriptor: relationFunctions.relationModel,
    ensureRelationFieldDescriptors: async () => {},
    one2manyRelationFieldDescriptor: () => ({
      type: 'many2one',
      relation: 'res.company',
      relationEntry: { can_read: true, options_limit: 80, options_search_limit: 20 },
    }),
    one2manyFieldRows: () => [{ key: 'draft-1', values: {} }],
    formData: {}, route: { query: {} }, pickContractNavQuery: () => ({}),
    captureRelationRequest: () => {
      const generation = sharedGeneration;
      return () => sharedGeneration === generation;
    },
    fetchRelationOptionsFromRuntime: async (request: { fetchOptions: (search: string, limit: number) => Promise<unknown> }) =>
      request.fetchOptions('', 80),
    listContractFormRecords: () => new Promise((resolve) => {
      recordResolvers.push(resolve);
    }),
  } as never);

  const staleOwnerQuery = guardedRuntime.queryOne2manyColumnOptions('lines', 'draft-1', { name: 'company_id' });
  for (let turn = 0; turn < 8 && !recordResolvers.length; turn += 1) await Promise.resolve();
  assert.equal(recordResolvers.length, 1, 'the owner-guarded query reaches its owned transport');
  sharedGeneration += 1;
  recordResolvers[0]!({ records: [{ id: 11, display_name: 'Old company' }] });
  assert.deepEqual(await staleOwnerQuery, [], 'a superseded page owner cannot publish row candidates');

  const previousEpoch = currentContextEpoch();
  const staleContextQuery = guardedRuntime.queryOne2manyColumnOptions('lines', 'draft-1', { name: 'company_id' });
  for (let turn = 0; turn < 8 && recordResolvers.length < 2; turn += 1) await Promise.resolve();
  assert.equal(recordResolvers.length, 2, 'the context-guarded query reaches its owned transport');
  invalidateContextRequests();
  assert.notEqual(currentContextEpoch(), previousEpoch);
  recordResolvers[1]!({ records: [{ id: 12, display_name: 'Old-context company' }] });
  assert.deepEqual(await staleContextQuery, [], 'an old context epoch cannot publish row candidates');
}
console.log('[professional_detail_collection] row candidate owner/context epoch PASS');

const { evaluateNativeValueExpression } = await import('../src/pages/contractForm/nativeRelationDomain');
const taxContext = {version: 1, raw: "{'append_type_to_tax_name': not parent.invoice_filter_type_domain}",
  dependencies: ['parent.invoice_filter_type_domain'], tree: {kind: 'mapping', entries: [
    {key: 'append_type_to_tax_name', value: {kind: 'not', items: [{kind: 'field', name: 'parent.invoice_filter_type_domain'}]}},
  ]}};
assert.deepEqual(evaluateNativeValueExpression(taxContext, taxContext.raw, () => false), {append_type_to_tax_name: true});
assert.deepEqual(evaluateNativeValueExpression(taxContext, taxContext.raw, () => 'sale'), {append_type_to_tax_name: false});
assert.throws(() => evaluateNativeValueExpression(taxContext, taxContext.raw, () => undefined), {name: 'ContractGapError'});
