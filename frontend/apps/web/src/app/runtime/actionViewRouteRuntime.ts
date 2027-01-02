type Dict = Record<string, unknown>;
type AnalysisPanelRouteValue = string | number;
import { buildPageRouteTarget } from '../contracts/v2/pageEntry';

export function normalizeActionViewRouteQuery(query: unknown): Dict {
  if (!query || typeof query !== 'object') return {};
  return query as Dict;
}

export type ActionViewRouteSnapshot = {
  preset: string;
  presetFilter: string;
  savedFilter: string;
  groupBy: string;
  groupValue: string;
  groupSampleLimitRaw: number;
  groupSortRaw: string;
  groupCollapsedRaw: string;
  groupPageRaw: string;
  groupOffsetRaw: number;
  groupFingerprintRaw: string;
  groupWindowIdRaw: string;
  groupWindowDigestRaw: string;
  groupWindowIdentityKeyRaw: string;
  routeSearch: string;
  routeOrder: string;
  routeActiveFilter: string;
  ctxSource: string;
};

export function resolveActionViewRouteSnapshot(query: Dict): ActionViewRouteSnapshot {
  return {
    preset: String(query.preset || '').trim(),
    presetFilter: String(query.preset_filter || '').trim(),
    savedFilter: String(query.saved_filter || '').trim(),
    groupBy: String(query.group_by || '').trim(),
    groupValue: String(query.group_value || '').trim(),
    groupSampleLimitRaw: Number(query.group_sample_limit || 0),
    groupSortRaw: String(query.group_sort || '').trim().toLowerCase(),
    groupCollapsedRaw: String(query.group_collapsed || '').trim(),
    groupPageRaw: String(query.group_page || '').trim(),
    groupOffsetRaw: Number(query.group_offset || 0),
    groupFingerprintRaw: String(query.group_fp || '').trim(),
    groupWindowIdRaw: String(query.group_wid || '').trim(),
    groupWindowDigestRaw: String(query.group_wdg || '').trim(),
    groupWindowIdentityKeyRaw: String(query.group_wik || '').trim(),
    routeSearch: String(query.search || '').trim(),
    routeOrder: String(query.order || query.sort || '').trim(),
    routeActiveFilter: String(query.active_filter || '').trim(),
    ctxSource: String(query.ctx_source || '').trim(),
  };
}

export function buildActionActivityRouteKey(options: {
  actionId: unknown;
  menuId: unknown;
}): string {
  const currentActionId = String(options.actionId || '').trim();
  const currentMenuId = String(options.menuId || '').trim() || '0';
  return currentActionId ? `action:${currentActionId}:menu:${currentMenuId}` : '';
}

export function isActionPageIdentityOwner(options: {
  routeName: unknown;
  active: boolean;
  instanceRouteKey: string;
  currentRouteKey: string;
}): boolean {
  return options.active && options.routeName === 'page'
    && Boolean(options.instanceRouteKey)
    && options.instanceRouteKey === options.currentRouteKey;
}

import { pickCurrentPageContractNavQuery } from '../navigationContext';
import { stripWorkspaceContext } from '../workspaceContext';
import { serializeGroupPageOffsets } from './actionViewGroupWindowRuntime';

type ListStatePatchOptions = {
  searchTerm: string;
  sortValue: string;
  filterValue: 'all' | 'active' | 'archived';
  groupSampleLimit: number;
  groupSort: 'asc' | 'desc';
  defaultGroupSampleLimit?: number;
  defaultGroupSort?: 'asc' | 'desc';
  collapsedGroupKeys: string[];
  groupPage: string;
  activeGroupByField: string;
  groupWindowOffset: number;
  groupQueryFingerprint: string;
  groupWindowId: string;
  groupWindowDigest: string;
  groupWindowIdentityKey: string;
  listOffset?: number;
  extra?: Dict;
};

export function buildActionViewListStatePatch(options: ListStatePatchOptions): Dict {
  const defaultGroupSampleLimit = Number(options.defaultGroupSampleLimit || 0) > 0
    ? Math.trunc(Number(options.defaultGroupSampleLimit || 0))
    : 3;
  const defaultGroupSort = options.defaultGroupSort === 'asc' || options.defaultGroupSort === 'desc'
    ? options.defaultGroupSort
    : 'desc';
  const includeGroupWindowIdentity = Boolean(options.activeGroupByField) && options.groupWindowOffset > 0;
  return {
    search: options.searchTerm.trim() || undefined,
    order: options.sortValue.trim() || undefined,
    active_filter: options.filterValue !== 'all' ? options.filterValue : undefined,
    list_offset: Number(options.listOffset || 0) > 0 ? String(Math.trunc(Number(options.listOffset))) : undefined,
    group_by: options.activeGroupByField || undefined,
    group_sample_limit: options.groupSampleLimit !== defaultGroupSampleLimit ? options.groupSampleLimit : undefined,
    group_sort: options.groupSort !== defaultGroupSort ? options.groupSort : undefined,
    group_collapsed: options.collapsedGroupKeys.filter(Boolean).join(',') || undefined,
    group_page: options.groupPage || undefined,
    group_offset: options.activeGroupByField && options.groupWindowOffset > 0 ? options.groupWindowOffset : undefined,
    group_fp: includeGroupWindowIdentity && options.groupQueryFingerprint ? options.groupQueryFingerprint : undefined,
    group_wid: includeGroupWindowIdentity && options.groupWindowId ? options.groupWindowId : undefined,
    group_wdg: includeGroupWindowIdentity && options.groupWindowDigest ? options.groupWindowDigest : undefined,
    group_wik: includeGroupWindowIdentity && options.groupWindowIdentityKey ? options.groupWindowIdentityKey : undefined,
    ...(options.extra || {}),
  };
}

type SyncRouteQueryOptions = Omit<ListStatePatchOptions, 'groupPage'> & {
  groupPageOffsets: Record<string, number>;
};

export function buildActionViewSyncedRouteQuery(currentQuery: Dict, options: SyncRouteQueryOptions): Dict {
  return pickCurrentPageContractNavQuery(
    currentQuery,
    buildActionViewListStatePatch({
      searchTerm: options.searchTerm,
      sortValue: options.sortValue,
      filterValue: options.filterValue,
      groupSampleLimit: options.groupSampleLimit,
      groupSort: options.groupSort,
      defaultGroupSampleLimit: options.defaultGroupSampleLimit,
      defaultGroupSort: options.defaultGroupSort,
      collapsedGroupKeys: options.collapsedGroupKeys,
      groupPage: serializeGroupPageOffsets(options.groupPageOffsets),
      activeGroupByField: options.activeGroupByField,
      groupWindowOffset: options.groupWindowOffset,
      groupQueryFingerprint: options.groupQueryFingerprint,
      groupWindowId: options.groupWindowId,
      groupWindowDigest: options.groupWindowDigest,
      groupWindowIdentityKey: options.groupWindowIdentityKey,
      listOffset: options.listOffset,
      extra: options.extra,
    }),
  );
}

export function buildActionViewPatchedRouteQuery(currentQuery: Dict, patch: Dict): Dict {
  return pickCurrentPageContractNavQuery({ ...currentQuery, order: currentQuery.order || currentQuery.sort }, patch);
}

export function buildActionViewListControlPatch(patch: Dict): Dict {
  return {
    list_offset: undefined,
    group_offset: undefined,
    group_fp: undefined,
    group_wid: undefined,
    group_wdg: undefined,
    group_wik: undefined,
    ...patch,
  };
}

export function resolveActionViewFilterSelection(query: Dict): string[] | undefined {
  const analysisFilters = query.analysis_filters;
  if (typeof analysisFilters === 'string' && analysisFilters.trim()) {
    return [analysisFilters.trim()];
  }
  if (Array.isArray(analysisFilters)
      && analysisFilters.every((item) => typeof item === 'string' && item.trim())) {
    return analysisFilters.map((item) => item.trim());
  }
  if (query.analysis_filters_cleared === '1') return [];
  const presetFilter = String(query.preset_filter || '').trim();
  return presetFilter ? [presetFilter] : undefined;
}

export function buildActionViewFilterPatch(filters: string[] | undefined): Dict {
  if (!filters) {
    return {
      preset_filter: undefined,
      analysis_filters: undefined,
      analysis_filters_cleared: undefined,
    };
  }
  if (!filters.length) {
    return {
      preset_filter: undefined,
      analysis_filters: undefined,
      analysis_filters_cleared: '1',
    };
  }
  if (filters.length === 1) {
    return {
      preset_filter: filters[0],
      analysis_filters: undefined,
      analysis_filters_cleared: undefined,
    };
  }
  return {
    preset_filter: undefined,
    analysis_filters: filters,
    analysis_filters_cleared: undefined,
  };
}

export function routeAnalysisPeriods(query: Record<string, unknown>): Record<string, string[]> | undefined {
  const raw = query.analysis_periods;
  if (raw === undefined) return undefined;
  if (typeof raw !== 'string') throw new Error('ANALYSIS_DATE_FILTER_UNAVAILABLE');
  const parsed: unknown = JSON.parse(raw);
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)
    || Object.values(parsed).some((periods) => !Array.isArray(periods) || periods.some((key) => typeof key !== 'string'))) {
    throw new Error('ANALYSIS_DATE_FILTER_UNAVAILABLE');
  }
  return parsed as Record<string, string[]>;
}

function isAnalysisPanelRouteValue(value: unknown): value is AnalysisPanelRouteValue {
  return typeof value === 'string'
    ? value.length > 0
    : typeof value === 'number' && Number.isSafeInteger(value) && value > 0;
}

export function routeAnalysisPanel(query: Record<string, unknown>): Record<string, AnalysisPanelRouteValue[]> | undefined {
  const raw = query.analysis_panel;
  if (raw === undefined) return undefined;
  if (typeof raw !== 'string') throw new Error('ANALYSIS_SEARCH_PANEL_UNAVAILABLE');
  const parsed: unknown = JSON.parse(raw);
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)
    || Object.values(parsed).some((values) => !Array.isArray(values) || !values.every(isAnalysisPanelRouteValue))) {
    throw new Error('ANALYSIS_SEARCH_PANEL_UNAVAILABLE');
  }
  return parsed as Record<string, AnalysisPanelRouteValue[]>;
}

export function buildActionViewModeSwitchState(query: Dict, mode: string, hasEffectiveAnalysisSelection = false) {
  const targetMode = String(mode || '').trim();
  const filters = resolveActionViewFilterSelection(query);
  if (!['pivot', 'graph'].includes(targetMode)) {
    try {
      if ((filters?.length || 0) > 1
        || hasEffectiveAnalysisSelection
        || Object.values(routeAnalysisPeriods(query) || {}).some((values) => values.length)
        || Object.values(routeAnalysisPanel(query) || {}).some((values) => values.length)) {
        return { blocked: true, patch: {} };
      }
    } catch {
      return { blocked: true, patch: {} };
    }
  }
  return {
    blocked: false,
    patch: {
      view_mode: targetMode || undefined,
      ...buildActionViewFilterPatch(filters),
    },
  };
}

export function buildActionViewClearedPresetQuery(currentQuery: Dict): Dict {
  return stripWorkspaceContext(currentQuery);
}

export function buildWorkbenchRouteTarget(query: Dict): { name: 'workbench'; query: Dict } {
  return {
    name: 'workbench',
    query,
  };
}

export function buildPathRouteTarget(path: string, query?: Dict): { path: string; query?: Dict } {
  return {
    path,
    query,
  };
}

export function buildScenePageRouteTarget<TQuery extends Dict>(options: {
  sceneKey: string;
  query: TQuery;
}) {
  return buildPageRouteTarget(options.sceneKey, options.query);
}

export function buildPresetFilterPatch(key?: string): Dict {
  return { preset_filter: key || undefined };
}

export function buildSavedFilterPatch(key?: string): Dict {
  return { saved_filter: key || undefined, saved_filter_cleared: key ? undefined : true };
}

export function buildGroupByPatch(field?: string): Dict {
  return {
    group_by: field || undefined,
    group_by_cleared: field ? undefined : true,
    group_value: undefined,
    group_page: undefined,
    group_collapsed: undefined,
    group_offset: undefined,
    group_fp: undefined,
    group_wid: undefined,
    group_wdg: undefined,
    group_wik: undefined,
  };
}

export function buildActionViewClearListConditionsPatch(): Dict {
  return buildActionViewListControlPatch({
    search: undefined,
    active_filter: undefined,
    field_filter: undefined,
    preset: undefined,
    ...buildActionViewFilterPatch([]),
    analysis_periods: undefined,
    analysis_panel: '{}',
    ...buildSavedFilterPatch(),
    ...buildGroupByPatch(),
    group_sample_limit: undefined,
    group_sort: undefined,
  });
}
