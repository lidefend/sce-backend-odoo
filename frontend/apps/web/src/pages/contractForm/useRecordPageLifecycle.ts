/* eslint-disable @typescript-eslint/no-explicit-any */
import { computed, nextTick, ref } from 'vue';
import { dispatchSceneBlockAction } from './sceneBlockAction';
import { resolveContractV2FormFieldMap } from '../../app/contracts/v2';
import type { FormRecordHydrationTarget } from './recordHydration';
import { readonlyMainDataCoversFields } from './readonlyMainDataCoverage';
import { contractLoadProfileOptions } from './contractRenderProfile';
import {
  consumerDefectFromError,
  type ContractConsumerDefectRef,
} from '../../app/contract/contractGap';
import { resolveContractFormReadContext } from './contractRuntimeVm';
import { canPublishRecordReady, markStartupPhase } from '../../app/performance/startupTiming';
import {
  loadAuthoritativeCreateDefaults,
  resolveCreateRouteRelationLabels,
  shouldHydrateCreateDefaults,
} from './createDefaults';
import { resolveSceneRouteKey } from '../../app/sceneEntryContract';
import { findActionMeta } from '../../app/menu';

type LifecycleDependencies = Record<string, any>;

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
    changedFieldSet,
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
    onchangeModifiersPatch,
    getOnchangeTimer,
    setOnchangeTimer,
    onchangeWarnings,
    originalValues,
    pageContractBootstrap,
    pickContractNavQuery,
    readContractFormRecord,
    recordId,
    recordIdDisplay,
    recordMissing,
    recordVersionPolicy,
    recordVersionToken,
    relationKeywords,
    relationOptions,
    renderErrorMessage,
    renderProfile,
    runOnchangeRoundtrip,
    requestedSourceMode,
    requestedSurface,
    resolveContractV2MainData,
    resolveCreateDefaultsFromState,
    resolveNavigationUrlFromOrigin,
    restoreIntakeAutosave,
    retainedRouteIdentity,
    rights,
    route,
    router,
    session,
    setStatusbarValue,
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
  let consumedPageContractBootstrapKey = '';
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
  async function loadContract() {
    contract.value = null;
    v2ContractStore.value = null;
    v2ContractDecodeError.value = '';
    const profileOptions = contractLoadProfileOptions(renderProfile.value);
    const currentModel = String(model.value || '').trim();
    const contractContext = buildRouteContractContext(route.query as Record<string, unknown>);
    const contextRaw = String(route.query.context_raw || '').trim();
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
    const requestedViewId =
      toPositiveInt(route.query.view_id) || toPositiveInt(route.query.viewId) || 0;
    let response: Awaited<ReturnType<typeof loadActionContractV2>> | null = null;
    const bootstrap = pageContractBootstrap?.value;
    const bootstrapKey = bootstrap
      ? `${bootstrap.sceneKey}|${bootstrap.traceId}|${bootstrap.actionId}|${bootstrap.recordId || ''}`
      : '';
    if (bootstrap?.store && bootstrapKey !== consumedPageContractBootstrapKey) {
      consumedPageContractBootstrapKey = bootstrapKey;
      response = {
        snapshot: bootstrap.snapshot,
        store: bootstrap.store,
        traceId: bootstrap.traceId,
      };
    }
    if (!response && actionId.value && recordId.value) {
      response = await loadActionContractV2(actionId.value, {
        sceneKey: sceneKey || undefined,
        menuId: menuId.value || undefined,
        viewType: 'form',
        viewId: requestedViewId || undefined,
        recordId: recordId.value,
        ...profileOptions,
        surface: requestedSurface.value,
        sourceMode: requestedSourceMode.value,
        context: contractContext,
        contextRaw,
        previewToken: String(route.query.preview_token || '').trim() || undefined,
        previewRoleKey: String(route.query.preview_role_key || '').trim() || undefined,
      });
      const pageInfo = response.snapshot.pageInfo;
      if (
        pageInfo.viewType !== 'form' ||
        (currentModel && pageInfo.model && pageInfo.model !== currentModel)
      ) {
        throw new Error('动作表单配置与请求的模型或视图不一致');
      }
    }
    if (!response && currentModel) {
      response = await loadModelContractV2(currentModel, {
        sceneKey: sceneKey || undefined,
        actionId: actionId.value || undefined,
        menuId: menuId.value || undefined,
        viewType: 'form',
        viewId: requestedViewId || undefined,
        recordId: recordId.value,
        ...profileOptions,
        surface: requestedSurface.value,
        sourceMode: requestedSourceMode.value,
        context: contractContext,
        contextRaw,
        previewToken: String(route.query.preview_token || '').trim() || undefined,
        previewRoleKey: String(route.query.preview_role_key || '').trim() || undefined,
      });
    }
    if (!response?.snapshot || !response.store) {
      throw new Error('表单配置返回为空');
    }
    if (response.snapshot.pageInfo.viewType !== 'form') {
      throw new Error(`表单配置视图类型错误：${response.snapshot.pageInfo.viewType}`);
    }
    contract.value = response.snapshot;
    contractMeta.value = response.snapshot.meta as unknown as Record<string, unknown>;
    v2ContractStore.value = response.store;
    const policy = contractAccessPolicy.value;
    if (policy.mode === 'block') {
      const message = policy.message || 'contract access policy blocked this page';
      throw new ContractAccessPolicyError(message, policy.reasonCode || 'CONTRACT_ACCESS_BLOCKED');
    }
    markStartupPhase('contract_loaded', 'record.loadContract');
    const hasCore = coreFieldNames.value.length > 0;
    advancedExpanded.value = renderProfile.value !== 'create' || !hasCore;
  }

  async function loadRecord() {
    const versionPolicy = recordVersionPolicy();
    const fieldNames = formDataFieldNames();
    if (!fieldNames.includes('display_name')) fieldNames.push('display_name');
    if (versionPolicy?.tokenField && !fieldNames.includes(versionPolicy.tokenField)) {
      fieldNames.push(versionPolicy.tokenField);
    }
    recordVersionToken.value = '';
    closeNativeChatterComposer();
    clearNativeChatterForRecordLoad();
    nativeChatterAutoLoadKey.value = '';
    clearNativeAttachmentError();
    if (!recordId.value) {
      clearPendingNativeAttachments();
    }
    Object.keys(formData).forEach((key) => {
      delete formData[key];
    });
    Object.keys(relationKeywords).forEach((key) => {
      delete relationKeywords[key];
    });
    relationOptions.value = {};
    clearOne2manyRows();
    if (feedbackDependencyPresence) feedbackDependencyPresence.value = new Set();
    onchangeModifiersPatch.value = {};
    onchangeWarnings.value = [];
    onchangeLinePatches.value = [];
    changedFieldSet.clear();
    dirtyFieldSet.clear();
    dependencies.resetPendingInlineRelationCreates();
    const pendingOnchangeTimer = getOnchangeTimer();
    if (pendingOnchangeTimer) {
      clearTimeout(pendingOnchangeTimer);
      setOnchangeTimer(null);
    }
    const hydrationTarget: FormRecordHydrationTarget = {
      formData,
      relationOptions: relationOptions.value,
      relationKeywords,
      upsertRelationOption,
      initOne2manyRows,
    };
    if (shouldHydrateCreateDefaults(recordId.value, renderProfile.value)) {
      const baseDefaults = resolveCreateDefaultsFromState({
        routeQuery: route.query as Record<string, unknown>,
        v2ContractStore: v2ContractStore.value,
      });
      const defaults = await loadAuthoritativeCreateDefaults({
        primaryDataSource: v2ContractStore.value?.primaryDataSource || {},
        model: model.value,
        fieldNames,
        baseDefaults,
        fieldTypes: Object.fromEntries(fieldNames.map((name) => {
          const field = formFields()[name];
          return [name, String(field?.type || field?.ttype || '')];
        })),
        fetchDefaults: defaultContractFormRecord,
      });
      const presentFields = new Set<string>();
      fieldNames.forEach((name) => {
        const descriptor = formFields()[name];
        if (Object.prototype.hasOwnProperty.call(defaults, name)) presentFields.add(name);
        applyIncomingFormFieldValue({
          fieldName: name,
          descriptor,
          incoming: name in defaults ? defaults[name] : '',
          target: hydrationTarget,
        });
      });
      if (feedbackDependencyPresence) feedbackDependencyPresence.value = presentFields;
      Object.entries(
        resolveCreateRouteRelationLabels(
          v2ContractStore.value,
          route.query as Record<string, unknown>,
          defaults,
        ),
      ).forEach(([name, label]) => {
        if (!fieldNames.includes(name)) return;
        const id = Number(formData[name] || 0);
        if (!Number.isFinite(id) || id <= 0) return;
        upsertRelationOption(name, { id, label });
        relationKeywords[name] = label;
      });
      // New-record computed defaults (journal/date) are only derived through the
      // native onchange; mark the default-set fields so the roundtrip recomputes
      // the dependent fields before the draft is saved.
      presentFields.forEach((name) => changedFieldSet.add(name));
      await runOnchangeRoundtrip();
      prepareVisibleOne2manyHydration();
      originalValues.value = snapshotOriginalFormValues(fieldNames, formData);
      nativeLayoutVisibilityRevision.value += 1;
      await restoreIntakeAutosave();
      return;
    }
    const storeMainData = resolveContractV2MainData(v2ContractStore.value);
    const contractMainData = storeMainData;
    const canUseReadonlyMainData = readonlyMainDataCoversFields({
      renderProfile: renderProfile.value,
      fieldNames,
      mainData: contractMainData,
    });
    let row: Record<string, unknown> | undefined;
    if (canUseReadonlyMainData) {
      row = contractMainData;
    } else {
      const read = await readContractFormRecord({
        model: model.value,
        ids: [recordId.value],
        fields: fieldNames.length ? fieldNames : '*',
        context: resolveContractFormReadContext(v2ContractStore.value),
      });
      row = read.records?.[0];
    }
    if (!row) {
      recordMissing.value = true;
      return;
    }
    recordMissing.value = false;
    if (versionPolicy?.tokenField) {
      recordVersionToken.value = String(
        (row as Record<string, unknown>)[versionPolicy.tokenField] || '',
      ).trim();
    }
    const presentFields = new Set<string>();
    fieldNames.forEach((name) => {
      if (name === versionPolicy?.tokenField && !formFields()[name]) return;
      const rowHasField = Object.prototype.hasOwnProperty.call(row, name);
      const contractHasField = Object.prototype.hasOwnProperty.call(contractMainData, name);
      if (rowHasField || contractHasField) presentFields.add(name);
      const incoming = rowHasField
        ? (row as Record<string, unknown>)[name]
        : (contractMainData[name] ?? '');
      applyIncomingFormFieldValue({
        fieldName: name,
        descriptor: formFields()[name],
        incoming,
        target: hydrationTarget,
      });
    });
    if (feedbackDependencyPresence) feedbackDependencyPresence.value = presentFields;
    // Publish the loading state in the same synchronous batch as ID-only rows.
    // An await in reload yields to Vue before its continuation can mark them.
    prepareVisibleOne2manyHydration();
    originalValues.value = snapshotOriginalFormValues(fieldNames, formData);
    nativeLayoutVisibilityRevision.value += 1;
  }
  function handleSceneBlockAction(payload: { action?: { target?: Record<string, unknown> } }) {
    dispatchSceneBlockAction(payload, { router, setStatusbarValue });
  }
  async function reload() {
    const reloadIdentity = formRouteIdentity();
    if (activeReloadPromise && reloadIdentity && reloadIdentity === activeReloadIdentity) {
      return activeReloadPromise;
    }
    const run = (async () => {
      const reloadToken = activeReloadToken + 1;
      activeReloadToken = reloadToken;
      const reloadIsCurrent = () => activeReloadToken === reloadToken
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
        await loadContract();
        if (!reloadIsCurrent()) return;
        await loadRecord();
        if (!reloadIsCurrent()) return;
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
        if (activeReloadIdentity === reloadIdentity) {
          activeReloadPromise = null;
          activeReloadIdentity = '';
        }
      }
    })();
    activeReloadIdentity = reloadIdentity;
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
    try {
      if (!isComponentActive.value || reloadToken !== activeReloadToken) return;
      const ownsAuxiliaryLoad = dependencies.captureRelationRequest('auxiliary');
      // Relation candidates are interaction-time data. Eagerly enumerating all
      // writable relations here leaves requests in flight across route/actor
      // changes and probes models the user never opened. Both create defaults
      // and existing records need their already-selected identities hydrated
      // so labels render correctly (e.g. many2many tag fields).
      if (renderProfile.value !== 'readonly') {
        await hydrateSelectedRelationOptions();
        if (!ownsAuxiliaryLoad() || !isComponentActive.value || reloadToken !== activeReloadToken) return;
      }
      await hydrateVisibleOne2manyRows();
    } catch {
      // Auxiliary data can be completed by explicit field interactions after the form renders.
    }
  }

  return {
    resolveNavigationUrl,
    viewOrchestrationHudSummary,
    hudEntries,
    loadContract,
    loadRecord,
    handleSceneBlockAction,
    reload,
    ensureFormInitialReload,
    preloadFormAuxiliaryData,
  };
}
