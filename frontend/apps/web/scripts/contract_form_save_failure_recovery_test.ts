import assert from 'node:assert/strict';
import { ref, type Ref } from 'vue';

import { ApiError } from '../src/api/client';
import { executeProjectionRefresh } from '../src/app/projectionRefreshRuntime';
import type { ContractAction } from '../src/pages/contractForm/types';
import { buildSaveRecordPayload, validateBeforeSaveRecord } from '../src/pages/contractForm/saveRecordHelpers';
import { snapshotOriginalFormValues } from '../src/pages/contractForm/recordHydration';
import { sanitizeUiErrorMessage } from '../src/pages/contractForm/fieldUtils';
import { createStandardFormValidationRegistry } from '../src/pages/contractForm/standardFormCompositionRuntime';
import { useRecordFormActions } from '../src/pages/contractForm/useRecordFormActions';
import type { BusinessFieldError } from '../src/app/businessValidationError';

// WEB-FIX-02 / frontend failure recovery. This drives the real saveRecord
// composable (not a copy of it) through the real payload builder, so the
// assertions describe shipped behaviour: a business rejection must keep the
// draft, must not report success, must not refresh the draft away, and must
// stay retryable without duplicating the write.

type WriteCall = { model: string; ids: number[]; vals: Record<string, unknown>; ifMatch?: string };
type CreateCall = { model: string; vals: Record<string, unknown> };
type Feedback = { kind: string; message: string };

type Harness = {
  actions: ReturnType<typeof useRecordFormActions>;
  refs: {
    dirtyFieldSet: Set<string>;
    submissionFeedback: Ref<Feedback | null>;
    busyKind: Ref<string | null>;
    originalValues: Ref<Record<string, unknown>>;
    validationErrors: Ref<string[]>;
    recordVersionToken: Ref<string>;
    recordReadRevision: Ref<number>;
    canSave: Ref<boolean>;
  };
  calls: {
    writes: WriteCall[];
    creates: CreateCall[];
    reloads: number;
    sessionRefreshes: number;
    relationCreatePrechecks: number;
    created: number[];
    clearedIntakes: Array<{ key: string; policyVersion: number; scope: string; draftToken: string } | null>;
    redirects: unknown[];
    completedActivities: string[];
    completionRedirectCounts: number[];
  };
  failWrite: (error: unknown) => void;
  succeedWrite: (result?: unknown) => void;
  onWrite: (callback: () => unknown) => void;
  failCreate: (error: unknown) => void;
  succeedCreate: (id?: number) => void;
};

function buildHarness(options: {
  recordId: number | null;
  formData: Record<string, unknown>;
  originalValues: Record<string, unknown>;
  dirty: string[];
  uploadFails?: boolean;
  versionToken?: string;
  refreshPolicy?: ContractAction['refreshPolicy'];
  refreshFailure?: Error;
  sessionRefreshFailure?: Error;
  readMissing?: boolean;
  revokeOnReload?: boolean;
  one2many?: boolean;
}): Harness {
  const calls: Harness['calls'] = {
    writes: [], creates: [], reloads: 0, sessionRefreshes: 0, relationCreatePrechecks: 0, created: [], clearedIntakes: [], redirects: [],
    completedActivities: [], completionRedirectCounts: [],
  };

  let writeBehavior: () => Promise<unknown> = async () => ({});
  let createBehavior: () => Promise<{ id: number }> = async () => ({ id: 900 });

  const dirtyFieldSet = new Set<string>(options.dirty);
  const submissionFeedback = ref<Feedback | null>(null);
  const busyKind = ref<string | null>(null);
  const canSave = ref(true);
  const recordVersionToken = ref(options.versionToken ?? '');
  const recordReadRevision = ref(0);
  const originalValues = ref<Record<string, unknown>>({ ...options.originalValues });
  const validationErrors = ref<string[]>([]);
  const router = { replace: async (target: unknown) => { calls.redirects.push(target); } };

  const dependencies: Record<string, unknown> = {
    ApiError,
    buildFormRequestContext: () => ({}),
    buildSaveRecordPayload,
    busy: ref(false),
    busyKind,
    canSave,
    hasChanges: { get value() { return dirtyFieldSet.size > 0; } },
    captureIntakeAutosave: () => ({ key: 'draft:create-1', policyVersion: 1, scope: 'project_intake_standard', draftToken: 'draft-token-1' }),
    clearIntakeAutosave: (captured: { key: string; policyVersion: number; scope: string; draftToken: string } | null) => {
      calls.clearedIntakes.push(captured);
    },
    collectSceneValidationPrecheckErrors: () => [] as string[],
    // Mirrors the real runtime: a relation draft is handed to the write payload
    // as an Odoo command list, not as a bare id array.
    collectWritableValues: () => ({
      title: options.formData.title,
      links: [[6, 0, [...((options.formData.links as number[]) ?? [])]]],
    }),
    contract: ref({}),
    contractSaveAction: ref({ label: '保存', refreshPolicy: options.refreshPolicy }),
    comparableFieldValue: (_name: string, value: unknown) => JSON.stringify(value ?? null),
    createContractFormRecord: async (params: CreateCall) => {
      calls.creates.push(params);
      const created = await createBehavior();
      calls.created.push(created.id);
      return created;
    },
    dirtyFieldSet,
    executeProjectionRefresh,
    focusFirstValidationError: async () => undefined,
    formConflict: ref(false),
    formCreateContextFromState: () => ({}),
    // The shipped composable keys every save operation to the bound surface, so
    // the harness must publish the same surface identity inputs the page does:
    // component activity, route identity, route owner identity and session scope.
    isComponentActive: ref(true),
    formRouteIdentity: () => 'x.document|action|1|||',
    formRouteOwnerIdentity: () => 'action|1',
    formData: options.formData,
    formUiLabel: (key: string) => key,
    formFields: ref({ title: { type: 'char' }, links: { type: options.one2many ? 'one2many' : 'many2many' } }),
    isWritableFieldVisible: () => true,
    layoutNodes: ref([]),
    model: ref('x.document'),
    navigateCreatedRecord: async (target: unknown) => { calls.redirects.push(target); return true; },
    normalizeFieldValue: (_name: string, value: unknown) => value,
    onErrorCaptured: () => undefined,
    one2manyValidation: ref({ cellErrors: {}, issues: [] }),
    originalValues,
    recordId: ref(options.recordId),
    route: { fullPath: '/action/1', path: '/action/1', query: {} },
    recordVersionPolicy: () => options.versionToken === undefined
      ? null : { tokenField: 'write_date', strategy: 'write_date_if_match' },
    recordVersionToken,
    recordReadRevision,
    reload: async () => {
      calls.reloads += 1;
      if (options.refreshFailure) throw options.refreshFailure;
      if (options.readMissing) return;
      originalValues.value = { ...options.formData };
      recordReadRevision.value += 1;
      if (options.versionToken !== undefined) recordVersionToken.value = 'scoped-read-version';
      if (options.revokeOnReload) canSave.value = false;
    },
    resolvePendingInlineRelationCreates: async () => {
      calls.relationCreatePrechecks += 1;
      return [] as string[];
    },
    resolvePendingMany2manyTagCreates: async () => [] as string[],
    router,
    sanitizeUiErrorMessage,
    session: {
      loadAppInit: async () => {
        calls.sessionRefreshes += 1;
        if (options.sessionRefreshFailure) throw options.sessionRefreshFailure;
      },
      recordIntentTrace: () => undefined,
      logout: async () => undefined,
      token: 'harness-token',
      user: { id: 1 },
      recordContext: {},
      activeActivityPageKey: 'new:x.document:page:create-1',
      completeCreatedActivityPage: (key: string) => {
        calls.completedActivities.push(key);
        calls.completionRedirectCounts.push(calls.redirects.length);
        return true;
      },
    },
    showOne2manyErrors: ref(false),
    snapshotOriginalFormValues,
    status: ref('ok'),
    submissionFeedback,
    uploadPendingNativeAttachments: async () => !options.uploadFails,
    v2ContractStore: ref({ snapshot: { pageInfo: { pageName: '付款申请' } } }),
    useFormPageLifecycleRuntime: () => undefined,
    // This harness has no required fields; use the real adopted empty registry.
    validateAdoptedFormSections: createStandardFormValidationRegistry(() => ({ pageType: 'record-form', reason: 'contract-record-view' } as const)).validateAdoptedFields,
    validateBeforeSaveRecord,
    validationErrors,
    validationFieldErrors: ref<Record<string, BusinessFieldError>>({}),
    writeContractFormRecord: async (params: WriteCall) => {
      calls.writes.push(params);
      return writeBehavior();
    },
  };

  const actions = useRecordFormActions(dependencies as never);

  return {
    actions,
    refs: { dirtyFieldSet, submissionFeedback, busyKind, originalValues, validationErrors, recordVersionToken, recordReadRevision, canSave },
    calls,
    failWrite: (error: unknown) => { writeBehavior = async () => { throw error; }; },
    succeedWrite: (result = {}) => { writeBehavior = async () => result; },
    onWrite: (callback) => { writeBehavior = async () => callback(); },
    failCreate: (error: unknown) => { createBehavior = async () => { throw error; }; },
    succeedCreate: (id = 900) => { createBehavior = async () => ({ id }); },
  };
}

const businessRejection = () => new ApiError('金额必须大于零', 422, 'trace-wf02', {
  reasonCode: 'USER_ERROR',
  errorCategory: 'validation',
  suggestedAction: 'fix_input',
  retryable: false,
});

// ---------------------------------------------------------------------------
// edit: business rejection keeps the draft, then a corrected retry succeeds
// ---------------------------------------------------------------------------
{
  const formData = { title: '修订标题', links: [9] };
  const harness = buildHarness({
    recordId: 501,
    formData,
    originalValues: { title: '原标题', links: [7] },
    dirty: ['title', 'links'],
  });
  const { actions, calls, refs } = harness;

  harness.failWrite(businessRejection());
  const rejected = await actions.saveRecord();
  assert.equal(rejected, false, 'a business rejection must not report a successful save');
  assert.deepEqual(Array.from(refs.dirtyFieldSet), ['title', 'links'], 'the field/relation draft must stay dirty');
  assert.deepEqual(formData, { title: '修订标题', links: [9] }, 'the typed draft must survive a rejection');
  assert.equal(calls.reloads, 0, 'a rejected save must not refresh the draft away');
  assert.equal(calls.writes.length, 1);
  assert.equal(refs.submissionFeedback.value?.kind, 'error', 'a rejection is reported as an error, never as success');
  assert.match(refs.submissionFeedback.value?.message ?? '', /金额必须大于零/, 'the user must see the business reason');
  assert.deepEqual(refs.validationErrors.value, ['金额必须大于零']);
  assert.equal(refs.busyKind.value, null, 'the save button must become operable again');

  harness.succeedWrite();
  const accepted = await actions.saveRecord();
  assert.equal(accepted, true, 'a corrected retry must succeed');
  assert.equal(calls.writes.length, 2, 'the retry writes exactly once');
  assert.deepEqual(calls.writes[1].vals, { title: '修订标题', links: [[6, 0, [9]]] }, 'the retry sends the corrected draft');
  assert.equal(refs.dirtyFieldSet.size, 0, 'a successful save clears the draft markers');
  assert.equal(refs.originalValues.value.title, '修订标题', 'a successful save re-baselines the draft');
  assert.equal(refs.submissionFeedback.value?.kind, 'success');
}

// ---------------------------------------------------------------------------
// duplicate clicks share one in-flight write (no duplicate submit)
// ---------------------------------------------------------------------------
{
  const harness = buildHarness({
    recordId: 501,
    formData: { title: '并发标题' },
    originalValues: { title: '原标题' },
    dirty: ['title'],
  });
  harness.failWrite(businessRejection());
  const first = harness.actions.saveRecord();
  const second = harness.actions.saveRecord();
  await Promise.all([first, second]);
  assert.equal(harness.calls.writes.length, 1, 'double-clicking save must not duplicate the write');
}

// ---------------------------------------------------------------------------
// create: rejection keeps the draft, retry creates exactly one record
// ---------------------------------------------------------------------------
{
  const formData = { title: '新建标题', links: [4] };
  const harness = buildHarness({ recordId: null, formData, originalValues: {}, dirty: ['title', 'links'] });
  const { actions, calls, refs } = harness;

  harness.failCreate(businessRejection());
  const rejected = await actions.saveRecord();
  assert.equal(rejected, false, 'a rejected create must not report success');
  assert.deepEqual(formData, { title: '新建标题', links: [4] }, 'the create draft must survive a rejection');
  assert.equal(calls.creates.length, 1, 'the rejected attempt really reached the create write');
  assert.equal(calls.created.length, 0, 'a rejected create leaves no record behind');
  assert.deepEqual(calls.clearedIntakes, [], 'a failed create keeps the initiating local draft');
  assert.equal(calls.reloads, 0);
  assert.equal(refs.dirtyFieldSet.has('title'), true, 'the create draft stays dirty');
  assert.equal(refs.submissionFeedback.value?.kind, 'error');

  harness.succeedCreate(900);
  const accepted = await actions.saveRecord();
  assert.equal(accepted, true, 'a corrected create must succeed');
  assert.equal(calls.creates.length, 2, 'the retry creates exactly once');
  assert.deepEqual(calls.created, [900], 'no duplicate record is created');
  assert.deepEqual(calls.clearedIntakes, [{ key: 'draft:create-1', policyVersion: 1, scope: 'project_intake_standard', draftToken: 'draft-token-1' }]);
  assert.deepEqual(calls.completedActivities, ['new:x.document:page:create-1'], 'the committed create page is retired');
  assert.deepEqual(calls.completionRedirectCounts, [1], 'retirement follows the completed record navigation');
}

// ---------------------------------------------------------------------------
// permission denial stays a distinct, non-silent outcome
// ---------------------------------------------------------------------------
{
  const formData = { title: '越权标题' };
  const harness = buildHarness({ recordId: 501, formData, originalValues: { title: '原标题' }, dirty: ['title'] });

  harness.failWrite(new ApiError('无写入权限', 403, 'trace-wf02', { reasonCode: 'PERMISSION_DENIED' }));
  const rejected = await harness.actions.saveRecord();

  assert.equal(rejected, false);
  assert.deepEqual(harness.calls.redirects, [{ name: 'access-denied' }], 'a permission denial routes to access-denied');
  assert.deepEqual(formData, { title: '越权标题' }, 'the draft is not discarded by the redirect');
  assert.equal(harness.refs.submissionFeedback.value, null, 'a permission denial is never reported as a successful save');
}

console.log('[contract-form-save-failure-recovery] PASS: edit-retry, single-flight, create-retry, permission-denial');

{
  const harness = buildHarness({ recordId: null, formData: { title: 'Create then submit' }, originalValues: {}, dirty: ['title'] });
  const outcome = await harness.actions.saveRecord(undefined, { navigateAfterCreate: false });
  assert.equal(outcome, 900, 'create-only mode returns the generated identity');
  assert.deepEqual(harness.calls.completedActivities, [], 'create-only mode keeps the source instance until the outer submit finishes');
  assert.equal(harness.actions.completeCreatedActivity(), true);
  assert.deepEqual(harness.calls.completedActivities, ['new:x.document:page:create-1']);
}
console.log('[contract-form-save-failure-recovery] create submit handoff defers source retirement PASS count=2');

{
  const harness = buildHarness({ recordId: null, formData: { title: 'Created before upload failure' }, originalValues: {}, dirty: ['title'], uploadFails: true });
  const outcome = await harness.actions.saveRecord(undefined, { navigateAfterCreate: false });
  assert.equal(outcome, false, 'upload failure must not proceed to submission');
  assert.deepEqual(harness.calls.created, [900]);
  assert.deepEqual(harness.calls.clearedIntakes, [{ key: 'draft:create-1', policyVersion: 1, scope: 'project_intake_standard', draftToken: 'draft-token-1' }], 'record identity clears the draft before attachment failure handling');
  assert.equal(harness.calls.creates.length, 1);
  assert.deepEqual(harness.calls.completedActivities, ['new:x.document:page:create-1']);
  assert.deepEqual(harness.calls.completionRedirectCounts, [1]);
  assert.equal(harness.calls.redirects.length, 1);
  const { ownsOperation, ...redirect } = harness.calls.redirects[0] as {
    ownsOperation: () => boolean; createdId: number; refreshPolicy?: unknown; recovery: string;
  };
  assert.equal(typeof ownsOperation, 'function');
  assert.deepEqual(redirect, { createdId: 900, refreshPolicy: undefined, recovery: 'upload' });
  assert.equal(harness.calls.reloads, 0, 'never reload the empty new route');
}
console.log('[contract-form-save-failure-recovery] post-create upload failure opens generated record PASS count=1');

{
  const draft = { recordId: 7, formData: { title: 'New title' }, originalValues: { title: 'Old title' }, dirty: ['title'] };
  const missing = buildHarness({ ...draft, versionToken: '' });
  assert.equal(await missing.actions.saveRecord(), false);
  assert.equal(missing.calls.writes.length, 0);
  assert.equal(missing.calls.reloads, 0);
  assert.equal(missing.calls.relationCreatePrechecks, 0);
  assert.deepEqual([...missing.refs.dirtyFieldSet], ['title']);
  assert.match(missing.refs.submissionFeedback.value?.message ?? '', /记录版本/);

  const versioned = buildHarness({ ...draft, versionToken: 'scoped-read-version' });
  assert.equal(await versioned.actions.saveRecord(), true);
  assert.equal(versioned.calls.writes.length, 1);
  assert.equal(versioned.calls.writes[0].ifMatch, 'scoped-read-version');
}
console.log('[contract-form-save-failure-recovery] declared record version PASS count=2');

function refreshDraft() {
  return { recordId: 7, formData: { title: 'Submitted title' }, originalValues: { title: 'Old title' }, dirty: ['title'] };
}

{
  const draft = refreshDraft();
  const form = buildHarness({
    ...draft, versionToken: 'initial', refreshPolicy: { on_success: [], mode: 'none' },
  });
  form.succeedWrite({ ids: [7], record_version: 'accepted-version' });
  assert.equal(await form.actions.saveRecord(), true);
  assert.equal(form.refs.submissionFeedback.value?.kind, 'success');
  assert.equal(form.calls.reloads, 0);
  assert.equal(form.calls.sessionRefreshes, 0);
  assert.equal(form.refs.recordVersionToken.value, 'accepted-version');
  draft.formData.title = 'Second title';
  form.refs.dirtyFieldSet.add('title');
  form.succeedWrite({ ids: [7], record_version: 'second-version' });
  assert.equal(await form.actions.saveRecord(), true);
  assert.equal(form.calls.writes[1].ifMatch, 'accepted-version');
}

{
  const form = buildHarness({ ...refreshDraft(), refreshPolicy: {
    on_success: ['workbench_projection', 'role_surface_projection'],
  } });
  assert.equal(await form.actions.saveRecord(), true);
  assert.equal(form.calls.reloads, 0);
  assert.equal(form.calls.sessionRefreshes, 1);
}

{
  const form = buildHarness({
    ...refreshDraft(), versionToken: 'initial', refreshPolicy: { on_success: ['scene_projection'] }, revokeOnReload: true,
  });
  assert.equal(await form.actions.saveRecord(), true);
  assert.equal(form.calls.reloads, 1);
  assert.equal(form.refs.recordVersionToken.value, 'scoped-read-version');
  assert.equal(form.refs.canSave.value, false);
  assert.equal(form.refs.submissionFeedback.value?.kind, 'success');
}

{
  const form = buildHarness({
    ...refreshDraft(), refreshPolicy: { on_success: ['scene_projection'] },
    refreshFailure: new ApiError('refresh denied', 403, 'after-write'),
  });
  assert.equal(await form.actions.saveRecord(), true);
  assert.equal(form.calls.reloads, 1);
  assert.equal(form.calls.redirects.length, 0);
  assert.equal(form.refs.submissionFeedback.value?.kind, 'warn');
  assert.match(form.refs.submissionFeedback.value?.message ?? '', /已写入/);
  assert.equal(await form.actions.ensureSavedBeforeRecordAction(), false);
  assert.equal(form.calls.writes.length, 1);
}

for (const result of [{ ids: [8], record_version: 'other-version' }, { ids: [7] }]) {
  const form = buildHarness({ ...refreshDraft(), versionToken: 'initial', refreshPolicy: { on_success: [] } });
  form.succeedWrite(result);
  assert.equal(await form.actions.saveRecord(), true);
  assert.equal(form.calls.reloads, 0);
  assert.equal(form.refs.recordVersionToken.value, '');
  assert.equal(form.refs.submissionFeedback.value?.kind, 'warn');
  assert.equal(await form.actions.saveRecord(), false);
  assert.equal(form.calls.writes.length, 1);
}

{
  const form = buildHarness({
    ...refreshDraft(), formData: { title: 'Submitted title', links: [7] },
    dirty: ['links'], one2many: true, refreshPolicy: { on_success: [] },
  });
  assert.equal(await form.actions.saveRecord(), true);
  assert.equal(form.refs.submissionFeedback.value?.kind, 'warn');
  assert.equal(await form.actions.ensureSavedBeforeRecordAction(), false);
  form.refs.originalValues.value = { ...form.refs.originalValues.value };
  assert.equal(await form.actions.ensureSavedBeforeRecordAction(), false);
  form.refs.recordReadRevision.value += 1;
  assert.equal(await form.actions.ensureSavedBeforeRecordAction(), true);
  assert.equal(form.calls.writes.length, 1);
}

{
  const draft = refreshDraft();
  const form = buildHarness({ ...draft, refreshPolicy: { on_success: ['scene_projection'] } });
  form.onWrite(() => { draft.formData.title = 'Still editing'; });
  assert.equal(await form.actions.saveRecord(), true);
  assert.equal(form.refs.originalValues.value.title, 'Submitted title');
  assert.equal(draft.formData.title, 'Still editing');
  assert.deepEqual([...form.refs.dirtyFieldSet], ['title']);
  assert.equal(form.calls.reloads, 0);
  assert.equal(await form.actions.ensureSavedBeforeRecordAction(), false);
}

{
  const form = buildHarness({
    ...refreshDraft(), versionToken: 'initial',
    refreshPolicy: { on_success: ['workbench_projection'] }, sessionRefreshFailure: new Error('offline'),
  });
  form.succeedWrite({ ids: [7], record_version: 'accepted-version' });
  assert.equal(await form.actions.saveRecord(), true);
  assert.equal(form.refs.submissionFeedback.value?.kind, 'warn');
  assert.equal(await form.actions.ensureSavedBeforeRecordAction(), true);
  assert.equal(form.calls.reloads, 0);
}

{
  const form = buildHarness({
    ...refreshDraft(), refreshPolicy: { on_success: ['scene_projection'] }, readMissing: true,
  });
  assert.equal(await form.actions.saveRecord(), true);
  assert.equal(form.refs.submissionFeedback.value?.kind, 'warn');
  assert.equal(await form.actions.ensureSavedBeforeRecordAction(), false);
  assert.equal(form.calls.reloads, 1);
}

console.log('[contract-form-save-failure-recovery] declared refresh settlement PASS cases=10');
