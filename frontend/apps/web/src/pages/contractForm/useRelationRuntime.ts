import type { RelationCandidateStatus } from '../../components/template/relationField.types';
import type { FieldDescriptor } from '@sc/schema';
import { computed, getCurrentScope, onScopeDispose, reactive, ref, watch, type WatchStopHandle } from 'vue';
import { isContractGapError } from '../../app/contract/contractGap';
import { emptyRelationSearchSelection, type RelationSearchResult, type RelationSearchSelection } from './relationSearchControls';
import type { RelationSearchDialogState } from './RelationSearchDialog.vue';
import {
  closedRelationSearchDialogState,
  mergeRelationOptionRows,
  openRelationSearchDialogState,
  relationCandidateKey,
  relationOccurrenceKeyPrefix,
  relationOptionsWithSelectedFallback,
  selectedRelationOptionsFromValue,
  upsertRelationOptionRows,
} from './relationDescriptor';
import type { RelationOption, RelationSearchColumn, RelationSearchRow, RelationUiLabels } from './types';

export function useRelationRuntime() {
  const relationOptions = ref<Record<string, RelationOption[]>>({});
  const relationFieldDescriptors = ref<Record<string, Record<string, FieldDescriptor>>>({});
  const relationKeywords = reactive<Record<string, string>>({});
  const invalidatedRelationKeywords = reactive<Record<string, string>>({});
  const clearedDynamicRelationFields = reactive<Record<string, boolean>>({});
  const closedSearchState = () => ({
    ...closedRelationSearchDialogState(), controls: undefined, selection: emptyRelationSearchSelection(),
    result: undefined, activeGroup: '',
  });
  const relationSearchDialog = reactive<RelationSearchDialogState>(closedSearchState());
  const deniedRelationModels = new Set<string>();
  const relationQueryTimers: Record<string, ReturnType<typeof setTimeout>> = {};

  const candidateScopes = reactive(new Map<string, { keyword: string; isCurrent: () => boolean; rows: RelationOption[] | null; status?: RelationCandidateStatus }>());
  const relationRuntimeGeneration = ref(0);
  const requestOwners = new Map<string, object>();
  let disposed = false;
  function captureRelationRequest(key: string): () => boolean {
    const generation = relationRuntimeGeneration.value;
    const owner = {};
    requestOwners.set(key, owner);
    return () => !disposed && relationRuntimeGeneration.value === generation && requestOwners.get(key) === owner;
  }
  if (getCurrentScope()) onScopeDispose(() => {
    disposed = true;
    invalidateRelationRequests();
  });

  function relationKeyword(name: string, widgetId?: string) {
    return String(relationKeywords[relationCandidateKey(name, widgetId)] || '');
  }

  function currentRelationCandidateScope(candidateKey: string) {
    const scope = candidateScopes.get(candidateKey);
    return scope?.isCurrent() && scope.keyword === String(relationKeywords[candidateKey] || '').trim() ? scope : undefined;
  }

  function relationCandidateStatus(name: string, widgetId?: string) {
    return currentRelationCandidateScope(relationCandidateKey(name, widgetId))?.status;
  }

  function hasCurrentRelationCandidates(name: string, candidateKey = name) {
    return Boolean(currentRelationCandidateScope(candidateKey)?.rows);
  }

  function relationOptionsForField(name: string, value: unknown, candidateKey = name) {
    if (candidateKey !== name) {
      const selected = selectedRelationOptions(name, value);
      const rows = currentRelationCandidateScope(candidateKey)?.rows;
      return rows ? mergeRelationOptionRows(selected, rows) : selected;
    }
    if (candidateScopes.has(name) && !hasCurrentRelationCandidates(name)) return selectedRelationOptions(name, value);
    return relationOptionsWithSelectedFallback(relationOptions.value[name]);
  }

  function selectedRelationOptions(name: string, value: unknown) {
    return selectedRelationOptionsFromValue(relationOptions.value[name], value);
  }

  function clearCandidateTimer(name: string) {
    clearTimeout(relationQueryTimers[name]);
    delete relationQueryTimers[name];
  }

  function invalidateRelationCandidates(name: string, unavailableWhile?: () => boolean) {
    clearCandidateTimer(name);
    const ownsRequest = captureRelationRequest(`query:${name}`);
    candidateScopes.set(name, {
      keyword: String(relationKeywords[name] || '').trim(),
      isCurrent: () => Boolean(unavailableWhile && ownsRequest() && unavailableWhile()),
      rows: null,
      status: unavailableWhile ? 'unavailable' : undefined,
    });
  }

  function closeRelationCandidatePanel(name: string, widgetId: string) {
    const key = relationCandidateKey(name, widgetId);
    const current = currentRelationCandidateScope(key);
    delete relationKeywords[key];
    if (current?.keyword !== '' || current.rows === null) invalidateRelationCandidates(key);
  }

  function clearRelationFieldCandidates(name: string) {
    invalidateRelationCandidates(name);
    const prefix = relationOccurrenceKeyPrefix(name);
    for (const key of new Set([...candidateScopes.keys(), ...Object.keys(relationKeywords)])) {
      if (!key.startsWith(prefix)) continue;
      delete relationKeywords[key];
      invalidateRelationCandidates(key);
    }
  }

  function scheduleRelationOptions(name: string, keyword: string, query: (keyword: string) => Promise<unknown>, candidateKey = name) {
    const previous = String(relationKeywords[candidateKey] || '').trim();
    relationKeywords[candidateKey] = keyword;
    const requested = keyword.trim();
    const current = currentRelationCandidateScope(candidateKey);
    if (requested === previous && (relationQueryTimers[candidateKey] || (current && current.status !== 'failed'))) return;
    invalidateRelationCandidates(candidateKey);
    const ownsTimer = captureRelationRequest(`query:${candidateKey}`);
    candidateScopes.set(candidateKey, { keyword: requested, isCurrent: ownsTimer, rows: null, status: 'loading' });
    relationQueryTimers[candidateKey] = setTimeout(() => {
      delete relationQueryTimers[candidateKey];
      if (ownsTimer() && String(relationKeywords[candidateKey] || '').trim() === requested) void query(requested);
    }, 260);
  }

  function upsertRelationOption(fieldName: string, option: RelationOption | null) {
    const merged = upsertRelationOptionRows(relationOptions.value[fieldName], option);
    if (merged === relationOptions.value[fieldName]) return;
    relationOptions.value = {
      ...relationOptions.value,
      [fieldName]: merged,
    };
  }

  function mergeRelationOptions(fieldName: string, options: RelationOption[]) {
    relationOptions.value = {
      ...relationOptions.value,
      [fieldName]: mergeRelationOptionRows(relationOptions.value[fieldName], options),
    };
  }

  // Leaving a retained page cancels pending work without discarding its settled
  // labels or draft. A real record reload additionally clears those caches.
  function invalidateRelationRequests() {
    relationRuntimeGeneration.value += 1;
    requestOwners.clear();
    Object.keys(relationQueryTimers).forEach((key) => {
      clearTimeout(relationQueryTimers[key]);
      delete relationQueryTimers[key];
    });
    closeRelationSearchDialog();
  }

  function clearRelationRuntime() {
    invalidateRelationRequests();
    Object.keys(relationKeywords).forEach((key) => {
      delete relationKeywords[key];
    });
    Object.keys(invalidatedRelationKeywords).forEach((key) => {
      delete invalidatedRelationKeywords[key];
    });
    Object.keys(clearedDynamicRelationFields).forEach((key) => {
      delete clearedDynamicRelationFields[key];
    });
    relationOptions.value = {};
    candidateScopes.clear();
    relationFieldDescriptors.value = {};
    Object.assign(relationSearchDialog, closedSearchState());
    deniedRelationModels.clear();
  }

  let searchGeneration = 0;
  let pendingSearchCreate: object | undefined;
  let readSearchScope: (() => string | null) | undefined;
  let stopSearchScopeWatch: WatchStopHandle | undefined;
  let appliedSearchScope: string | null = null;
  let loadSearchColumns: (() => Promise<RelationSearchColumn[]>) | undefined;
  let readSearchCreateMode: (() => RelationSearchDialogState['createMode']) | undefined;
  let searchColumnsLoaded = false;

  function clearSearchResults() {
    relationSearchDialog.rows = [];
    relationSearchDialog.selectedId = null;
  }

  function ownsSearchScope() {
    if (!readSearchScope) return true;
    return appliedSearchScope !== null && readSearchScope() === appliedSearchScope;
  }

  function closeRelationSearchDialog() {
    searchGeneration += 1;
    pendingSearchCreate = undefined;
    stopSearchScopeWatch?.();
    stopSearchScopeWatch = undefined;
    readSearchScope = undefined;
    loadSearchColumns = undefined;
    readSearchCreateMode = undefined;
    searchColumnsLoaded = false;
    appliedSearchScope = null;
    Object.assign(relationSearchDialog, closedSearchState());
  }

  function restoreRelationSearchDialog() {
    if (relationSearchDialog.fieldName) relationSearchDialog.open = true;
  }

  function invalidateSearchScope(nextScope: string | null) {
    if (nextScope === null) {
      closeRelationSearchDialog();
      return;
    }
    searchGeneration += 1;
    pendingSearchCreate = undefined;
    searchColumnsLoaded = false;
    appliedSearchScope = null;
    relationSearchDialog.loading = false;
    relationSearchDialog.scopeChanged = true;
    relationSearchDialog.error = relationSearchDialog.labels.scope_changed || '关联条件已变化，请重新搜索。';
    relationSearchDialog.columns = [];
    relationSearchDialog.controls = undefined;
    relationSearchDialog.selection = emptyRelationSearchSelection();
    relationSearchDialog.result = undefined;
    relationSearchDialog.activeGroup = '';
    clearSearchResults();
  }

  function clearSearchGroups() {
    const result = relationSearchDialog.result;
    if (result) relationSearchDialog.result = { rows: [], groups: [], facets: result.facets };
  }

  function setRelationSearchKeyword(keyword: string) {
    if (relationSearchDialog.keyword === keyword) return;
    searchGeneration += 1;
    relationSearchDialog.keyword = keyword;
    relationSearchDialog.selection = { ...relationSearchDialog.selection, groupOffset: 0, rowOffsets: {} };
    clearSearchGroups();
    relationSearchDialog.loading = false;
    if (!relationSearchDialog.scopeChanged) relationSearchDialog.error = '';
    clearSearchResults();
  }

  function setRelationSearchSelection(selection: RelationSearchSelection) {
    searchGeneration += 1;
    relationSearchDialog.selection = selection;
    clearSearchGroups();
    relationSearchDialog.loading = false;
    if (!relationSearchDialog.scopeChanged) relationSearchDialog.error = '';
    clearSearchResults();
  }

  function selectRelationSearchGroup(key: string) {
    if (!canSelectSearchResults()) return;
    const group = relationSearchDialog.result?.groups.find(row => row.key === key);
    if (!group) return;
    relationSearchDialog.activeGroup = group.key;
    relationSearchDialog.selectedId = null;
    relationSearchDialog.rows = group.rows;
  }

  function canSelectSearchResults() {
    return relationSearchDialog.open && !relationSearchDialog.loading && !relationSearchDialog.error
      && !relationSearchDialog.scopeChanged && ownsSearchScope();
  }

  function selectRelationSearchRow(row: { id: number }) {
    if (!canSelectSearchResults() || !relationSearchDialog.rows.some((item) => item.id === row.id)) return;
    relationSearchDialog.selectedId = row.id;
  }

  async function openRelationSearch(params: {
    fieldName: string;
    occurrenceKey?: string;
    descriptor?: FieldDescriptor;
    labels: RelationUiLabels;
    keyword: string;
    columns: RelationSearchColumn[];
    createMode: 'none' | 'quick' | 'page' | 'dialog';
    readScope?: () => string | null;
    readCreateMode?: () => RelationSearchDialogState['createMode'];
    loadColumns: () => Promise<RelationSearchColumn[]>;
    runSearch: () => Promise<void>;
  }) {
    closeRelationSearchDialog();
    const scope = params.readScope && computed(params.readScope);
    readSearchScope = scope && (() => scope.value);
    appliedSearchScope = scope?.value ?? null;
    if (params.readScope && appliedSearchScope === null) {
      closeRelationSearchDialog();
      return;
    }
    Object.assign(relationSearchDialog, openRelationSearchDialogState({
      fieldName: params.fieldName,
      occurrenceKey: params.occurrenceKey,
      descriptor: params.descriptor,
      labels: params.labels,
      keyword: params.keyword,
      columns: params.columns,
      createMode: params.createMode,
    }));
    loadSearchColumns = params.loadColumns;
    readSearchCreateMode = params.readCreateMode;
    if (scope) {
      stopSearchScopeWatch = watch(scope, invalidateSearchScope, { flush: 'sync' });
    }
    await params.runSearch();
  }

  async function runRelationSearch(params: {
    fetchRows: (fieldName: string, keyword: string) => Promise<RelationSearchRow[] | RelationSearchResult>;
    sanitizeError: (error: unknown, fallback: string) => string;
  }) {
    const { fieldName, keyword } = relationSearchDialog;
    if (!relationSearchDialog.open || !fieldName) return;
    const generation = ++searchGeneration;
    const scope = readSearchScope?.() ?? null;
    if (readSearchScope && scope === null) {
      closeRelationSearchDialog();
      return;
    }
    appliedSearchScope = scope;
    const isCurrent = () => generation === searchGeneration && relationSearchDialog.open && ownsSearchScope();
    relationSearchDialog.loading = true;
    relationSearchDialog.error = '';
    clearSearchResults();
    try {
      if (!searchColumnsLoaded && loadSearchColumns) {
        const columns = await loadSearchColumns();
        if (!isCurrent()) return;
        relationSearchDialog.columns = columns;
        searchColumnsLoaded = true;
      }
      const result = await params.fetchRows(fieldName, keyword);
      if (!isCurrent()) return;
      relationSearchDialog.scopeChanged = false;
      if (readSearchCreateMode) relationSearchDialog.createMode = readSearchCreateMode();
      relationSearchDialog.result = Array.isArray(result) ? undefined : result;
      const group = relationSearchDialog.result?.groups.find(row => row.key === relationSearchDialog.activeGroup)
        ?? relationSearchDialog.result?.groups[0];
      relationSearchDialog.activeGroup = group?.key ?? '';
      relationSearchDialog.rows = Array.isArray(result) ? result : group?.rows ?? result.rows;
    } catch (err) {
      if (!isCurrent()) return;
      relationSearchDialog.error = params.sanitizeError(err, relationSearchDialog.labels.search_failed || '');
    } finally {
      if (generation === searchGeneration) relationSearchDialog.loading = false;
    }
  }

  function confirmRelationSearchSelection(selectOption: (option: RelationOption) => void, rowArg?: RelationSearchRow) {
    if (!canSelectSearchResults()) return;
    const row = relationSearchDialog.rows.find((item) => item.id === (rowArg?.id ?? relationSearchDialog.selectedId));
    if (!row) return;
    selectOption({ id: row.id, label: row.label });
  }

  function selectRelationSearchOption(option: RelationOption, applyOption: (fieldName: string, option: RelationOption) => void) {
    const fieldName = relationSearchDialog.fieldName;
    if (!fieldName || !canSelectSearchResults()) return;
    const selected = relationSearchDialog.rows.find((item) => item.id === option.id);
    if (!selected) return;
    applyOption(fieldName, { id: selected.id, label: selected.label });
    closeRelationSearchDialog();
  }

  async function createRelationFromSearchDialog(params: {
    resolveDescriptor: (fieldName: string) => FieldDescriptor | undefined;
    resolveMode: (descriptor?: FieldDescriptor) => 'none' | 'quick' | 'page' | 'dialog';
    quickCreate: (fieldName: string, descriptor: FieldDescriptor | undefined, label: string, ownsDialog: () => boolean) => Promise<boolean>;
    readValidationErrors: () => string[];
    clearValidationErrors: () => void;
    openCreateForm: (fieldName: string, descriptor: FieldDescriptor | undefined, ownsSelection: () => boolean) => Promise<void>;
  }) {
    const { fieldName } = relationSearchDialog;
    if (!relationSearchDialog.open || relationSearchDialog.loading || !fieldName || pendingSearchCreate
      || relationSearchDialog.scopeChanged || !ownsSearchScope()) return;
    const descriptor = params.resolveDescriptor(fieldName);
    const label = relationSearchDialog.keyword.trim();
    const mode = params.resolveMode(descriptor);
    if (mode === 'none') return;
    const generation = searchGeneration;
    const ownsSelection = () => generation === searchGeneration && ownsSearchScope();
    if (mode === 'quick') {
      if (!label) {
        relationSearchDialog.error = relationSearchDialog.labels.missing_name || '';
        return;
      }
      const owner = {};
      pendingSearchCreate = owner;
      const ownsDialog = () => pendingSearchCreate === owner && ownsSelection();
      try {
        params.clearValidationErrors();
        const applied = await params.quickCreate(fieldName, descriptor, label, ownsDialog);
        if (!ownsDialog()) return;
        const errors = params.readValidationErrors();
        if (applied) closeRelationSearchDialog();
        else if (errors.length) relationSearchDialog.error = errors.join('；');
        params.clearValidationErrors();
      } finally {
        if (pendingSearchCreate === owner) pendingSearchCreate = undefined;
      }
      return;
    }
    relationSearchDialog.open = false;
    await params.openCreateForm(fieldName, descriptor, ownsSelection);
  }

  async function queryRelationOptions(params: {
    fieldName: string;
    candidateKey?: string;
    keyword: string;
    relation: string;
    canRead: boolean;
    ownsScope?: () => boolean;
    currentValue: unknown;
    readCurrentValue?: () => unknown;
    dependencyError?: string;
    optionsLimit: number;
    optionsSearchLimit: number;
    fetchOptions: (keyword: string, limit: number) => Promise<RelationOption[]>;
    isDeniedError: (error: unknown) => boolean;
  }): Promise<RelationOption[]> {
    const candidateKey = params.candidateKey ?? params.fieldName;
    clearCandidateTimer(candidateKey);
    const ownsQuery = captureRelationRequest(`query:${candidateKey}`);
    const ownsScope = params.ownsScope ?? (() => true);
    const isCurrent = () => ownsQuery() && ownsScope();
    const relation = String(params.relation || '').trim();
    let search = params.keyword.trim();
    if (candidateKey !== params.fieldName && String(relationKeywords[candidateKey] || '').trim() !== search) {
      relationKeywords[candidateKey] = params.keyword;
    }
    if (candidateKey === params.fieldName && search && invalidatedRelationKeywords[params.fieldName] === search && !params.currentValue) {
      search = '';
      relationKeywords[params.fieldName] = '';
    }
    const recordCandidateScope = (rows: RelationOption[] | null, status: RelationCandidateStatus) => {
      candidateScopes.set(candidateKey, { keyword: search, isCurrent: rows === null ? isCurrent : ownsScope, rows, status });
    };
    if (!isCurrent()) return [];
    if (!relation || !params.canRead || (candidateKey === params.fieldName && deniedRelationModels.has(relation))) {
      invalidateRelationCandidates(candidateKey);
      return [];
    }
    recordCandidateScope(null, 'loading');
    try {
      const matched = await params.fetchOptions(search, search ? params.optionsSearchLimit : params.optionsLimit);
      if (!isCurrent()) return [];
      if (candidateKey === params.fieldName) {
        const current = relationOptions.value[params.fieldName];
        const selected = selectedRelationOptionsFromValue(current, params.readCurrentValue ? params.readCurrentValue() : params.currentValue);
        relationOptions.value = {
          ...relationOptions.value,
          [params.fieldName]: mergeRelationOptionRows(selected, matched),
        };
      }
      recordCandidateScope(matched, params.dependencyError ? 'unavailable' : matched.length ? 'ready' : 'empty');
      return matched;
    } catch (err) {
      if (!isCurrent()) return [];
      if (isContractGapError(err)) {
        invalidateRelationCandidates(candidateKey);
        throw err;
      }
      const denied = params.isDeniedError(err);
      recordCandidateScope(null, denied ? 'denied' : 'failed');
      if (candidateKey === params.fieldName && denied) deniedRelationModels.add(relation);
      return [];
    }
  }

  async function fetchRelationOptions(params: {
    relation: string;
    canRead: boolean;
    keyword: string;
    optionsLimit: number;
    optionsSearchLimit: number;
    fetchOptions: (keyword: string, limit: number) => Promise<RelationOption[]>;
  }): Promise<RelationOption[]> {
    const relation = String(params.relation || '').trim();
    if (!relation || !params.canRead || deniedRelationModels.has(relation)) return [];
    const keyword = String(params.keyword || '').trim();
    return params.fetchOptions(keyword, keyword ? params.optionsSearchLimit : params.optionsLimit);
  }

  return {
    relationOptions,
    relationFieldDescriptors,
    relationKeywords,
    invalidatedRelationKeywords,
    clearedDynamicRelationFields,
    relationSearchDialog,
    deniedRelationModels,
    relationQueryTimers,
    relationKeyword,
    relationCandidateStatus,
    relationOptionsForField,
    selectedRelationOptions,
    scheduleRelationOptions,
    invalidateRelationCandidates,
    clearRelationFieldCandidates,
    closeRelationCandidatePanel,
    hasCurrentRelationCandidates,
    upsertRelationOption,
    mergeRelationOptions,
    closeRelationSearchDialog,
    restoreRelationSearchDialog,
    setRelationSearchKeyword,
    setRelationSearchSelection,
    selectRelationSearchGroup,
    selectRelationSearchRow,
    openRelationSearch,
    runRelationSearch,
    confirmRelationSearchSelection,
    selectRelationSearchOption,
    createRelationFromSearchDialog,
    queryRelationOptions,
    fetchRelationOptions,
    clearRelationRuntime,
    invalidateRelationRequests,
    captureRelationRequest,
    relationRuntimeGeneration,
  };
}
