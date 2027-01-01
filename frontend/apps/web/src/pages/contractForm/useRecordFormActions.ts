/* eslint-disable @typescript-eslint/no-explicit-any */
import { getCurrentScope, onScopeDispose, ref, watch } from 'vue';
import { currentContextEpoch } from '../../app/contextEpoch';
import { useRecordFormDesignerActions, type FormDesignerActionDependencies } from './useRecordFormDesignerActions';
import { useRecordFormDesignerNavigation } from './useRecordFormDesignerNavigation';
import type { ContractAction, LayoutNode } from './types';
import { fieldType } from './fieldUtils';
import { resolveContractFormReadContext } from './contractRuntimeVm';
import { matchesRecordWriteScope, resolveRecordWriteReceipt, type RecordWriteBaseline, type RecordWritePolicy } from './recordWriteProtocol';
import {
  decodeServerFieldErrors,
  indexBusinessFieldErrors,
} from '../../app/businessValidationError';
import {
  buildRequiredFieldErrorPayload,
  canonicalizeSubmissionValues,
  createSingleFlightSave,
  collectRequiredFieldValidation,
} from './saveRecordHelpers';
import {
  consumerComponentTrace,
  consumerErrorDefect,
  consumerDefectFromError,
  isContractGapError,
} from '../../app/contract/contractGap';
import { resolveStandardFormComposition } from '../../app/presentation/standardFormComposition';
import type { StandardPageTypeDecision } from '../../app/presentation/standardPageType';
import { beginFormRuntimeBusy, endFormRuntimeBusy } from './runtimeStateApplier';

type ActionDependencies = Record<string, any> & FormDesignerActionDependencies;

/** Owns save, conflict recovery and projection refresh; delegates designer interactions. */
export function useRecordFormActions(dependencies: ActionDependencies) {
  const {
    ApiError,
    BUSINESS_CONFIG_ACTION_KEYS,
    BUSINESS_CONFIG_MODES,
    BUSINESS_CONFIG_ROUTE_FLAGS,
    RECORD_CONTEXT_CHANGED_EVENT,
    actionId,
    activeContractMode,
    buildFormRequestContext,
    buildLowCodeApplyBaseParams,
    buildLowCodePreviewQuery,
    buildLowCodeReturnQuery,
    buildSaveRecordPayload,
    busy,
    busyKind,
    busyActionIdentity,
    canSave,
    captureIntakeAutosave,
    clearIntakeAutosave,
    closeContractPromptAction,
    collectSceneValidationPrecheckErrors,
    collectWritableValues,
    comparableFieldValue,
    contract,
    contractSaveAction,
    contractActionRuleKey,
    contractActionConfirmationPrompt,
    contractFieldSequenceFromOrder,
    contractModeFeedback,
    contractPageType,
    contractV2ActionRules,
    createContractFormRecord,
    dirtyFieldSet,
    effectiveFieldGroupTitleForDraft,
    ensureFormInitialReload,
    executeProjectionRefresh,
    fieldOrderDraft,
    focusFirstValidationError,
    formConflict,
    formCreateContextFromState,
    formData,
    formFields,
    formRouteIdentity,
    formRouteOwnerIdentity,
    formUiLabel,
    handleRecordContextChanged,
    hasChanges,
    hasCurrentFormFieldDraftChanges,
    instanceRouteIdentity,
    intentConfirmationRef,
    isBusinessConfigMode,
    isBusinessConfigRuntimeModel,
    isComponentActive,
    isFormPageRouteOwner,
    isWritableFieldVisible,
    layoutNodes,
    model,
    navigateCreatedRecord,
    normalizeFieldValue,
    onErrorCaptured,
    onFieldOrderDragEnd,
    onFieldOrderWindowDragOver,
    onFieldOrderWindowDragStop,
    onRelationDialogDocumentKeydown,
    one2manyValidation,
    one2manySettlementIssues,
    settleOne2manyChanges,
    originalValues,
    parseMaybeJsonRecord,
    recordId,
    recordReadRevision,
    recordVersionPolicy,
    recordWriteBaseline,
    applyRecordWriteProjection,
    markRecordWriteUnavailable,
    reload,
    renderErrorDefect,
    renderErrorMessage,
    resolvePendingInlineRelationCreates,
    retainedRouteIdentity,
    route,
    routeQueryText,
    router,
    sanitizeUiErrorMessage,
    saveContractFieldOrder,
    snapshotOriginalFormValues,
    session,
    showOne2manyErrors,
    status,
    submissionFeedback,
    uploadPendingNativeAttachments,
    useFormPageLifecycleRuntime,
    v2ContractStore,
    nativeRequiredEditableFieldNames,
    validateAdoptedFormSections,
    validateBeforeSaveRecord,
    hasPendingOnchange,
    runOnchangeRoundtrip,
    validationErrors,
    validationFieldErrors,
    writeContractFormRecord,
  } = dependencies;
  const declaredSaveLabel = () => String(contractSaveAction.value?.label || '');

  // ---------------------------------------------------------------------------
  // Save-operation ownership across awaits
  // ---------------------------------------------------------------------------
  // An adopted save awaits the official engine, and may await relation creates
  // and the write itself. The record the page is bound to can move during any
  // of those waits - including back to a record it showed before - so "same
  // model, same record id" is not an identity: the id comes back but the draft
  // session does not. This epoch advances on every change to the bound surface,
  // and every save takes an operation id, so a resumed operation can prove it
  // still owns the surface before it writes an error, moves focus, sends a
  // write, paints feedback, or clears the busy flag.
  //
  // The key carries surface *identity* only. A save capability is not an
  // identity: the save's own post-write scene refresh re-reads the contract and
  // the record, so `canSave` visibly flaps false and back while that refresh
  // runs. Counting that flap as a surface move made a save supersede itself -
  // the write landed, the success answer was dropped, and the user got no
  // confirmation. Write authorization is checked before sending the mutation.
  // Its settlement stays with the same surface even if that authority changes.
  const boundSurfaceKey = () => JSON.stringify({
    model: model.value, recordId: recordId.value ?? 'new', active: isComponentActive.value,
    route: route.fullPath || route.path, query: route.query,
    identity: formRouteIdentity(), owner: formRouteOwnerIdentity(),
    token: session.token, user: session.user, context: session.recordContext,
  });
  let disposed = false;
  const surfaceEpoch = ref(0);
  let observedSurfaceKey = boundSurfaceKey();
  watch(boundSurfaceKey, (next) => {
    if (next === observedSurfaceKey) return;
    observedSurfaceKey = next;
    surfaceEpoch.value += 1;
    submissionFeedback.value = null;
    if (busyOwnerOperationId) {
      busyOwnerOperationId = 0;
      endFormRuntimeBusy({ busyKind, busyActionIdentity }, 'saveRecord', 'form.save');
    }
  }, { flush: 'sync' });

  // Save authority is not surface identity, so it is deliberately absent from
  // the key above. It still has to invalidate a decision that was taken under
  // different authority: a capability revoked while the adopted engine is
  // deciding must not let that stale answer paint errors or move focus, even
  // when the capability is granted again before the answer arrives.
  const authorityEpoch = ref(0);
  let observedCanSave = Boolean(canSave.value);
  watch(() => Boolean(canSave.value), (next) => {
    if (next === observedCanSave) return;
    observedCanSave = next;
    authorityEpoch.value += 1;
  }, { flush: 'sync' });

  type SaveOperation = {
    id: number;
    epoch: number;
    contextEpoch: number;
    model: string;
    recordId: number | null;
    activityPageKey: string;
    intakeAutosave: { key: string; policyVersion: number; scope: string; draftToken: string } | null;
  };
  let saveOperationSequence = 0;
  let activeSaveOperation: SaveOperation = {
    id: 0,
    epoch: -1,
    contextEpoch: -1,
    model: '',
    recordId: null,
    activityPageKey: '',
    intakeAutosave: null,
  };
  let busyOwnerOperationId = 0;
  let pendingCreatedActivityPageKey = '';
  let reloadRequiredForBaseline: { surface: number; context: number; revision: number } | undefined;

  const beginSaveOperation = (): SaveOperation => {
    saveOperationSequence += 1;
    activeSaveOperation = {
      id: saveOperationSequence,
      epoch: surfaceEpoch.value,
      contextEpoch: currentContextEpoch(),
      model: String(model.value ?? ''),
      recordId: recordId.value ?? null,
      activityPageKey: String(session.activeActivityPageKey || ''),
      intakeAutosave: typeof captureIntakeAutosave === 'function'
        ? captureIntakeAutosave()
        : null,
    };
    return activeSaveOperation;
  };

  const saveOperationOwnsSurface = (operation: SaveOperation) =>
    !disposed && isComponentActive.value
    && activeSaveOperation.id === operation.id
    && currentContextEpoch() === operation.contextEpoch
    && surfaceEpoch.value === operation.epoch
    && String(model.value ?? '') === operation.model
    && (recordId.value ?? null) === operation.recordId;

  function completeCreatedActivity() {
    const activityPageKey = pendingCreatedActivityPageKey;
    if (!activityPageKey) return false;
    pendingCreatedActivityPageKey = '';
    return session.completeCreatedActivityPage(activityPageKey);
  }

  if (getCurrentScope()) onScopeDispose(() => { disposed = true; surfaceEpoch.value += 1; });

  async function discardChanges() {
    if (!hasChanges.value || busy.value) return;
    await reload();
  }
  onErrorCaptured((err, instance, info) => {
    const message = err instanceof Error ? err.message : String(err || '系统处理问题');
    renderErrorDefect.value = consumerDefectFromError(err) || consumerErrorDefect(err, {
      stage: info,
      consumer: 'ContractFormPage',
      componentTrace: consumerComponentTrace(instance),
    });
    renderErrorMessage.value = `表单页面打开失败：${message}`;
    return false;
  });
  async function confirmActionSafety(action: ContractAction) {
    const prompt = contractActionConfirmationPrompt(action);
    if (!prompt) return true;
    return intentConfirmationRef.value?.confirm(prompt) ?? false;
  }

  function requireCurrentSaveBaseline() {
    if (reloadRequiredForBaseline?.surface !== surfaceEpoch.value
      || reloadRequiredForBaseline.context !== currentContextEpoch()
      || reloadRequiredForBaseline.revision !== recordReadRevision?.value) return true;
    submissionFeedback.value = { kind: 'warn', message: '请先重新加载已保存的记录，再继续操作。' };
    return false;
  }

  async function ensureSavedBeforeRecordAction() {
    if (!requireCurrentSaveBaseline()) return false;
    if (!hasChanges.value) return true;
    return Boolean(await saveRecord()) && requireCurrentSaveBaseline();
  }

  function applyClientMode(mode: string, toggle = true) {
    const next = String(mode || '').trim();
    if (!next) return false;
    activeContractMode.value = toggle && activeContractMode.value === next ? '' : next;
    contractModeFeedback.value = '';
    if (!activeContractMode.value) closeContractPromptAction();
    return true;
  }

  function applyRouteConfigMode(rawMode: unknown) {
    const mode = String(rawMode || '').trim();
    if (isBusinessConfigRuntimeModel(model.value)) {
      if (
        activeContractMode.value === BUSINESS_CONFIG_MODES.formFieldConfiguration ||
        activeContractMode.value === BUSINESS_CONFIG_MODES.lowCode
      ) {
        activeContractMode.value = '';
      }
      return;
    }
    if (isBusinessConfigMode(mode)) {
      applyClientMode(mode, false);
    }
  }

  const {
    onContractFieldAction,
    onFormSettingsFieldSelect,
    selectFormDesignerGroup,
    selectFormDesignerField,
    onSelectedFormSettingsGroupTitleChange,
    onSelectedFormSettingsFieldLabelChange,
    contractInlineFieldOrderIndex,
    onContractInlineFieldOrderMove,
    onContractInlineFieldOrderDragStart,
    onContractInlineFieldOrderDragOver,
    onContractInlineFieldOrderDragLeave,
    onContractInlineFieldOrderDrop,
    onContractInlineFieldOrderGroupDrop,
    onContractInlineFieldOrderDragEnd,
  } = useRecordFormDesignerActions(dependencies);

  const {
    lowCodeApplyBaseParams,
    lowCodeReturnQuery,
    previewLowCodeConfiguredPage,
    previewCurrentFormConfiguration,
    returnToBusinessConfigDesigner,
  } = useRecordFormDesignerNavigation({
    actionId,
    contractActionRuleKey,
    contractV2ActionRules,
    parseMaybeJsonRecord,
    buildLowCodeApplyBaseParams,
    buildLowCodePreviewQuery,
    buildLowCodeReturnQuery,
    BUSINESS_CONFIG_ACTION_KEYS,
    BUSINESS_CONFIG_ROUTE_FLAGS,
    hasCurrentFormFieldDraftChanges,
    model,
    route,
    routeQueryText,
    router,
    saveContractFieldOrder,
  });

  function contractFieldSequence(fieldKey: string, fallback = 100) {
    return contractFieldSequenceFromOrder(fieldOrderDraft.value, fieldKey, fallback);
  }

  function fieldGroupTitleForDraft(fieldKey: string) {
    return effectiveFieldGroupTitleForDraft(fieldKey);
  }

  async function applyProjectionRefreshPolicy(policy?: ContractAction['refreshPolicy'], ownsOperation?: () => boolean) {
    if (!policy || !Array.isArray(policy.on_success) || !policy.on_success.length) {
      return;
    }
    await executeProjectionRefresh({
      policy,
      ownsOperation,
      refreshScene: reload,
      refreshSession: () => session.loadAppInit(),
      recordTrace: ({ intent, writeMode, latencyMs }) => {
        session.recordIntentTrace({ intent, writeMode, latencyMs });
      },
    });
  }

  /**
   * Required editable positions the contract declares for this page.
   *
   * Used only to tell "the composition has nothing to validate" apart from
   * "the composition should have validated but had nothing registered".
   */
  function adoptedExpectedRequiredFieldNames(): string[] {
    const nativeFields = typeof nativeRequiredEditableFieldNames === 'function'
      ? nativeRequiredEditableFieldNames() : null;
    if (nativeFields !== null) return nativeFields;
    return (layoutNodes.value as LayoutNode[])
      .filter((node) => node.kind === 'field' && !node.readonly && Boolean(node.descriptor?.required))
      .filter((node) => isWritableFieldVisible(node.name))
      .map((node) => node.name);
  }

  /**
   * Ask the adopted form sections to validate before anything is written.
   *
   * Three boundaries are kept apart:
   *  - a dedicated surface outside the contract-record responsibility needs no runtime;
   *  - an adopted surface whose runtime or section registration is missing,
   *    while the contract still declares required editable positions, fails
   *    closed and keeps the draft instead of passing silently;
   *  - an adopted surface whose contract genuinely has no required editable
   *    position is a legal empty set, not a runtime failure.
   *
   * `coveredFieldNames` is what the official engine really evaluated. The save
   * chain excludes exactly those positions from the page-level generic precheck,
   * so one save is never decided twice by two generic authorities. Positions the
   * engine did not cover keep their pre-existing precheck, so an applicable but
   * unmounted position can never be auto-passed.
   *
   * The rejected codes join the same error store the rest of the save chain
   * uses, so there is one summary, one per-field message and one focus entry.
   */
  async function runAdoptedFormValidation(ownsSurface = saveOperationOwnsSurface.bind(null, activeSaveOperation)): Promise<{ ok: boolean; coveredFieldNames: string[]; superseded: boolean }> {
    const authorityEpochAtStart = authorityEpoch.value;
    // The page's own responsibility, resolved from the effective contract and
    // read before any await, so this run's adoption belongs to the surface it
    // started on. A page that declared no responsibility gets no adoption: the
    // composition is never guessed from a model name, a route or a caption.
    const declaredPageType: StandardPageTypeDecision | null = typeof contractPageType === 'function'
      ? contractPageType()
      : null;
    if (!declaredPageType || !resolveStandardFormComposition(declaredPageType).adopted) {
      return { ok: true, coveredFieldNames: [], superseded: false };
    }
    const validate = typeof validateAdoptedFormSections === 'function' ? validateAdoptedFormSections : null;
    const outcome = validate ? await validate() : null;
    // The engine can take a while, and the page can move on while it runs. A
    // stale answer must not enter the error store, focus a field, or announce
    // "validation could not finish" on a page it never validated: the guard is
    // here, at the write, not only at the caller's return value.
    if (!canSave.value || !ownsSurface() || authorityEpoch.value !== authorityEpochAtStart) {
      return { ok: false, coveredFieldNames: [], superseded: true };
    }
    const coveredFieldNames = outcome?.ok && Array.isArray(outcome.coveredFieldNames)
      ? outcome.coveredFieldNames
      : [];
    const coverageMissing = adoptedExpectedRequiredFieldNames().length > 0 && coveredFieldNames.length === 0;
    if (!outcome?.ok || coverageMissing) {
      const message = '表单校验未能完成，请重试。';
      submissionFeedback.value = { kind: 'warn', message };
      validationErrors.value = [message];
      validationFieldErrors.value = {};
      return { ok: false, coveredFieldNames: [], superseded: false };
    }
    const fieldNames: string[] = Array.isArray(outcome.fieldNames) ? outcome.fieldNames : [];
    if (!fieldNames.length) return { ok: true, coveredFieldNames, superseded: false };
    const labels = (layoutNodes.value as LayoutNode[]).reduce<Record<string, string>>((acc, node) => {
      if (node.kind === 'field') acc[node.name] = node.label || node.name;
      return acc;
    }, {});
    const payload = buildRequiredFieldErrorPayload(
      fieldNames.map((name) => ({ name, label: labels[name] || name })),
      { model: model.value, recordId: recordId.value },
    );
    validationErrors.value = payload.messages;
    validationFieldErrors.value = payload.fieldErrors;
    submissionFeedback.value = {
      kind: 'warn',
      message: `请先补充必填信息，再${declaredSaveLabel()}或提交。`,
    };
    await focusFirstValidationError();
    return { ok: false, coveredFieldNames: [], superseded: false };
  }

  async function validateCreateFieldsBeforeConfirmation(ownsSurface: () => boolean) {
    if (busy.value || !canSave.value || !ownsSurface()) return false;
    // The save flow settles linked fields and staged relation creates before validating them.
    if (hasPendingOnchange?.() || one2manySettlementIssues?.().length || dependencies.pendingInlineCreateFields?.value.length) return true;
    const adopted = await runAdoptedFormValidation(ownsSurface);
    if (!adopted.ok || !ownsSurface()) return false;
    const result = collectRequiredFieldValidation({
      excludedFieldNames: adopted.coveredFieldNames, formData, isWritableFieldVisible,
      layoutNodes: layoutNodes.value, model: model.value, normalizeFieldValue, recordId: null,
      values: collectWritableValues(),
    });
    if (!result.messages.length) return true;
    validationErrors.value = result.messages;
    validationFieldErrors.value = result.fieldErrors;
    submissionFeedback.value = null;
    await focusFirstValidationError();
    return false;
  }

  async function saveRecord(
    refreshPolicy?: ContractAction['refreshPolicy'],
    options: { navigateAfterCreate?: boolean } = {},
  ): Promise<boolean | number> {
    if (disposed || !isComponentActive.value || !canSave.value || status.value === 'loading' || !model.value) return false;
    const operation = beginSaveOperation();
    submissionFeedback.value = null;
    validationErrors.value = [];
    validationFieldErrors.value = {};
    if (!requireCurrentSaveBaseline()) return false;
    formConflict.value = false;
    const ownsSave = () => canSave.value && saveOperationOwnsSurface(operation);
    function reportUnsettledChildren(issues: string[]) {
      if (!ownsSave()) return;
      validationErrors.value = issues;
      submissionFeedback.value = { kind: 'warn', message: issues[0] || '请先完成明细联动，再保存表单。' };
    }
    if (one2manySettlementIssues?.().length) {
      if (!await settleOne2manyChanges(ownsSave) || !ownsSave()) {
        reportUnsettledChildren(one2manySettlementIssues());
        return false;
      }
    }
    function reportUnsettledOnchange() {
      if (!ownsSave()) return;
      submissionFeedback.value = {
        kind: 'warn',
        message: validationErrors.value[0] || '字段联动尚未结算，请核对当前表单后重新保存。',
      };
    }
    async function settlePendingOnchange() {
      const settled = await runOnchangeRoundtrip();
      if (!settled || hasPendingOnchange()) {
        reportUnsettledOnchange();
        return false;
      }
      return ownsSave();
    }
    if (hasPendingOnchange?.() && !await settlePendingOnchange()) return false;
    const appliedRefreshPolicy = refreshPolicy ?? contractSaveAction.value?.refreshPolicy;
    let versionPolicy: RecordWritePolicy | null = null;
    let versionedBaseline: RecordWriteBaseline | null = null;
    const writeContext = resolveContractFormReadContext(v2ContractStore.value);
    try {
      versionPolicy = operation.recordId ? recordVersionPolicy() : null;
      if (operation.recordId && versionPolicy) {
        const baseline = recordWriteBaseline.value;
        if (!matchesRecordWriteScope(baseline, {
          model: operation.model, recordId: operation.recordId, contextEpoch: operation.contextEpoch,
          actorId: session.user?.id ?? null, context: writeContext,
        })) {
          submissionFeedback.value = { kind: 'error', message: '当前表单缺少有效的记录版本，请重新加载后再保存。' };
          return false;
        }
        versionedBaseline = baseline;
      }
    } catch (error) {
      if (!isContractGapError(error)) throw error;
      submissionFeedback.value = { kind: 'error', message: error.message };
      return false;
    }
    let relationsPrepared = false;
    async function validateDraft(resolveRelations: boolean) {
      // Recheck the same snapshot after the official engine has had a chance
      // to validate it. Only an explicitly prepared relation may change it later.
      const validatedDraft = canonicalizeSubmissionValues(collectWritableValues());
      const adoptedValidation = await runAdoptedFormValidation();
      if (adoptedValidation.superseded || !adoptedValidation.ok || !ownsSave()) return null;
      if (canonicalizeSubmissionValues(collectWritableValues()) !== validatedDraft) {
        submissionFeedback.value = { kind: 'warn', message: '表单内容已变化，请重新保存。' };
        return null;
      }
      return validateBeforeSaveRecord({
        excludedRequiredFieldNames: adoptedValidation.coveredFieldNames,
        collectSceneValidationPrecheckErrors,
        collectWritableValues,
        formData,
        isWritableFieldVisible,
        layoutNodes: layoutNodes.value,
        layoutFieldLabels: () =>
          (layoutNodes.value as LayoutNode[]).reduce<Record<string, string>>((acc, node) => {
            if (node.kind === 'field') acc[node.name] = node.label || node.name;
            return acc;
          }, {}),
        normalizeFieldValue,
        one2manyFieldErrors: one2manyValidation.value.cellErrors,
        one2manyIssues: one2manyValidation.value.issues,
        model: operation.model,
        recordId: operation.recordId,
        saveLabel: declaredSaveLabel(),
        resolvePendingInlineRelationCreates: async () => {
          if (!ownsSave()) return ['保存上下文已变化'];
          if (!resolveRelations) return [];
          const issues = await resolvePendingInlineRelationCreates(ownsSave);
          relationsPrepared = issues.length === 0;
          return issues;
        },
      });
    }

    let validation = await validateDraft(true);
    if (!validation || !ownsSave()) return false;
    if (relationsPrepared && hasPendingOnchange?.()) {
      if (!await settlePendingOnchange()) return false;
      validation = await validateDraft(false);
      if (!validation || !ownsSave()) return false;
    }
    const childIssues = one2manySettlementIssues?.() ?? [];
    if (childIssues.length) {
      reportUnsettledChildren(childIssues);
      return false;
    }
    if (hasPendingOnchange?.() && validation.ok) {
      reportUnsettledOnchange();
      return false;
    }
    showOne2manyErrors.value = Boolean(validation.showOne2manyErrors);
    if (!validation.ok || !validation.editableMap) {
      validationErrors.value = validation.validationErrors || [];
      validationFieldErrors.value = validation.fieldErrors || {};
      submissionFeedback.value = validation.submissionFeedback || null;
      await focusFirstValidationError();
      return false;
    }
    const editableMap = validation.editableMap;
    const submittedDraft = canonicalizeSubmissionValues(editableMap);
    if (canonicalizeSubmissionValues(collectWritableValues()) !== submittedDraft) {
      submissionFeedback.value = { kind: 'warn', message: '表单内容已变化，请重新保存。' };
      return false;
    }
    beginFormRuntimeBusy({ busyKind, busyActionIdentity }, 'saveRecord', 'save', 'form.save');
    busyOwnerOperationId = operation.id;
    let recordWritten = false;
    try {
      const values = buildSaveRecordPayload({
        comparableFieldValue: (name, value) => comparableFieldValue(name, value),
        formFields: formFields.value,
        dirtyFieldSet,
        editableMap,
        formData,
        originalValues: originalValues.value,
        recordId: operation.recordId,
      });
      if (operation.recordId && !Object.keys(values).length) {
        if (busyOwnerOperationId === operation.id) {
          endFormRuntimeBusy({ busyKind, busyActionIdentity }, 'saveRecord', 'form.save');
        }
        dirtyFieldSet.clear();
        return true;
      }
      if (operation.recordId) {
        const currentVersionPolicy = recordVersionPolicy();
        const currentContext = resolveContractFormReadContext(v2ContractStore.value);
        if (status.value === 'loading' || Boolean(currentVersionPolicy) !== Boolean(versionedBaseline)
          || (versionedBaseline && (recordWriteBaseline.value !== versionedBaseline || !matchesRecordWriteScope(versionedBaseline, {
            model: operation.model, recordId: operation.recordId, contextEpoch: operation.contextEpoch,
            actorId: session.user?.id ?? null, context: currentContext,
          })))) {
          submissionFeedback.value = { kind: 'warn', message: '表单记录版本已变化，请核对后重新保存。' };
          return false;
        }
        const submittedFields = Object.keys(values);
        const submittedValues = snapshotOriginalFormValues(submittedFields, formData);
        const result = await writeContractFormRecord({
          model: operation.model,
          ids: [operation.recordId],
          vals: values,
          context: versionedBaseline?.context ?? currentContext,
          ...(versionedBaseline ? { ifMatch: versionedBaseline.token, returnFields: versionedBaseline.returnFields } : {}),
        });
        recordWritten = true;
        if (!saveOperationOwnsSurface(operation)) return false;

        const priorRead = { surface: operation.epoch, context: operation.contextEpoch, revision: recordReadRevision?.value };
        const stillBound = versionedBaseline && recordWriteBaseline.value === versionedBaseline;
        const baselineStillOwnsRecord = !versionedBaseline || (stillBound && matchesRecordWriteScope(versionedBaseline, {
          model: operation.model, recordId: operation.recordId, contextEpoch: operation.contextEpoch,
          actorId: session.user?.id ?? null, context: resolveContractFormReadContext(v2ContractStore.value),
        }));
        if (stillBound) recordWriteBaseline.value = null;
        const receipt = versionedBaseline ? resolveRecordWriteReceipt(result, versionedBaseline) : null;
        const draftChanged = canonicalizeSubmissionValues(collectWritableValues()) !== submittedDraft;
        if (!versionedBaseline) originalValues.value = { ...originalValues.value, ...submittedValues };
        if (receipt?.kind === 'unavailable' && baselineStillOwnsRecord && status.value !== 'loading') {
          markRecordWriteUnavailable(draftChanged);
          reloadRequiredForBaseline = priorRead;
          submissionFeedback.value = { kind: 'warn', message: '修改已写入，当前业务范围已无法读取该记录。' };
          return true;
        }
        if (draftChanged || !baselineStillOwnsRecord || status.value === 'loading') {
          reloadRequiredForBaseline = priorRead;
          submissionFeedback.value = {
            kind: 'warn',
            message: '本次修改已写入。当前表单已有变化，请先核对已保存的记录。',
          };
          return true;
        }
        const refreshScene = appliedRefreshPolicy?.on_success?.includes('scene_projection');
        const restricted = receipt?.kind === 'restricted';
        if (restricted || (receipt?.kind === 'available' && !refreshScene)) {
          applyRecordWriteProjection(receipt.row, receipt.baseline, !restricted);
        } else if (!versionedBaseline) {
          dirtyFieldSet.clear();
        }
        const needsTaxTotalsRead = !versionedBaseline && submittedFields.some(
          (name) => formFields.value[name]?.semanticType === 'tax_totals',
        );
        const needsAuthoritativeRead = refreshScene || needsTaxTotalsRead || (versionedBaseline
          ? receipt?.kind !== 'available'
          : submittedFields.some((name) => fieldType(formFields.value[name]) === 'one2many'));
        const projectedRevision = recordReadRevision?.value;
        try {
          if ((restricted || needsTaxTotalsRead) && !refreshScene) await reload();
          await applyProjectionRefreshPolicy(appliedRefreshPolicy, () => saveOperationOwnsSurface(operation));
        } catch {
          if (saveOperationOwnsSurface(operation)) {
            submissionFeedback.value = {
              kind: 'warn',
              message: restricted ? '修改已写入，但未能重新确认记录的可读字段。请重新加载。'
                : '修改已写入，但相关页面刷新失败，请重新加载。',
            };
            if (needsAuthoritativeRead && recordReadRevision?.value === projectedRevision) {
              reloadRequiredForBaseline = { ...priorRead, revision: projectedRevision };
            }
          }
          return true;
        }
        if (!saveOperationOwnsSurface(operation)) return false;
        const readStillRequired = needsAuthoritativeRead && (recordReadRevision?.value === projectedRevision
          || (restricted && !recordWriteBaseline.value));
        if (status.value !== 'ok' || readStillRequired) {
          if (readStillRequired) {
            reloadRequiredForBaseline = { ...priorRead, revision: recordReadRevision?.value };
          }
          submissionFeedback.value = {
            kind: 'warn',
            message: '修改已写入，请重新加载记录以取得最新数据。',
          };
          return true;
        }
        submissionFeedback.value = { kind: 'success', message: formUiLabel('save_success') };
        return true;
      }
      const context = buildFormRequestContext(
        route.query,
        formCreateContextFromState({
          contract: contract.value,
          v2ContractStore: v2ContractStore.value,
        }),
      );
      let created: { id: number } | undefined;
      try {
        created = await createContractFormRecord({ model: operation.model, vals: values, context });
      } catch (err) {
        if (!(err instanceof ApiError && err.reasonCode === 'NETWORK_ERROR')) throw err;
      }
      if (!created?.id) {
        if (saveOperationOwnsSurface(operation)) {
          submissionFeedback.value = {
            kind: 'warn', checkCreatedRecord: true,
            message: '未收到新记录编号，暂时无法确认保存结果。已保留填写内容，请先在当前公司查找刚填写的记录，再决定是否重新保存。',
          };
        }
        return false;
      }
      // Creation is the authoritative success boundary. Retire only the
      // draft captured by this operation; a newer page owns any newer draft.
      clearIntakeAutosave(operation.intakeAutosave);
      if (!saveOperationOwnsSurface(operation)) return false;
      pendingCreatedActivityPageKey = operation.activityPageKey;
      const attachmentsUploaded = await uploadPendingNativeAttachments(
        Number(created.id), () => saveOperationOwnsSurface(operation),
      );
      if (!saveOperationOwnsSurface(operation)) return false;
      if (!attachmentsUploaded) {
        // Creation already committed. Continue on that record rather than
        // leave a new-form surface whose next save would create again.
        const navigated = await navigateCreatedRecord({
          createdId: created.id,
          refreshPolicy: appliedRefreshPolicy, recovery: 'upload', ownsOperation: () => saveOperationOwnsSurface(operation),
        });
        if (navigated) completeCreatedActivity();
        return false;
      }
      const title = String(v2ContractStore.value?.snapshot.pageInfo.pageName || '').trim();
      submissionFeedback.value = { kind: 'success', message: `${title || '记录'}已创建` };
      if (options.navigateAfterCreate === false) {
        return Number(created.id);
      }
      const navigated = await navigateCreatedRecord({
        createdId: created.id,
        createdLabel: String(formData.display_name || formData.name || title || '').trim(),
        refreshPolicy: appliedRefreshPolicy,
        ownsOperation: () => saveOperationOwnsSurface(operation),
      });
      if (navigated) completeCreatedActivity();
      return navigated;
    } catch (err) {
      // A rejection that names a page the user has left must not mark the
      // current record, steal its focus, or drive it to login/denied.
      if (!saveOperationOwnsSurface(operation)) return false;
      if (recordWritten) {
        reloadRequiredForBaseline = { surface: operation.epoch, context: operation.contextEpoch, revision: recordReadRevision?.value };
        submissionFeedback.value = { kind: 'warn', message: '修改已写入，请重新加载记录以取得最新数据。' };
        return true;
      }
      const fallback = operation.recordId ? '保存失败，请检查填写内容' : '创建失败，请检查填写内容';
      if (err instanceof ApiError && err.status === 401) {
        await session.logout();
        await router.replace('/login');
        return false;
      }
      if (err instanceof ApiError && err.status === 403) {
        const deniedAction = operation.recordId ? '保存该记录' : '创建该记录';
        const message = `当前账号无权${deniedAction}。已保留当前填写内容；请核对当前公司、岗位或业务范围后重试，如仍不可用请联系管理员。`;
        validationErrors.value = [message];
        validationFieldErrors.value = {};
        submissionFeedback.value = { kind: 'error', message };
        await focusFirstValidationError();
        return false;
      }
      if (err instanceof ApiError && err.status === 409
        && (!versionPolicy || err.reasonCode === versionPolicy.conflictReasonCode)) {
        if (versionedBaseline && recordWriteBaseline.value === versionedBaseline) {
          recordWriteBaseline.value = null;
          reloadRequiredForBaseline = { surface: operation.epoch, context: operation.contextEpoch, revision: recordReadRevision?.value };
        }
        formConflict.value = true;
        validationErrors.value = [versionPolicy?.conflictMessage ?? '当前记录已发生变化，请加载最新数据后重新核对本次修改。'];
        validationFieldErrors.value = {};
        submissionFeedback.value = {
          kind: 'error',
          message: '记录已被其他操作更新，当前输入尚未写入。',
        };
        await focusFirstValidationError();
        return false;
      }
      // A business rejection that names its owning field is presented against
      // that field. A rejection that only carries a message stays an
      // operation-level error: the field is never recovered from the text.
      const serverFieldErrors = err instanceof ApiError && err.status === 422
        ? decodeServerFieldErrors(err.details, { model: operation.model, recordId: operation.recordId })
        : [];
      const message = sanitizeUiErrorMessage(err instanceof Error ? err.message : err, fallback);
      validationErrors.value = [message];
      validationFieldErrors.value = indexBusinessFieldErrors(serverFieldErrors);
      submissionFeedback.value = { kind: 'error', message: message && message !== fallback ? message : fallback };
      await focusFirstValidationError();
      return false;
    } finally {
      // Only the operation that took the busy flag may release it, so a
      // superseded save cannot switch off a newer save's loading state.
      if (!disposed) {
        if (busyOwnerOperationId === operation.id) {
          endFormRuntimeBusy({ busyKind, busyActionIdentity }, 'saveRecord', 'form.save');
          busyOwnerOperationId = 0;
        }
      }
    }
    return false;
  }
  // Collapse repeated clicks onto one save, but only inside one surface: a save
  // that belongs to another record or draft is never joined.
  const singleFlightSaveRecord = createSingleFlightSave(
    saveRecord,
    () => `${currentContextEpoch()}\u0000${surfaceEpoch.value}\u0000${boundSurfaceKey()}`,
  );

  useFormPageLifecycleRuntime({
    formRouteIdentity: () => formRouteIdentity(),
    formRouteOwnerIdentity: () => formRouteOwnerIdentity(),
    handleRecordContextChanged,
    instanceRouteIdentity,
    isComponentActive,
    onFieldOrderDragEnd,
    onFieldOrderWindowDragOver,
    onFieldOrderWindowDragStop,
    onRelationDialogDocumentKeydown,
    recordContextChangedEvent: RECORD_CONTEXT_CHANGED_EVENT,
    routeIsOwned: () => isFormPageRouteOwner(route.name),
    reload: () => reload(),
    retainedRouteIdentity,
    status,
    ensureFormInitialReload: () => ensureFormInitialReload(),
  });

  return {
    discardChanges,
    confirmActionSafety,
    ensureSavedBeforeRecordAction,
    applyClientMode,
    applyRouteConfigMode,
    onContractFieldAction,
    onFormSettingsFieldSelect,
    selectFormDesignerGroup,
    selectFormDesignerField,
    onSelectedFormSettingsGroupTitleChange,
    onSelectedFormSettingsFieldLabelChange,
    contractInlineFieldOrderIndex,
    onContractInlineFieldOrderMove,
    onContractInlineFieldOrderDragStart,
    onContractInlineFieldOrderDragOver,
    onContractInlineFieldOrderDragLeave,
    onContractInlineFieldOrderDrop,
    onContractInlineFieldOrderGroupDrop,
    onContractInlineFieldOrderDragEnd,
    lowCodeApplyBaseParams,
    contractFieldSequence,
    fieldGroupTitleForDraft,
    routeQueryText,
    lowCodeReturnQuery,
    previewLowCodeConfiguredPage,
    previewCurrentFormConfiguration,
    returnToBusinessConfigDesigner,
    applyProjectionRefreshPolicy,
    completeCreatedActivity,
    saveRecord: singleFlightSaveRecord,
    validateCreateFieldsBeforeConfirmation,
  };
}
