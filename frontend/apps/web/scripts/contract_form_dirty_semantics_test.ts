import assert from 'node:assert/strict';
import { computed, ref } from 'vue';

import { useRecordFormState } from '../src/pages/contractForm/useRecordFormState';
import { useRelationRuntime } from '../src/pages/contractForm/useRelationRuntime';
import { useRecordRelationships } from '../src/pages/contractForm/useRecordRelationships';
import { relationCandidateKey } from '../src/pages/contractForm/relationDescriptor';
import { decorateFormFavoriteField } from '../src/components/template/formSection.adapter';
import { dispatchTemplateFieldChange, favoriteFieldChange } from '../src/components/template/fieldChange.dispatcher';
import { buildSaveRecordPayload } from '../src/pages/contractForm/saveRecordHelpers';
import type { FormSectionFieldSchema } from '../src/components/template/formSection.types';
import { fieldType } from '../src/pages/contractForm/fieldUtils';

// Dirty semantics are a consumer responsibility, not a permission decision.
// The record form delivers the persisted record baseline; a value setter that
// receives a value identical to that baseline (for example a relation component
// writing its selection back on mount) has changed nothing. It must not mark the
// field dirty and must not dispatch an onchange. The dispatch trigger used here
// is the same declaration shape the runtime consumes (a `change` + `server`
// widget rule), so the negative case proves the guard is value-based and not a
// suppression of the declared action.

const SERVER_RULE = { sourceWidgetId: 'field.name', triggerType: 'change', dispatchMode: 'server' };

function harness(options: {
  fields: Record<string, unknown>;
  formData: Record<string, unknown>;
  originalValues: Record<string, unknown>;
  rules?: Array<Record<string, unknown>>;
  fieldOccurrenceDecision?: (name: string, key: string) => 'writable' | 'blocked' | 'unresolved';
}) {
  const fields = options.fields;
  const formData = { ...options.formData };
  const originalValues = ref<Record<string, unknown>>({ ...options.originalValues });
  const dirtyFieldSet = new Set<string>();
  const changedFieldSet = new Set<string>();
  const applyingOnchangePatch = ref(false);
  const validationErrors = ref<string[]>([]);
  const validationFieldErrors = ref<Record<string, unknown>>({});
  let timer: ReturnType<typeof setTimeout> | null = null;

  const context = {
    formFields: computed(() => fields),
    model: computed(() => 'project.project'),
    recordId: ref(581),
    formData,
    originalValues,
    relationKeywords: {},
    invalidatedRelationKeywords: {},
    clearedDynamicRelationFields: {},
    relationQueryTimers: {},
    relationOptions: ref({}),
    validationErrors,
    validationFieldErrors,
    onchangeModifiersPatch: ref({}),
    onchangeWarnings: ref([]),
    onchangeLinePatches: ref([]),
    applyingOnchangePatch,
    changedFieldSet,
    dirtyFieldSet,
    getOnchangeTimer: () => timer,
    setOnchangeTimer: (value: ReturnType<typeof setTimeout> | null) => { timer = value; },
    contractV2ActionRules: computed(() => options.rules || []),
    layoutNodes: computed(() => Object.keys(fields).map((name) => ({ kind: 'field', name, readonly: false, descriptor: fields[name] }))),
    nativeStatusbar: computed(() => ({ field: '', readonly: false })),
    route: { query: {} },
    clearDynamicRelationDependents: () => {},
    openRelationCreateForm: async () => undefined,
    openRelationSearchDialog: async () => undefined,
    openRelationRecordForm: async () => undefined,
    relationOptionsForField: () => [],
    fetchRelationOptions: async () => ({ options: [], isCurrent: () => true }),
    queryRelationOptions: async () => [],
    setRelationKeyword: () => {},
    mergeRelationOptions: () => {},
    relationKeyword: () => '',
    quickCreateRelation: async () => undefined,
    relationUiLabel: (_d: unknown, _k: string, fallback?: string) => fallback || '',
    relationModel: () => 'res.partner',
    relationIds: (name: string) => (Array.isArray(formData[name]) ? formData[name] : []),
    upsertRelationOption: () => {},
    buildOne2manyCommandValue: () => [],
    one2manyFieldRows: () => [],
    initOne2manyRows: () => {},
    applyOnchangeLinePatches: () => {},
    isWritableFieldVisible: () => true,
    canonicalFieldWritable: () => true,
    fieldOccurrenceDecision: options.fieldOccurrenceDecision ?? (() => 'writable'),
    pendingInlineCreateFields: ref([]),
  } as unknown as Parameters<typeof useRecordFormState>[0];

  const api = useRecordFormState(context);
  return {
    api,
    context,
    dirtyFieldSet,
    changedFieldSet,
    hasTimer: () => timer !== null,
    stopTimer: () => { if (timer) { clearTimeout(timer); timer = null; } },
  };
}

{
  const h = harness({
    fields: {
      file: { type: 'binary', name: 'file', filename: 'filename', readonly: false },
    },
    formData: { file: '', filename: '' },
    originalValues: { file: false, filename: false },
  });
  h.context.canonicalFieldWritable = (name: string) => name !== 'filename';
  h.api.setTechnicalCompanionTextField('filename', '真实工程量清单.xls');
  h.context.formData.file = 'YWJj';
  h.context.dirtyFieldSet.add('file');
  const values = h.api.collectWritableValues();
  assert.equal(values.file, 'YWJj');
  assert.equal(values.filename, '真实工程量清单.xls');
}

// A formal field's native readonly expression can change after initialization.
{
  const writable = ref(false);
  const h = harness({
    fields: { amount: { type: 'monetary', readonly: true } },
    formData: { amount: 30 },
    originalValues: { amount: 30 },
    fieldOccurrenceDecision: (_name, key) => writable.value && key === 'field.amount' ? 'writable' : 'blocked',
  });
  const context = { ...h.context, recordId: ref(null),
    canonicalFieldWritable: () => writable.value, layoutNodes: computed(() => []) };
  const form = useRecordFormState(context);
  form.setTextField('amount', '31', 'field.amount');
  assert.deepEqual(form.collectWritableValues(), {});
  writable.value = true;
  form.setTextField('amount', '31', 'field.amount');
  assert.equal(context.formData.amount, '31');
  assert.deepEqual(form.collectWritableValues(), { amount: 31 });
  writable.value = false;
  assert.deepEqual(form.collectWritableValues(), {});
}

// 1. A relation write-back that repeats the loaded value is not a change.
{
  const h = harness({
    fields: { tag_ids: { ttype: 'many2many', name: 'tag_ids' } },
    formData: { tag_ids: [3, 1] },
    originalValues: { tag_ids: [1, 3] },
    rules: [{ sourceWidgetId: 'field.tag_ids', triggerType: 'change', dispatchMode: 'server' }],
  });
  h.api.setRelationIds('tag_ids', [3, 1]);
  assert.equal(h.dirtyFieldSet.size, 0, 'an identical relation value must not be dirty');
  assert.equal(h.changedFieldSet.size, 0, 'an identical relation value must not dispatch onchange');
  assert.equal(h.hasTimer(), false, 'no onchange timer for an identical value');
}

// 2. A relation write-back that adds an id is a change and still dispatches.
{
  const h = harness({
    fields: { tag_ids: { ttype: 'many2many', name: 'tag_ids' } },
    formData: { tag_ids: [1, 3] },
    originalValues: { tag_ids: [1] },
    rules: [{ sourceWidgetId: 'field.tag_ids', triggerType: 'change', dispatchMode: 'server' }],
  });
  h.api.setRelationIds('tag_ids', [1, 3]);
  assert.equal(h.dirtyFieldSet.has('tag_ids'), true, 'a changed relation value is dirty');
  assert.equal(h.changedFieldSet.has('tag_ids'), true, 'a changed relation value dispatches onchange');
  h.stopTimer();
}

// 3. Setting the same scalar back leaves no dirty state; reverting clears it.
{
  const h = harness({
    fields: { name: { ttype: 'char', name: 'name' } },
    formData: { name: 'A' },
    originalValues: { name: 'A' },
    rules: [SERVER_RULE],
  });
  h.api.setTextField('name', 'A');
  assert.equal(h.dirtyFieldSet.size, 0, 'identical text must not be dirty');
  assert.equal(h.changedFieldSet.size, 0, 'identical text must not dispatch onchange');

  h.api.setTextField('name', 'B');
  assert.equal(h.dirtyFieldSet.has('name'), true, 'changed text is dirty');
  assert.equal(h.changedFieldSet.has('name'), true, 'changed text dispatches onchange');
  assert.equal(h.hasTimer(), true, 'changed text schedules onchange');

  h.api.setTextField('name', 'A');
  assert.equal(h.dirtyFieldSet.has('name'), false, 'reverting to the record value clears dirty');
  assert.equal(h.changedFieldSet.has('name'), false, 'reverting clears the pending onchange field');
  assert.equal(h.hasTimer(), false, 'reverting cancels the pending onchange timer');
}

// 4. An identical selection or boolean is not a change; a different one is.
{
  const h = harness({
    fields: { state: { ttype: 'selection', name: 'state' }, active: { ttype: 'boolean', name: 'active' } },
    formData: { state: 'done', active: true },
    originalValues: { state: 'done', active: true },
    rules: [],
  });
  h.api.setSelectionField('state', 'done');
  h.api.setBooleanField('active', true);
  assert.equal(h.dirtyFieldSet.size, 0, 'identical selection/boolean must not be dirty');

  h.api.setSelectionField('state', 'cancel');
  assert.equal(h.dirtyFieldSet.has('state'), true, 'a different selection is dirty');
  h.api.setBooleanField('active', false);
  assert.equal(h.dirtyFieldSet.has('active'), true, 'a different boolean is dirty');
}

// 4a. A declared field with no current value cannot be sent as a changed field:
//     the native onchange handler requires every changed name to exist in the
//     values payload. This happens for invisible computed companions such as
//     validation_status on the project-intake form.
{
  const h = harness({
    fields: {
      name: { ttype: 'char', name: 'name' },
    },
    formData: { name: 'Before' },
    originalValues: { name: 'Before' },
    rules: [SERVER_RULE, {
      sourceWidgetId: 'field.validation_status',
      triggerType: 'change',
      dispatchMode: 'server',
    }],
  });
  let request: Record<string, unknown> | null = null;
  h.context.requestOnchange = async (params: Record<string, unknown>) => {
    request = params;
    return { patch: {} };
  };
  h.api.setTextField('name', 'After');
  h.changedFieldSet.add('validation_status');
  h.stopTimer();
  await h.api.runOnchangeRoundtrip();
  assert.ok(request, 'valid changed input must still dispatch');
  assert.deepEqual(
    (request as Record<string, unknown>).changed_fields,
    ['name'],
    'changed fields absent from the values payload must be filtered',
  );
}

// 5. A relation search keyword is a transient input buffer, never a field value:
//    it has no delivered-record baseline to differ from. The live contract
//    declares `tag_ids` on the project ledger edit layout with
//    `widget: "many2many_tags"`, and that control writes its (empty) keyword
//    back when it mounts. That interaction changed nothing and must not mark the
//    field dirty or dispatch an api.onchange. The keyword channel itself must
//    keep working (buffer update + option query), so this is a value-based
//    guard, not a suppression of the declared keyword behaviour.
{
  // The declaration is consumed from the contract-v2 store exactly as the page
  // consumes it (field code -> widgetType), not from a hand-written descriptor.
  const v2ContractStore = ref({
    widgetsByFieldCode: new Map([
      ['tag_ids', {
        label: '\u6807\u7b7e',
        widgetType: 'many2many_tags',
        componentConfig: { fieldType: 'many2many', relation: 'res.partner.category' },
      }],
    ]),
  });
  const dirtyCalls: string[] = [];
  const keywordWrites: Array<[string, string]> = [];
  const timers: Record<string, ReturnType<typeof setTimeout>> = {};
  const stub = () => undefined;
  const overrides: Record<string, unknown> = {
    fieldType,
    v2ContractStore,
    findNativeFieldNodeInTree: () => null,
    nativeFormLayoutNodes: ref([]),
    markFieldChanged: (name: string) => { dirtyCalls.push(name); },
    scheduleRelationOptions: (name: string, keyword: string) => {
      keywordWrites.push([name, keyword]);
      timers[name] = setTimeout(() => {}, 100);
    },
    relationKeywords: {},
    relationQueryTimers: timers,
    queryRelationOptions: async () => [],
    relationRuntimeGeneration: ref(0),
    layoutNodes: ref([]),
    route: { query: {} },
  };
  // Only the declarations the keyword path consumes are bound explicitly; the
  // rest of the hook's dependency surface is inert for this call.
  const dependencies = new Proxy(overrides, {
    get: (target, key) => (typeof key === 'string' && key in target ? target[key] : stub),
  }) as unknown as Parameters<typeof useRecordRelationships>[0];
  const { setRelationKeyword } = useRecordRelationships(dependencies);
  setRelationKeyword('tag_ids', '');
  assert.deepEqual(keywordWrites, [['tag_ids', '']], 'the keyword buffer must still be updated');
  assert.ok(timers.tag_ids, 'the option query must still be scheduled');
  clearTimeout(timers.tag_ids);
  assert.deepEqual(dirtyCalls, [], 'a search keyword is not a field value change: no dirty, no onchange');
}

process.stdout.write('contract_form_dirty_semantics_test: PASS\n');


const { useOne2manyRuntime } = await import('../src/pages/contractForm/useOne2manyRuntime');
const replayColumns = [{ name: 'name', label: 'Name', ttype: 'char' }];
const child = useOne2manyRuntime({ model: () => 'project.project', recordId: () => 581,
  originalValues: () => ({ lines: [42] }), parentValues: () => ({}), onchangeLinePatches: () => [],
  resolveColumns: () => replayColumns, resolvePrimaryColumn: () => 'name', resolveRelationOptions: () => [], markFieldChanged: () => {},
});
child.initRows('lines', [42]);
await child.addRow('lines');
const h = harness({ fields: { name: { ttype: 'char' }, lines: { ttype: 'one2many' } },
  formData: { name: 'Keep', lines: [42] }, originalValues: { name: 'Keep', lines: [42] } });
h.context.prepareOne2manyOnchange = child.prepareOnchangeRows;
h.context.one2manyFieldRows = child.fieldRows;
h.context.buildOne2manyCommandValue = child.buildCommandValue;
for (const malformed of ['bad', { id: 42 }, null]) {
  h.context.requestOnchange = async () => ({ patch: { name: 'Must not apply', lines: malformed } });
  const beforeRows = JSON.stringify(child.fieldRows('lines'));
  const beforeValues = JSON.stringify(h.context.formData);
  h.changedFieldSet.add('name');
  await h.api.runOnchangeRoundtrip();
  assert.equal(JSON.stringify(child.fieldRows('lines')), beforeRows);
  assert.equal(JSON.stringify(h.context.formData), beforeValues);
  assert.equal(h.context.applyingOnchangePatch.value, false);
  assert.equal(h.context.validationErrors.value.length, 1);
}
h.context.requestOnchange = async () => ({ patch: { name: 'Updated', lines: [[1, 42, { name: 'Server update' }]] } });
h.changedFieldSet.add('name');
await h.api.runOnchangeRoundtrip();
assert.equal(h.context.formData.name, 'Updated');
assert.equal(child.fieldRows('lines')[0]!.values.name, 'Server update');
assert.equal(child.fieldRows('lines').some(row => row.isNew), true);
assert.equal(h.context.applyingOnchangePatch.value, false);
console.log('formstate real onchange entry staged rejection and success: passed');

await child.addRow('lines');
const newRows = child.visibleRows('lines').filter(row => row.isNew);
const targetKey = newRows[1]!.key;
let sentVirtualKeys: unknown[] = [];
h.context.requestOnchange = async request => {
  sentVirtualKeys = (request.values.lines as unknown[][]).filter(command => command[0] === 0).map(command => command[1]);
  return { patch: { lines: [[1, targetKey, { name: 'Targeted virtual row' }]] } };
};
h.changedFieldSet.add('name');
await h.api.runOnchangeRoundtrip();
assert.deepEqual(sentVirtualKeys, newRows.map(row => row.key));
assert.equal(child.visibleRows('lines').find(row => row.key === targetKey)?.values.name, 'Targeted virtual row');
assert.notEqual(child.visibleRows('lines').find(row => row.key === newRows[0]!.key)?.values.name, 'Targeted virtual row');
assert.equal(h.context.applyingOnchangePatch.value, false);
console.log('formstate virtual request/response identity: passed');

const failureDraft = JSON.stringify(h.context.formData);
const failureRows = JSON.stringify(child.fieldRows('lines'));
h.context.validationErrors.value = [];
h.context.requestOnchange = async () => { throw new Error('字段联动失败，请稍后重试'); };
h.changedFieldSet.add('name');
await h.api.runOnchangeRoundtrip();
assert.deepEqual(h.context.validationErrors.value, ['字段联动失败，请稍后重试']);
assert.equal(JSON.stringify(h.context.formData), failureDraft);
assert.equal(JSON.stringify(child.fieldRows('lines')), failureRows);
assert.equal(h.context.applyingOnchangePatch.value, false);

// A failed older request must not replace the current form's error state.
for (const change of ['record', 'draft', 'sequence']) {
  h.context.validationErrors.value = [];
  let rejectRequest!: (reason: Error) => void;
  h.context.requestOnchange = () => new Promise((_resolve, reject) => { rejectRequest = reject; });
  h.changedFieldSet.add('name');
  const pending = h.api.runOnchangeRoundtrip();
  const previousId = h.context.recordId.value;
  const previousName = h.context.formData.name;
  if (change === 'record') h.context.recordId.value = Number(previousId || 0) + 1;
  if (change === 'draft') h.context.formData.name = 'Newer unsent draft';
  if (change === 'sequence') {
    h.context.formData.name = 'A newer dispatched draft';
    h.context.requestOnchange = async () => ({ patch: {} });
    h.changedFieldSet.add('name');
    await h.api.runOnchangeRoundtrip();
  }
  rejectRequest(new Error('Stale failure'));
  await pending;
  assert.deepEqual(h.context.validationErrors.value, [], change);
  h.context.recordId.value = previousId;
  h.context.formData.name = previousName;
}
console.log('formstate visible current failure and stale error isolation: passed');

let selectedView: unknown;
h.context.route.query.view_id = '17';
h.context.requestOnchange = async request => { selectedView = request.view_id; return { patch: {} }; };
h.changedFieldSet.add('name');
await h.api.runOnchangeRoundtrip();
assert.equal(selectedView, '17');
h.context.resolveOnchangeViewId = () => 731;
h.changedFieldSet.add('name');
await h.api.runOnchangeRoundtrip();
assert.equal(selectedView, 731);
delete h.context.resolveOnchangeViewId;
delete h.context.route.query.view_id;
console.log('formstate selected native view transport: passed');

const relationForm = harness({ fields: { partner_id: { ttype: 'many2one', name: 'partner_id' } },
  formData: { partner_id: false }, originalValues: { partner_id: false } });
relationForm.context.requestOnchange = async () => ({ patch: { partner_id: [9, 'Native partner'] } });
relationForm.changedFieldSet.add('partner_id');
await relationForm.api.runOnchangeRoundtrip();
assert.equal(relationForm.context.formData.partner_id, 9);
assert.equal(relationForm.context.relationKeywords.partner_id, 'Native partner');
console.log('formstate normalized native many2one preserves selected identity: passed');

h.context.requestOnchange = async () => ({ patch: { lines: [[4, 105, { id: 105, name: 'Native linked row' }]] } });
h.changedFieldSet.add('name');
await h.api.runOnchangeRoundtrip();
assert.equal(child.fieldRows('lines').find(row => row.id === 105)?.values.name, 'Native linked row');
assert.equal(child.fieldRows('lines').find(row => row.id === 105)?.dirty, false);
assert.equal(child.buildCommandValue('lines', 'write').some(command => command[0] === 1 && command[1] === 105), false);
const linkFailureBefore = JSON.stringify(child.fieldRows('lines'));
const linkParentBefore = h.context.formData.name;
h.context.requestOnchange = async () => ({ patch: { name: 'Must not apply', lines: [[4, 106, { id: 107 }]] } });
h.changedFieldSet.add('name');
await h.api.runOnchangeRoundtrip();
assert.equal(JSON.stringify(child.fieldRows('lines')), linkFailureBefore);
assert.equal(h.context.formData.name, linkParentBefore);
assert.equal(h.context.validationErrors.value.length, 1);
console.log('formstate native LINK data and cross-field staged rejection: passed');

{
  const favorite: FormSectionFieldSchema = {
    key: 'field.is_favorite.editable',
    name: 'is_favorite', label: '收藏', type: 'boolean', widget: 'boolean_favorite',
    required: false, readonly: false, inputValue: true,
  };
  const title: FormSectionFieldSchema = {
    key: 'field.name', name: 'name', label: '名称', type: 'char', required: true, readonly: false,
  };
  const [displayTitle] = decorateFormFavoriteField([favorite, title]);
  const change = favoriteFieldChange(displayTitle.favoriteToggle);
  assert.deepEqual(change, {
    occurrenceKey: favorite.key, name: favorite.name, type: 'boolean', value: false, descriptor: undefined,
  });

  const h = harness({
    fields: { is_favorite: { type: 'boolean', name: 'is_favorite', widget: 'boolean_favorite' } },
    formData: { is_favorite: true },
    originalValues: { is_favorite: true },
    fieldOccurrenceDecision: (_name, key) => key === favorite.key ? 'writable' : 'blocked',
  });
  const dispatch = (event: NonNullable<typeof change>) => dispatchTemplateFieldChange(event, {
    onBoolean: h.api.setBooleanField,
    onMany2one: () => assert.fail('favorite changes are boolean'),
    onSelection: () => assert.fail('favorite changes are boolean'),
    onText: () => assert.fail('favorite changes are boolean'),
  });
  assert.ok(change);
  dispatch({ ...change, occurrenceKey: 'field.is_favorite.readonly' });
  assert.equal(h.context.formData.is_favorite, true);
  assert.equal(h.dirtyFieldSet.size, 0);
  dispatch(change);
  assert.equal(h.context.formData.is_favorite, false);
  assert.equal(h.context.originalValues.value.is_favorite, true);
  assert.deepEqual([...h.dirtyFieldSet], ['is_favorite']);
  assert.deepEqual(buildSaveRecordPayload({
    comparableFieldValue: h.api.comparableFieldValue,
    formFields: h.context.formFields.value,
    editableMap: h.api.collectWritableValues(),
    dirtyFieldSet: h.dirtyFieldSet,
    formData: h.context.formData,
    originalValues: h.context.originalValues.value,
    recordId: h.context.recordId.value,
  }), { is_favorite: false });
  dispatch({ ...change, value: true });
  assert.equal(h.dirtyFieldSet.size, 0);
  assert.deepEqual(h.api.collectWritableValues(), {});
  assert.deepEqual(decorateFormFavoriteField([favorite]), [favorite]);
  const [readonlyTitle] = decorateFormFavoriteField([{ ...favorite, readonly: true }, title]);
  assert.equal(favoriteFieldChange(readonlyTitle.favoriteToggle), null);
}
console.log('[contract-form-dirty-semantics] favorite draft and occurrence PASS cases=4');

{
  const field = {
    ttype: 'many2many', name: 'tag_ids', relation: 'res.partner',
    relationEntry: { can_create: true, inline_create: {
      enabled: true, create_on_no_match: true, match: 'single_contains_or_exact', name_field: 'name',
    } },
  };
  const { api, context } = harness({
    fields: { tag_ids: field }, formData: { tag_ids: [1] }, originalValues: { tag_ids: [1] },
  });
  const name = 'tag_ids';
  const occurrenceKey = 'tag_ids.edit';
  const keywordKey = relationCandidateKey(name, occurrenceKey);
  const siblingKey = relationCandidateKey(name, 'tag_ids.sibling');
  context.fieldOccurrenceDecision = () => 'writable';
  context.relationKeyword = (fieldName = name, key = occurrenceKey) => context.relationKeywords[relationCandidateKey(fieldName, key)] || '';
  const keywords: string[] = [];
  context.executeRelationQuickCreate = async (_field, key, label) => {
    assert.equal(key, occurrenceKey);
    keywords.push(label);
    if (label === 'Failed') throw new Error('candidate transport unavailable');
    return { id: 27, label: 'Canonical tag' };
  };
  context.relationKeywords[keywordKey] = 'Typed only';
  context.relationKeywords[siblingKey] = 'Sibling input';
  assert.deepEqual(await api.resolvePendingInlineRelationCreates(), []);
  assert.deepEqual(keywords, [], 'typing a tag does not initiate a write during save');
  await api.quickCreateMany2manyTag(name, { keyword: 'Typed only' });
  assert.deepEqual(keywords, [], 'a tag action must identify its field occurrence');
  await api.quickCreateMany2manyTag(name, { keyword: 'Typed only', occurrenceKey });
  assert.deepEqual([context.formData[name], context.relationKeywords[keywordKey]], [[1, 27], undefined]);
  assert.equal(context.relationKeywords[siblingKey], 'Sibling input');
  context.relationKeywords[keywordKey] = 'Failed';
  await api.quickCreateMany2manyTag(name, { keyword: 'Failed', occurrenceKey });
  assert.deepEqual(context.formData[name], [1, 27]);
  assert.match(context.validationErrors.value[0], /candidate transport unavailable/);
  assert.deepEqual(keywords, ['Typed only', 'Failed']);
  console.log('[contract-form-dirty-semantics] PASS explicit tag creation');

}


{
  const name = 'owner_id';
  const field = { type: 'many2one', name };
  const { api, context, dirtyFieldSet, changedFieldSet, hasTimer, stopTimer } = harness({
    fields: { [name]: field },
    formData: { [name]: 1, note: 'unsaved' }, originalValues: { [name]: 1, note: '' },
    rules: [{ sourceWidgetId: `field.${name}`, triggerType: 'change', dispatchMode: 'server' }],
    fieldOccurrenceDecision: (_name, key) => key === 'visible' ? 'writable' : 'blocked',
  });
  const relation = useRelationRuntime();
  let writable = true;
  let clears = 0;
  context.canonicalFieldWritable = () => writable;
  context.clearDynamicRelationDependents = () => { clears += 1; };
  context.mergeRelationOptions = relation.mergeRelationOptions;
  context.relationOptionsForField = (fieldName) => relation.relationOptionsForField(fieldName, context.formData[fieldName]);
  const { confirmRelationSearchSelection } = useRecordRelationships({
    relationRuntimeGeneration: relation.relationRuntimeGeneration,
    relationSearchDialog: relation.relationSearchDialog,
    confirmRelationSearchSelectionFromRuntime: relation.confirmRelationSearchSelection,
    selectRelationSearchOptionFromRuntime: relation.selectRelationSearchOption,
    setMany2oneOption: api.setMany2oneOption,
    router: { replace: () => assert.fail('relation selection must not replace the route') },
    reload: () => assert.fail('relation selection must not reload the record'),
  } as never);
  const selectFromDialog = async (id: number, label: string) => {
    await relation.openRelationSearch({
      fieldName: name, descriptor: undefined, labels: {}, keyword: '', columns: [], createMode: 'none',
      loadColumns: async () => [],
      runSearch: () => relation.runRelationSearch({
        fetchRows: async () => [{ id, label, values: {} }],
        sanitizeError: () => 'query failed',
      }),
    });
    confirmRelationSearchSelection({ id, label, values: {} });
  };

  await selectFromDialog(1, 'Existing owner');
  assert.deepEqual([context.formData[name], context.relationKeywords[name], clears, dirtyFieldSet.has(name), hasTimer()],
    [1, 'Existing owner', 0, false, false]);

  writable = false;
  await selectFromDialog(2, 'Forbidden owner');
  assert.deepEqual([context.formData[name], context.relationKeywords[name], clears], [1, 'Existing owner', 0]);

  writable = true;
  await selectFromDialog(2, 'Updated owner');
  assert.deepEqual([context.formData[name], context.formData.note, clears, changedFieldSet.has(name), hasTimer()],
    [2, 'unsaved', 1, true, true]);
  stopTimer();
  api.setMany2oneField(name, undefined, '1', 'readonly-copy');
  assert.deepEqual([context.formData[name], clears], [2, 1]);
  await selectFromDialog(2, 'Updated owner');
  assert.deepEqual([context.formData[name], clears, hasTimer()], [2, 1, false]);

  api.setMany2oneField(name, undefined, '1', 'visible');
  assert.deepEqual([context.formData[name], context.formData.note, clears, dirtyFieldSet.has(name), changedFieldSet.has(name)],
    [1, 'unsaved', 2, false, false]);
  console.log('[contract-form-dirty-semantics] PASS single-relation-selection=6');
}
