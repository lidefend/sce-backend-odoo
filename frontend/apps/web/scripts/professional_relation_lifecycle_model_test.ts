import assert from 'node:assert/strict';
import fs from 'node:fs';
import { computed, effectScope, reactive, ref, watch, nextTick } from 'vue';
import { useRecordRelationships } from '../src/pages/contractForm/useRecordRelationships';
import * as relationDescriptor from '../src/pages/contractForm/relationDescriptor';
import { fieldType } from '../src/pages/contractForm/fieldUtils';
import { pickContractNavQuery } from '../src/app/navigationContext';
import { relationCandidateKey } from '../src/pages/contractForm/relationDescriptor';
import { useRelationRuntime } from '../src/pages/contractForm/useRelationRuntime';
import {
  buildRelationSearchRequest, emptyRelationSearchSelection, readRelationSearchControls, readRelationSearchResult,
} from '../src/pages/contractForm/relationSearchControls';
import { useRecordRelationshipFields } from '../src/pages/contractForm/useRecordRelationshipFields';
import { useRecordPageLifecycle } from '../src/pages/contractForm/useRecordPageLifecycle';
import { useActionViewLoadSuccessRuntime } from '../src/app/action_runtime/useActionViewLoadSuccessRuntime';
import { mergeUploadedAttachmentIds } from '../src/components/template/attachmentRelationMerge';
import { createAttachmentViewerRequestLease } from '../src/components/attachment/attachmentViewerRequestLease';
import {
  buildProfessionalRelationCancelledMessage,
  buildProfessionalRelationCreatedMessage,
  resolveProfessionalRelationLifecycleEvent,
  settleProfessionalRelationLifecycle,
} from '../src/pages/contractForm/professionalRelationLifecycleModel';

{
  const source = { model: 'x.parent', record_id: 3, field: 'partner_id', view_id: 6, locator: '/form[1]/field[1]' };
  const execution = {
    available: true, intent: 'api.data', operation: 'list', parameter: 'relation_search',
    scope: 'effective_relation_candidates', facets_result: 'relation_facets',
    filter_combination: 'or_within_group_and_across_groups',
    source: { ...source, entry: null }, view_token: 'view-proof',
    filters: [{ id: 'date', label: 'Created', available: true,
      periods: [{ id: 'this_month', label: 'This month' }], default_periods: ['this_month'] }],
    facets: [{ id: 'unsupported', label: 'Unsupported', select: 'one', available: false }],
    group_by: [{ id: 'state', label: 'By state' }],
  };
  const info = { relation_entry: { search_dialog: { execution } } };
  assert.throws(() => readRelationSearchControls(info, { ...source, locator: '/form[1]/field[2]' }), /当前字段位置不一致/);
  const controls = readRelationSearchControls(info, source)!;
  assert.deepEqual(buildRelationSearchRequest(controls, {
    ...emptyRelationSearchSelection(), group: 'state', filters: { date: ['this_month'], foreign: [] },
    facets: { unsupported: [1] },
  }), {
    source: { ...source, entry: null }, view_token: 'view-proof', group_by: 'state',
    filters: [{ id: 'date', periods: ['this_month'] }], facets: [], facet_values: {},
  });
  const group = readRelationSearchResult({
    records: [], relation_facets: [], group_paging: {}, grouped_rows: [{
      group_key: 'state:open', label: 'Open', sample_rows: [], page_offset: 0, page_size: 3,
      page_clamped: true, page_has_next: true,
    }],
  }, [], true, controls).groups[0];
  assert.equal(group.next, undefined);
  assert.match(group.pageNotice || '', /服务端调整/);
  const unknown = readRelationSearchResult({ records: [{ id: 1, name: '甲' }], next_offset: 1 }, [], false, undefined, { offset: 0, limit: 1 });
  assert.equal(unknown.page?.total, undefined);
  assert.equal(unknown.page?.next, 1);
  const exhausted = readRelationSearchResult({ records: [], next_offset: 1 }, [], false, undefined, { offset: 1, limit: 1 });
  assert.equal(exhausted.page?.previous, 0);
  assert.equal(exhausted.page?.next, undefined);
  console.log('[professional_relation_lifecycle_model_test] PASS scene-relation-search-controls=4');
}

const query = {
  relation_create_mode: 'dialog',
  relation_dialog_nonce: 'relation-nonce-1234',
  relation_return_field: 'partner_id',
  relation_return_model: 'sale.order',
};
const created = buildProfessionalRelationCreatedMessage({ query, createdId: 42, relationModel: 'res.partner', label: '伙伴 A' });
const cancelled = buildProfessionalRelationCancelledMessage({ query, relationModel: 'res.partner' });
assert.deepEqual(created, {
  type: 'sc.relation_record_created.v1', nonce: 'relation-nonce-1234', fieldName: 'partner_id',
  parentModel: 'sale.order', relationModel: 'res.partner', id: 42, label: '伙伴 A',
});
assert.equal(buildProfessionalRelationCreatedMessage({ query: {}, createdId: 42, relationModel: 'res.partner' }), null);
assert.ok(cancelled);
const context = { nonce: 'relation-nonce-1234', fieldName: 'partner_id', parentModel: 'sale.order', relationModel: 'res.partner' };
assert.equal(resolveProfessionalRelationLifecycleEvent({ active: true, context, eventOrigin: 'https://app.test', expectedOrigin: 'https://app.test', sourceMatches: true, payload: created })?.kind, 'created');
assert.equal(resolveProfessionalRelationLifecycleEvent({ active: true, context, eventOrigin: 'https://evil.test', expectedOrigin: 'https://app.test', sourceMatches: true, payload: created }), null);
assert.equal(resolveProfessionalRelationLifecycleEvent({ active: true, context, eventOrigin: 'https://app.test', expectedOrigin: 'https://app.test', sourceMatches: false, payload: created }), null);
assert.equal(resolveProfessionalRelationLifecycleEvent({ active: true, context, eventOrigin: 'https://app.test', expectedOrigin: 'https://app.test', sourceMatches: true, payload: { ...created, nonce: 'wrong-nonce' } }), null);
assert.equal(resolveProfessionalRelationLifecycleEvent({ active: true, context, eventOrigin: 'https://app.test', expectedOrigin: 'https://app.test', sourceMatches: true, payload: cancelled })?.kind, 'cancelled');

let active = true;
let createdCount = 0;
let closeSearchCount = 0;
assert.equal(settleProfessionalRelationLifecycle({
  active, closeLifecycle: () => { active = false; }, kind: 'created', restoreSearchOnCancel: true,
  restoreSearch: () => assert.fail('success must not restore search'),
  closeSearch: () => { closeSearchCount += 1; }, onCreated: () => { createdCount += 1; },
}), true);
assert.equal(settleProfessionalRelationLifecycle({
  active, closeLifecycle: () => {}, kind: 'created', restoreSearchOnCancel: true,
  restoreSearch: () => {}, closeSearch: () => { closeSearchCount += 1; }, onCreated: () => { createdCount += 1; },
}), false);
assert.equal(createdCount, 1);
assert.equal(closeSearchCount, 1);

active = true;
let restoreCount = 0;
assert.equal(settleProfessionalRelationLifecycle({
  active, closeLifecycle: () => { active = false; }, kind: 'cancelled', restoreSearchOnCancel: true,
  restoreSearch: () => { restoreCount += 1; }, closeSearch: () => assert.fail('cancel must preserve search'),
}), true);
assert.equal(restoreCount, 1);
console.log('[professional_relation_lifecycle_model_test] PASS cases=12 exact_once=1 dirty_preservation=1');

const runtime = useRelationRuntime();
Object.assign(runtime.relationSearchDialog, { open: true, fieldName: 'owner_id', rows: [{ id: 1, label: 'Old' }], selectedId: 1 });
const sanitizeError = () => 'Query failed';
await runtime.runRelationSearch({ fetchRows: async () => { throw new Error('offline'); }, sanitizeError });
assert.equal(runtime.relationSearchDialog.selectedId, null);
assert.deepEqual(runtime.relationSearchDialog.rows, []);
runtime.confirmRelationSearchSelection(() => assert.fail('a failed search cannot confirm an old row'), { id: 1, label: 'Old' } as never);
let completeOld!: (rows: never[]) => void;
const oldSearch = runtime.runRelationSearch({ fetchRows: () => new Promise((resolve) => { completeOld = resolve; }), sanitizeError });
await runtime.runRelationSearch({ fetchRows: async () => [{ id: 2, label: 'New', values: {} }], sanitizeError });
completeOld([{ id: 1, label: 'Old', values: {} }] as never[]);
await oldSearch;
assert.equal(runtime.relationSearchDialog.rows[0]?.id, 2);
let completeClosed!: (rows: never[]) => void;
const closedSearch = runtime.runRelationSearch({ fetchRows: () => new Promise((resolve) => { completeClosed = resolve; }), sanitizeError });
runtime.closeRelationSearchDialog();
completeClosed([{ id: 3, label: 'Closed', values: {} }] as never[]);
await closedSearch;
assert.equal(runtime.relationSearchDialog.open, false);
assert.deepEqual(runtime.relationSearchDialog.rows, []);
console.log('[professional_relation_lifecycle_model_test] PASS search-failure-order-cancel=3');

let completeColumns!: (columns: never[]) => void;
let staleSearches = 0;
const opening = runtime.openRelationSearch({ fieldName: 'old_id', descriptor: undefined, labels: {}, keyword: '', columns: [], createMode: 'none',
  loadColumns: () => new Promise((resolve) => { completeColumns = resolve; }),
  runSearch: () => runtime.runRelationSearch({ fetchRows: async () => { staleSearches += 1; return []; }, sanitizeError }),
});
runtime.closeRelationSearchDialog();
await runtime.openRelationSearch({ fieldName: 'new_id', descriptor: undefined, labels: {}, keyword: '', columns: [], createMode: 'none',
  loadColumns: async () => [{ name: 'name', label: 'New name' }],
  runSearch: () => runtime.runRelationSearch({ fetchRows: async () => [], sanitizeError }),
});
completeColumns([{ name: 'stale', label: 'Old name' }] as never[]);
await opening;
assert.equal(runtime.relationSearchDialog.fieldName, 'new_id');
assert.equal(runtime.relationSearchDialog.columns[0]?.name, 'name');
assert.equal(staleSearches, 0);
console.log('[professional_relation_lifecycle_model_test] PASS delayed-columns-cancel-reopen=1');

// Candidate search ordering: different keywords are independent requests now,
// so a late response for an earlier keyword must not repaint the panel.
{
  const guarded = useRelationRuntime();
  const pendingRows: Array<(rows: Array<{ id: number; label: string }>) => void> = [];
  const fetchOptions = () => new Promise<Array<{ id: number; label: string }>>((resolve) => { pendingRows.push(resolve); });
  const query = (keyword: string) => guarded.queryRelationOptions({
    fieldName: 'partner_id', keyword, relation: 'res.partner', canRead: true,
    currentValue: null, fetchOptions, isDeniedError: () => false,
  });
  const earlierKeyword = query('UM-P3');
  const laterKeyword = query('P1');
  assert.equal(pendingRows.length, 2, 'each keyword must reach the request layer');
  pendingRows[1]([{ id: 2, label: 'P1 record' }]);
  assert.deepEqual(await laterKeyword, [{ id: 2, label: 'P1 record' }]);
  assert.deepEqual(guarded.relationOptions.value.partner_id, [{ id: 2, label: 'P1 record' }], 'the newest keyword owns the panel');
  pendingRows[0]([{ id: 1, label: 'UM-P3 record' }]);
  assert.deepEqual(await earlierKeyword, [], 'a stale caller cannot publish returned rows elsewhere');
  assert.deepEqual(guarded.relationOptions.value.partner_id, [{ id: 2, label: 'P1 record' }], 'the late response must not repaint the panel');
  console.log('[professional_relation_lifecycle_model_test] PASS stale-candidate-search-guard=1');
}

// Exercise production lifecycle functions with deferred transport, including
// the actual reload entry. The dependency stubs supply contracts/data only.
let lifetimeChecks = 0;
const equal = (actual: unknown, expected: unknown, label: string) => {
  assert.deepEqual(actual, expected, label); lifetimeChecks += 1;
};
function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}
{
  const dialog = useRelationRuntime();
  const open = (fieldName: string, keyword: string) => dialog.openRelationSearch({
    fieldName, keyword, descriptor: undefined, labels: {}, columns: [], createMode: 'quick',
    loadColumns: async () => [], runSearch: async () => {},
  });
  await open('owner_id', 'Old');
  const rows = deferred<Array<{ id: number; label: string; values: Record<string, unknown> }>>();
  const oldSearch = dialog.runRelationSearch({ fetchRows: () => rows.promise, sanitizeError });
  dialog.setRelationSearchKeyword('New');
  rows.resolve([{ id: 4, label: 'Old', values: {} }]);
  await oldSearch;
  assert.deepEqual([dialog.relationSearchDialog.rows, dialog.relationSearchDialog.loading], [[], false]);
  assert.equal(dialog.relationOptions.value.owner_id, undefined, 'superseded rows are not cached');

  const checked = deferred<void>();
  let errors = ['previous'];
  let lookupCount = 0;
  const create = () => dialog.createRelationFromSearchDialog({
    resolveDescriptor: () => undefined, resolveMode: () => 'quick',
    quickCreate: async (_field, _descriptor, _label, ownsDialog) => {
      lookupCount += 1;
      await checked.promise;
      assert.equal(ownsDialog(), false, 'replaced dialog relinquishes pending creation');
      return false;
    },
    readValidationErrors: () => errors,
    clearValidationErrors: () => { errors = []; },
    openCreateForm: async () => {},
  });
  const creation = create();
  await create();
  assert.equal(lookupCount, 1, 'repeated confirmation shares the in-flight dialog operation');
  await open('reviewer_id', 'Current');
  errors = ['current form feedback'];
  checked.resolve();
  await creation;
  assert.deepEqual([dialog.relationSearchDialog.open, dialog.relationSearchDialog.fieldName, errors],
    [true, 'reviewer_id', ['current form feedback']], 'old creation cannot dismiss a new dialog or clear its feedback');
  console.log('[professional_relation_lifecycle_model_test] PASS current-dialog-query-and-create=4');
}
{
  const runtime = useRelationRuntime();
  const parent = ref(10);
  const read = ref(true);
  const draft = { owner_id: 7 };
  const name = 'owner_id';
  const descriptor = () => ({
    name, type: 'many2one', relation: 'x.owner',
    relationEntry: { model: 'x.owner', can_read: read.value, options_limit: 8, options_search_limit: 4 },
  });
  type Row = { id: number; name: string };
  const requests: Array<{ input: { search_term?: string; domain: unknown; need_total?: boolean }; response: ReturnType<typeof deferred<{ records: Row[]; total?: number }>> }> = [];
  const relationships = useRecordRelationships({
    ...runtime, ...relationDescriptor, formData: draft, route: { query: {} },
    recordId: ref(1), v2ContractStore: ref(null), nativeFormLayoutNodes: ref([]),
    findNativeFieldNodeInTree: () => descriptor(), nativeNodeFieldDescriptorFromNode: (field: unknown) => field,
    relationModelFromDescriptor: relationDescriptor.relationModel,
    queryRelationOptionsFromRuntime: runtime.queryRelationOptions,
    pickContractNavQuery, ApiError: Error, fieldModifierMap: ref({}), onchangeModifiersPatch: ref({}),
    dynamicRelationDomainFromDescriptor: () => [['parent_id', '=', parent.value]],
    runtimeRelationDomainFromModifiers: () => [],
    listContractFormRecords: (input: (typeof requests)[number]['input']) => {
      const response = deferred<{ records: Row[]; total?: number }>();
      requests.push({ input, response });
      return response.promise;
    },
  } as never);
  runtime.upsertRelationOption(name, { id: 7, label: 'Selected' });
  runtime.relationKeywords[name] = 'Al';
  const first = relationships.queryRelationOptions(name, 'Al');
  relationships.setRelationKeyword(name, 'Alpha');
  requests[0].response.resolve({ records: [{ id: 1, name: 'Alpha old' }] });
  assert.deepEqual(await first, []);
  assert.deepEqual(runtime.relationOptionsForField(name, draft.owner_id), [{ id: 7, label: 'Selected' }]);

  const second = relationships.queryRelationOptions(name, 'Alpha');
  parent.value = 20;
  requests[1].response.resolve({ records: [{ id: 2, name: 'Alpha old parent' }] });
  assert.deepEqual(await second, []);
  assert.equal(runtime.hasCurrentRelationCandidates(name), false);

  const current = relationships.queryRelationOptions(name, 'Alpha');
  assert.deepEqual(requests[2].input.domain, [['parent_id', '=', 20]]);
  requests[2].response.resolve({ records: [{ id: 3, name: 'Alpha current' }] });
  assert.deepEqual(await current, [{ id: 3, label: 'Alpha current' }]);
  assert.equal(runtime.hasCurrentRelationCandidates(name), true);
  parent.value = 30;
  assert.deepEqual(runtime.relationOptionsForField(name, draft.owner_id), [{ id: 7, label: 'Selected' }]);

  const superseded = relationships.queryRelationOptions(name, 'Alpha');
  read.value = false;
  requests[3].response.resolve({ records: [], total: 0 });
  assert.deepEqual(await superseded, []);
  assert.deepEqual(await relationships.queryRelationOptions(name, 'Alpha'), []);
  assert.equal(requests.length, 4);
  runtime.clearRelationRuntime();
  console.log('[professional_relation_lifecycle_model_test] PASS candidate-debounce-and-domain=5');
}

{
  const runtime = useRelationRuntime();
  const company = ref(11);
  const canRead = ref(true);
  const writable = ref(true);
  const recordId = ref(1);
  const badLocator = ref(false);
  const lines = [{ name: 'name', label: 'Supplier name' }, { name: 'vat', label: 'VAT' }];
  const publishColumns = ref(true);
  const readFields = ref(['id', 'display_name', 'name', 'vat']);
  const createMode = ref<'quick' | 'dialog'>('quick');
  const descriptor = () => ({
    name: 'partner_id', type: 'many2one', relation: 'x.partner',
    relationEntry: {
      model: 'x.partner', can_read: canRead.value, can_create: true, create_mode: createMode.value,
      options_limit: 8, options_search_limit: 4, display_field: 'name',
      action_id: 21, menu_id: 11, scene_key: 'entry.partner',
      search_dialog: { columns: publishColumns.value ? lines : undefined, read_fields: readFields.value, order: 'name', limit: 9 },
    },
  });
  const relationContextNode = (widgetId: string, locator: string) => ({
    type: 'field', fieldCode: 'partner_id', widgetId, children: [],
    nativeIdentity: { authoritative: true, kind: 'field', name: 'partner_id', model: 'x.parent',
      viewType: 'form', viewId: 6, nativeLocator: locator },
    fieldInfo: {
      relationContext: { model: 'x.parent', record_id: recordId.value, view_id: 6, field: 'partner_id',
        locator: badLocator.value ? '/form[1]/field[9]' : locator },
    },
  });
  const store = computed(() => {
    const { relationEntry } = descriptor();
    const fieldDescriptor = { fieldCode: 'partner_id', fieldType: 'many2one', label: 'Supplier', relation: 'x.partner', relationEntry };
    return {
      snapshot: {
        pageInfo: { pageId: 'parent-form', model: 'x.parent' }, dataContract: { dataMeta: {} },
        layoutContract: { containerTree: [relationContextNode('first-partner', '/form[1]/field[1]'),
          relationContextNode('second-partner', '/form[1]/field[2]')] },
      },
      widgetsById: new Map([
        ['first-partner', { fieldCode: 'partner_id', fieldDescriptor: { ...fieldDescriptor, relationEntry: {
          ...relationEntry, can_read: true, domain: [['supplier_rank', '=', 0]],
          search_dialog: { columns: [{ name: 'name', label: 'Customer' }], read_fields: ['id', 'name'], order: 'id', limit: 2 },
        } } }],
        ['second-partner', { fieldCode: 'partner_id', fieldDescriptor }],
      ]),
    };
  });
  const requests: Array<{ params: { model: string; offset?: number; need_total?: boolean; domain: unknown[]; fields: string[]; search_term?: string; relation_context?: unknown };
    complete: ReturnType<typeof deferred<{ records: Record<string, unknown>[]; next_offset?: number; total?: number }>> }> = [];
  const selected: Array<[number, string | undefined]> = [];
  const dialogs: Array<{ ownsSelection: () => boolean; occurrenceKey?: string }> = [];
  const relationships = useRecordRelationships({
    ...runtime, ...relationDescriptor, formData: {}, route: { query: {} },
    recordId, v2ContractStore: store, nativeFormLayoutNodes: ref([]),
    fieldType,
    fieldOccurrenceDecision: (_field: string, key: string) => key === 'first-partner' || writable.value ? 'writable' : 'blocked',
    findNativeFieldNodeInTree: () => { throw new Error('Relation search cannot resolve a field by name'); },
    relationModelFromDescriptor: relationDescriptor.relationModel,
    pickContractNavQuery, ApiError: Error, fieldModifierMap: ref({}), onchangeModifiersPatch: ref({}),
    dynamicRelationDomainFromDescriptor: () => [['company_id', '=', company.value]],
    runtimeRelationDomainFromModifiers: () => [],
    openRelationSearchFromRuntime: runtime.openRelationSearch,
    queryRelationOptionsFromRuntime: runtime.queryRelationOptions,
    relationOptionsForFieldFromRuntime: runtime.relationOptionsForField,
    bindRelationQuickCreate: () => true,
    runRelationSearchFromRuntime: runtime.runRelationSearch,
    selectRelationSearchOptionFromRuntime: runtime.selectRelationSearchOption,
    confirmRelationSearchSelectionFromRuntime: runtime.confirmRelationSearchSelection,
    createRelationFromSearchDialogFromRuntime: runtime.createRelationFromSearchDialog,
    setMany2oneOption: (_field: string, option: { id: number }, key?: string) => selected.push([option.id, key]),
    validationErrors: ref([]),
    sanitizeUiErrorMessage: (message: string) => message,
    model: ref('x.parent'),
    relationUiLabel: (_field: unknown, key: string) => key,
    openRelationCreateDialog: (dialog: (typeof dialogs)[number]) => dialogs.push(dialog),
    router: { resolve: () => ({ href: '/p/entry.partner' }) },
    listContractFormRecords: (params: (typeof requests)[number]['params']) => {
      const complete = deferred<{ records: Record<string, unknown>[]; next_offset?: number; total?: number }>();
      requests.push({ params, complete });
      return complete.promise;
    },
  } as never);

  runtime.relationKeywords[relationCandidateKey('partner_id', 'first-partner')] = 'Customer';
  runtime.relationKeywords[relationCandidateKey('partner_id', 'second-partner')] = 'Alpha';
  const stale = relationships.openRelationSearchDialog('partner_id', 'second-partner');
  await Promise.resolve();
  assert.deepEqual(requests[0].params.domain, [['company_id', '=', 11]]);
  assert.deepEqual(requests[0].params.fields, readFields.value);
  assert.deepEqual(requests[0].params.relation_context, {
    model: 'x.parent', record_id: 1, view_id: 6, field: 'partner_id', locator: '/form[1]/field[2]',
  });
  assert.deepEqual(runtime.relationSearchDialog.columns, lines, 'preserve the published labels regardless of language');
  company.value = 12;
  requests[0].complete.resolve({ records: [{ id: 7, name: 'Alpha', vat: 'old' }] });
  await stale;
  assert.deepEqual(runtime.relationSearchDialog.rows, []);
  assert.equal(runtime.relationSearchDialog.scopeChanged, true);

  const current = relationships.runRelationSearch();
  await Promise.resolve();
  requests[1].complete.resolve({ records: [{ id: 8, name: 'Alpha', vat: 'new' }] });
  await current;
  const oldRow = runtime.relationSearchDialog.rows[0];
  runtime.selectRelationSearchRow(oldRow);
  assert.equal(runtime.relationSearchDialog.selectedId, 8);
  company.value = 13;
  relationships.confirmRelationSearchSelection(oldRow);
  await relationships.createRelationFromSearchDialog();
  assert.deepEqual(selected, []);
  assert.deepEqual([runtime.relationSearchDialog.rows, runtime.relationSearchDialog.selectedId, runtime.relationSearchDialog.keyword],
    [[], null, 'Alpha']);
  assert.equal(requests.length, 2, 'changing dependencies does not silently repeat the search or start creation');

  const latest = relationships.runRelationSearch();
  await Promise.resolve();
  requests[2].complete.resolve({ records: [{ id: 9, name: 'Alpha' }] });
  await latest;
  relationships.confirmRelationSearchSelection(runtime.relationSearchDialog.rows[0]);
  assert.deepEqual(selected, [[9, 'second-partner']]);

  const revoked = relationships.openRelationSearchDialog('partner_id', 'second-partner');
  await Promise.resolve();
  canRead.value = false;
  requests[3].complete.resolve({ records: [{ id: 10, name: 'Alpha' }] });
  await revoked;
  runtime.restoreRelationSearchDialog();
  assert.equal(runtime.relationSearchDialog.open, false);
  assert.deepEqual(runtime.relationSearchDialog.rows, []);
  assert.deepEqual(selected, [[9, 'second-partner']]);

  canRead.value = true;
  createMode.value = 'dialog';
  const beforeWindow = Object.getOwnPropertyDescriptor(globalThis, 'window');
  Object.defineProperty(globalThis, 'window', {
    configurable: true,
    value: {
      location: { origin: 'http://app.test' },
      crypto: { getRandomValues: (buffer: Uint8Array) => buffer.fill(29) },
    },
  });
  try {
    const parent = relationships.openRelationSearchDialog('partner_id', 'second-partner');
    await Promise.resolve();
    requests[4].complete.resolve({ records: [] });
    await parent;
    await relationships.createRelationFromSearchDialog();
    assert.equal(dialogs.length, 1);
    assert.equal(dialogs[0].ownsSelection(), true);
    assert.equal(dialogs[0].occurrenceKey, 'second-partner');
    assert.equal(runtime.relationSearchDialog.open, false);
    company.value = 14;
    assert.equal(dialogs[0].ownsSelection(), false);
    runtime.restoreRelationSearchDialog();
    assert.equal(runtime.relationSearchDialog.open, true);
    assert.equal(runtime.relationSearchDialog.scopeChanged, true);
  } finally {
    if (beforeWindow) Object.defineProperty(globalThis, 'window', beforeWindow);
    else Reflect.deleteProperty(globalThis, 'window');
    runtime.closeRelationSearchDialog();
  }
  publishColumns.value = false;
  await relationships.openRelationSearchDialog('partner_id', 'second-partner');
  assert.match(runtime.relationSearchDialog.error, /缺少已声明的列/);
  assert.equal(requests.length, 5, 'a broken column declaration never starts a list request');
  publishColumns.value = true;
  readFields.value = ['id', 'display_name', 'name'];
  await relationships.openRelationSearchDialog('partner_id', 'second-partner');
  assert.match(runtime.relationSearchDialog.error, /读取字段未覆盖/);
  assert.equal(requests.length, 5, 'no request may synthesize an undeclared read field');
  runtime.closeRelationSearchDialog();

  await relationships.openRelationSearchDialog('partner_id');
  await relationships.openRelationSearchDialog('parent_id', 'first-partner');
  await relationships.openRelationSearchDialog('partner_id', 'missing');
  assert.equal(requests.length, 5, 'an absent, mismatched or stale occurrence cannot dispatch');

  const firstOccurrence = relationships.openRelationSearchDialog('partner_id', 'first-partner');
  await Promise.resolve();
  assert.deepEqual(requests[5].params.fields, ['id', 'name']);
  assert.deepEqual(requests[5].params.relation_context, {
    model: 'x.parent', record_id: 1, view_id: 6, field: 'partner_id', locator: '/form[1]/field[1]',
  });
  assert.deepEqual(requests[5].params.domain, [['supplier_rank', '=', 0], ['company_id', '=', 14]]);
  recordId.value = 2;
  requests[5].complete.resolve({ records: [{ id: 11, name: 'Old parent' }] });
  await firstOccurrence;
  assert.deepEqual(runtime.relationSearchDialog.rows, []);
  runtime.closeRelationSearchDialog();

  readFields.value = ['id', 'display_name', 'name', 'vat'];
  const lostOccurrence = relationships.openRelationSearchDialog('partner_id', 'second-partner');
  await Promise.resolve();
  writable.value = false;
  requests[6].complete.resolve({ records: [{ id: 12, name: 'Revoked' }] });
  await lostOccurrence;
  assert.equal(runtime.relationSearchDialog.open, false);
  assert.deepEqual(runtime.relationSearchDialog.rows, []);
  assert.deepEqual(selected, [[9, 'second-partner']]);
  writable.value = true;
  badLocator.value = true;
  await relationships.openRelationSearchDialog('partner_id', 'second-partner');
  assert.match(runtime.relationSearchDialog.error, /上下文与当前字段位置不一致/);
  assert.equal(requests.length, 7, 'native field context from a different occurrence cannot reach api.data/list');
  runtime.closeRelationSearchDialog();
  badLocator.value = false;
  const leftCandidate = relationships.queryRelationOptions('partner_id', 'Customer', 'first-partner');
  const rightCandidate = relationships.queryRelationOptions('partner_id', 'Supplier', 'second-partner');
  const leftKey = relationCandidateKey('partner_id', 'first-partner');
  runtime.scheduleRelationOptions('partner_id', 'Customer', async () => {
    assert.fail('an identical input must share the pending candidate read');
  }, leftKey);
  assert.equal(runtime.relationQueryTimers[leftKey], undefined);
  assert.deepEqual(requests[7].params.relation_context, {
    model: 'x.parent', record_id: 2, view_id: 6, field: 'partner_id', locator: '/form[1]/field[1]',
  });
  assert.deepEqual(requests[8].params.relation_context, {
    model: 'x.parent', record_id: 2, view_id: 6, field: 'partner_id', locator: '/form[1]/field[2]',
  });
  assert.equal(requests[7].params.search_term, 'Customer');
  assert.equal(requests[8].params.search_term, 'Supplier');
  assert.equal(runtime.relationKeyword('partner_id', 'first-partner'), 'Customer');
  assert.equal(runtime.relationKeyword('partner_id', 'second-partner'), 'Supplier');
  requests[8].complete.resolve({ records: [{ id: 13, name: 'Alpha Supplier' }] });
  requests[7].complete.resolve({ records: [{ id: 14, name: 'Alpha Customer' }] });
  await Promise.all([leftCandidate, rightCandidate]);
  assert.deepEqual(relationships.relationOptionsForField('partner_id', 'first-partner'), [{ id: 14, label: 'Alpha Customer' }]);
  assert.deepEqual(relationships.relationOptionsForField('partner_id', 'second-partner'), [{ id: 13, label: 'Alpha Supplier' }]);
  writable.value = false;
  assert.deepEqual(relationships.relationOptionsForField('partner_id', 'second-partner'), []);
  assert.deepEqual(relationships.relationOptionsForField('partner_id', 'first-partner'), [{ id: 14, label: 'Alpha Customer' }]);
  const initialKeywords = deferred<void>();
  const requested: string[][] = [];
  const schedule = (widgetId: string, keyword: string) => {
    runtime.scheduleRelationOptions('partner_id', keyword, async (query) => {
      requested.push([widgetId, query]);
      if (requested.length === 2) initialKeywords.resolve();
    }, relationCandidateKey('partner_id', widgetId));
  };
  schedule('first-partner', 'new customer');
  schedule('second-partner', '');
  await initialKeywords.promise;
  assert.deepEqual(requested, [['first-partner', 'new customer'], ['second-partner', '']]);
  assert.equal(runtime.relationKeyword('partner_id', 'first-partner'), 'new customer');
  runtime.clearRelationFieldCandidates('partner_id');
  assert.equal(runtime.relationKeyword('partner_id', 'first-partner'), '');
  assert.deepEqual(relationships.relationOptionsForField('partner_id', 'first-partner'), []);
  const failed = relationships.queryRelationOptions('partner_id', 'Customer', 'first-partner');
  assert.equal(runtime.relationCandidateStatus('partner_id', 'first-partner'), 'loading');
  requests[9].complete.reject(new Error('temporary read failure'));
  assert.deepEqual(await failed, []);
  assert.equal(runtime.relationCandidateStatus('partner_id', 'first-partner'), 'failed');
  schedule('first-partner', 'Customer');
  assert.ok(runtime.relationQueryTimers[leftKey], 'the same input can be retried after a failed read');
  runtime.clearRelationFieldCandidates('partner_id');
  const firstPage = relationships.openRelationSearchDialog('partner_id', 'first-partner');
  await Promise.resolve();
  const initial = requests[10];
  assert.equal(initial.params.need_total, true);
  assert.equal(initial.params.offset, 0);
  initial.complete.resolve({ records: [{ id: 11, name: '甲' }, { id: 12, name: '乙' }], total: 3, next_offset: 2 });
  await firstPage;
  assert.equal(runtime.relationSearchDialog.result?.page?.next, 2);
  runtime.selectRelationSearchRow({ id: 12 });
  const secondPage = relationships.runRelationSearch(2);
  assert.equal(runtime.relationSearchDialog.selectedId, null);
  assert.deepEqual(requests[11].params, { ...initial.params, offset: 2 });
  requests[11].complete.resolve({ records: [{ id: 13, name: '丙' }], total: 3, next_offset: 3 });
  await secondPage;
  assert.deepEqual(runtime.relationSearchDialog.result?.page, { offset: 2, total: 3, previous: 0, next: undefined });
  relationships.confirmRelationSearchSelection(runtime.relationSearchDialog.rows[0]);
  assert.deepEqual(selected.at(-1), [13, 'first-partner']);
  console.log('[professional_relation_lifecycle_model_test] PASS inline-candidate-occurrence-and-context=5');
  console.log('[professional_relation_lifecycle_model_test] PASS modal-candidate-scope=11');
}

type Option = { id: number; label: string };
const scope = effectScope();
const guarded = scope.run(() => useRelationRuntime())!;
const issue = (pending: ReturnType<typeof deferred<Option[]>>, keyword = '') => guarded.queryRelationOptions({
  fieldName: 'owner_id', relation: 'x.owner', keyword, canRead: true,
  currentValue: null, fetchOptions: () => pending.promise,
  isDeniedError: () => true,
});
const oldRows = deferred<Option[]>();
const oldQuery = issue(oldRows);
const contractRead = deferred<never>();
const lifecycle = useRecordPageLifecycle({
  clearRelationRuntime: guarded.clearRelationRuntime,
  formRouteIdentity: () => 'record-b', renderErrorMessage: ref(''), loadError: {}, recordMissing: ref(false),
  applyPageStatusEvent: () => {}, validationErrors: ref([]), validationFieldErrors: ref({}), showOne2manyErrors: ref(false),
  contract: ref(null), v2ContractStore: ref(null), v2ContractDecodeError: ref(''), renderProfile: ref('edit'),
  model: ref('x.document'), actionId: ref(0), recordId: ref(2), menuId: ref(0),
  requestedSurface: ref(''), requestedSourceMode: ref(''), route: { query: {} },
  buildRouteContractContext: () => ({}), toPositiveInt: () => 0,
  loadModelContractV2: () => contractRead.promise, ApiError: class extends Error {}, ContractAccessPolicyError: class extends Error {},
});
const reload = lifecycle.reload();
oldRows.resolve([{ id: 1, label: 'Old record' }]);
equal(await oldQuery, [], 'actual reload invalidates pending query without a replacement query');
equal(guarded.relationOptions.value, {}, 'old success cannot refill reset options');
contractRead.reject(new Error('controlled load failure after invalidation'));
await reload;

const staleDenied = deferred<Option[]>();
const oldDeniedQuery = issue(staleDenied, 'old');
const currentRows = deferred<Option[]>();
const currentQuery = issue(currentRows, 'new');
currentRows.resolve([{ id: 2, label: 'Current' }]);
await currentQuery;
staleDenied.reject(new Error('old 403'));
await oldDeniedQuery;
equal(guarded.deniedRelationModels.has('x.owner'), false, 'stale 403 cannot deny current context');
guarded.invalidateRelationRequests();
equal(guarded.relationOptions.value.owner_id, [{ id: 2, label: 'Current' }], 'deactivation preserves settled labels');

const requestedReadFields: string[][] = [];
const requestedReadContexts: Record<string, unknown>[] = [];
const reads: Array<ReturnType<typeof deferred<{ records: Array<Record<string, unknown>> }>>> = [];
const formData = reactive({ owner_id: [2] });
const rows = ref([{ id: 4, key: 'row-4', isNew: false, removed: false }]);
const mergedChildren: unknown[] = [];
let childReadAuthority: { canRead: boolean } | undefined = { canRead: true };
const store = ref({
  widgetsByFieldCode: new Map([
    ['owner_id', { fieldDescriptor: { fieldCode: 'owner_id', fieldType: 'many2one', relation: 'x.owner' } }],
    ['line_ids', { fieldDescriptor: { fieldCode: 'line_ids', fieldType: 'one2many', relation: 'x.line' } }],
  ]),
  snapshot: { dataContract: { dataMeta: { sourceContext: { context: { company_id: 8, allowed_company_ids: [8] } } } } },
});
class Denied extends Error { status = 403; reasonCode = 'PERMISSION_DENIED'; }
const childInitializationRequests: Array<Record<string, unknown>> = [];
let childInitializationSideEffects: Record<string, unknown> = {};
let childInitializationPatch: Record<string, unknown> = { name: 'Native name', internal_note: 'Native computed' };
const hiddenInputs: Array<Record<string, unknown>> = [];
let hiddenInverseTree = false;
const fields = scope.run(() => useRecordRelationshipFields({
  ...guarded, formData, v2ContractStore: store,
  fetchCreateDefaults: async () => ({ record: { name: 'Default name' } }),
  initializeChild: async (request: unknown) => { assert(request && typeof request === 'object' && !Array.isArray(request)); childInitializationRequests.push(request as Record<string, unknown>); return { patch: childInitializationPatch, ...childInitializationSideEffects }; },
  one2manySubviewPolicies: () => ({}), one2manyCanCreateFromPolicies: () => true,
  relationFieldDescriptors: ref({ 'x.line': { name: { type: 'char' }, internal_note: { type: 'char' } } }),

  fieldType: (descriptor: { type: string }) => descriptor.type,
  relationModel: (name: string) => name === 'line_ids' ? 'x.line' : 'x.owner',
  relationEntry: (descriptor: { name: string }) => descriptor.name === 'line_ids' ? childReadAuthority : { canRead: true },
  normalizeRelationIds: (value: unknown) => Array.isArray(value) ? value.map(Number) : [],
  relationReadFields: relationDescriptor.relationReadFields,
  readContractFormRecord: (request: { fields: string[]; context: Record<string, unknown> }) => {
    requestedReadFields.push(request.fields);
    requestedReadContexts.push(request.context);
    const read = deferred<{ records: Array<Record<string, unknown>> }>();
    reads.push(read);
    return read.promise;
  },
  relationOptionsFromRecords: relationDescriptor.relationOptionsFromRecords,
  ensureOne2manyRows: () => rows.value, one2manyFieldRows: () => rows.value,
  mergeHydratedOne2manyRecords: (_name: string, records: unknown) => mergedChildren.push(records),
  nativeFormLayoutNodes: ref([]), findNativeFieldNodeInTree: () => null,
  nativeFieldSubviewFromTree: () => null,
  selectOne2manySubview: () => ({
    fields: { name: { type: 'char' }, internal_note: { type: 'char' }, document_id: { type: 'many2one', relation: 'x.parent', relationEntry: { canRead: false } } },
    tree: {
      columns: ['name'],
      ...(hiddenInverseTree ? {
        columns_schema: [{ name: 'name', type: 'char' }, { name: 'document_id', type: 'many2one' }],
        column_occurrences: [
          { name: 'name', field_type: 'char' },
          { name: 'document_id', field_type: 'many2one', modifiers: { invisible: true } },
        ],
      } : {}),
    },
    form: { layout: [{ type: 'field', name: 'internal_note', fieldInfo: { type: 'char' } }, ...hiddenInputs] },
  }),
  one2manyColumnsFromSubview: () => [{ name: 'name' }], isWritableFieldVisible: () => true,
}))!;
const firstOwnerDescriptor = fields.effectiveFieldDescriptor('owner_id');
assert.equal(fields.effectiveFieldDescriptor('owner_id'), firstOwnerDescriptor,
  'repeated cell metadata reads reuse the same contract projection');
store.value.widgetsByFieldCode.get('owner_id')!.fieldDescriptor.relation = 'x.replacement';
assert.equal(fields.effectiveFieldDescriptor('owner_id')?.relation, 'x.replacement',
  'in-place reactive contract edits invalidate the projection');
assert.notEqual(fields.effectiveFieldDescriptor('owner_id'), firstOwnerDescriptor);
store.value = { ...store.value, widgetsByFieldCode: new Map([
  ...store.value.widgetsByFieldCode,
  ['owner_id', { fieldDescriptor: { fieldCode: 'owner_id', fieldType: 'many2one', relation: 'x.owner' } }],
]) };
assert.equal(fields.effectiveFieldDescriptor('owner_id')?.relation, 'x.owner',
  'a replacement contract cannot retain the previous company or role metadata');
const initializedValues = await fields.loadOne2manyCreateDefaults('line_ids', {
  model: 'x.parent', res_id: null, view_id: 17, values: { owner_id: 2 },
});
equal(initializedValues.values, { name: 'Native name', internal_note: 'Native computed' }, 'loader consumes computed native values before returning');
equal(initializedValues.modifiersPatch, {}, 'plain child initialization has no modifier overlay');
equal(initializedValues.warnings, [], 'plain child initialization has no warnings');
equal(childInitializationRequests[0].model, 'x.parent', 'parent model remains request authority');
equal(childInitializationRequests[0].view_id, 17, 'selected parent view is preserved');
equal(childInitializationRequests[0].child_initialization,
  { field: 'line_ids', fields: ['name', 'internal_note'], values: { name: 'Default name' } }, 'only declared child fields and authoritative defaults initialize');
childInitializationPatch = { unexpected: 'Not declared' };
await assert.rejects(fields.loadOne2manyCreateDefaults('line_ids', { model: 'x.parent', res_id: null, values: {} }), /返回字段与声明不一致/);
childInitializationPatch = { name: 'Native name' };
childInitializationSideEffects = {
  warnings: [{ message: 'Native warning', reason_code: 'VALIDATION_ERROR' }],
  modifiers_patch: { name: { readonly: true, invisible: false } },
};
const childInteraction = await fields.loadOne2manyCreateDefaults('line_ids', { model: 'x.parent', res_id: null, values: {} });
equal(childInteraction.values, {name:'Native name'}, 'child initialization returns its declared patch');
equal(childInteraction.modifiersPatch, {name:{readonly:true,invisible:false}}, 'child initialization modifier patch reaches the row runtime');
equal(childInteraction.warnings, [{message:'Native warning',reason_code:'VALIDATION_ERROR'}], 'child initialization warnings reach the row runtime');
childInitializationSideEffects = { line_patches: [{ field: 'nested' }] };
await assert.rejects(fields.loadOne2manyCreateDefaults('line_ids', { model: 'x.parent', res_id: null, values: {} }), /嵌套明细补丁/);
childInitializationSideEffects = {};
const rowChangeResult = await fields.loadOne2manyRowChange('line_ids', { id: 4, values: { name: 'Edited' }, changed: ['name'] },
  { model: 'x.parent', res_id: 9, view_id: 17, values: { owner_id: 2 } });
equal(rowChangeResult.values, {name:'Native name'}, 'child edit consumes native result');
equal(rowChangeResult.modifiersPatch, {}, 'plain child edit has no modifier overlay');
equal(rowChangeResult.warnings, [], 'plain child edit has no warnings');
const childEditRequest=childInitializationRequests.at(-1)!;
equal(childEditRequest.child_onchange, {field:'line_ids',fields:['name','internal_note'],values:{name:'Edited'},changed_fields:['name'],record_id:4}, 'child edit uses explicit owned identity and changed fields');
equal(childEditRequest.view_id,17,'child edit retains selected parent view');
equal(childEditRequest.context, {company_id:8,allowed_company_ids:[8]}, 'child edit retains authoritative company context');
hiddenInputs.push({ type: 'field', name: 'owner_id', fieldInfo: { type: 'many2one', relation: 'x.owner' } });
const parentInput = { model: 'x.parent', res_id: 9, values: {} };
for (const [wire, expected] of [[[7, 'Label'], 7], [7, 7], [false, false]] as const) {
  const values = { name: 'Edited', owner_id: wire };
  await fields.loadOne2manyRowChange('line_ids', { id: 0, values, changed: ['name'] }, parentInput);
  const block = childInitializationRequests.at(-1)!.child_onchange as { values: unknown };
  equal(block.values, { name: 'Edited', owner_id: expected }, 'onchange consumes relation identity, including hidden data fields');
  equal(values.owner_id, wire, 'draft retains relation label');
}
await assert.rejects(fields.loadOne2manyRowChange('line_ids',
  { id: 0, values: { owner_id: ['7', 'Invalid'] }, changed: ['owner_id'] }, parentInput), /记录身份/);
hiddenInputs.length = 0;
const childRelationDescriptor = store.value.widgetsByFieldCode.get('line_ids')!.fieldDescriptor;
Object.assign(childRelationDescriptor, { relationField: 'document_id' });
hiddenInverseTree = true;
hiddenInputs.push({ type: 'field', name: 'owner_id', fieldInfo: { type: 'many2one', relation: 'x.owner' } });
const newParent = { model: 'x.parent', res_id: null, view_id: 17, values: { name: 'Draft', line_ids: [] } };
await fields.loadOne2manyCreateDefaults('line_ids', newParent);
const firstRowRequest = childInitializationRequests.at(-1)!;
equal(firstRowRequest.child_initialization,
  { field: 'line_ids', fields: ['name', 'internal_note', 'owner_id'], values: { name: 'Default name' } },
  'first child initialization leaves the declared inverse to the native parent binding');
equal(firstRowRequest.changed_fields, [], 'parent field changes remain empty during child initialization');
equal(firstRowRequest.values, newParent.values, 'parent draft and empty child relation reach native initialization');
const hydratedChild = { name: 'Edited', document_id: [9, 'Parent'], owner_id: [7, 'Owner'] };
await fields.loadOne2manyRowChange('line_ids', { id: 4, values: hydratedChild, changed: ['name'] }, parentInput);
equal(childInitializationRequests.at(-1)!.child_onchange,
  { field: 'line_ids', fields: ['name', 'internal_note', 'owner_id'],
    values: { name: 'Edited', owner_id: 7 }, changed_fields: ['name'], record_id: 4 },
  'existing child onchange omits its hydrated inverse while retaining other declared relation values');
equal(hydratedChild.document_id, [9, 'Parent'], 'excluding the inverse does not mutate the hydrated row');
Reflect.deleteProperty(childRelationDescriptor, 'relationField');
hiddenInverseTree = false;
console.log('[child-onchange-native-inverse] PASS first draft and existing row');
hiddenInputs.length = 0;
childInitializationSideEffects={warnings:[{message:'Native warning'}],modifiers_patch:{name:{readonly:true}}};
const changedInteraction = await fields.loadOne2manyRowChange('line_ids',{id:0,values:{name:'Edited'},changed:['name']},
 {model:'x.parent',res_id:null,values:{}});
equal(changedInteraction.values, {name:'Native name'}, 'child edit returns declared patch through structured interaction');
equal(changedInteraction.modifiersPatch, {name:{readonly:true}}, 'child edit modifiers reach the row runtime');
equal(changedInteraction.warnings, [{message:'Native warning'}], 'child edit warnings reach the row runtime');
childInitializationSideEffects={line_patches:[{field:'nested'}]};
await assert.rejects(fields.loadOne2manyRowChange('line_ids',{id:0,values:{name:'Edited'},changed:['name']},
 {model:'x.parent',res_id:null,values:{}}),/嵌套明细补丁/);
childInitializationSideEffects={};

guarded.clearRelationRuntime();
const labelOld = fields.hydrateSelectedRelationOptions();
equal(reads.length, 1, 'canonical relation descriptor initiates a selected-label read');
guarded.clearRelationRuntime();
reads.at(-1)!.resolve({ records: [{ id: 2, display_name: 'Stale label' }] });
await labelOld;
equal(guarded.relationOptions.value, {}, 'selected labels cannot merge across reload');
const changedSelection = fields.hydrateSelectedRelationOptions();
formData.owner_id = [3];
reads.at(-1)!.resolve({ records: [{ id: 2, display_name: 'Previous selection' }] });
await changedSelection;
equal(guarded.relationOptions.value, {}, 'selection changes invalidate label publication');
const changedContext = fields.hydrateSelectedRelationOptions();
store.value.snapshot.dataContract.dataMeta.sourceContext.context.company_id = 9;
reads.at(-1)!.reject(new Denied());
await changedContext;
equal(guarded.deniedRelationModels.has('x.owner'), false, 'hydration old-context 403 cannot poison deny cache');
const nestedContext = fields.hydrateSelectedRelationOptions();
store.value.snapshot.dataContract.dataMeta.sourceContext.context.allowed_company_ids.push(9);
equal(requestedReadContexts.at(-1)?.allowed_company_ids, [8], 'request context owns its nested snapshot');
reads.at(-1)!.resolve({ records: [{ id: 3, display_name: 'Old nested context' }] });
await nestedContext;
equal(guarded.relationOptions.value, {}, 'nested context mutation cannot change the captured identity');
const freshLabels = fields.hydrateSelectedRelationOptions();
reads.at(-1)!.resolve({ records: [{ id: 3, display_name: 'Current owner' }, { id: 9, display_name: 'Unrequested owner' }] });
await freshLabels;
equal(guarded.relationOptions.value.owner_id, [{ id: 3, label: 'Current owner' }], 'only requested selected identities can publish');

guarded.clearRelationRuntime();
const replacedContractLabels = fields.hydrateSelectedRelationOptions();
store.value = { ...store.value };
reads.at(-1)!.resolve({ records: [{ id: 3, display_name: 'Old contract' }] });
await replacedContractLabels;
equal(guarded.relationOptions.value, {}, 'a contract replacement retires the previous projection even when IDs and context match');

const selectedWhileEditing = fields.hydrateSelectedRelationOptions();
guarded.upsertRelationOption('owner_id', { id: 3, label: 'Latest selection' });
reads.at(-1)!.resolve({ records: [{ id: 3, display_name: 'Earlier label read' }] });
await selectedWhileEditing;
equal(guarded.relationOptions.value.owner_id, [{ id: 3, label: 'Latest selection' }], 'a label read fills missing labels and keeps a label acquired since dispatch');

guarded.clearRelationRuntime();
const deniedSelected = fields.hydrateSelectedRelationOptions();
reads.at(-1)!.reject(new Denied());
await deniedSelected;
equal(guarded.deniedRelationModels.has('x.owner'), false, 'a selected record denial cannot suppress other records of the model');
guarded.deniedRelationModels.add('x.owner');
const selectedAfterCandidateDenial = fields.hydrateSelectedRelationOptions();
reads.at(-1)!.resolve({ records: [{ id: 3, display_name: 'Selected record still readable' }] });
await selectedAfterCandidateDenial;
equal(guarded.relationOptions.value.owner_id, [{ id: 3, label: 'Selected record still readable' }], 'candidate denial cannot veto a selected projection');

const beforeReadonlyLabels = reads.length;
await fields.hydrateSelectedRelationOptions({ readonlyColorOnly: true });
equal(reads.length, beforeReadonlyLabels, 'a readonly view without an inline color table skips label hydration');
const coloredDescriptor = store.value.widgetsByFieldCode.get('owner_id')!.fieldDescriptor;
const originalColoredDescriptor = { ...coloredDescriptor };
Object.assign(coloredDescriptor, {
  fieldType: 'many2many',
  relationEntry: { can_read: true },
  subview: { readonlyColorTree: {
    colorField: 'color', colorLocator: '/form[1]/field[1]/tree[1]/field[2]',
    nameLabel: '名称', colorLabel: '颜色', colorFirst: false,
  } },
});
const readonlyColor = fields.hydrateSelectedRelationOptions({ readonlyColorOnly: true });
equal(requestedReadFields.at(-1), ['id', 'display_name', 'color'], 'readonly table hydrates the declared color, even for a cached label');
reads.at(-1)!.resolve({ records: [{ id: 3, display_name: 'Current color', color: 0 }] });
await readonlyColor;
equal(guarded.relationOptions.value.owner_id, [{ id: 3, label: 'Current color', color: 0 }], 'color zero is published as a declared color value');
store.value.widgetsByFieldCode.set('owner_id', { fieldDescriptor: originalColoredDescriptor });
guarded.clearRelationRuntime();

const beforeDeniedChild = reads.length;
childReadAuthority = undefined;
await fields.hydrateOne2manyRows('line_ids');
childReadAuthority = { canRead: false };
await fields.hydrateOne2manyRows('line_ids');
equal(reads.length, beforeDeniedChild, 'child hydration needs explicit permission');
equal(guarded.deniedRelationModels.has('x.line'), false, 'one field cannot deny the entire relation model');
childReadAuthority = { canRead: true };

const childrenOld = fields.hydrateVisibleOne2manyRows();
const childOldRead = reads.at(-1)!;
equal(requestedReadFields.at(-1), ['id', 'display_name', 'name', 'internal_note'], 'actual read includes declared form-only field');
guarded.clearRelationRuntime();
equal(fields.isOne2manyHydrating('line_ids'), false, 'reset clears cancelled loading');
const childrenNew = fields.hydrateVisibleOne2manyRows();
const childNewRead = reads.at(-1)!;
childOldRead.resolve({ records: [{ id: 4, name: 'Old child' }] });
await childrenOld;
equal(mergedChildren.length, 0, 'old child data cannot merge');
equal(fields.isOne2manyHydrating('line_ids'), true, 'old finally cannot end new hydration');
childNewRead.resolve({ records: [{ id: 4, name: 'Current child' }] });
await childrenNew;
equal(mergedChildren, [[{ id: 4, name: 'Current child' }]], 'current child hydration merges once');
equal(fields.isOne2manyHydrating('line_ids'), false, 'current finally settles loading');
const changedRows = fields.hydrateOne2manyRows('line_ids');
rows.value = [{ id: 5, key: 'row-5', isNew: false, removed: false }];
reads.at(-1)!.resolve({ records: [{ id: 4, name: 'Removed child' }] });
await changedRows;
equal(mergedChildren.length, 1, 'removed child identities cannot merge');

rows.value = [
  { id: 4, key: 'row-4', isNew: false, removed: false },
  { id: 5, key: 'row-5', isNew: false, removed: false },
];
const partialChildren = fields.hydrateOne2manyRows('line_ids');
rows.value = [
  { id: 4, key: 'replacement-row-4', isNew: false, removed: false },
  { id: 5, key: 'row-5', isNew: false, removed: false },
  { id: 6, key: 'row-6', isNew: false, removed: false },
];
reads.at(-1)!.resolve({ records: [
  { id: 4, name: 'Replaced row' }, { id: 5, name: 'Still current' }, { id: 6, name: 'Unrequested row' },
] });
await partialChildren;
equal(mergedChildren.at(-1), [{ id: 5, name: 'Still current' }], 'row changes preserve the owned sibling and exclude replacement and unrequested rows');

const revokedChild = fields.hydrateOne2manyRows('line_ids');
childReadAuthority = { canRead: false };
reads.at(-1)!.resolve({ records: [{ id: 5, name: 'Formerly readable' }] });
await revokedChild;
equal(mergedChildren.length, 2, 'permission revoked during hydration prevents publication');
childReadAuthority = { canRead: true };
console.log('[relation-hydration-ownership] PASS checks=8');

const auxiliaryReads: Array<ReturnType<typeof deferred<void>>> = [];
const retainedActive = ref(true);
let auxiliaryChildren = 0;
const retainedLifecycle = useRecordPageLifecycle({
  isComponentActive: retainedActive, renderProfile: ref('edit'), status: ref('ok'),
  formRouteIdentity: () => 'retained', retainedRouteIdentity: ref('retained'),
  hydrateSelectedRelationOptions: () => { const read = deferred<void>(); auxiliaryReads.push(read); return read.promise; },
  hydrateVisibleOne2manyRows: async () => { auxiliaryChildren += 1; },
});
const oldAuxiliary = retainedLifecycle.preloadFormAuxiliaryData(0);
equal(auxiliaryChildren, 1, 'child hydration starts even while selected labels are pending');
retainedActive.value = false;
guarded.invalidateRelationRequests();
retainedActive.value = true;
retainedLifecycle.ensureFormInitialReload();
equal(auxiliaryReads.length, 2, 'retained activation resumes auxiliary reads without resetting its draft');
equal(auxiliaryChildren, 2, 'retained activation resumes child hydration immediately');
auxiliaryReads[0].resolve();
await oldAuxiliary;
equal(auxiliaryChildren, 2, 'old selected labels cannot start new child work');
auxiliaryReads[1].resolve();
await Promise.resolve();
equal(auxiliaryChildren, 2, 'settled labels do not trigger another child read');

guarded.clearRelationRuntime();
const deniedCurrent = deferred<Option[]>();
const deniedCurrentQuery = issue(deniedCurrent);
deniedCurrent.reject(new Error('current 403'));
await deniedCurrentQuery;
equal(guarded.deniedRelationModels.has('x.owner'), true, 'current authority denial is retained');
guarded.clearRelationRuntime();
const disposeRows = deferred<Option[]>();
const disposeQuery = issue(disposeRows);
const disposeLabels = fields.hydrateSelectedRelationOptions();
const disposeRead = reads.at(-1)!;
let timerCalls = 0;
guarded.relationQueryTimers.owner_id = setTimeout(() => { timerCalls += 1; }, 0);
scope.stop();
disposeRows.resolve([{ id: 9, label: 'Disposed' }]);
disposeRead.reject(new Denied());
equal(await disposeQuery, [], 'disposed query returns no publishable result');
await disposeLabels;
await new Promise(resolve => setTimeout(resolve, 5));
equal([timerCalls, guarded.deniedRelationModels.size, guarded.relationOptions.value], [0, 0, {}], 'dispose cancels timers and suppresses hydration errors');
const pageSource = fs.readFileSync('frontend/apps/web/src/pages/ContractFormPage.vue', 'utf8');
assert.match(pageSource, /isComponentActive\.value\], \(\) => \{\s*invalidateRelationRequests\(\);\s*\}, \{ flush: 'sync' \}/);
assert.match(pageSource, /watch\(\[onchangeSurfaceIdentity, \(\) => formContractStore\.value\.loaded\], \(\[surface\]\) => \{\s*invalidateOne2manyRequests\(\);\s*recordFormStateRuntime\.adoptOnchangeSurface\(surface\);\s*\}, \{ immediate: true, flush: 'sync' \}/);
lifetimeChecks += 1;
console.log(`[professional_relation_lifecycle_model_test] PASS shared-record-lifetime=${lifetimeChecks}`);

// Empty results stay empty. A response that arrives after a new query cannot replace it.
{
  const superseded = useRelationRuntime();
  const keywords: string[] = [];
  const pendingRows: Array<(rows: Array<{ id: number; label: string }>) => void> = [];
  const query = (keyword: string) => superseded.queryRelationOptions({
    fieldName: 'partner_id', keyword, relation: 'res.partner', canRead: true,
    currentValue: null,
    fetchOptions: (search: string) => {
      keywords.push(search);
      return new Promise<Array<{ id: number; label: string }>>((resolve) => { pendingRows.push(resolve); });
    },
    isDeniedError: () => false,
  });
  const noMatch = query('zzz-no-match');
  pendingRows[0]([]);
  assert.deepEqual(await noMatch, []);
  assert.deepEqual(keywords, ['zzz-no-match'], 'empty results do not start an empty-keyword request');
  const stale = query('late');
  const emptyKeyword = query('');
  assert.deepEqual(keywords, ['zzz-no-match', 'late', '']);
  pendingRows[2]([{ id: 5, label: 'Unfiltered record' }]);
  await emptyKeyword;
  pendingRows[1]([{ id: 8, label: 'Stale record' }]);
  assert.deepEqual(await stale, []);
  assert.deepEqual(keywords, ['zzz-no-match', 'late', '']);
  assert.deepEqual(superseded.relationOptions.value.partner_id, [{ id: 5, label: 'Unfiltered record' }]);
  console.log('[professional_relation_lifecycle_model_test] PASS empty-candidate-and-explicit-reset=2');
}

{
  const runtime = useRelationRuntime();
  const name = 'tag_ids';
  const widgetId = 'field.tag_ids';
  const key = relationCandidateKey(name, widgetId);
  const query = (keyword: string, rows: Promise<Option[]>) => runtime.queryRelationOptions({
    fieldName: name, candidateKey: key, keyword, relation: 'project.tags', canRead: true,
    currentValue: [], optionsLimit: 6, optionsSearchLimit: 12,
    fetchOptions: () => rows, isDeniedError: error => error === 'denied',
  });
  await query('王', Promise.reject('denied'));
  assert.equal(runtime.relationCandidateStatus(name, widgetId), 'denied');
  await query('陈', Promise.resolve([]));
  assert.equal(runtime.relationCandidateStatus(name, widgetId), 'empty');
  await query('', Promise.resolve([{ id: 1, label: 'Initial' }]));
  assert.equal(runtime.relationCandidateStatus(name, widgetId), 'ready');
  runtime.closeRelationCandidatePanel(name, widgetId);
  assert.deepEqual(runtime.relationOptionsForField(name, [], key), [{ id: 1, label: 'Initial' }]);
  const pending = deferred<Option[]>();
  const search = query('new tag', pending.promise);
  runtime.closeRelationCandidatePanel(name, widgetId);
  pending.resolve([{ id: 2, label: 'Late result' }]);
  assert.deepEqual(await search, []);
  assert.deepEqual(runtime.relationOptionsForField(name, [], key), []);
  assert.equal(runtime.relationKeyword(name, widgetId), '');
  console.log('[professional_relation_lifecycle_model_test] PASS close-candidate-panel=2');
}

// Vue flushes queued rendering before an async loadRecord caller resumes.
// ID-only rows must already be marked loading in that first render.
{
  const loadedRows = ref<number[]>([]), childLoading = ref(false);
  const observations: boolean[] = [];
  const stop = watch(loadedRows, rows => { if (rows.length) observations.push(childLoading.value); });
  const formData = reactive<Record<string, unknown>>({});
  const noOp = () => {};
  const recordLoader = useRecordPageLifecycle({
    recordVersionPolicy: () => null, formDataFieldNames: () => ['line_ids'],
    recordWriteBaseline: ref(null), closeNativeChatterComposer: noOp, clearNativeChatterForRecordLoad: noOp,
    nativeChatterAutoLoadKey: ref(''), clearNativeAttachmentError: noOp,
    recordId: ref(42), formData, relationKeywords: {}, relationOptions: ref({}),
    clearOne2manyRows: noOp, onchangeModifiersPatch: ref({}), onchangeWarnings: ref([]), onchangeLinePatches: ref([]),
    changedFieldSet: new Set(), dirtyFieldSet: new Set(), resetPendingInlineRelationCreates: noOp,
    resetOnchange: noOp, renderProfile: ref('readonly'), v2ContractStore: ref(null),
    model: ref('x.document'),
    readContractFormRecord: async () => ({ records: [{ id: 42, line_ids: [7], display_name: 'Existing' }] }),
    recordMissing: ref(false), originalValues: ref({}), nativeLayoutVisibilityRevision: ref(0),
    applyIncomingFormFieldValue: ({fieldName, incoming}: {fieldName: string; incoming: unknown}) => {
      formData[fieldName] = incoming;
      if (fieldName === 'line_ids') loadedRows.value = incoming as number[];
    },
    prepareVisibleOne2manyHydration: () => { childLoading.value = true; },
    snapshotOriginalFormValues: () => ({}),
  });
  await recordLoader.loadRecord();
  await nextTick();
  assert.deepEqual(observations, [true], 'first Vue render must not evaluate ID-only persisted child rows');
  stop();
}
console.log('persisted child loading: first Vue flush is protected');

assert.deepEqual(
  mergeUploadedAttachmentIds([10, 101], [102]),
  [10, 101, 102],
  'one completed attachment batch cannot replace another concurrent batch',
);
assert.deepEqual(
  mergeUploadedAttachmentIds([10], [101]),
  [10, 101],
  'an attachment removed during upload is not resurrected from a stale snapshot',
);
assert.deepEqual(
  mergeUploadedAttachmentIds([10, 101], [101, 102, 102]),
  [10, 101, 102],
  'attachment merge remains deterministic and duplicate-free',
);
console.log('[attachment_relation_merge_test] PASS cases=3');

const viewerLease = createAttachmentViewerRequestLease();
const viewerA = viewerLease.begin();
const viewerB = viewerLease.begin();
assert.equal(viewerLease.owns(viewerA), false, 'an older viewer response is stale after a newer open');
assert.equal(viewerLease.owns(viewerB), true, 'the latest viewer response owns the dialog');
viewerLease.invalidate();
assert.equal(viewerLease.owns(viewerB), false, 'closing invalidates the in-flight viewer response');
console.log('[attachment_viewer_request_lease_test] PASS cases=3');

// A collection success that lost its route/generation lease cannot publish
// records, status or trace data. The unused scope probes must not run at all.
{
  const records = ref<Array<Record<string, unknown>>>([{ id: 99, name: 'newer result' }]);
  const status = ref<'idle' | 'loading' | 'ok' | 'empty' | 'error'>('loading');
  const traceId = ref('newer-trace');
  const lastTraceId = ref('newer-trace');
  let scopeProbeCalls = 0;
  const success = useActionViewLoadSuccessRuntime();
  await success.applyLoadSuccess({
    loadGeneration: 2,
    isLoadCurrent: () => false,
    result: { data: { records: [{ id: 1, name: 'stale result' }] }, meta: {} },
    contractColumns: ['name'],
    baseDomain: [],
    requestContext: {},
    requestContextRaw: '',
    startedAt: Date.now(),
    routeQueryMap: {},
    routeGroupValueRaw: '',
    activeGroupByField: '',
    searchTerm: '',
    sortLabel: '',
    pageMode: 'list',
    hasActiveField: true,
    activeField: 'active',
    resolvedModel: 'x.document',
    resolveEffectiveFilterDomainRaw: () => '',
    pageText: (_key: string, fallback: string) => fallback,
    fetchScopedTotal: async () => { scopeProbeCalls += 1; return 10; },
    fetchCollectionScopeMetrics: async () => { scopeProbeCalls += 1; return []; },
    restartLoadWithRouteSync: async () => {},
    syncRouteListState: () => {},
    normalizeGroupedRouteState: () => {},
    hydrateGroupedRowsByOffset: () => {},
    deriveListStatus: () => 'ok',
    readTotalFromListResult: () => 1,
    buildGroupKey: () => '',
    normalizeGroupPageOffset: () => 0,
    resolveActionViewGroupPagingState: () => ({
      resultData: { records: [{ id: 1 }] }, groupPaging: {}, effectiveGroupOffset: 0, responseGroupFingerprint: '',
    }),
    resolveGroupPagingIdentityApplyState: () => ({
      groupWindowOffset: 0, groupWindowId: '', groupQueryFingerprint: '', groupWindowDigest: '', groupWindowIdentityKey: '',
    }),
    resolveActionViewRouteSnapshot: () => ({}),
    resolveLoadGroupRouteSyncPlan: () => ({}),
    resolveLoadRouteResetApplyState: () => ({
      shouldReset: false, groupWindowOffset: 0, groupPageOffsets: {}, collapsedGroupKeys: [],
    }),
    resolveLoadGroupRouteSyncPatch: () => ({}),
    resolveLoadRouteSyncApplyState: () => ({ shouldSync: false }),
    resolveLoadListTotalApplyState: () => ({ listTotalCount: 1 }),
    resolveLoadSuccessCollectionScopeApplyState: async () => {
      scopeProbeCalls += 1;
      return {};
    },
    resolveCollectionScopeApplyState: () => ({ collectionScopeTotals: {}, collectionScopeMetrics: [] }),
    resolveLoadSuccessRecordsState: () => [{ id: 1, name: 'stale result' }],
    resolveLoadGroupSummaryApplyState: () => ({ groupSummaryItems: [] }),
    resolveLoadSuccessGroupSummaryState: () => [],
    resolveLoadSuccessWindowApplyState: () => ({}),
    resolveWindowMetricsApplyState: () => ({
      groupWindowCount: 0, groupWindowStart: 0, groupWindowEnd: 0,
      groupWindowTotal: 0, groupWindowNextOffset: 0, groupWindowPrevOffset: 0,
    }),
    resolveLoadGroupedRowsApplyState: () => ({ groupedRows: [] }),
    resolveLoadSuccessGroupedRowsState: () => [],
    resolveLoadFinalizeApplyState: () => ({
      activeGroupSummaryKey: '', selectedIds: [], columns: ['name'],
      statusInput: { error: '', recordsLength: 1 },
    }),
    resolveLoadFinalizeSummaryKeyState: () => '',
    resolveLoadFinalizeSelectedIdsState: () => [],
    resolveLoadFinalizeColumnsState: () => ['name'],
    resolveLoadFinalizeStatusState: () => ({ error: '', recordsLength: 1 }),
    resolveLoadTraceApplyState: () => ({ traceId: 'stale-trace', lastTraceId: 'stale-trace', lastLatencyMs: 1 }),
    resolveLoadFinalizeTraceTimingState: () => ({ traceId: 'stale-trace', lastTraceId: 'stale-trace', lastLatencyMs: 1 }),
    groupWindowOffsetRef: ref(0),
    groupWindowIdRef: ref(''),
    groupQueryFingerprintRef: ref(''),
    groupWindowDigestRef: ref(''),
    groupWindowIdentityKeyRef: ref(''),
    groupPageOffsetsRef: ref({}),
    collapsedGroupKeysRef: ref([]),
    listTotalCountRef: ref<number | null>(null),
    listAggregatesRef: ref({}),
    collectionScopeTotalsRef: ref({}),
    collectionScopeMetricsRef: ref([]),
    recordsRef: records,
    groupSummaryItemsRef: ref([]),
    groupWindowCountRef: ref(0),
    groupWindowStartRef: ref(0),
    groupWindowEndRef: ref(0),
    groupWindowTotalRef: ref(0),
    groupWindowNextOffsetRef: ref(0),
    groupWindowPrevOffsetRef: ref(0),
    groupedRowsRef: ref([]),
    activeGroupSummaryKeyRef: ref(''),
    selectedIdsRef: ref([]),
    columnsRef: ref([]),
    statusRef: status,
    traceIdRef: traceId,
    lastTraceIdRef: lastTraceId,
    lastLatencyMsRef: ref<number | null>(1),
  } as never);
  assert.deepEqual(records.value, [{ id: 99, name: 'newer result' }], 'stale list success cannot replace current records');
  assert.equal(status.value, 'loading', 'stale list success cannot settle current status');
  assert.equal(traceId.value, 'newer-trace', 'stale list success cannot replace current trace');
  assert.equal(scopeProbeCalls, 0, 'formal list success must not issue collection-scope probes');
  const actionSource = fs.readFileSync('frontend/apps/web/src/views/ActionView.vue', 'utf8');
  assert.doesNotMatch(actionSource, /collectionScopeTotals|collectionScopeMetrics|useActionViewScopedMetricsRuntime/);
  console.log('[professional_relation_lifecycle_model_test] PASS stale-list-success=1 scope-probes=0');
}
