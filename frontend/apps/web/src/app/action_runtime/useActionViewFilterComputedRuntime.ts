import { resolveSavedSearchDeleteAction } from '../runtime/savedSearchSubmission';
import { computed, type Ref } from 'vue';
import { resolveDeclaredSurfaceBudget } from '../runtime/actionViewSurfacePolicyBudget';
import {
  resolveContractV2SearchContract,
  resolveContractV2SelectorStatus,
  resolveContractV2SurfacePolicies,
} from '../contracts/v2/store';
import type { ContractV2NormalizedStore } from '../contracts/v2/types';

type Dict = Record<string, unknown>;

export function resolveDeclaredSavedFilterIdentity(value: unknown): string {
  const row = value && typeof value === 'object' && !Array.isArray(value) ? value as Dict : {};
  const id = row.id;
  if (typeof id === 'number') {
    return Number.isInteger(id) && id > 0 ? String(id) : '';
  }
  return typeof id === 'string' ? id.trim() : '';
}

/** Consume explicit saved-search authority; an absent grant is never a grant. */
export function resolveSavedSearchMutationCapability(value: unknown) {
  const favorites = value && typeof value === 'object' && !Array.isArray(value) ? value as Dict : {};
  const intent = String(favorites.intent || '').trim();
  const saveEnabled = favorites.save_enabled === true && intent === 'search.favorite.set';
  const reasonCode = String(favorites.disabled_reason || '').trim();
  const reasonLabels: Record<string, string> = {
    SAVED_SEARCH_AUTHORITY_UNAVAILABLE: '暂时无法确认收藏权限',
    SAVED_SEARCH_REQUIRES_INTERNAL_USER: '当前账号不支持保存收藏',
    SAVED_SEARCH_MODEL_UNAVAILABLE: '当前数据暂不可用',
    SAVED_SEARCH_MODEL_READ_DENIED: '没有当前数据的读取权限',
    SAVED_SEARCH_CREATE_DENIED: '没有保存收藏的权限',
  };
  return {
    declared: typeof favorites.save_enabled === 'boolean',
    saveEnabled,
    sharedEnabled: saveEnabled && favorites.shared_enabled === true,
    intent,
    reasonCode,
    disabledReason: saveEnabled ? '' : reasonLabels[reasonCode] || '当前页面暂不支持保存收藏',
  };
}


type UseActionViewFilterComputedRuntimeOptions = {
  actionContract: Ref<ContractV2NormalizedStore | null>;
  activeGroupByField: Ref<string>;
  parseContractContextRaw: (value: unknown) => Dict;
  isActionViewNumericToken: (value: unknown) => boolean;
  hasActionViewNoiseMarker: (key: unknown, label: unknown, domainRaw: unknown, contextRaw: unknown) => boolean;
};

export function resolveDeclaredFilterBudget(
  surfacePolicies: Dict,
  key: 'filters_primary_max' | 'filters_max',
): number {
  return resolveDeclaredSurfaceBudget(surfacePolicies, key);
}

export function resolveDeclaredPrimaryFilterBudget(surfacePolicies: Dict): number {
  return resolveDeclaredFilterBudget(surfacePolicies, 'filters_primary_max');
}

export function resolveLoadedPrimaryFilterBudget(store: ContractV2NormalizedStore | null): number {
  if (!store) return 0;
  return resolveDeclaredPrimaryFilterBudget(resolveContractV2SurfacePolicies(store));
}

export function resolveDeclaredGroupByLabel(rows: unknown, field: unknown): string {
  const normalizedField = String(field || '').trim();
  if (!normalizedField || !Array.isArray(rows)) return '';
  const found = rows.find((row) => (
    row && typeof row === 'object' && !Array.isArray(row)
    && String((row as Dict).field || '').trim() === normalizedField
  )) as Dict | undefined;
  return String(found?.label || '').trim();
}

function resolveGroupByFromContextRaw(value: unknown): string {
  const text = String(value || '').trim();
  if (!text) return '';
  const scalarMatch = text.match(/['"]group_by['"]\s*:\s*['"]([^'"]+)['"]/);
  if (scalarMatch?.[1]) return scalarMatch[1].trim();
  const listMatch = text.match(/['"]group_by['"]\s*:\s*\[\s*['"]([^'"]+)['"]/);
  return listMatch?.[1]?.trim() || '';
}

function resolveGroupByField(
  row: Record<string, unknown>,
  context: Dict,
  contextRaw: unknown,
): string {
  const direct = String(row.field || row.group_by || row.groupBy || row.group || '').trim();
  if (direct) return direct;
  const fromContext = context.group_by;
  if (typeof fromContext === 'string') return fromContext.trim();
  if (Array.isArray(fromContext)) return String(fromContext[0] || '').trim();
  const fromContextRaw = resolveGroupByFromContextRaw(contextRaw);
  if (fromContextRaw) return fromContextRaw;
  return '';
}

function isGroupByFilter(row: Record<string, unknown>, context: Dict): boolean {
  const hasGroupBy = Boolean(resolveGroupByField(row, context, row.context_raw));
  if (!hasGroupBy) return false;
  const domain = Array.isArray(row.domain) ? row.domain : [];
  const domainRaw = String(row.domain_raw || '').trim();
  return !domain.length && !domainRaw;
}

function selectorTokens(...items: unknown[]): string[] {
  return items
    .map((item) => String(item || '').trim())
    .filter(Boolean);
}

export function useActionViewFilterComputedRuntime(options: UseActionViewFilterComputedRuntimeOptions) {
  function isSelectorEnabled(selectors: string[]): boolean {
    const status = resolveContractV2SelectorStatus(options.actionContract.value, selectors);
    return status?.visible !== false && status?.disabled !== true;
  }

  const contractFilterChips = computed(() => {
    const rows = resolveContractV2SearchContract(options.actionContract.value).filters;
    if (!Array.isArray(rows)) return [];
    const max = resolveDeclaredFilterBudget(
      resolveContractV2SurfacePolicies(options.actionContract.value),
      'filters_max',
    );
    return [...rows]
      .sort((left, right) => Number(right?.default === true) - Number(left?.default === true))
      .map((row) => {
        const key = String(row?.key || '').trim();
        const label = String(row?.label || '').trim();
        if (!key || !label) return null;
        if (options.isActionViewNumericToken(key) || options.isActionViewNumericToken(label)) return null;
        if (options.hasActionViewNoiseMarker(key, label, row?.domain_raw, row?.context_raw)) return null;
        if (!isSelectorEnabled(selectorTokens(`filter.${key}`, key))) return null;
        const domain = Array.isArray(row?.domain) ? row.domain : [];
        const domainRaw = String(row?.domain_raw || '').trim();
        const contextRaw = String(row?.context_raw || '').trim();
        const context = options.parseContractContextRaw(row?.context_raw);
        if (isGroupByFilter(row, context)) return null;
        return { key, label, domain, domainRaw, context, contextRaw };
      })
      .filter(Boolean)
      .slice(0, max);
  });

  const filterPrimaryBudget = computed(() => {
    return resolveLoadedPrimaryFilterBudget(options.actionContract.value);
  });

  const contractPrimaryFilterChips = computed(() =>
    contractFilterChips.value.slice(0, filterPrimaryBudget.value),
  );

  const contractOverflowFilterChips = computed(() =>
    contractFilterChips.value.slice(filterPrimaryBudget.value),
  );

  const contractSavedFilterChips = computed(() => {
    const rows = resolveContractV2SearchContract(options.actionContract.value).saved_filters;
    if (!Array.isArray(rows)) return [];
    return rows
      .map((row) => {
        const raw = row as Record<string, unknown>;
        const key = resolveDeclaredSavedFilterIdentity(raw);
        const label = String(raw.label || raw.name || '').trim();
        if (!key || !label) return null;
        if (!isSelectorEnabled(selectorTokens(`saved_filter.${key}`, key))) return null;
        const domain = Array.isArray(raw.domain) ? raw.domain : [];
        const domainRaw = String(raw.domain_raw || '').trim();
        const contextRaw = String(raw.context_raw || '').trim();
        const context = options.parseContractContextRaw(raw.context_raw);
        const isDefault = raw.default === true || raw.is_default === true;
        const isShared = raw.is_shared === true;
        return { key, label, domain, domainRaw, context, contextRaw, isDefault, isShared, deleteAction: resolveSavedSearchDeleteAction(raw.delete_action) };
      })
      .filter(Boolean)
      .slice(0, 12);
  });

  const savedFilterPrimaryChips = computed(() =>
    contractSavedFilterChips.value.slice(0, filterPrimaryBudget.value),
  );

  const savedFilterOverflowChips = computed(() =>
    contractSavedFilterChips.value.slice(filterPrimaryBudget.value),
  );

  const contractGroupByChips = computed(() => {
    const search = resolveContractV2SearchContract(options.actionContract.value);
    const explicitRows = search.group_by;
    const filterRows = search.filters;
    const rows = [
      ...(Array.isArray(filterRows) ? filterRows.map((row) => ({ row, source: 'filter' as const })) : []),
      ...(Array.isArray(explicitRows) ? explicitRows.map((row) => ({ row, source: 'group' as const })) : []),
    ];
    const seen = new Set<string>();
    return rows
      .map((entry) => {
        const raw = entry.row as Record<string, unknown>;
        const contextRaw = String(raw.context_raw || '').trim();
        const context = options.parseContractContextRaw(contextRaw);
        const field = resolveGroupByField(raw, context, contextRaw);
        const label = String(raw.label || raw.string || raw.name || '').trim();
        if (!field || !label) return null;
        if (seen.has(field)) return null;
        if (options.isActionViewNumericToken(field) || options.isActionViewNumericToken(label)) return null;
        if (!isSelectorEnabled(selectorTokens(`group.${field}`, field))) return null;
        seen.add(field);
        const isDefault = raw.default === true || raw.is_default === true;
        return { key: field, field, label, context, contextRaw, isDefault };
      })
      .filter(Boolean)
      .slice(0, 12);
  });

  const nativeFilterFields = computed(() => {
    const rows = resolveContractV2SearchContract(options.actionContract.value).fields;
    if (!Array.isArray(rows)) return [];
    return rows
      .map((row) => {
        const raw = row as Dict;
        const field = String(raw.field || raw.name || '').trim();
        const label = String(raw.label || raw.string || '').trim();
        const type = String(raw.type || '').trim();
        const occurrenceKey = String(raw.occurrence_key || raw.occurrenceKey || '').trim();
        const queryMode = String(raw.query_mode || raw.queryMode || '').trim();
        if (!field || !label || !type || !occurrenceKey || !queryMode) return null;
        if (options.isActionViewNumericToken(field) || options.isActionViewNumericToken(label)) return null;
        if (!isSelectorEnabled(selectorTokens(`custom_filter.${occurrenceKey}`, `filter.${field}`, field))) return null;
        const operator = String(raw.operator || '').trim();
        const operators = Array.isArray(raw.operators) ? raw.operators : [];
        return {
          identity: occurrenceKey,
          occurrenceKey,
          field,
          label,
          type,
          relation: String(raw.relation || '').trim(),
          operator,
          operators: queryMode === 'filter_domain'
            ? operators.filter(item => String((item as Dict)?.value || '') === operator)
            : operators,
          choices: Array.isArray(raw.choices) ? raw.choices : [],
          queryMode,
          native: true,
        };
      })
      .filter(Boolean)
      .slice(0, 40);
  });

  const customFilterFields = computed(() => {
    const custom = resolveContractV2SearchContract(options.actionContract.value).custom as Dict | undefined;
    const filterConfig = (custom?.filters || {}) as Dict;
    const rows = filterConfig.enabled === false ? [] : filterConfig.fields;
    const nativeFields = new Set(nativeFilterFields.value.map((row) => String((row as Dict).field || '')));
    const customRows = Array.isArray(rows) ? rows
      .map((row) => {
        const raw = row as Dict;
        const field = String(raw.field || '').trim();
        const label = String(raw.label || '').trim();
        const type = String(raw.type || '').trim();
        const operators = Array.isArray(raw.operators) ? raw.operators : [];
        const operator = String((operators[0] as Dict | undefined)?.value || '').trim();
        if (!field || !label || !type || !operator || nativeFields.has(field)) return null;
        if (options.isActionViewNumericToken(field) || options.isActionViewNumericToken(label)) return null;
        if (!isSelectorEnabled(selectorTokens(`custom_filter.${field}`, `filter.${field}`, field))) return null;
        const choices = Array.isArray(raw.choices) ? raw.choices : [];
        return {
          identity: `custom:${field}`,
          occurrenceKey: '',
          field,
          label,
          type,
          relation: String(raw.relation || '').trim(),
          operator,
          operators,
          choices,
          queryMode: 'domain',
          native: false,
        };
      })
      .filter(Boolean) : [];
    return [...nativeFilterFields.value, ...customRows].slice(0, 40);
  });

  const customGroupByChips = computed(() => {
    const custom = resolveContractV2SearchContract(options.actionContract.value).custom as Dict | undefined;
    const groupConfig = (custom?.group_by || {}) as Dict;
    const rows = groupConfig.enabled === false ? [] : groupConfig.fields;
    if (!Array.isArray(rows)) return [];
    const seen = new Set<string>();
    return rows
      .map((row) => {
        const raw = row as Dict;
        const field = String(raw.field || '').trim();
        const label = String(raw.label || '').trim();
        if (!field || !label || seen.has(field)) return null;
        if (options.isActionViewNumericToken(field) || options.isActionViewNumericToken(label)) return null;
        if (!isSelectorEnabled(selectorTokens(`custom_group.${field}`, `group.${field}`, field))) return null;
        seen.add(field);
        return { key: field, field, label, context: {}, contextRaw: '', isDefault: false, custom: true };
      })
      .filter(Boolean)
      .slice(0, 30);
  });

  const routeGroupByChips = computed(() => {
    const seen = new Set<string>();
    return [...contractGroupByChips.value, ...customGroupByChips.value].filter((chip) => {
      const field = String((chip as Dict).field || '').trim();
      if (!field || seen.has(field)) return false;
      seen.add(field);
      return true;
    });
  });

  const customSearchCapabilities = computed(() => {
    const search = resolveContractV2SearchContract(options.actionContract.value);
    const searchLabels = (search.ui_labels || {}) as Dict;
    const custom = search.custom as Dict | undefined;
    const filters = (custom?.filters || {}) as Dict;
    const groups = (custom?.group_by || {}) as Dict;
    const favorites = (custom?.favorites || {}) as Dict;
    const favoriteAuthority = resolveSavedSearchMutationCapability(favorites);
    const customLabels = (custom?.ui_labels || {}) as Dict;
    const uiLabels = { ...searchLabels, ...customLabels };
    const label = (key: string, fallback: string) => String(uiLabels[key] || fallback);
    return {
      enabled: custom?.enabled !== false,
      filterEnabled: filters.enabled !== false && customFilterFields.value.length > 0,
      filterLabel: String(filters.label || label('custom_filter', '添加自定义筛选')),
      groupEnabled: groups.enabled !== false && customGroupByChips.value.length > 0,
      groupLabel: String(groups.label || label('custom_group', '添加自定义分组')),
      favoriteSaveEnabled: favoriteAuthority.saveEnabled,
      favoriteSaveVisible: favoriteAuthority.declared,
      favoriteSharedEnabled: favoriteAuthority.sharedEnabled,
      favoriteDisabledReason: favoriteAuthority.disabledReason,
      favoriteLabel: String(favorites.label || label('favorite_save', '加入收藏')),
      favoriteIntent: favoriteAuthority.intent,
      uiLabels,
    };
  });

  const groupByPrimaryChips = computed(() =>
    contractGroupByChips.value.slice(0, filterPrimaryBudget.value),
  );

  const groupByOverflowChips = computed(() =>
    contractGroupByChips.value.slice(filterPrimaryBudget.value),
  );

  const activeGroupByLabel = computed(() => {
    const field = options.activeGroupByField.value;
    if (!field) return '';
    return resolveDeclaredGroupByLabel(routeGroupByChips.value, field);
  });

  return {
    contractFilterChips,
    filterPrimaryBudget,
    contractPrimaryFilterChips,
    contractOverflowFilterChips,
    contractSavedFilterChips,
    savedFilterPrimaryChips,
    savedFilterOverflowChips,
    contractGroupByChips,
    nativeFilterFields,
    customFilterFields,
    customGroupByChips,
    routeGroupByChips,
    customSearchCapabilities,
    groupByPrimaryChips,
    groupByOverflowChips,
    activeGroupByLabel,
  };
}
