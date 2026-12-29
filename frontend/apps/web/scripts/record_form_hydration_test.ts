import assert from 'node:assert/strict';
import { reactive, ref, shallowRef, watch } from 'vue';
import { useRecordPageLifecycle } from '../src/pages/contractForm/useRecordPageLifecycle';
import { applyIncomingFormFieldValue, projectFormReferenceDisplays, snapshotOriginalFormValues } from '../src/pages/contractForm/recordHydration';
import type { ContractV2CreateInitialization } from '../src/app/contracts/v2/types';
import type { RecordWriteBaseline } from '../src/pages/contractForm/recordWriteProtocol';
import {
  contractLoadProfileOptions,
  resolveEffectiveContractRenderProfile,
  resolveRequestedContractRenderProfile,
} from '../src/pages/contractForm/contractRenderProfile';
import {
  resolveContractV2EffectiveFormCapabilities,
} from '../src/app/contracts/v2/store';

assert.equal(resolveRequestedContractRenderProfile({
  routeName: 'record',
  recordId: 7,
}), 'readonly');

assert.equal(resolveRequestedContractRenderProfile({
  routeName: 'model-form',
  recordId: 7,
}), 'edit');

assert.equal(resolveRequestedContractRenderProfile({
  routeName: 'model-form',
  recordId: null,
}), 'create');

assert.equal(resolveRequestedContractRenderProfile({
  routeName: 'record',
  recordId: 7,
  requestedProfile: 'edit',
}), 'edit');

assert.equal(resolveEffectiveContractRenderProfile({
  backendProfile: 'readonly',
  normalizedReady: true,
  requestedProfile: 'edit',
}), 'readonly', 'backend effective profile must downgrade an /f/:model/:id edit request');
assert.equal(resolveEffectiveContractRenderProfile({
  backendProfile: '',
  normalizedReady: true,
  requestedProfile: 'edit',
}), 'readonly', 'missing normalized verdict must fail closed instead of forcing /f/:id to edit');

assert.deepEqual(contractLoadProfileOptions('readonly'), { renderProfile: 'readonly' });

const authoritativeCapabilities = {
  effective: { read: true, write: false, create: true, unlink: true, duplicate: false },
};
assert.deepEqual(resolveContractV2EffectiveFormCapabilities({
  snapshot: { statusContract: { globalStatus: { effectiveRecordCapabilities: authoritativeCapabilities.effective } } },
} as never), { read: true, write: false, create: true, unlink: true, duplicate: false });
assert.equal(resolveContractV2EffectiveFormCapabilities({
  snapshot: { statusContract: { globalStatus: { effectiveRecordCapabilities: {} } } },
} as never), null, 'missing backend verdict must not be reconstructed by the frontend');

{
  const formData: Record<string, unknown> = {};
  const labels: Array<[string, number, string]> = [];
  const target = {
    formData, relationOptions: {}, relationKeywords: {},
    upsertRelationOption: (field: string, option: { id: number; label: string } | null) => {
      if (option) labels.push([field, option.id, option.label]);
    },
    initOne2manyRows: () => {},
  };
  const displayValues = {
    tech_files: [{ id: 22, label: 'Technical' }, { id: 33, label: 'Wrong role' }, { id: 22, label: 'Duplicate' }],
    biz_files: [{ id: 33, label: 'Commercial' }, { id: 22, label: 'Wrong role' }],
  };
  applyIncomingFormFieldValue({ fieldName: 'tech_files', incoming: [22, 7], displayValues,
    descriptor: { type: 'many2many', relation: 'ir.attachment' } as never, target });
  applyIncomingFormFieldValue({ fieldName: 'biz_files', incoming: [33], displayValues,
    descriptor: { type: 'many2many', relation: 'ir.attachment' } as never, target });
  const incoming = Object.freeze([33, 22, 8]);
  const descriptor = { type: 'many2many', relation: 'x.document' } as never;
  applyIncomingFormFieldValue({ fieldName: 'documents', incoming, descriptor, target,
    displayValues: { ...displayValues, documents: [
      { id: 22, label: ' First ' }, { id: 33, label: 'Second' }, { id: 33, label: 'Duplicate' },
      { id: 8, label: ' ' }, { id: 77, label: 'Not a member' }, { id: '8', label: 'Invalid' },
    ] } });
  assert.equal(formData.documents, incoming);
  const commands = [[6, 0, [33]]];
  applyIncomingFormFieldValue({ fieldName: 'biz_files', incoming: commands, descriptor, target, displayValues });
  assert.equal(formData.biz_files, commands);
  applyIncomingFormFieldValue({ fieldName: 'unlabelled', incoming: [33], descriptor, target, displayValues });
  assert.deepEqual(formData.unlabelled, [33]);
  assert.deepEqual(formData.tech_files, [22, 7]);
  assert.deepEqual(labels, [['tech_files', 22, 'Technical'], ['biz_files', 33, 'Commercial'],
    ['documents', 33, 'Second'], ['documents', 22, 'First']]);
}

{
  const fields = {
    source_id: { type: 'many2one_reference', referenceModelField: 'source_model' },
    note: { type: 'char' },
  };
  const row = { source_id: 24, source_model: 'project.project', note: 'unrelated' };
  const displays = projectFormReferenceDisplays(row, fields, ['source_id', 'note']);
  assert.deepEqual([...displays], [['source_id', { value: 24, text: 'project.project #24' }]]);
  assert.deepEqual([...projectFormReferenceDisplays({ source_id: 24, other_model: 'project.project' }, fields, ['source_id'])],
    [['source_id', { value: 24, text: '#24（缺少目标模型）' }]]);
  assert.deepEqual([...projectFormReferenceDisplays(row, fields, ['note'])], []);
}

type Row = Record<string, unknown>;

function harness(read: () => Promise<{ records: Row[] }>, profile = 'readonly', versioned = false,
  overrides: Parameters<typeof useRecordPageLifecycle>[0] = {}) {
  const noOp = () => {};
  const requests: unknown[] = [];
  const formData: Row = {};
  const recordWriteBaseline = shallowRef<RecordWriteBaseline | null>(null);
  const recordReadRevision = ref(0);
  const recordMissing = ref(false);
  const feedbackDependencyPresence = ref(new Set());
  const fieldNames = ['name', 'status', 'amount', 'unset'];
  const lifecycle = useRecordPageLifecycle({
    recordVersionPolicy: () => versioned ? { tokenField: '_sc_record_version' } : null,
    formDataFieldNames: () => fieldNames,
    recordWriteBaseline, recordReadRevision, recordMissing, feedbackDependencyPresence,
    closeNativeChatterComposer: noOp, clearNativeChatterForRecordLoad: noOp,
    nativeChatterAutoLoadKey: ref(''), clearNativeAttachmentError: noOp,
    model: ref('x.document'), recordId: ref(7), formData, relationKeywords: {}, relationOptions: ref({}),
    clearOne2manyRows: noOp, onchangeModifiersPatch: ref({}), onchangeWarnings: ref([]), onchangeLinePatches: ref([]),
    changedFieldSet: new Set(), dirtyFieldSet: new Set(), resetPendingInlineRelationCreates: noOp,
    resetOnchange: noOp, renderProfile: ref('edit'), isComponentActive: ref(true),
    hydrateVisibleOne2manyRows: noOp, hydrateSelectedRelationOptions: noOp,
    v2ContractStore: ref({ snapshot: {
      pageInfo: { model: 'x.document' },
      statusContract: { globalStatus: { effectiveRenderProfile: profile } },
      dataContract: {
        mainData: { id: 7, name: 'Snapshot', status: 'hidden', amount: 25, unset: 'old', display_name: 'Snapshot', write_date: 'snapshot-version' },
        dataMeta: { sourceContext: { context: { active_test: false } } },
      },
    } }),
    readContractFormRecord: (request: unknown) => {
      requests.push(request);
      return read();
    },
    originalValues: ref({}), nativeLayoutVisibilityRevision: ref(0),
    applyIncomingFormFieldValue: ({ fieldName, incoming }: { fieldName: string; incoming: unknown }) => {
      formData[fieldName] = incoming;
    },
    prepareVisibleOne2manyHydration: noOp,
    snapshotOriginalFormValues: () => ({}),
    ...overrides,
  });
  return { lifecycle, requests, formData, fieldNames, recordWriteBaseline, recordReadRevision, recordMissing, feedbackDependencyPresence };
}

{
  const formData = reactive<Row>({ obsolete: 13 });
  const relationOptions = ref({});
  const relationKeywords: Record<string, string> = {};
  const originalValues = ref({});
  const status: string[] = [];
  const dirtyFieldSet = new Set(['obsolete']);
  let relationPublications = 0;
  const unwatch = watch(relationOptions, () => { relationPublications += 1; }, { flush: 'sync' });
  const source = [[0, 'virtual-5', { name: 'Initial item' }]];
  const form = harness(async () => { throw new Error('native create must not read saved data'); }, 'create', false, {
    formData, relationOptions, relationKeywords, originalValues, dirtyFieldSet, snapshotOriginalFormValues,
    recordId: ref(null), renderProfile: ref('create'),
    route: { query: { default_partner_id: '7', default_partner_id_label: 'Route label' } },
    formDataFieldNames: () => ['partner_id', 'project_id', 'line_ids', 'amount', 'unset', 'null_value', 'flag'],
    v2ContractStore: shallowRef({ widgetsByFieldCode: new Map([
      ['partner_id', { fieldDescriptor: { fieldType: 'many2one', relation: 'res.partner' } }],
      ['project_id', { fieldDescriptor: { fieldType: 'many2one', relation: 'project.project' } }],
      ['line_ids', { fieldDescriptor: { fieldType: 'one2many', relation: 'x.document.line' } }],
    ]) }),
    applyIncomingFormFieldValue,
    clearPendingNativeAttachments: () => {},
    defaultContractFormRecord: () => { throw new Error('native create defaults have already been supplied'); },
    initializeOnchangeFromDefaults: () => { throw new Error('native create onchange has already run'); },
    upsertRelationOption: () => { throw new Error('relation options must be staged'); },
    initOne2manyRows: (_name: string, received: unknown) => {
      assert.equal(received, source, 'native row commands and virtual identities are passed through');
      assert.equal(formData.partner_id, 7);
      status.push('rows');
    },
    applyCreateInitializationOnchange: () => {
      status.push('onchange');
      return true;
    },
    restoreIntakeAutosave: () => {
      assert.deepEqual(originalValues.value, formData);
      status.push('restore');
    },
  });
  const publishedDraftStates: boolean[] = [];
  const stopDirty = watch(
    () => form.lifecycle.installingNativeDraft.value
      ? undefined
      : JSON.stringify(formData) !== JSON.stringify(originalValues.value),
    (dirty) => { if (dirty !== undefined) publishedDraftStates.push(dirty); },
    { flush: 'sync' },
  );
  const initialization = {
    status: 'complete',
    values: { partner_id: 7, project_id: [11, 'Authorized project'], line_ids: source,
      amount: 0, null_value: null, flag: false },
    onchange: {},
    changedFields: [],
  } as ContractV2CreateInitialization;
  await form.lifecycle.loadRecord(undefined, undefined, initialization);
  assert.deepEqual(formData, { partner_id: 7, project_id: 11, line_ids: source,
    amount: 0, unset: '', null_value: null, flag: false, display_name: '' });
  assert.deepEqual(relationKeywords, { partner_id: 'Route label', project_id: 'Authorized project' });
  assert.deepEqual(relationOptions.value, {
    partner_id: [{ id: 7, label: 'Route label' }],
    project_id: [{ id: 11, label: 'Authorized project' }],
  });
  assert.equal(relationPublications, 2, 'clear stale relations then publish new labels once');
  assert.deepEqual([...form.feedbackDependencyPresence.value], ['partner_id', 'project_id', 'line_ids', 'amount', 'null_value', 'flag']);
  assert.equal(dirtyFieldSet.size, 0);
  assert.deepEqual(status, ['rows', 'onchange', 'restore']);
  assert.deepEqual(publishedDraftStates, [false], 'publish only the settled authoritative baseline');
  formData.amount = 31;
  assert.deepEqual(publishedDraftStates, [false, true], 'later edits publish immediately');
  stopDirty();
  await assert.rejects(form.lifecycle.loadRecord(undefined, undefined, initialization), /cannot be reused/);
  assert.equal(form.lifecycle.installingNativeDraft.value, false, 'release the draft transaction after a failure');
  unwatch();
}

{
  const form = harness(async () => ({ records: [{ id: 7, name: 'Scoped row', amount: 0, unset: null, display_name: false }] }));
  await form.lifecycle.loadRecord();
  assert.deepEqual(form.requests, [{
    ids: [7], model: 'x.document', fields: ['id', 'name', 'status', 'amount', 'unset', 'display_name'],
    context: { active_test: false },
  }]);
  assert.deepEqual(form.fieldNames, ['name', 'status', 'amount', 'unset']);
  assert.deepEqual(form.formData, { name: 'Scoped row', amount: 0, unset: null, display_name: false });
  assert.deepEqual([...form.feedbackDependencyPresence.value], ['name', 'amount', 'unset', 'display_name']);
}

{
  const form = harness(async () => ({ records: [{ id: 7, name: 'Scoped row', _sc_record_version: `row:${'a'.repeat(64)}` }] }), 'edit', true);
  await form.lifecycle.loadRecord();
  assert.equal(form.recordWriteBaseline.value?.token, `row:${'a'.repeat(64)}`);
  assert.deepEqual(form.recordWriteBaseline.value?.returnFields, ['id', 'name']);
  assert.deepEqual(form.recordWriteBaseline.value?.context, { active_test: false });
  assert.equal(form.recordWriteBaseline.value?.actorId, null);
  assert.equal(form.recordReadRevision.value, 1);
  assert.deepEqual(form.formData, { name: 'Scoped row' });
  assert.deepEqual(form.requests, [{
    ids: [7], model: 'x.document', fields: ['id', 'name', 'status', 'amount', 'unset', 'display_name', '_sc_record_version'],
    context: { active_test: false },
  }]);
}

{
  const form = harness(async () => ({ records: [{ id: 7, name: 'No version' }] }), 'edit', true);
  await assert.rejects(form.lifecycle.loadRecord(), { name: 'ContractGapError', defect: {
    kind: 'contract_defect', missing: 'api.data.read.records[]._sc_record_version',
    requiredDeclarationLayer: 'P0:smart_core:api.data',
  } });
  assert.deepEqual(form.formData, {});
  assert.equal(form.recordWriteBaseline.value, null);
  assert.equal(form.recordReadRevision.value, 0);
}

for (const records of [[{ id: 8, name: 'Wrong row' }], [{ id: 7 }, { id: 8 }], [{ id: '7' }]]) {
  const form = harness(async () => ({ records }));
  await assert.rejects(form.lifecycle.loadRecord(), { name: 'ContractGapError' });
  assert.deepEqual(form.formData, {});
}

{
  const form = harness(async () => ({ records: [] }));
  await form.lifecycle.loadRecord();
  assert.equal(form.recordMissing.value, true);
  assert.deepEqual(form.formData, {});
}

{
  let current = true;
  const form = harness(async () => ({ records: [{ id: 7, name: 'Late row', _sc_record_version: `row:${'b'.repeat(64)}` }] }), 'edit', true);
  const pending = form.lifecycle.loadRecord(() => current);
  current = false;
  await pending;
  assert.deepEqual(form.formData, {});
  assert.equal(form.recordWriteBaseline.value, null);
  assert.equal(form.recordReadRevision.value, 0);
  assert.equal(form.requests.length, 1);
}

{
  const denied = new Error('read outside business scope');
  const form = harness(async () => { throw denied; });
  await assert.rejects(form.lifecycle.loadRecord(), (error) => error === denied);
  assert.deepEqual(form.formData, {});
  assert.deepEqual([...form.feedbackDependencyPresence.value], []);
}

{
  const first = `row:${'a'.repeat(64)}`;
  const next = `row:${'b'.repeat(64)}`;
  const form = harness(async () => ({ records: [{ id: 7, name: 'Before', status: false, _sc_record_version: first }] }), 'edit', true);
  await form.lifecycle.loadRecord();
  const baseline = form.recordWriteBaseline.value;
  assert.ok(baseline);
  form.lifecycle.applyRecordWriteProjection({ id: 7, name: 'Server-normalized', status: null, surprise: 'excluded' }, { ...baseline, token: next });
  assert.deepEqual(form.formData, { name: 'Server-normalized', status: null });
  assert.equal(form.recordReadRevision.value, 2);
  assert.equal(form.recordWriteBaseline.value?.token, next);
  assert.equal(form.requests.length, 1);
  form.lifecycle.applyRecordWriteProjection({ id: 7, name: 'Still readable' },
    { ...baseline, token: next, returnFields: ['id', 'name'] }, false);
  assert.deepEqual(form.formData, { name: 'Still readable' });
  assert.equal(form.recordWriteBaseline.value, null);
  form.lifecycle.markRecordWriteUnavailable();
  assert.equal(form.recordMissing.value, true);
  assert.equal(form.recordWriteBaseline.value, null);
  assert.deepEqual(form.formData, {});
}

console.log('[record-form-hydration] PASS cases=19 profile-and-capability=8 hydration=11');
