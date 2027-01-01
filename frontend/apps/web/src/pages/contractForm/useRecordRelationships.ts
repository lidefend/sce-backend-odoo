/* eslint-disable @typescript-eslint/no-explicit-any */
import type { FieldDescriptor } from '@sc/schema';
import {
  bindRelationDraftCandidate, readRelationDraftPolicy, relationDraftRequired, relationSavedParentMessage,
} from '../../../../../packages/schema/src/nativeRelationDraft';
import type { ContractV2FieldDescriptor } from '../../app/contracts/v2';
import type { FieldOccurrenceDecision } from './fieldOccurrenceWritability';
import {
  resolveContractV2FormFieldMap,
  toContractV2FormFieldDescriptor,
} from '../../app/contracts/v2/store';
import { buildRelationSearchRequest, readRelationSearchControls, readRelationSearchResult } from './relationSearchControls';
import type { RelationOption, RelationSearchRow } from './types';
import { createOne2manyColumnOptionsRuntime, type One2manyColumnOptionsDependencies } from './one2manyColumnOptionsRuntime';
import { useRecordRelationshipFields } from './useRecordRelationshipFields';
import { useRecordRelationshipNavigation } from './useRecordRelationshipNavigation';
import { resolveContractFormReadContext } from './contractRuntimeVm';
import { contractGapError } from '../../app/contract/contractGap';
import { resolveNativeRelationField, resolveWebRelationContext } from './nativeRelationField';
import { relationCandidateKey } from './relationDescriptor';

type RelationshipDependencies = Record<string, any>
  & Omit<One2manyColumnOptionsDependencies, 'ensureRelationFieldDescriptors' | 'one2manyRelationFieldDescriptor'>
  & {
    ApiError: typeof import('../../api/client').ApiError;
    fieldOccurrenceDecision: (field: string, widgetId: string) => FieldOccurrenceDecision;
  };

/** Owns relation discovery, access-aware navigation, and inline relation editing. */
export function useRecordRelationships(dependencies: RelationshipDependencies) {
  const {
    ApiError,
    actionId,
    clearedDynamicRelationFields,
    clearRelationFieldCandidates,
    closeRelationSearchDialog,
    confirmRelationSearchSelectionFromRuntime,
    createRelationFromSearchDialogFromRuntime,
    contractFieldLabel,
    dynamicDomainDependencyFields,
    dynamicRelationDomainFromDescriptor,
    ensureOne2manyRows,
    fieldModifierMap,
    fieldOccurrenceDecision,
    fieldType,
    findNativeFieldNodeInTree,
    formData,
    formUiLabelFromLabels,
    formUiLabelsFromFormView,
    invalidatedRelationKeywords,
    isWritableFieldVisible,
    listContractFormRecords,
    menuId,
    mergeHydratedOne2manyRecords,
    mergeRelationDomains,
    mergeRelationOptions,
    model,
    nativeFieldSubviewFromTree,
    nativeFormLayoutNodes,
    nativeNodeFieldDescriptorFromNode,
    normalizeFieldValue,
    normalizeRelationIds,
    onchangeModifiersPatch,
    one2manyCanCreateFromPolicies,
    one2manyCanInlineEditFromPolicies,
    one2manyCanUnlinkFromPolicies,
    one2manyColumnsFromSubview,
    one2manyCreateLabelFromPolicies,
    one2manyDraftSummary,
    one2manyFieldRows,
    one2manyPrimaryColumnFromColumns,
    one2manyRemovalLabelsFromPolicies,
    one2manyRowLabelFromPrimary,
    one2manySubviewPolicies,
    one2manyValidation,
    openRelationCreateDialog,
    openRelationSearchFromRuntime,
    pickContractNavQuery,
    queryRelationOptionsFromRuntime,
    readContractFormRecord,
    recordId,
    relationCreateMode,
    relationDomainFromDescriptor,
    relationEntry,
    relationFieldDescriptors,
    relationKeyword,
    relationKeywords,
    relationModelFromDescriptor,
    relationOptions,
    relationOptionsForFieldFromRuntime,
    relationOptionsFromRecords,
    relationOrder,
    relationReadFields,
    resolveRelationDomainDependencyValue,
    relationSearchColumnsFromContract,
    relationSearchDialog,
    relationSearchDialogContract,
    relationOptionsLimit,
    relationOptionsSearchLimit,
    relationSearchLimit,
    relationSearchOrder,
    relationSearchReadFields,
    relationUiLabel,
    relationUiLabels,
    route,
    router,
    runRelationSearchFromRuntime,
    runtimeRelationDomainFromModifiers,
    sanitizeUiErrorMessage,
    selectOne2manySubview,
    selectRelationSearchOptionFromRuntime,
    selectedRelationOptionsFromRuntime,
    setMany2oneOption,
    scheduleRelationOptions,
    invalidateRelationCandidates,
    v2ContractStore,
    validationErrors,
  } = dependencies;
  const {
    relationIds,
    selectedRelationOptions,
    many2oneValue,
    relationOptionsForField,
    hydrateSelectedRelationOptions,
    one2manyRelationModel,
    one2manyRelationFieldDescriptor,
    nativeNodeFieldDescriptor,
    findNativeFieldNode,
    effectiveFieldDescriptor,
    nativeFieldSubview,
    one2manyColumns,
    one2manyDataColumns,
    one2manyPolicies,
    one2manyCanCreate,
    one2manyCanInlineEdit,
    one2manyCanUnlink,
    one2manyRowRecordId,
    one2manyCreateLabel,
    one2manyRemovalLabels,
    one2manyPrimaryColumn,
    one2manyRowLabel,
    one2manySummary,
    loadOne2manyCreateDefaults,
    loadOne2manyRowChange,
    hydrateOne2manyRows,
    prepareVisibleOne2manyHydration,
    hydrateVisibleOne2manyRows,
    isOne2manyHydrating,
    one2manyRowErrors,
    one2manyCellError,
  } = useRecordRelationshipFields({
    captureRelationRequest: dependencies.captureRelationRequest,
    relationRuntimeGeneration: dependencies.relationRuntimeGeneration,
    contractFieldLabel,
    ensureOne2manyRows,
    fieldType,
    findNativeFieldNodeInTree,
    formData,
    isWritableFieldVisible,
    mergeHydratedOne2manyRecords,
    mergeRelationOptions,
    nativeFieldSubviewFromTree,
    nativeFormLayoutNodes,
    nativeNodeFieldDescriptorFromNode,
    normalizeRelationIds,
    one2manyCanCreateFromPolicies,
    one2manyCanInlineEditFromPolicies,
    one2manyCanUnlinkFromPolicies,
    one2manyColumnsFromSubview,
    one2manyCreateLabelFromPolicies,
    one2manyDraftSummary,
    one2manyFieldRows,
    one2manyPrimaryColumnFromColumns,
    one2manyRemovalLabelsFromPolicies,
    one2manyRowLabelFromPrimary,
    one2manySubviewPolicies,
    one2manyValidation,
    readContractFormRecord,
    relationFieldDescriptors,
    relationModel,
    relationEntry,
    relationOptions,
    relationOptionsForFieldFromRuntime,
    relationOptionsFromRecords,
    relationReadFields,
    selectOne2manySubview,
    selectedRelationOptionsFromRuntime,
    v2ContractStore,
  });
  const formFields = () =>
    resolveContractV2FormFieldMap(v2ContractStore.value) as Record<string, FieldDescriptor>;
  function setRelationKeyword(name: string, keyword: string, widgetId?: string) {
    scheduleRelationOptions(name, keyword, (search: string) => queryRelationOptions(name, search, widgetId), relationCandidateKey(name, widgetId));
  }

  function relationModel(name: string) {
    return relationModelFromDescriptor(effectiveFieldDescriptor(name));
  }

  function formUiLabels(): Record<string, string> {
    return formUiLabelsFromFormView(undefined);
  }

  function formUiLabel(key: string) {
    return formUiLabelFromLabels(formUiLabels(), key);
  }

  function dynamicDomainFromDescriptor(
    descriptor?: FieldDescriptor,
    draftDefaults: Record<string, string | number | boolean> = {},
  ) {
    const readContext = resolveContractFormReadContext(v2ContractStore.value);
    return dynamicRelationDomainFromDescriptor({
      descriptor,
      context: { ...readContext, ...draftDefaults, ...descriptor?.context },
      resolveDependencyValue: (fieldName) => {
        const current = resolveDynamicDomainDependencyValue(fieldName);
        return current === undefined || current === null || current === '' || current === false
          ? draftDefaults[fieldName] ?? readContext[fieldName] ?? current
          : current;
      },
      normalizeDependencyValue: (fieldName, value) => {
        const dependency = effectiveFieldDescriptor(fieldName);
        if (['many2many', 'one2many'].includes(fieldType(dependency))) {
          return normalizeRelationIds(value);
        }
        return normalizeFieldValue(fieldName, value);
      },
      currentFieldValue: (fieldName) => formData[fieldName],
    });
  }

  function resolveDynamicDomainDependencyValue(valueField: string) {
    return resolveRelationDomainDependencyValue({
      dependency: valueField,
      recordId: recordId.value,
      formValue: formData[valueField],
      routeDefaultValue: route.query[`default_${valueField}`],
      routeValue: route.query[valueField],
    });
  }

  function clearDynamicRelationDependents(changedName: string) {
    const fields = formFields();
    const changed = String(changedName || '').trim();
    if (!changed) return;
    Object.entries(fields).forEach(([name, descriptor]) => {
      descriptor = effectiveFieldDescriptor(name) || descriptor;
      if (name === changed) return;
      if (!['many2one', 'many2many'].includes(fieldType(descriptor))) return;
      if (!dynamicDomainDependencyFields(descriptor).includes(changed)) return;
      const currentIds = relationIds(name);
      const selectedOption = currentIds.length
        ? (relationOptions.value[name] || []).find((option) => option.id === currentIds[0])
        : null;
      const staleKeyword =
        relationKeyword(name).trim() || String(selectedOption?.label || '').trim();
      if (staleKeyword) invalidatedRelationKeywords[name] = staleKeyword;
      clearedDynamicRelationFields[name] = true;
      if (fieldType(descriptor) === 'many2many') {
        formData[name] = [];
      } else {
        formData[name] = false;
      }
      clearRelationFieldCandidates(name);
      relationKeywords[name] = '';
      relationOptions.value = {
        ...relationOptions.value,
        [name]: [],
      };
    });
  }

  function relationDomain(
    descriptor?: FieldDescriptor,
    draftDefaults: Record<string, string | number | boolean> = {},
  ) {
    return relationDomainFromDescriptor({
      descriptor,
      dynamicDomain: dynamicDomainFromDescriptor(descriptor, draftDefaults),
      routeDefaultType: String(route.query.default_type || '').trim(),
    });
  }

  function runtimeRelationDomain(name: string) {
    return runtimeRelationDomainFromModifiers({
      fieldName: name,
      baseModifiers: fieldModifierMap.value,
      patchModifiers: onchangeModifiersPatch.value,
    });
  }

  function mergedRelationDomain(
    name: string,
    descriptor?: FieldDescriptor,
    draftDefaults: Record<string, string | number | boolean> = {},
  ) {
    return mergeRelationDomains(relationDomain(descriptor, draftDefaults), runtimeRelationDomain(name));
  }

  function relationCandidateRequest(name: string, widgetId?: string) {
    const descriptor = widgetId ? relationOccurrenceDescriptor(name, widgetId) : effectiveFieldDescriptor(name);
    const entry = relationEntry(descriptor);
    const model = relationModelFromDescriptor(descriptor);
    if (!model || entry?.canRead !== true) return null;
    const nativeContext = widgetId ? relationContextForOccurrence(name, widgetId, descriptor) : undefined;
    if (nativeContext === null) return null;
    let policy: ReturnType<typeof readRelationDraftPolicy> = undefined;
    let dependencyError = '';
    if (widgetId) {
      const info = resolveNativeRelationField(v2ContractStore.value, name, widgetId)?.fieldInfo;
      try {
        policy = readRelationDraftPolicy(info?.relationDraftPolicy, 'candidate_query');
      } catch (error) {
        dependencyError = error instanceof Error ? error.message : '关系候选依赖暂不可用。';
      }
    }
    let domain = mergedRelationDomain(
      name, descriptor,
      policy?.defaults ?? {},
    );
    if (widgetId && !dependencyError) {
      try {
        domain = bindRelationDraftCandidate(
          policy, domain,
          policy?.status === 'requires_draft_values' ? formData[policy.parentField] : undefined,
        );
      } catch (error) {
        dependencyError = error instanceof Error ? error.message : '关系候选依赖暂不可用。';
      }
    }
    const request = {
      model, fields: relationReadFields(descriptor), order: relationOrder(descriptor),
      domain,
      context: widgetId ? resolveContractFormReadContext(v2ContractStore.value) : pickContractNavQuery(route.query as Record<string, unknown>),
      relation_context: nativeContext,
      optionsLimit: relationOptionsLimit(entry),
      optionsSearchLimit: relationOptionsSearchLimit(entry),
    };
    return { descriptor, request, dependencyError, owner: widgetId ? relationOccurrenceOwner(name, widgetId) : undefined };
  }

  function relationCandidateScope(name: string, widgetId?: string) {
    const candidate = relationCandidateRequest(name, widgetId);
    if (!candidate) return null;
    const { descriptor, request, owner, dependencyError } = candidate;
    const identity = JSON.stringify([owner, request, dependencyError]);
    const ownsScope = () => {
      try {
        const current = relationCandidateRequest(name, widgetId);
        return JSON.stringify([current?.owner, current?.request, current?.dependencyError]) === identity;
      } catch {
        return false;
      }
    };
    const { optionsLimit, optionsSearchLimit, ...input } = request;
    const fetchOptions = async (search: string, limit: number) => {
      if (dependencyError) {
        if (ownsScope() && !validationErrors.value.includes(dependencyError)) validationErrors.value = [...validationErrors.value, dependencyError];
        return [];
      }
      const listed = await listContractFormRecords({
        ...input, limit, search_term: search || undefined, silentErrors: true,
        search_mode: search && descriptor?.widgetType === 'many2one_barcode' ? 'native_name' : undefined,
      });
      if (!ownsScope()) return [];
      if (!Array.isArray(listed?.records)) throw new Error('关系候选回执缺少记录列表');
      return relationOptionsFromRecords(listed.records, descriptor);
    };
    return { model: request.model, dependencyError, optionsLimit, optionsSearchLimit, ownsScope, fetchOptions };
  }

  async function queryRelationOptions(name: string, keyword: string, widgetId?: string): Promise<RelationOption[]> {
    const candidateKey = relationCandidateKey(name, widgetId);
    const scope = relationCandidateScope(name, widgetId);
    if (!scope) {
      invalidateRelationCandidates(candidateKey, () => !relationCandidateScope(name, widgetId));
      return [];
    }
    return queryRelationOptionsFromRuntime({
      ...scope,
      fieldName: name,
      candidateKey,
      keyword,
      relation: scope.model,
      canRead: true,
      currentValue: formData[name],
      readCurrentValue: () => formData[name],
      isDeniedError: (err: unknown) =>
        err instanceof ApiError &&
        (err.status === 403 || String(err.reasonCode || '').toUpperCase() === 'PERMISSION_DENIED'),
    });
  }


  function relationOccurrenceDescriptor(name: string, widgetId: string | undefined): FieldDescriptor | undefined {
    if (!widgetId || fieldOccurrenceDecision(name, widgetId) !== 'writable') return undefined;
    const widget = v2ContractStore.value?.widgetsById.get(widgetId);
    const descriptor = widget?.fieldDescriptor as ContractV2FieldDescriptor | undefined;
    if (widget?.fieldCode !== name || descriptor?.fieldCode !== name) return undefined;
    return toContractV2FormFieldDescriptor(descriptor);
  }

  function relationContextForOccurrence(name: string, widgetId: string, descriptor?: FieldDescriptor) {
    const store = v2ContractStore.value;
    const node = resolveNativeRelationField(store, name, widgetId);
    return resolveWebRelationContext(node, name, store.snapshot.pageInfo.model, recordId.value ?? 0, descriptor?.context);
  }

  function relationOccurrenceOwner(name: string, widgetId: string) {
    return { pageId: v2ContractStore.value?.snapshot.pageInfo.pageId, recordId: recordId.value, name, widgetId };
  }

  function relationSearchSource(name: string, widgetId: string | undefined) {
    if (!widgetId) return null;
    const descriptor = relationOccurrenceDescriptor(name, widgetId);
    const model = relationModelFromDescriptor(descriptor);
    const entry = relationEntry(descriptor);
    if (!model || entry?.canRead !== true) return null;
    const nativeContext = relationContextForOccurrence(name, widgetId, descriptor);
    const fieldInfo = resolveNativeRelationField(v2ContractStore.value, name, widgetId)?.fieldInfo;
    const candidate = relationCandidateRequest(name, widgetId);
    return {
      owner: relationOccurrenceOwner(name, widgetId),
      singleRelation: fieldType(descriptor) === 'many2one',
      model,
      fieldInfo,
      dialog: relationSearchDialogContract(descriptor),
      nativeContext,
      domain: candidate?.request.domain,
      dependencyError: candidate?.dependencyError,
      context: resolveContractFormReadContext(v2ContractStore.value),
      createMode: relationCreateMode(descriptor),
      createTarget: { sceneKey: entry.sceneKey, defaults: entry.defaultVals },
      createDefaults: Object.entries(entry.defaultFromFields).map(([target, source]) => [
        target, typeof source === 'string' ? formData[source] : undefined,
      ]),
    };
  }

  function relationSearchScope(name: string, widgetId: string | undefined) {
    try {
      const source = relationSearchSource(name, widgetId);
      return source ? JSON.stringify(source) : null;
    } catch {
      return null;
    }
  }

  async function fetchRelationSearchRows(name: string, keyword: string, offset: number) {
    const source = relationSearchSource(name, relationSearchDialog.occurrenceKey);
    if (!source) return [];
    const { dialog, model, domain, context, nativeContext, fieldInfo, dependencyError } = source;
    if (dependencyError) throw new Error(dependencyError);
    if (nativeContext === null) {
      throw contractGapError({
        kind: 'contract_defect',
        failureClass: 'contract_mismatch',
        missing: 'fieldInfo.relationContext',
        requiredDeclarationLayer: 'P0:smart_core:hydrate_final_field_contexts',
      }, '关系候选上下文与当前字段位置不一致，请重新加载。');
    }
    const { columns, selection } = relationSearchDialog;
    const controls = readRelationSearchControls(fieldInfo, nativeContext);
    relationSearchDialog.controls = controls;
    if (controls?.reasonCode === relationDraftRequired) throw new Error(relationSavedParentMessage);
    const request = controls && buildRelationSearchRequest(controls, selection);
    const limit = relationSearchLimit(dialog);
    const paging = !request?.group_by && (request || source.singleRelation) ? { offset, limit } : undefined;
    const listed = await listContractFormRecords({
      model,
      fields: relationSearchReadFields(columns, dialog),
      ...(paging && { offset, need_total: true }),
      limit,
      context,
      ...(request ? {
        relation_search: request,
        ...(!recordId.value ? { domain } : {}),
        ...(request.group_by ? {
          group_offset: selection.groupOffset,
          group_page_offsets: selection.rowOffsets,
        } : {}),
      } : { relation_context: nativeContext, domain, order: relationSearchOrder(dialog) }),
      search_term: keyword.trim() || undefined,
      silentErrors: true,
    });
    return readRelationSearchResult(listed, columns, Boolean(request?.group_by), controls, paging);
  }

  function onRelationDialogDocumentKeydown(event: KeyboardEvent) {
    if (!relationSearchDialog.open || event.key !== 'Escape') return;
    event.preventDefault();
    closeRelationSearchDialog();
  }

  async function openRelationSearchDialog(fieldName: string, occurrenceKey?: string) {
    const descriptor = relationOccurrenceDescriptor(fieldName, occurrenceKey);
    if (relationEntry(descriptor)?.canRead !== true) return;
    function searchCreateMode() {
      const mode = relationCreateMode(relationOccurrenceDescriptor(fieldName, occurrenceKey));
      return mode === 'quick' && !dependencies.bindRelationQuickCreate(fieldName, occurrenceKey ?? '') ? 'none' : mode;
    }
    await openRelationSearchFromRuntime({
      fieldName,
      descriptor,
      occurrenceKey,
      labels: relationUiLabels(descriptor),
      keyword: relationKeyword(fieldName, occurrenceKey),
      columns: [],
      createMode: searchCreateMode(),
      readScope: () => relationSearchScope(fieldName, occurrenceKey),
      readCreateMode: searchCreateMode,
      loadColumns: async () => {
        const source = relationSearchSource(fieldName, occurrenceKey);
        return source ? relationSearchColumnsFromContract(source.dialog) : [];
      },
      runSearch: runRelationSearch,
    });
  }

  async function runRelationSearch(offset = 0) {
    await runRelationSearchFromRuntime({
      fetchRows: (fieldName, keyword) => fetchRelationSearchRows(fieldName, keyword, offset),
      sanitizeError: (error, fallback) => {
        if (error instanceof ApiError && error.reasonCode === 'RELATION_SEARCH_CHANGED') {
          return '关系搜索条件已更新，请重新加载当前表单后再搜索。';
        }
        return sanitizeUiErrorMessage(error instanceof Error ? error.message : error, fallback);
      },
    });
  }

  function confirmRelationSearchSelection(rowArg?: RelationSearchRow) {
    confirmRelationSearchSelectionFromRuntime(selectRelationSearchOption, rowArg);
  }

  function selectRelationSearchOption(option: RelationOption) {
    selectRelationSearchOptionFromRuntime(option, (field: string, item: RelationOption) => setMany2oneOption(field, item, relationSearchDialog.occurrenceKey));
  }

  async function createRelationFromSearchDialog() {
    await createRelationFromSearchDialogFromRuntime({
      resolveDescriptor: (fieldName: string) => relationOccurrenceDescriptor(fieldName, relationSearchDialog.occurrenceKey),
      resolveMode: (descriptor: FieldDescriptor | undefined) => {
        const currentMode = relationCreateMode(descriptor);
        return currentMode === relationSearchDialog.createMode ? currentMode : 'none';
      },
      quickCreate: (fieldName: string, descriptor: FieldDescriptor | undefined, label: string, ownsDialog: () => boolean) =>
        quickCreateRelation(fieldName, descriptor, label, { occurrenceKey: relationSearchDialog.occurrenceKey, ownsOperation: ownsDialog }),
      readValidationErrors: () => validationErrors.value,
      clearValidationErrors: () => { validationErrors.value = []; },
      openCreateForm: (fieldName: string, descriptor: FieldDescriptor | undefined, ownsSelection: () => boolean) =>
        openRelationCreateForm(fieldName, descriptor, {
          restoreSearchOnCancel: true, ownsSelection, occurrenceKey: relationSearchDialog.occurrenceKey,
        }),
    });
  }

  const {
    ensureRelationFieldDescriptors,
    openRelationCreateForm,
    currentRelationRecordId,
    canOpenRelationRecord,
    canOpenRelationRecordForm,
    openRelationRecord,
    openRelationRecordForm,
    quickCreateRelation,
  } = useRecordRelationshipNavigation({
    actionId,
    captureRelationRequest: dependencies.captureRelationRequest,
    executeRelationQuickCreate: dependencies.executeRelationQuickCreate,
    effectiveFieldDescriptor,
    formData,
    menuId,
    nativeFieldSubview,
    selectOne2manySubview,
    model,
    normalizeFieldValue,
    one2manyRelationModel,
    openRelationCreateDialog,
    pickContractNavQuery,
    recordId,
    relationCreateMode,
    relationEntry,
    relationIds,
    relationKeyword,
    relationModel,
    relationUiLabel,
    route,
    router,
    sanitizeUiErrorMessage,
    setMany2oneOption,
    validationErrors,
  });
  const {
    one2manyColumnQueryScope,
    queryOne2manyColumnOptions,
  } = createOne2manyColumnOptionsRuntime({
    ...dependencies,
    parentFieldDescriptor: (name) => effectiveFieldDescriptor(name),
    ensureRelationFieldDescriptors,
    one2manyRelationFieldDescriptor,
  });

  return {
    relationIds,
    selectedRelationOptions,
    many2oneValue,
    relationOptionsForField,
    hydrateSelectedRelationOptions,
    one2manyRelationModel,
    one2manyRelationFieldDescriptor,
    nativeNodeFieldDescriptor,
    findNativeFieldNode,
    effectiveFieldDescriptor,
    nativeFieldSubview,
    one2manyColumns,
    one2manyDataColumns,
    one2manyPolicies,
    one2manyCanCreate,
    one2manyCanInlineEdit,
    one2manyCanUnlink,
    one2manyRowRecordId,
    one2manyCreateLabel,
    one2manyRemovalLabels,
    one2manyPrimaryColumn,
    one2manyRowLabel,
    one2manySummary,
    loadOne2manyCreateDefaults,
    loadOne2manyRowChange,
    hydrateOne2manyRows,
    prepareVisibleOne2manyHydration,
    hydrateVisibleOne2manyRows,
    isOne2manyHydrating,
    one2manyRowErrors,
    one2manyCellError,
    one2manyColumnQueryScope,
    queryOne2manyColumnOptions,
    setRelationKeyword,
    relationModel,
    formUiLabels,
    formUiLabel,
    dynamicDomainFromDescriptor,
    resolveDynamicDomainDependencyValue,
    clearDynamicRelationDependents,
    relationDomain,
    runtimeRelationDomain,
    mergedRelationDomain,
    queryRelationOptions,
    onRelationDialogDocumentKeydown,
    openRelationSearchDialog,
    relationOccurrenceDescriptor,
    runRelationSearch,
    confirmRelationSearchSelection,
    selectRelationSearchOption,
    createRelationFromSearchDialog,
    ensureRelationFieldDescriptors,
    openRelationCreateForm,
    currentRelationRecordId,
    canOpenRelationRecord,
    canOpenRelationRecordForm,
    openRelationRecord,
    openRelationRecordForm,
    quickCreateRelation,
  };
}
