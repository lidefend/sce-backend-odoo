/* eslint-disable @typescript-eslint/no-explicit-any */
import type { FieldDescriptor } from '@sc/schema';
import {
  resolveContractV2FormFieldMap,
  resolveContractV2VisibleFieldCodes,
} from '../../app/contracts/v2/store';
import type { RelationOption, RelationSearchColumn, RelationSearchRow } from './types';
import { createOne2manyColumnOptionsRuntime, type One2manyColumnOptionsDependencies } from './one2manyColumnOptionsRuntime';
import { useRecordRelationshipFields } from './useRecordRelationshipFields';
import { useRecordRelationshipNavigation } from './useRecordRelationshipNavigation';

type RelationshipDependencies = Record<string, any>
  & Omit<One2manyColumnOptionsDependencies, 'ensureRelationFieldDescriptors' | 'one2manyRelationFieldDescriptor'>
  & { ApiError: typeof import('../../api/client').ApiError };

/** Owns relation discovery, access-aware navigation, and inline relation editing. */
export function useRecordRelationships(dependencies: RelationshipDependencies) {
  const {
    ApiError,
    actionId,
    clearedDynamicRelationFields,
    closeRelationSearchDialog,
    confirmRelationSearchSelectionFromRuntime,
    createRelationFromSearchDialogFromRuntime,
    contractFieldLabel,
    createContractFormRecord,
    deniedRelationModels,
    dynamicDomainDependencyFields,
    dynamicRelationDomainFromDescriptor,
    ensureOne2manyRows,
    fallbackRelationSearchColumns,
    fieldModifierMap,
    fieldType,
    filteredRelationOptionsFromRuntime,
    findNativeFieldNodeInTree,
    formData,
    formUiLabelFromLabels,
    formUiLabelsFromFormView,
    invalidatedRelationKeywords,
    isWritableFieldVisible,
    listContractFormRecords,
    menuId,
    loadModelContractV2,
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
    relationInlineCreate,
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
    relationSearchRowsFromRecords,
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
    ApiError,
    contractFieldLabel,
    deniedRelationModels,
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
  function setRelationKeyword(name: string, keyword: string) {
    scheduleRelationOptions(name, keyword, (search: string) => queryRelationOptions(name, search));
  }

  function filteredRelationOptions(name: string) {
    return filteredRelationOptionsFromRuntime(name, formData[name]);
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

  function dynamicDomainFromDescriptor(descriptor?: FieldDescriptor) {
    return dynamicRelationDomainFromDescriptor({
      descriptor,
      resolveDependencyValue: resolveDynamicDomainDependencyValue,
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
      invalidateRelationCandidates(name);
      dependencies.captureRelationRequest(`candidate-lookup:${name}`);
      relationKeywords[name] = '';
      relationOptions.value = {
        ...relationOptions.value,
        [name]: [],
      };
      void queryRelationOptions(name, '');
    });
  }

  function relationDomain(descriptor?: FieldDescriptor) {
    return relationDomainFromDescriptor({
      descriptor,
      dynamicDomain: dynamicDomainFromDescriptor(descriptor),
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

  function mergedRelationDomain(name: string, descriptor?: FieldDescriptor) {
    return mergeRelationDomains(relationDomain(descriptor), runtimeRelationDomain(name));
  }

  function relationCandidateRequest(name: string) {
    const descriptor = effectiveFieldDescriptor(name);
    const entry = relationEntry(descriptor);
    const model = relationModelFromDescriptor(descriptor);
    if (!model || entry?.canRead !== true) return null;
    const request = {
      model, fields: relationReadFields(descriptor), order: relationOrder(descriptor),
      domain: mergedRelationDomain(name, descriptor),
      context: pickContractNavQuery(route.query as Record<string, unknown>),
      optionsLimit: relationOptionsLimit(entry),
      optionsSearchLimit: relationOptionsSearchLimit(entry),
    };
    return { descriptor, request };
  }

  function relationCandidateScope(name: string) {
    const candidate = relationCandidateRequest(name);
    if (!candidate) return null;
    const { descriptor, request } = candidate;
    const identity = JSON.stringify(request);
    const ownsScope = () => {
      try {
        return JSON.stringify(relationCandidateRequest(name)?.request) === identity;
      } catch {
        return false;
      }
    };
    const { optionsLimit, optionsSearchLimit, ...input } = request;
    const fetchOptions = async (search: string, limit: number, requireComplete = false) => {
      const listed = await listContractFormRecords({
        ...input, limit, search_term: search || undefined, need_total: requireComplete || undefined, silentErrors: true,
      });
      if (!ownsScope()) return [];
      if (!Array.isArray(listed?.records)) throw new Error('关系候选回执缺少记录列表');
      const options = relationOptionsFromRecords(listed.records, descriptor);
      if (requireComplete && listed.total !== options.length) {
        throw new Error('关系候选查询未覆盖完整结果，请缩小搜索范围后重试');
      }
      return options;
    };
    return { model: request.model, optionsLimit, optionsSearchLimit, ownsScope, fetchOptions };
  }

  async function queryRelationOptions(name: string, keyword: string): Promise<RelationOption[]> {
    const scope = relationCandidateScope(name);
    if (!scope) {
      invalidateRelationCandidates(name);
      return [];
    }
    return queryRelationOptionsFromRuntime({
      ...scope,
      fieldName: name,
      keyword,
      relation: scope.model,
      canRead: true,
      hasDynamicFallback: Boolean(
        dynamicDomainDependencyFields(effectiveFieldDescriptor(name)).length || runtimeRelationDomain(name).length,
      ),
      currentValue: formData[name],
      readCurrentValue: () => formData[name],
      isDeniedError: (err: unknown) =>
        err instanceof ApiError &&
        (err.status === 403 || String(err.reasonCode || '').toUpperCase() === 'PERMISSION_DENIED'),
    });
  }

  async function fetchRelationOptions(name: string, keyword: string) {
    const scope = relationCandidateScope(name);
    if (!scope || deniedRelationModels.has(scope.model)) return null;
    const ownsLookup = dependencies.captureRelationRequest(`candidate-lookup:${name}`);
    const isCurrent = () => ownsLookup() && scope.ownsScope();
    const search = keyword.trim();
    try {
      const options = await scope.fetchOptions(search, search ? scope.optionsSearchLimit : scope.optionsLimit, true);
      return isCurrent() ? { options, isCurrent } : null;
    } catch (error) {
      if (!isCurrent()) return null;
      throw error;
    }
  }

  async function loadRelationSearchColumns(fieldName: string): Promise<RelationSearchColumn[]> {
    const descriptor = effectiveFieldDescriptor(fieldName);
    if (relationEntry(descriptor)?.canRead !== true) return [];
    const contractColumns = relationSearchColumnsFromContract(
      relationSearchDialogContract(descriptor),
    );
    if (contractColumns.length) return contractColumns;
    const relation = relationModel(fieldName);
    if (!relation) return fallbackRelationSearchColumns(descriptor);
    try {
      const response = await loadModelContractV2(relation, {
        viewType: 'tree',
        renderProfile: 'readonly',
      });
      const fields = resolveContractV2FormFieldMap(response.store);
      const visible = resolveContractV2VisibleFieldCodes(response.store);
      const columns = visible
        .filter((name) => name && name !== 'id' && fields[name])
        .slice(0, 6)
        .map((name) => ({ name, label: String(fields[name]?.string || name) }));
      return columns.length ? columns : fallbackRelationSearchColumns(descriptor);
    } catch {
      return fallbackRelationSearchColumns(descriptor);
    }
  }

  async function fetchRelationSearchRows(
    name: string,
    keyword: string,
  ): Promise<RelationSearchRow[]> {
    const descriptor = effectiveFieldDescriptor(name);
    const relation = relationModel(name);
    if (!relation) return [];
    const entry = relationEntry(descriptor);
    if (entry?.canRead !== true) return [];
    const domain = mergedRelationDomain(name, descriptor);
    const dialog = relationSearchDialogContract(descriptor);
    const columns = relationSearchDialog.columns.length
      ? relationSearchDialog.columns
      : relationSearchColumnsFromContract(dialog);
    const listed = await listContractFormRecords({
      model: relation,
      fields: relationSearchReadFields(
        columns.length ? columns : fallbackRelationSearchColumns(descriptor),
        dialog,
      ),
      limit: relationSearchLimit(dialog),
      order: relationSearchOrder(dialog),
      domain,
      search_term: String(keyword || '').trim() || undefined,
      silentErrors: true,
    });
    const records = Array.isArray(listed?.records) ? listed.records : [];
    return relationSearchRowsFromRecords(records, columns);
  }

  function onRelationDialogDocumentKeydown(event: KeyboardEvent) {
    if (!relationSearchDialog.open || event.key !== 'Escape') return;
    event.preventDefault();
    closeRelationSearchDialog();
  }

  async function openRelationSearchDialog(fieldName: string, descriptor?: FieldDescriptor) {
    const relation = relationModel(fieldName);
    if (!relation) return;
    const labels = relationUiLabels(descriptor);
    const resolvedDescriptor = effectiveFieldDescriptor(fieldName);
    if (relationEntry(resolvedDescriptor)?.canRead !== true) return;
    await openRelationSearchFromRuntime({
      fieldName,
      descriptor,
      labels,
      keyword: relationKeyword(fieldName),
      columns: relationSearchColumnsFromContract(relationSearchDialogContract(resolvedDescriptor)),
      createMode: relationCreateMode(resolvedDescriptor),
      loadColumns: () => loadRelationSearchColumns(fieldName),
      runSearch: runRelationSearch,
    });
  }

  async function runRelationSearch() {
    await runRelationSearchFromRuntime({
      fetchRows: (fieldName, keyword) => fetchRelationSearchRows(fieldName, keyword),
      sanitizeError: (error, fallback) =>
        sanitizeUiErrorMessage(error instanceof Error ? error.message : error, fallback),
    });
  }

  function confirmRelationSearchSelection(rowArg?: RelationSearchRow) {
    confirmRelationSearchSelectionFromRuntime(selectRelationSearchOption, rowArg);
  }

  function selectRelationSearchOption(option: RelationOption) {
    selectRelationSearchOptionFromRuntime(option, setMany2oneOption);
  }

  async function createRelationFromSearchDialog() {
    await createRelationFromSearchDialogFromRuntime({
      resolveDescriptor: (fieldName: string) => formFields()[fieldName],
      resolveMode: relationCreateMode,
      selectOption: selectRelationSearchOption,
      quickCreate: (fieldName: string, descriptor: FieldDescriptor | undefined, label: string, ownsDialog: () => boolean) =>
        quickCreateRelation(fieldName, descriptor, label, { stayInDialog: true, ownsDialog }),
      readValidationErrors: () => validationErrors.value,
      clearValidationErrors: () => { validationErrors.value = []; },
      openCreateForm: (fieldName: string, descriptor?: FieldDescriptor) =>
        openRelationCreateForm(fieldName, descriptor, { restoreSearchOnCancel: true }),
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
    createContractFormRecord,
    effectiveFieldDescriptor,
    fetchRelationOptions,
    formData,
    menuId,
    nativeFieldSubview,
    selectOne2manySubview,
    model,
    normalizeFieldValue,
    one2manyRelationModel,
    openRelationCreateDialog,
    pickContractNavQuery,
    queryRelationOptions,
    recordId,
    relationCreateMode,
    relationEntry,
    relationIds,
    relationInlineCreate,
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
    filteredRelationOptions,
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
    fetchRelationOptions,
    loadRelationSearchColumns,
    fetchRelationSearchRows,
    onRelationDialogDocumentKeydown,
    openRelationSearchDialog,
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
