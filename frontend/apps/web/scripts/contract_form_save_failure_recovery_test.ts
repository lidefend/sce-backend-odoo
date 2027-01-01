import './browser_globals_shim';
import { createPinia, setActivePinia } from 'pinia';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { ref, shallowRef, type Ref } from 'vue';

import { currentContextEpoch } from '../src/app/contextEpoch';
import { resolveRecordWritePolicy, resolveRecordWriteReceipt, type RecordWriteBaseline } from '../src/pages/contractForm/recordWriteProtocol';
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

type WriteCall = { model: string; ids: number[]; vals: Record<string, unknown>; ifMatch?: string; returnFields?: readonly string[]; context?: Record<string, unknown> };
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
    recordWriteBaseline: Ref<RecordWriteBaseline | null>;
    requestContext: Ref<Record<string, unknown>>;
    recordMissing: Ref<boolean>;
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
  reloadVersionToken?: string;
  refreshPolicy?: ContractAction['refreshPolicy'];
  refreshFailure?: Error;
  sessionRefreshFailure?: Error;
  readMissing?: boolean;
  revokeOnReload?: boolean;
  one2many?: boolean;
  onchange?: { pending: () => boolean; settle: () => Promise<boolean> };
  child?: { issues: () => string[]; settle: (ownsSave: () => boolean) => Promise<boolean> };
  onInlineRelationsPrepared?: () => void;
  onScenePrecheck?: () => void;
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
  const requestContext = ref<Record<string, unknown>>({ current_project_id: 17 });
  const buildBaseline = (token: string): RecordWriteBaseline => ({
    token, model: 'x.document', recordId: options.recordId ?? 0,
    contextEpoch: currentContextEpoch(), actorId: 1, context: { ...requestContext.value }, returnFields: ['id', 'title', 'links'],
  });
  const recordWriteBaseline = shallowRef<RecordWriteBaseline | null>(options.versionToken ? buildBaseline(options.versionToken) : null);
  const recordMissing = ref(false);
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
    collectSceneValidationPrecheckErrors: () => {
      options.onScenePrecheck?.();
      return [] as string[];
    },
    hasPendingOnchange: options.onchange?.pending,
    runOnchangeRoundtrip: options.onchange?.settle,
    one2manySettlementIssues: options.child?.issues,
    settleOne2manyChanges: options.child?.settle,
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
      ? null : { tokenField: '_sc_record_version', conflictReasonCode: 'RECORD_VERSION_CONFLICT', conflictMessage: '请重新核对服务端记录。' },
    recordWriteBaseline,
    applyRecordWriteProjection: (row: Record<string, unknown>, baseline: RecordWriteBaseline, readyForWrite = true) => {
      for (const key of Object.keys(options.formData)) delete options.formData[key];
      Object.assign(options.formData, row);
      originalValues.value = { ...row };
      dirtyFieldSet.clear();
      recordReadRevision.value += 1;
      recordWriteBaseline.value = readyForWrite ? baseline : null;
    },
    markRecordWriteUnavailable: (preserveDraft: boolean) => {
      recordWriteBaseline.value = null;
      recordMissing.value = true;
      if (!preserveDraft) {
        for (const key of Object.keys(options.formData)) delete options.formData[key];
        dirtyFieldSet.clear();
      }
    },
    recordReadRevision,
    reload: async () => {
      calls.reloads += 1;
      if (options.refreshFailure) throw options.refreshFailure;
      if (options.readMissing) return;
      originalValues.value = { ...options.formData };
      recordReadRevision.value += 1;
      if (options.versionToken !== undefined) recordWriteBaseline.value = buildBaseline(options.reloadVersionToken ?? SCOPED_VERSION);
      if (options.revokeOnReload) canSave.value = false;
    },
    resolvePendingInlineRelationCreates: async () => {
      calls.relationCreatePrechecks += 1;
      options.onInlineRelationsPrepared?.();
      return [] as string[];
    },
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
    v2ContractStore: ref({ snapshot: {
      pageInfo: { pageName: '付款申请' },
      dataContract: { dataMeta: { sourceContext: { get context() { return requestContext.value; } } } },
    } }),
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
    refs: { dirtyFieldSet, submissionFeedback, busyKind, originalValues, validationErrors, recordWriteBaseline, requestContext, recordMissing, recordReadRevision, canSave },
    calls,
    failWrite: (error: unknown) => { writeBehavior = async () => { throw error; }; },
    succeedWrite: (result = {}) => { writeBehavior = async () => result; },
    onWrite: (callback) => { writeBehavior = async () => callback(); },
    failCreate: (error: unknown) => { createBehavior = async () => { throw error; }; },
    succeedCreate: (id = 900) => { createBehavior = async () => ({ id }); },
  };
}

{
  const formData = { title: 'Typed before derivation', links: [] };
  const started = Promise.withResolvers<void>();
  const settled = Promise.withResolvers<void>();
  let pending = true;
  const harness = buildHarness({
    recordId: 18, formData, originalValues: { title: 'Original', links: [] }, dirty: ['title'],
    onchange: {
      pending: () => pending,
      settle: async () => {
        started.resolve();
        await settled.promise;
        formData.title = 'Settled by onchange';
        pending = false;
        return true;
      },
    },
  });
  const saving = harness.actions.saveRecord();
  await started.promise;
  assert.deepEqual(harness.calls.writes, []);
  assert.equal(harness.calls.relationCreatePrechecks, 0);
  settled.resolve();
  assert.equal(await saving, true);
  assert.equal(harness.calls.writes[0]?.vals.title, 'Settled by onchange');
}

{
  const formData = { title: 'Preserve this draft', links: [] };
  const harness = buildHarness({
    recordId: 18, formData, originalValues: { title: 'Original', links: [] }, dirty: ['title'],
    onchange: { pending: () => true, settle: async () => false },
  });
  assert.equal(await harness.actions.saveRecord(), false);
  assert.equal(harness.calls.relationCreatePrechecks, 0);
  assert.deepEqual(harness.calls.writes, []);
  assert.equal(formData.title, 'Preserve this draft');
  assert.match(harness.refs.submissionFeedback.value?.message ?? '', /字段联动尚未结算/);
}

{
  const formData = { title: 'Before relation resolution', links: [] as number[] };
  const prechecks: string[] = [];
  let pending = false;
  let settled = 0;
  const harness = buildHarness({
    recordId: 18, formData, originalValues: { title: 'Original', links: [] }, dirty: ['title', 'links'],
    onInlineRelationsPrepared: () => {
      formData.links = [71];
      pending = true;
    },
    onScenePrecheck: () => prechecks.push(formData.title),
    onchange: {
      pending: () => pending,
      settle: async () => {
        settled += 1;
        formData.title = 'Derived from the resolved relation';
        pending = false;
        return true;
      },
    },
  });
  assert.equal(await harness.actions.saveRecord(), true);
  assert.equal(settled, 1);
  assert.equal(harness.calls.relationCreatePrechecks, 1, 'a fresh validation cannot replay relation creation');
  assert.deepEqual(prechecks, ['Before relation resolution', 'Derived from the resolved relation']);
  assert.equal(harness.calls.writes[0]?.vals.title, 'Derived from the resolved relation');
}
console.log('[record-save-onchange] PASS checks=3');

{
  const harness = buildHarness({
    recordId: 18, formData: { title: 'Draft' }, originalValues: { title: 'Original' }, dirty: ['title'],
    child: { issues: () => ['明细初始化尚未完成，请稍后保存'], settle: async () => false },
  });
  assert.equal(await harness.actions.saveRecord(), false);
  assert.deepEqual(harness.calls.writes, []);
  assert.equal(harness.calls.relationCreatePrechecks, 0);
  assert.match(harness.refs.submissionFeedback.value?.message ?? '', /明细初始化尚未完成/);
}

{
  const events: string[] = [];
  const formData = { title: 'Draft' };
  let childPending = true;
  let parentPending = false;
  const harness = buildHarness({
    recordId: 18, formData, originalValues: { title: 'Original' }, dirty: ['title'],
    child: {
      issues: () => childPending ? ['明细联动尚未结算'] : [],
      settle: async (ownsSave) => {
        assert.equal(ownsSave(), true);
        events.push('child');
        childPending = false;
        parentPending = true;
        return true;
      },
    },
    onchange: {
      pending: () => parentPending,
      settle: async () => {
        events.push('parent');
        formData.title = 'Derived from settled lines';
        parentPending = false;
        return true;
      },
    },
    onScenePrecheck: () => events.push('validation'),
  });
  assert.equal(await harness.actions.saveRecord(), true);
  assert.deepEqual(events, ['child', 'parent', 'validation']);
  assert.equal(harness.calls.writes[0]?.vals.title, 'Derived from settled lines');
}

{
  let defaultStarted = false;
  const harness = buildHarness({
    recordId: 18, formData: { title: 'Draft' }, originalValues: { title: 'Original' }, dirty: ['title'],
    child: {
      issues: () => defaultStarted ? ['明细初始化尚未完成，请稍后保存'] : [],
      settle: async () => assert.fail('the original draft had no pending child work'),
    },
    onScenePrecheck: () => { defaultStarted = true; },
  });
  assert.equal(await harness.actions.saveRecord(), false);
  assert.deepEqual(harness.calls.writes, []);
  assert.match(harness.refs.submissionFeedback.value?.message ?? '', /明细初始化尚未完成/);
}
console.log('[record-save-child-onchange] PASS checks=3');

const SCOPED_VERSION = `row:${'a'.repeat(64)}`;
const ACCEPTED_VERSION = `row:${'b'.repeat(64)}`;
const NEXT_VERSION = `row:${'c'.repeat(64)}`;
const fullReceipt = (token: string, record: Record<string, unknown> = {}) => ({
  ids: [7], record_status: 'available', record_version: token,
  record: { id: 7, title: 'Server-normalized title', links: [], ...record },
  field_results: [{ status: 'available' }, { status: 'available' }, { status: 'available' }],
});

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
// permission denial preserves an operation-scoped draft and recovery context
// ---------------------------------------------------------------------------
{
  const formData = { title: '越权标题' };
  const harness = buildHarness({ recordId: 501, formData, originalValues: { title: '原标题' }, dirty: ['title'] });

  harness.failWrite(new ApiError('无写入权限', 403, 'trace-wf02', { reasonCode: 'PERMISSION_DENIED' }));
  const rejected = await harness.actions.saveRecord();

  assert.equal(rejected, false);
  assert.deepEqual(harness.calls.redirects, [], 'a save denial must not discard the form by navigating away');
  assert.deepEqual(formData, { title: '越权标题' }, 'the edited draft must remain available for recovery');
  assert.equal(harness.refs.dirtyFieldSet.has('title'), true, 'a denied save must not clear dirty state');
  assert.equal(harness.refs.submissionFeedback.value?.kind, 'error');
  assert.match(harness.refs.submissionFeedback.value?.message ?? '', /已保留当前填写内容/);
  assert.deepEqual(harness.refs.validationErrors.value, [harness.refs.submissionFeedback.value?.message]);

  const createForm = { title: '越权新建标题' };
  const createHarness = buildHarness({
    recordId: null,
    formData: createForm,
    originalValues: {},
    dirty: ['title'],
  });
  createHarness.failCreate(new ApiError('无创建权限', 403, 'trace-create-403', {
    reasonCode: 'PERMISSION_DENIED',
  }));
  const createRejected = await createHarness.actions.saveRecord();

  assert.equal(createRejected, false);
  assert.deepEqual(createHarness.calls.redirects, [], 'a create denial must keep the create page');
  assert.deepEqual(createForm, { title: '越权新建标题' }, 'the create draft must remain available');
  assert.deepEqual(createHarness.calls.clearedIntakes, [], 'a denied create must retain local autosave');
  assert.equal(createHarness.refs.dirtyFieldSet.has('title'), true);
  assert.equal(createHarness.refs.submissionFeedback.value?.kind, 'error');
  assert.match(createHarness.refs.submissionFeedback.value?.message ?? '', /创建该记录/);
}

{
  const formData = { title: '采购经办' };
  const form = buildHarness({ recordId: null, formData, originalValues: {}, dirty: ['title'] });
  form.failCreate(new ApiError('Failed to fetch', 0, 'lost-receipt', { reasonCode: 'NETWORK_ERROR' }));
  assert.equal(await form.actions.saveRecord(), false);
  assert.equal(form.calls.creates.length, 1);
  assert.deepEqual(form.calls.redirects, []);
  assert.deepEqual(form.calls.clearedIntakes, []);
  assert.equal(form.refs.dirtyFieldSet.has('title'), true);
  assert.deepEqual(formData, { title: '采购经办' });
  assert.match(form.refs.submissionFeedback.value?.message ?? '', /暂时无法确认保存结果/);
}
console.log('[contract-form-save-failure-recovery] PASS: missing create receipt retains draft');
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

  const versioned = buildHarness({ ...draft, versionToken: SCOPED_VERSION });
  assert.equal(await versioned.actions.saveRecord(), true);
  assert.equal(versioned.calls.writes.length, 1);
  assert.equal(versioned.calls.writes[0].ifMatch, SCOPED_VERSION);
  assert.deepEqual(versioned.calls.writes[0].returnFields, ['id', 'title', 'links']);
  assert.deepEqual(versioned.calls.writes[0].context, { current_project_id: 17 });
}
console.log('[contract-form-save-failure-recovery] declared record version PASS count=2');

function refreshDraft() {
  return { recordId: 7, formData: { title: 'Submitted title' }, originalValues: { title: 'Old title' }, dirty: ['title'] };
}

{
  const draft = refreshDraft();
  const form = buildHarness({
    ...draft, versionToken: SCOPED_VERSION, refreshPolicy: { on_success: [], mode: 'none' },
  });
  form.succeedWrite(fullReceipt(ACCEPTED_VERSION));
  assert.equal(await form.actions.saveRecord(), true);
  assert.equal(form.refs.submissionFeedback.value?.kind, 'success');
  assert.equal(form.calls.reloads, 0);
  assert.equal(form.calls.sessionRefreshes, 0);
  assert.equal(form.refs.recordWriteBaseline.value?.token, ACCEPTED_VERSION);
  assert.equal(draft.formData.title, 'Server-normalized title');
  draft.formData.title = 'Second title';
  form.refs.dirtyFieldSet.add('title');
  form.succeedWrite(fullReceipt(NEXT_VERSION));
  assert.equal(await form.actions.saveRecord(), true);
  assert.equal(form.calls.writes[1].ifMatch, ACCEPTED_VERSION);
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
    ...refreshDraft(), versionToken: SCOPED_VERSION, refreshPolicy: { on_success: ['scene_projection'] }, revokeOnReload: true,
  });
  assert.equal(await form.actions.saveRecord(), true);
  assert.equal(form.calls.reloads, 1);
  assert.equal(form.refs.recordWriteBaseline.value?.token, SCOPED_VERSION);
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
  const form = buildHarness({ ...refreshDraft(), versionToken: SCOPED_VERSION, refreshPolicy: { on_success: [] } });
  form.succeedWrite(result);
  assert.equal(await form.actions.saveRecord(), true);
  assert.equal(form.calls.reloads, 0);
  assert.equal(form.refs.recordWriteBaseline.value, null);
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
    ...refreshDraft(), versionToken: SCOPED_VERSION,
    refreshPolicy: { on_success: ['workbench_projection'] }, sessionRefreshFailure: new Error('offline'),
  });
  form.succeedWrite(fullReceipt(ACCEPTED_VERSION));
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

{
  const schema = JSON.parse(readFileSync(
    'docs/architecture/unified_page_contract_v2/unified_page_contract_v2.schema.json', 'utf8',
  ));
  const properties = schema.$defs.recordVersionPolicy.properties;
  const constants = (entries: Record<string, { const?: unknown }>) => Object.fromEntries(
    Object.entries(entries).filter(([, value]) => 'const' in value).map(([name, value]) => [name, value.const]),
  );
  const strict = {
    ...constants(properties),
    conflict_message: '请重新核对服务端记录。',
    receipt: {
      ...constants(properties.receipt.properties),
      field_results: { ...constants(properties.receipt.properties.field_results.properties),
        reasons: constants(properties.receipt.properties.field_results.properties.reasons.properties) },
    },
  };
  assert.deepEqual(resolveRecordWritePolicy(strict), {
    tokenField: '_sc_record_version', conflictReasonCode: 'RECORD_VERSION_CONFLICT', conflictMessage: '请重新核对服务端记录。',
  });
  assert.equal(resolveRecordWritePolicy(undefined), null);
  assert.throws(() => resolveRecordWritePolicy({ ...strict, strategy: 'write_date_if_match' }), { name: 'ContractGapError' });
  assert.throws(() => resolveRecordWritePolicy({ ...strict, receipt: { ...strict.receipt, fields_required: false } }), { name: 'ContractGapError' });
  assert.throws(() => resolveRecordWritePolicy({ ...strict, receipt: { ...strict.receipt, field_results: undefined } }),
    { name: 'ContractGapError' });
  assert.throws(() => resolveRecordWritePolicy({ ...strict, receipt: { ...strict.receipt,
    field_results: { ...strict.receipt.field_results, mapping: 'arbitrary' } } }), { name: 'ContractGapError' });
  const authorizedBaseline: RecordWriteBaseline = { model: 'x.record', recordId: 7, contextEpoch: 1, actorId: 2,
    context: {}, token: 'row:before', returnFields: ['id', 'title', 'links'] };
  const response = { ids: [7], record_version: 'row:after', record_status: 'available', record: { id: 7, title: false },
    field_results: [{ status: 'available' }, { status: 'available' }, { status: 'omitted', reason: 'unavailable' }] };
  const checked = resolveRecordWriteReceipt(response, authorizedBaseline);
  assert.equal(checked.kind, 'restricted');
  if (checked.kind === 'restricted') assert.deepEqual(checked.baseline.returnFields, ['id', 'title']);
  assert.equal(resolveRecordWriteReceipt({ ...response, field_results: undefined }, authorizedBaseline).kind, 'invalid');
  assert.equal(resolveRecordWriteReceipt({ ...response, record: { ...response.record, links: [12] } }, authorizedBaseline).kind, 'invalid');
}

{
  const form = buildHarness({ ...refreshDraft(), versionToken: '2026-12-11 08:00:00' });
  assert.equal(await form.actions.saveRecord(), false);
  assert.equal(form.calls.writes.length, 0);
  assert.equal(form.calls.relationCreatePrechecks, 0);
}

{
  const form = buildHarness({ ...refreshDraft(), versionToken: SCOPED_VERSION });
  form.refs.requestContext.value = { current_project_id: 18 };
  assert.equal(await form.actions.saveRecord(), false);
  assert.equal(form.calls.writes.length, 0);
}

for (const field of ['recordId', 'contextEpoch', 'actorId'] as const) {
  const form = buildHarness({ ...refreshDraft(), versionToken: SCOPED_VERSION });
  const baseline = form.refs.recordWriteBaseline.value!;
  form.refs.recordWriteBaseline.value = { ...baseline, [field]: Number(baseline[field]) + 1 };
  assert.equal(await form.actions.saveRecord(), false);
  assert.equal(form.calls.writes.length, 0);
}

{
  const form = buildHarness({ ...refreshDraft(), versionToken: SCOPED_VERSION });
  form.succeedWrite({ ids: [7], record_status: 'unavailable', record_version: ACCEPTED_VERSION });
  assert.equal(await form.actions.saveRecord(), true);
  assert.equal(form.refs.recordMissing.value, true);
  assert.equal(form.refs.recordWriteBaseline.value, null);
  assert.equal(await form.actions.ensureSavedBeforeRecordAction(), false);
  assert.equal(form.calls.reloads, 0);
}

for (const invalid of [fullReceipt(SCOPED_VERSION), fullReceipt(ACCEPTED_VERSION, { id: 8 }), {
  ...fullReceipt(ACCEPTED_VERSION), record: { title: 'Missing record identity' },
}]) {
  const draft = refreshDraft();
  const form = buildHarness({ ...draft, versionToken: SCOPED_VERSION });
  form.succeedWrite(invalid);
  assert.equal(await form.actions.saveRecord(), true);
  assert.equal(draft.formData.title, 'Submitted title');
  assert.equal(form.refs.recordWriteBaseline.value, null);
  assert.equal(await form.actions.ensureSavedBeforeRecordAction(), false);
}

{
  const draft = { ...refreshDraft(), formData: { title: 'Submitted title', links: [7] }, dirty: ['links'] };
  const form = buildHarness({ ...draft, versionToken: SCOPED_VERSION, one2many: true });
  form.succeedWrite(fullReceipt(ACCEPTED_VERSION, { links: [9] }));
  assert.equal(await form.actions.saveRecord(), true);
  assert.deepEqual(draft.formData.links, [9]);
  assert.equal(form.calls.reloads, 0);
  assert.equal(await form.actions.ensureSavedBeforeRecordAction(), true);
}
{
  setActivePinia(createPinia());
  const { writeRecord } = await import('../src/api/data');
  const fetchBefore = globalThis.fetch;
  const wires: Array<{ intent: string; params: Record<string, unknown> }> = [];
  globalThis.fetch = (async (_url, init) => {
    wires.push(JSON.parse(String(init?.body)));
    return new Response(JSON.stringify({ ok: true, data: fullReceipt(ACCEPTED_VERSION), meta: {} }), { status: 200 });
  }) as typeof fetch;
  try {
    const input = { model: 'x.document', ids: [7], vals: { title: 'Draft' }, context: { current_project_id: 17 } };
    const response = await writeRecord({ ...input, ifMatch: SCOPED_VERSION, returnFields: ['id', 'title', 'links'] });
    assert.equal(response.record_version, ACCEPTED_VERSION);
    assert.equal(wires[0].intent, 'api.data');
    assert.deepEqual(wires[0].params, {
      ...input, op: 'write', if_match: SCOPED_VERSION, return_fields: ['id', 'title', 'links'],
    });
    await writeRecord(input);
    assert.deepEqual(wires[1].params, { ...input, op: 'write' });
  } finally {
    globalThis.fetch = fetchBefore;
  }
}

{
  const draft = refreshDraft();
  const form = buildHarness({ ...draft, versionToken: SCOPED_VERSION });
  form.failWrite(new ApiError('record changed', 409, 'conflict-trace', { reasonCode: 'RECORD_VERSION_CONFLICT' }));
  assert.equal(await form.actions.saveRecord(), false);
  assert.equal(form.refs.recordWriteBaseline.value, null);
  assert.equal(draft.formData.title, 'Submitted title');
  assert.deepEqual([...form.refs.dirtyFieldSet], ['title']);
  assert.deepEqual(form.refs.validationErrors.value, ['请重新核对服务端记录。']);
  assert.equal(await form.actions.saveRecord(), false);
  assert.equal(form.calls.writes.length, 1);
}

{
  const draft = refreshDraft();
  const form = buildHarness({ ...draft, versionToken: SCOPED_VERSION });
  form.onWrite(() => {
    draft.formData.title = 'Later draft';
    return { ids: [7], record_status: 'unavailable', record_version: ACCEPTED_VERSION };
  });
  assert.equal(await form.actions.saveRecord(), true);
  assert.equal(form.refs.recordMissing.value, true);
  assert.equal(draft.formData.title, 'Later draft');
  assert.equal(form.refs.recordWriteBaseline.value, null);
}

{
  const draft = refreshDraft();
  const form = buildHarness({ ...draft, versionToken: SCOPED_VERSION });
  form.onWrite(() => {
    form.refs.requestContext.value = { current_project_id: 18 };
    return fullReceipt(ACCEPTED_VERSION);
  });
  assert.equal(await form.actions.saveRecord(), true);
  assert.equal(draft.formData.title, 'Submitted title');
  assert.equal(form.refs.recordWriteBaseline.value, null);
  assert.equal(await form.actions.ensureSavedBeforeRecordAction(), false);
}

const restrictedReceipt = {
  ...fullReceipt(ACCEPTED_VERSION),
  record: { id: 7, title: 'Confirmed readable field' },
  field_results: [{ status: 'available' }, { status: 'available' }, { status: 'omitted', reason: 'unavailable' }],
};
for (const refreshPolicy of [undefined, { on_success: ['scene_projection'] }]) {
  const draft = { ...refreshDraft(), formData: { title: 'Submitted title', links: [77] } };
  const form = buildHarness({ ...draft, versionToken: SCOPED_VERSION, reloadVersionToken: ACCEPTED_VERSION, refreshPolicy });
  form.succeedWrite(restrictedReceipt);
  assert.equal(await form.actions.saveRecord(), true);
  assert.deepEqual(draft.formData, { id: 7, title: 'Confirmed readable field' });
  assert.equal(form.calls.reloads, 1, 'refresh the narrowed projection once with either policy');
  assert.equal(form.refs.recordWriteBaseline.value?.token, ACCEPTED_VERSION);
  assert.equal(await form.actions.ensureSavedBeforeRecordAction(), true);
  assert.equal(form.calls.writes.length, 1);
}
for (const failedRead of [{ readMissing: true }, { refreshFailure: new Error('readback unavailable') }]) {
  const draft = { ...refreshDraft(), formData: { title: 'Submitted title', links: [77] } };
  const form = buildHarness({ ...draft, versionToken: SCOPED_VERSION, ...failedRead });
  form.succeedWrite(restrictedReceipt);
  assert.equal(await form.actions.saveRecord(), true);
  assert.deepEqual(draft.formData, { id: 7, title: 'Confirmed readable field' });
  assert.equal(form.refs.recordWriteBaseline.value, null);
  assert.equal(form.refs.submissionFeedback.value?.kind, 'warn');
  assert.equal(await form.actions.ensureSavedBeforeRecordAction(), false);
  assert.equal(form.calls.writes.length, 1);
}
{
  const draft = refreshDraft();
  const form = buildHarness({ ...draft, versionToken: SCOPED_VERSION });
  form.onWrite(() => {
    draft.formData.title = 'Later draft';
    return restrictedReceipt;
  });
  assert.equal(await form.actions.saveRecord(), true);
  assert.equal(draft.formData.title, 'Later draft');
  assert.equal(form.calls.reloads, 0);
  assert.equal(await form.actions.ensureSavedBeforeRecordAction(), false);
}
console.log('[record-versioned-write] PASS restricted-projection=5');

console.log('[record-versioned-write] PASS cases=15');
