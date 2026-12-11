import assert from 'node:assert/strict';
import { ref } from 'vue';
import { useRecordPageLifecycle } from '../src/pages/contractForm/useRecordPageLifecycle';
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

type Row = Record<string, unknown>;

function harness(read: () => Promise<{ records: Row[] }>, profile = 'readonly', versioned = false) {
  const noOp = () => {};
  const requests: unknown[] = [];
  const formData: Row = {};
  const recordVersionToken = ref('');
  const recordReadRevision = ref(0);
  const recordMissing = ref(false);
  const feedbackDependencyPresence = ref(new Set());
  const fieldNames = ['name', 'status', 'amount', 'unset'];
  const lifecycle = useRecordPageLifecycle({
    recordVersionPolicy: () => versioned ? { tokenField: 'write_date' } : null,
    formDataFieldNames: () => fieldNames,
    recordVersionToken, recordReadRevision, recordMissing, feedbackDependencyPresence,
    closeNativeChatterComposer: noOp, clearNativeChatterForRecordLoad: noOp,
    nativeChatterAutoLoadKey: ref(''), clearNativeAttachmentError: noOp,
    model: ref('x.document'), recordId: ref(7), formData, relationKeywords: {}, relationOptions: ref({}),
    clearOne2manyRows: noOp, onchangeModifiersPatch: ref({}), onchangeWarnings: ref([]), onchangeLinePatches: ref([]),
    changedFieldSet: new Set(), dirtyFieldSet: new Set(), resetPendingInlineRelationCreates: noOp,
    getOnchangeTimer: () => null, renderProfile: ref('edit'),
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
  });
  return { lifecycle, requests, formData, fieldNames, recordVersionToken, recordReadRevision, recordMissing, feedbackDependencyPresence };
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
  const form = harness(async () => ({ records: [{ id: 7, name: 'Scoped row', write_date: 'read-version' }] }), 'edit', true);
  await form.lifecycle.loadRecord();
  assert.equal(form.recordVersionToken.value, 'read-version');
  assert.equal(form.recordReadRevision.value, 1);
  assert.deepEqual(form.formData, { name: 'Scoped row' });
  assert.deepEqual(form.requests, [{
    ids: [7], model: 'x.document', fields: ['id', 'name', 'status', 'amount', 'unset', 'display_name', 'write_date'],
    context: { active_test: false },
  }]);
}

{
  const form = harness(async () => ({ records: [{ id: 7, name: 'No version' }] }), 'edit', true);
  await assert.rejects(form.lifecycle.loadRecord(), { name: 'ContractGapError', defect: {
    kind: 'contract_defect', missing: 'api.data.read.records[].write_date',
    requiredDeclarationLayer: 'P0:smart_core:api.data',
  } });
  assert.deepEqual(form.formData, {});
  assert.equal(form.recordVersionToken.value, '');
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
  const form = harness(async () => ({ records: [{ id: 7, name: 'Late row', write_date: 'late-version' }] }), 'edit', true);
  const pending = form.lifecycle.loadRecord(() => current);
  current = false;
  await pending;
  assert.deepEqual(form.formData, {});
  assert.equal(form.recordVersionToken.value, '');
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

console.log('[record-form-hydration] PASS cases=17 profile-and-capability=8 hydration=9');
