import type { FieldDescriptor } from '@sc/schema';
import { computed, getCurrentScope, onScopeDispose, reactive, ref, watch, type WatchStopHandle } from 'vue';
import { isContractGapError } from '../../app/contract/contractGap';
import type { RelationSearchDialogState } from './RelationSearchDialog.vue';
import {
  closedRelationSearchDialogState,
  mergeRelationOptionRows,
  openRelationSearchDialogState,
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
  const relationSearchDialog = reactive<RelationSearchDialogState>(closedRelationSearchDialogState());
  const deniedRelationModels = new Set<string>();
  const relationQueryTimers: Record<string, ReturnType<typeof setTimeout>> = {};

  const candidateScopes = reactive(new Map<string, { keyword: string; isCurrent: () => boolean; ready: boolean }>());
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

  function relationKeyword(name: string) {
    return String(relationKeywords[name] || '');
  }

  function hasCurrentRelationCandidates(name: string) {
    const scope = candidateScopes.get(name);
    return Boolean(scope?.ready && scope.isCurrent() && scope.keyword === relationKeyword(name).trim());
  }

  function relationOptionsForField(name: string, value: unknown) {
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

  function invalidateRelationCandidates(name: string) {
    clearCandidateTimer(name);
    captureRelationRequest(`query:${name}`);
    candidateScopes.set(name, { keyword: '', isCurrent: () => false, ready: false });
  }

  function scheduleRelationOptions(name: string, keyword: string, query: (keyword: string) => Promise<unknown>) {
    const previous = relationKeyword(name).trim();
    relationKeywords[name] = keyword;
    const requested = keyword.trim();
    if (requested === previous && (relationQueryTimers[name] || hasCurrentRelationCandidates(name))) return;
    invalidateRelationCandidates(name);
    const ownsTimer = captureRelationRequest(`query:${name}`);
    relationQueryTimers[name] = setTimeout(() => {
      delete relationQueryTimers[name];
      if (ownsTimer() && relationKeyword(name).trim() === requested) void query(requested);
    }, 260);
  }

  function filteredRelationOptions(name: string, value: unknown) {
    const rows = relationOptionsForField(name, value);
    const kw = relationKeyword(name).trim().toLowerCase();
    if (!kw) return rows;
    return rows.filter((row) => row.label.toLowerCase().includes(kw) || String(row.id).includes(kw));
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
    Object.assign(relationSearchDialog, closedRelationSearchDialogState());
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
    Object.assign(relationSearchDialog, closedRelationSearchDialogState());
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
    clearSearchResults();
  }

  function setRelationSearchKeyword(keyword: string) {
    if (relationSearchDialog.keyword === keyword) return;
    searchGeneration += 1;
    relationSearchDialog.keyword = keyword;
    relationSearchDialog.loading = false;
    if (!relationSearchDialog.scopeChanged) relationSearchDialog.error = '';
    clearSearchResults();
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
    fetchRows: (fieldName: string, keyword: string) => Promise<RelationSearchRow[]>;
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
      const rows = await params.fetchRows(fieldName, keyword);
      if (!isCurrent()) return;
      relationSearchDialog.scopeChanged = false;
      if (readSearchCreateMode) relationSearchDialog.createMode = readSearchCreateMode();
      relationSearchDialog.rows = rows;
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
    selectOption: (option: RelationOption) => void;
    quickCreate: (fieldName: string, descriptor: FieldDescriptor | undefined, label: string, ownsDialog: () => boolean) => Promise<void>;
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
    const exact = !relationSearchDialog.error && label
      ? relationSearchDialog.rows.find((item) => item.label.trim().toLowerCase() === label.toLowerCase())
      : null;
    if (exact && mode === 'quick') return params.selectOption({ id: exact.id, label: exact.label });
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
        await params.quickCreate(fieldName, descriptor, label, ownsDialog);
        if (!ownsDialog()) return;
        const errors = params.readValidationErrors();
        if (!errors.length) closeRelationSearchDialog();
        else relationSearchDialog.error = errors.join('；');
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
    keyword: string;
    relation: string;
    canRead: boolean;
    hasDynamicFallback: boolean;
    ownsScope?: () => boolean;
    currentValue: unknown;
    readCurrentValue?: () => unknown;
    optionsLimit: number;
    optionsSearchLimit: number;
    fetchOptions: (keyword: string, limit: number) => Promise<RelationOption[]>;
    isDeniedError: (error: unknown) => boolean;
  }): Promise<RelationOption[]> {
    clearCandidateTimer(params.fieldName);
    const ownsQuery = captureRelationRequest(`query:${params.fieldName}`);
    const ownsScope = params.ownsScope ?? (() => true);
    const isCurrent = () => ownsQuery() && ownsScope();
    const relation = String(params.relation || '').trim();
    let search = params.keyword.trim();
    if (search && invalidatedRelationKeywords[params.fieldName] === search && !params.currentValue) {
      search = '';
      relationKeywords[params.fieldName] = '';
    }
    const recordCandidateScope = (ready: boolean) => {
      candidateScopes.set(params.fieldName, { keyword: search, isCurrent: ownsScope, ready });
    };
    if (!isCurrent()) return [];
    recordCandidateScope(false);
    if (!relation || !params.canRead || deniedRelationModels.has(relation)) return [];
    try {
      const matched = await params.fetchOptions(search, search ? params.optionsSearchLimit : params.optionsLimit);
      if (!isCurrent()) return [];
      const useUnfiltered = Boolean(search && !matched.length && params.hasDynamicFallback);
      const mapped = useUnfiltered ? await params.fetchOptions('', params.optionsLimit) : matched;
      if (!isCurrent()) return [];
      const current = relationOptions.value[params.fieldName];
      const selected = selectedRelationOptionsFromValue(current, params.readCurrentValue ? params.readCurrentValue() : params.currentValue);
      relationOptions.value = {
        ...relationOptions.value,
        [params.fieldName]: mergeRelationOptionRows(selected, mapped),
      };
      recordCandidateScope(true);
      return matched;
    } catch (err) {
      if (!isCurrent()) return [];
      if (isContractGapError(err)) throw err;
      if (params.isDeniedError(err)) deniedRelationModels.add(relation);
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
    relationOptionsForField,
    selectedRelationOptions,
    scheduleRelationOptions,
    invalidateRelationCandidates,
    hasCurrentRelationCandidates,
    filteredRelationOptions,
    upsertRelationOption,
    mergeRelationOptions,
    closeRelationSearchDialog,
    restoreRelationSearchDialog,
    setRelationSearchKeyword,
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
