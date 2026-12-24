import { sceneNavigationOptions } from '../../app/contracts/v2/pageNavigationRead';
import { loadSceneContractV2 } from '../../app/contracts/v2/client';
/* eslint-disable @typescript-eslint/no-explicit-any */
import { computed, nextTick, ref, type ShallowRef } from 'vue';
import { resolveContractV2FormFieldMap } from '../../app/contracts/v2';
import type { ContractV2CreateInitialization } from '../../app/contracts/v2/types';
import { projectFormReferenceDisplays, type FormRecordHydrationTarget } from './recordHydration';
import { contractLoadProfileOptions } from './contractRenderProfile';
import {
  consumerDefectFromError,
  contractGapError,
  type ContractConsumerDefectRef,
} from '../../app/contract/contractGap';
import { isRecordRowVersion, type RecordWriteBaseline } from './recordWriteProtocol';
import { resolveContractFormReadContext } from './contractRuntimeVm';
import { canPublishRecordReady, markCreateTiming, markStartupPhase } from '../../app/performance/startupTiming';
import {
  loadAuthoritativeCreateDefaults,
  resolveCreateRouteRelationLabels,
  shouldHydrateCreateDefaults,
} from './createDefaults';
import type { TakeCreateDefaultsRead } from '../../app/runtime/contractFormDataRuntime';
import { currentContextEpoch, isCurrentContextEpoch } from '../../app/contextEpoch';
import { resolveSceneRouteKey } from '../../app/sceneEntryContract';
import { findActionMeta } from '../../app/menu';
import { upsertRelationOptionRows } from './relationDescriptor';

type LifecycleDependencies = Record<string, any> & {
  referenceDisplays?: ShallowRef<ReturnType<typeof projectFormReferenceDisplays> | undefined>;
};

/** Owns authoritative contract loading, record hydration, and stale-response isolation. */
export function useRecordPageLifecycle(dependencies: LifecycleDependencies) {
  const {
    ApiError,
    ContractAccessPolicyError,
    ErrorCodes,
    actionId,
    advancedExpanded,
    applyIncomingFormFieldValue,
    applyPageStatusEvent,
    buildRouteContractContext,
    changedFieldCount,
    clearNativeAttachmentError,
    clearNativeChatterForRecordLoad,
    clearOne2manyRows,
    clearPendingNativeAttachments,
    closeNativeChatterComposer,
    contract,
    contractAccessPolicy,
    contractActions,
    contractMeta,
    contractReadiness,
    coreFieldNames,
    defaultContractFormRecord,
    dirtyFieldSet,
    formContractAuthorityError,
    formData,
    formDataFieldNames,
    formRouteIdentity,
    feedbackDependencyPresence,
    hydrateSelectedRelationOptions,
    prepareVisibleOne2manyHydration, hydrateVisibleOne2manyRows,
    initOne2manyRows,
    isComponentActive,
    layoutNodes,
    loadActionContractV2,
    loadError,
    loadModelContractV2,
    menuId,
    model,
    nativeChatterAutoLoadKey,
    nativeLayoutVisibilityRevision,
    onchangeLinePatches,
    onchangeWarnings,
    originalValues,
    readScenePageContract,
    pickContractNavQuery,
    readContractFormRecord,
    recordId,
    recordIdDisplay,
    recordMissing,
    recordReadRevision,
    recordVersionPolicy,
    recordWriteBaseline,
    relationKeywords,
    relationOptions,
    renderErrorMessage,
    renderProfile,
    initializeOnchangeFromDefaults,
    applyCreateInitializationOnchange,
    requestedSourceMode,
    requestedSurface,
    resolveCreateDefaultsFromState,
    resolveNavigationUrlFromOrigin,
    restoreIntakeAutosave,
    retainedRouteIdentity,
    rights,
    route,
    router,
    session,
    showHud,
    showOne2manyErrors,
    snapshotOriginalFormValues,
    status,
    toPositiveInt,
    upsertRelationOption,
    v2ContractDecodeError,
    v2ContractStore,
    v2ShadowActionCount,
    v2ShadowButtonStatusCount,
    v2ShadowFieldCodeCount,
    v2ShadowGlobalSourceKind,
    v2ShadowLayoutSourceKind,
    v2ShadowLegacyFieldMissingPreview,
    v2ShadowLegacyFieldOverlapCount,
    v2ShadowMainDataFieldCount,
    v2ShadowReadonlyValueCount,
    v2ShadowSourceContextKind,
    v2ShadowStatusFieldCount,
    v2ShadowStoreReady,
    v2ShadowValueFieldCount,
    v2ShadowValueSourceKind,
    v2ShadowWidgetCount,
    validationErrors,
    validationFieldErrors,
    writableFieldCount,
  } = dependencies;
  const renderErrorDefect = dependencies.renderErrorDefect || ref<ContractConsumerDefectRef | null>(null);
  let activeReloadToken = 0;
  let activeReloadIdentity = '';
  let activeReloadPromise: Promise<void> | null = null;
  const formFields = () => resolveContractV2FormFieldMap(v2ContractStore.value);

  function resolveNavigationUrl(url: string) {
    return resolveNavigationUrlFromOrigin(url, window.location.origin);
  }

  const viewOrchestrationHudSummary = computed(() => {
    const rootGovernance =
      contract.value && typeof contract.value === 'object'
        ? (contract.value as Record<string, unknown>).governance
        : undefined;
    const governance =
      rootGovernance && typeof rootGovernance === 'object' && !Array.isArray(rootGovernance)
        ? (rootGovernance as Record<string, unknown>)
        : {};
    const orchestration =
      governance.view_orchestration &&
      typeof governance.view_orchestration === 'object' &&
      !Array.isArray(governance.view_orchestration)
        ? (governance.view_orchestration as Record<string, unknown>)
        : {};
    const views =
      orchestration.views &&
      typeof orchestration.views === 'object' &&
      !Array.isArray(orchestration.views)
        ? (orchestration.views as Record<string, unknown>)
        : {};
    const current = (views.form || {}) as Record<string, unknown>;
    const contracts = Array.isArray(current.business_config_contracts)
      ? (current.business_config_contracts as Array<Record<string, unknown>>)
      : [];
    const businessConfigFormFields = Array.isArray(current.business_config_form_fields)
      ? current.business_config_form_fields.map((item) => String(item || '').trim()).filter(Boolean)
      : [];
    const skippedLegacyPolicyFields = Array.isArray(current.skipped_legacy_policy_fields)
      ? current.skipped_legacy_policy_fields
          .map((item) => String(item || '').trim())
          .filter(Boolean)
      : [];
    return {
      applied: Boolean(orchestration.applied || current.applied || contracts.length),
      owner: String(orchestration.owner_layer || current.owner_layer || '-'),
      contractCount: contracts.length,
      contractNames:
        contracts
          .map((row) => String(row.name || row.id || '').trim())
          .filter(Boolean)
          .join(',') || '-',
      legacyOverlay: Boolean(current.legacy_field_policy_overlay),
      businessConfigFieldCount: businessConfigFormFields.length,
      skippedLegacyPolicyFields: skippedLegacyPolicyFields.join(',') || '-',
    };
  });

  const hudEntries = computed(() => [
    { label: '业务对象', value: model.value || '-' },
    { label: '操作编号', value: actionId.value || '-' },
    { label: '记录编号', value: recordIdDisplay.value },
    { label: '配置已加载', value: Boolean(contract.value) },
    { label: '配置可用', value: contractReadiness.value.usable },
    { label: '配置问题数', value: contractReadiness.value.issues.length },
    { label: '新版配置暂存可用', value: v2ShadowStoreReady.value },
    { label: '新版配置组件数', value: v2ShadowWidgetCount.value },
    { label: '新版配置操作数', value: v2ShadowActionCount.value },
    { label: '新版配置按钮状态数', value: v2ShadowButtonStatusCount.value },
    { label: '新版配置字段编码数', value: v2ShadowFieldCodeCount.value },
    { label: '新版配置字段重叠数', value: v2ShadowLegacyFieldOverlapCount.value },
    { label: '新版配置缺失字段', value: v2ShadowLegacyFieldMissingPreview.value },
    { label: '新版配置布局来源', value: v2ShadowLayoutSourceKind.value },
    { label: '新版配置全局来源', value: v2ShadowGlobalSourceKind.value },
    { label: '新版配置上下文来源', value: v2ShadowSourceContextKind.value },
    { label: '新版配置状态字段数', value: v2ShadowStatusFieldCount.value },
    { label: '新版配置值字段数', value: v2ShadowValueFieldCount.value },
    { label: '新版配置主数据字段数', value: v2ShadowMainDataFieldCount.value },
    { label: '新版配置只读值数', value: v2ShadowReadonlyValueCount.value },
    { label: '新版配置值来源', value: v2ShadowValueSourceKind.value },
    { label: '配置解析问题', value: v2ContractDecodeError.value || '-' },
    { label: '配置视图类型', value: v2ContractStore.value?.snapshot.pageInfo.viewType || '-' },
    { label: '页面编排已应用', value: viewOrchestrationHudSummary.value.applied },
    { label: '页面编排责任层', value: viewOrchestrationHudSummary.value.owner },
    { label: '页面编排配置数', value: viewOrchestrationHudSummary.value.contractCount },
    { label: '页面编排名称', value: viewOrchestrationHudSummary.value.contractNames },
    { label: '表单配置字段数', value: viewOrchestrationHudSummary.value.businessConfigFieldCount },
    { label: '跳过策略字段', value: viewOrchestrationHudSummary.value.skippedLegacyPolicyFields },
    { label: '历史策略覆盖', value: viewOrchestrationHudSummary.value.legacyOverlay },
    { label: '渲染档位', value: renderProfile.value },
    { label: '字段数', value: Object.keys(formFields()).length },
    { label: '布局节点数', value: layoutNodes.value.length },
    { label: '可写字段数', value: writableFieldCount.value },
    { label: '已变更字段数', value: changedFieldCount.value },
    { label: '操作数', value: contractActions.value.length },
    {
      label: '权限',
      value: `${rights.value.read ? 'R' : '-'}${rights.value.write ? 'W' : '-'}${rights.value.create ? 'C' : '-'}${rights.value.unlink ? 'D' : '-'}`,
    },
    { label: '联动提醒数', value: onchangeWarnings.value.length },
    { label: '明细联动补丁数', value: onchangeLinePatches.value.length },
  ]);
  async function readStandaloneFormContract(currentModel: string, targetRecordId = recordId.value) {
    const routeSceneKey = resolveSceneRouteKey({
      params: route.params as Record<string, unknown>,
      meta: route.meta as Record<string, unknown>,
      query: route.query as Record<string, unknown>,
    });
    const currentActionId = Number(actionId.value || 0);
    const actionMeta = currentActionId ? findActionMeta(session?.menuTree || [], currentActionId) : null;
    const sceneKey = routeSceneKey || String(
      actionMeta?.scene_key
      || actionMeta?.sceneKey
      || session?.currentAction?.scene_key
      || session?.currentAction?.sceneKey
      || '',
    ).trim();
    const options = {
      sceneKey: sceneKey || undefined,
      menuId: menuId.value || undefined,
      viewType: 'form',
      viewId: toPositiveInt(route.query.view_id) || toPositiveInt(route.query.viewId) || undefined,
      recordId: targetRecordId,
      ...contractLoadProfileOptions(targetRecordId && !recordId.value ? 'edit' : renderProfile.value),
      surface: requestedSurface.value,
      sourceMode: requestedSourceMode.value,
      context: buildRouteContractContext(route.query as Record<string, unknown>),
      contextRaw: String(route.query.context_raw || '').trim(),
      previewToken: String(route.query.preview_token || '').trim() || undefined,
      previewRoleKey: String(route.query.preview_role_key || '').trim() || undefined,
    };
    if (actionId.value && targetRecordId) {
      const response = await loadActionContractV2(actionId.value, options);
      if (!response?.snapshot || !response.store) return response;
      const { pageInfo } = response.snapshot;
      if (pageInfo.viewType !== 'form' || (currentModel && pageInfo.model && pageInfo.model !== currentModel)) {
        throw new Error('动作表单配置与请求的模型或视图不一致');
      }
      return response;
    }
    return currentModel
      ? loadModelContractV2(currentModel, { ...options, actionId: actionId.value || undefined })
      : null;
  }

  async function readSavedRecordContract(targetRecordId: number) {
    if (route.name !== 'page') return readStandaloneFormContract(model.value, targetRecordId);
    const sceneKey = String(route.params.sceneKey || '').trim();
    return loadSceneContractV2(sceneKey, {
      ...sceneNavigationOptions(route.query, sceneKey),
      viewType: 'form',
      renderProfile: 'edit',
      recordId: targetRecordId,
      initializeCreate: false,
    });
  }

  async function loadContract(
    isCurrent = () => true,
    initializeRecord?: (takePreparedRead?: TakeCreateDefaultsRead, initialization?: ContractV2CreateInitialization) => Promise<void>,
  ) {
    contract.value = null;
    v2ContractStore.value = null;
    v2ContractDecodeError.value = '';
    const currentModel = String(model.value || '').trim();
    const scenePage = route.name === 'page';
    const response = scenePage
      ? await readScenePageContract()
      : await readStandaloneFormContract(currentModel);
    if (!isCurrent() || (scenePage && response === null)) return false;
    if (!response?.snapshot || !response.store) {
      throw new Error('表单配置返回为空');
    }
    if (response.snapshot.pageInfo.viewType !== 'form') {
      throw new Error(`表单配置视图类型错误：${response.snapshot.pageInfo.viewType}`);
    }
    if (scenePage && (!currentModel || response.snapshot.pageInfo.model !== currentModel)) {
      throw new Error('刷新后的表单模型与当前页面契约不一致');
    }
    contract.value = response.snapshot;
    contractMeta.value = response.snapshot.meta as unknown as Record<string, unknown>;
    v2ContractStore.value = response.store;
    const policy = contractAccessPolicy.value;
    if (policy.mode === 'block') {
      const message = policy.message || 'contract access policy blocked this page';
      throw new ContractAccessPolicyError(message, policy.reasonCode || 'CONTRACT_ACCESS_BLOCKED');
    }
    const authorityError = formContractAuthorityError?.value;
    if (authorityError) throw authorityError;
    markStartupPhase('contract_loaded', 'record.loadContract');
    const hasCore = coreFieldNames.value.length > 0;
    advancedExpanded.value = renderProfile.value !== 'create' || !hasCore;
    // Start the required data read before yielding to the queued render.
    if (initializeRecord) {
      await initializeRecord(scenePage ? response.takeCreateDefaultsRead : undefined, response.snapshot.createInitialization);
    }
    return true;
  }

  function resetFormData() {
    Object.keys(formData).forEach((key) => {
      delete formData[key];
    });
    Object.keys(relationKeywords).forEach((key) => {
      delete relationKeywords[key];
    });
    relationOptions.value = {};
    clearOne2manyRows();
    if (feedbackDependencyPresence) feedbackDependencyPresence.value = new Set();
    if (dependencies.referenceDisplays) dependencies.referenceDisplays.value = undefined;
    dependencies.resetOnchange();
    dirtyFieldSet.clear();
    dependencies.resetPendingInlineRelationCreates();
  }

  function formHydrationTarget(): FormRecordHydrationTarget {
    return {
      formData,
      relationOptions: relationOptions.value,
      relationKeywords,
      upsertRelationOption,
      initOne2manyRows,
    };
  }

  function hydratePersistedRecord(row: Record<string, unknown>, fieldNames: readonly string[]) {
    const fields = formFields();
    const hydrationTarget = formHydrationTarget();
    const presentFields = new Set<string>();
    fieldNames.forEach((name) => {
      if (!Object.prototype.hasOwnProperty.call(row, name)) return;
      presentFields.add(name);
      applyIncomingFormFieldValue({
        fieldName: name,
        descriptor: fields[name],
        incoming: row[name],
        displayValues: row.__display_values,
        target: hydrationTarget,
      });
    });
    if (feedbackDependencyPresence) feedbackDependencyPresence.value = presentFields;
    if (dependencies.referenceDisplays) dependencies.referenceDisplays.value = projectFormReferenceDisplays(row, fields, fieldNames);
    // Publish child loading in the same Vue update as the returned IDs.
    prepareVisibleOne2manyHydration();
    originalValues.value = snapshotOriginalFormValues(fieldNames, formData);
    if (recordReadRevision) recordReadRevision.value += 1;
    nativeLayoutVisibilityRevision.value += 1;
  }

  function applyRecordWriteProjection(row: Record<string, unknown>, baseline: RecordWriteBaseline, readyForWrite = true) {
    dependencies.clearRelationRuntime?.();
    resetFormData();
    hydratePersistedRecord(row, baseline.returnFields.filter((name) => name !== 'id' || Boolean(formFields().id)));
    recordWriteBaseline.value = readyForWrite ? baseline : null;
    if (readyForWrite) void preloadFormAuxiliaryData(activeReloadToken);
  }

  function markRecordWriteUnavailable(preserveDraft = false) {
    recordWriteBaseline.value = null;
    dependencies.clearRelationRuntime?.();
    if (preserveDraft) {
      if (dependencies.referenceDisplays) dependencies.referenceDisplays.value = undefined;
      dependencies.invalidateOne2manyRequests?.();
    } else resetFormData();
    recordMissing.value = true;
  }

  const consumedInitializations = new WeakSet<object>();
  const nativeDraftInstallations = ref(0);
  const installingNativeDraft = computed(() => nativeDraftInstallations.value > 0);

  async function loadRecord(
    isCurrent = () => true,
    takePreparedRead?: TakeCreateDefaultsRead,
    initialization?: ContractV2CreateInitialization,
  ) {
    if (!initialization || !isCurrent()) return hydrateRecord(isCurrent, takePreparedRead, initialization);
    nativeDraftInstallations.value += 1;
    try {
      await hydrateRecord(isCurrent, takePreparedRead, initialization);
    } finally {
      nativeDraftInstallations.value -= 1;
    }
    if (isCurrent()) markCreateTiming('draft_initialized');
  }

  async function hydrateRecord(
    isCurrent = () => true,
    takePreparedRead?: TakeCreateDefaultsRead,
    initialization?: ContractV2CreateInitialization,
  ) {
    if (!isCurrent()) return;
    if (initialization) markCreateTiming('record_initializing');
    const versionPolicy = recordVersionPolicy();
    const fieldNames = [...new Set([...formDataFieldNames(), 'display_name'])]
      .filter((name) => name !== versionPolicy?.tokenField);
    const currentRecordId = recordId.value;
    if (initialization && (consumedInitializations.has(initialization) || !shouldHydrateCreateDefaults(currentRecordId, renderProfile.value))) {
      throw new Error('Create initialization cannot be reused or applied to an existing record');
    }
    const fields = formFields();
    recordWriteBaseline.value = null;
    closeNativeChatterComposer();
    clearNativeChatterForRecordLoad();
    nativeChatterAutoLoadKey.value = '';
    clearNativeAttachmentError();
    if (!currentRecordId) {
      clearPendingNativeAttachments();
    }
    resetFormData();
    if (shouldHydrateCreateDefaults(currentRecordId, renderProfile.value)) {
      const deferredRows: Array<[fieldName: string, source: unknown]> = [];
      const hydrationTarget: FormRecordHydrationTarget = initialization
        ? {
            formData: {},
            relationOptions: {},
            relationKeywords: {},
            upsertRelationOption: (fieldName, option) => {
              const existing = hydrationTarget.relationOptions[fieldName];
              hydrationTarget.relationOptions[fieldName] = upsertRelationOptionRows(existing, option);
            },
            initOne2manyRows: (fieldName, source) => { deferredRows.push([fieldName, source]); },
          }
        : formHydrationTarget();
      const defaults = initialization?.values ?? await loadAuthoritativeCreateDefaults({
        primaryDataSource: v2ContractStore.value?.primaryDataSource || {},
        model: model.value,
        fieldNames,
        baseDefaults: resolveCreateDefaultsFromState({
          routeQuery: route.query as Record<string, unknown>,
          v2ContractStore: v2ContractStore.value,
        }),
        fieldTypes: Object.fromEntries(fieldNames.map((name) => {
          const field = fields[name];
          return [name, String(field?.type || field?.ttype || '')];
        })),
        fetchDefaults: defaultContractFormRecord,
        takePreparedRead,
      });
      if (!isCurrent()) return;
      const presentFields = new Set<string>();
      fieldNames.forEach((name) => {
        const descriptor = fields[name];
        if (Object.prototype.hasOwnProperty.call(defaults, name)) presentFields.add(name);
        applyIncomingFormFieldValue({
          fieldName: name,
          descriptor,
          incoming: name in defaults ? defaults[name] : descriptor?.semanticType === 'tax_totals' ? null : '',
          target: hydrationTarget,
        });
      });
      Object.entries(
        resolveCreateRouteRelationLabels(
          v2ContractStore.value,
          route.query as Record<string, unknown>,
          defaults,
        ),
      ).forEach(([name, label]) => {
        if (!fieldNames.includes(name)) return;
        const id = Number(hydrationTarget.formData[name] || 0);
        if (!Number.isFinite(id) || id <= 0) return;
        hydrationTarget.upsertRelationOption(name, { id, label });
        hydrationTarget.relationKeywords[name] = label;
      });
      if (feedbackDependencyPresence) feedbackDependencyPresence.value = presentFields;
      if (initialization) {
        Object.assign(formData, hydrationTarget.formData);
        Object.assign(relationKeywords, hydrationTarget.relationKeywords);
        relationOptions.value = hydrationTarget.relationOptions;
        for (const [name, source] of deferredRows) initOne2manyRows(name, source);
        markCreateTiming('draft_values_applied');
        consumedInitializations.add(initialization);
        if (!applyCreateInitializationOnchange(initialization.onchange, initialization.changedFields)) {
          throw new Error('Create initialization left unsettled onchange fields');
        }
      } else {
        await initializeOnchangeFromDefaults(presentFields);
      }
      if (!isCurrent()) return;
      prepareVisibleOne2manyHydration();
      originalValues.value = snapshotOriginalFormValues(fieldNames, formData);
      nativeLayoutVisibilityRevision.value += 1;
      restoreIntakeAutosave();
      return;
    }
    // Persisted values come from the record read, which enforces business scope.
    const returnFields: RecordWriteBaseline['returnFields'] = ['id', ...fieldNames.filter((name) => name !== 'id')];
    const readScope = {
      model: model.value,
      recordId: currentRecordId,
      contextEpoch: currentContextEpoch(),
      actorId: session?.user?.id ?? null,
      context: JSON.parse(JSON.stringify(resolveContractFormReadContext(v2ContractStore.value))),
    };
    const read = await readContractFormRecord({
      model: readScope.model,
      ids: [currentRecordId],
      fields: versionPolicy ? [...returnFields, versionPolicy.tokenField] : returnFields,
      context: readScope.context,
    });
    if (!isCurrent() || !isCurrentContextEpoch(readScope.contextEpoch) || readScope.actorId !== (session?.user?.id ?? null)) return;
    const records = read.records ?? [];
    const row = records[0];
    if (records.length && (records.length !== 1 || row?.id !== currentRecordId)) {
      throw contractGapError({
        kind: 'contract_defect',
        failureClass: 'contract_mismatch',
        missing: 'api.data.read.records[].id',
        requiredDeclarationLayer: 'P0:smart_core:api.data',
      }, '记录读取结果与当前表单的记录标识不一致。');
    }
    if (!row) {
      recordMissing.value = true;
      return;
    }
    recordMissing.value = false;
    let baseline: RecordWriteBaseline | null = null;
    if (versionPolicy) {
      const token = row[versionPolicy.tokenField];
      if (!isRecordRowVersion(token)) {
        throw contractGapError({
          kind: 'contract_defect',
          missing: `api.data.read.records[].${versionPolicy.tokenField}`,
          requiredDeclarationLayer: 'P0:smart_core:api.data',
        }, '读取结果缺少有效的记录版本，请重新加载表单。');
      }
      const readableFields = returnFields.filter((name) => name !== 'id' && Object.prototype.hasOwnProperty.call(row, name));
      baseline = { ...readScope, token, returnFields: ['id', ...readableFields] };
    }
    hydratePersistedRecord(row, fieldNames);
    recordWriteBaseline.value = baseline;
  }
  async function reload() {
    const reloadIdentity = formRouteIdentity();
    const requestEpoch = currentContextEpoch();
    const reloadKey = JSON.stringify([reloadIdentity, requestEpoch]);
    if (activeReloadPromise && reloadIdentity && reloadKey === activeReloadIdentity) {
      return activeReloadPromise;
    }
    const run = (async () => {
      const reloadToken = activeReloadToken + 1;
      activeReloadToken = reloadToken;
      const reloadIsCurrent = () => activeReloadToken === reloadToken
        && isCurrentContextEpoch(requestEpoch)
        && (!isComponentActive || isComponentActive.value)
        && formRouteIdentity() === reloadIdentity;
      dependencies.clearRelationRuntime();
      if (dependencies.submissionFeedback) dependencies.submissionFeedback.value = null;
      renderErrorDefect.value = null;
      renderErrorMessage.value = '';
      Object.assign(loadError, { status: null, reason: '', trace: '' });
      recordMissing.value = false;
      applyPageStatusEvent({ kind: 'status', transaction: 'formReload', status: 'loading' });
      validationErrors.value = [];
      // Reloading means a new record identity or draft. Errors produced for the
      // previous one must not decorate this one.
      validationFieldErrors.value = {};
      showOne2manyErrors.value = false;
      try {
        if (!await loadContract(reloadIsCurrent, (takePreparedRead, initialization) => loadRecord(reloadIsCurrent, takePreparedRead, initialization)) || !reloadIsCurrent()) return;
        applyPageStatusEvent({ kind: 'status', transaction: 'formReload', status: 'ok' });
        retainedRouteIdentity.value = formRouteIdentity();
        if (recordMissing.value) return;
        await nextTick();
        if (!canPublishRecordReady({
          routeCurrent: reloadIsCurrent(),
          recordMissing: recordMissing.value,
          hasContract: Boolean(contract.value),
          status: status.value,
        })) return;
        markStartupPhase('record_ready', 'record.formReload');
        void preloadFormAuxiliaryData(reloadToken);
      } catch (err) {
        if (!reloadIsCurrent()) return;
        renderErrorDefect.value = consumerDefectFromError(err);
        if (err instanceof ApiError) {
          Object.assign(loadError, {
            status: err.status,
            reason: String(err.reasonCode || ''),
            trace: String(err.traceId || ''),
          });
        }
        // Preview failures remain rejected, with a local route back to the owning designer.
        if (err instanceof ApiError && err.status === 403 && !String(route.query.preview_token || '').trim()) {
          await router.replace({
            name: 'access-denied',
            query: { from: route.fullPath, reason: err.reasonCode || 'PERMISSION_DENIED' },
          });
          return;
        }
        if (err instanceof ApiError && err.status === 404) {
          recordMissing.value = true;
          renderErrorDefect.value = null;
          renderErrorMessage.value = '';
          // The status protocol clears any prior loading error without a direct ref write.
          applyPageStatusEvent({ kind: 'status', transaction: 'formReload', status: 'ok' });
          return;
        }
        if (err instanceof ContractAccessPolicyError) {
          await router.push({
            name: 'workbench',
            query: pickContractNavQuery(route.query as Record<string, unknown>, {
              reason: ErrorCodes.CAPABILITY_MISSING,
              action_id: actionId.value || undefined,
              menu_id: Number(route.query.menu_id || 0) || undefined,
              diag: showHud.value ? err.reasonCode || 'CONTRACT_ACCESS_BLOCKED' : undefined,
            }),
          });
          return;
        }
        applyPageStatusEvent({
          kind: 'status',
          transaction: 'formReload',
          status: 'error',
          errorMessage: err instanceof Error ? err.message : '表单加载失败',
        });
      } finally {
        if (activeReloadToken === reloadToken) {
          activeReloadPromise = null;
          activeReloadIdentity = '';
        }
      }
    })();
    activeReloadIdentity = reloadKey;
    activeReloadPromise = run;
    return run;
  }

  function ensureFormInitialReload() {
    const identity = formRouteIdentity();
    if (!identity) return;
    if (identity === retainedRouteIdentity.value && status.value === 'ok') {
      // Keep the retained draft; resume auxiliary reads cancelled on deactivation.
      void preloadFormAuxiliaryData(activeReloadToken);
      return;
    }
    if (status.value === 'loading' || !contract.value) {
      void reload();
    }
  }

  async function preloadFormAuxiliaryData(reloadToken: number) {
    if (!isComponentActive.value || reloadToken !== activeReloadToken) return;
    // Each read owns its publication. Selected labels and child rows can load
    // independently while the form renders.
    const pending = [hydrateVisibleOne2manyRows()];
    if (renderProfile.value !== 'readonly') pending.push(hydrateSelectedRelationOptions());
    else pending.push(hydrateSelectedRelationOptions({ readonlyColorOnly: true }));
    await Promise.allSettled(pending);
  }

  return {
    resolveNavigationUrl,
    viewOrchestrationHudSummary,
    hudEntries,
    loadContract,
    readSavedRecordContract,
    loadRecord,
    installingNativeDraft,
    applyRecordWriteProjection,
    markRecordWriteUnavailable,
    reload,
    ensureFormInitialReload,
    preloadFormAuxiliaryData,
  };
}
