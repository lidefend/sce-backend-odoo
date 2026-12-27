import type { Ref } from 'vue';
import type { SceneListProfile } from '../resolvers/sceneRegistry';
import type { ActionViewQueryNavigationResult } from '../runtime/actionViewNavigationApplyRuntime';

type Dict = Record<string, unknown>;

type RouteSnapshot = {
  preset: string;
  presetFilter: string;
  savedFilter: string;
  groupBy: string;
  groupValue: string;
  groupSampleLimitRaw: string | number;
  groupSortRaw: string;
  groupCollapsedRaw: string;
  groupPageRaw: string;
  groupOffsetRaw: string | number;
  groupFingerprintRaw: string;
  groupWindowIdRaw: string;
  groupWindowDigestRaw: string;
  groupWindowIdentityKeyRaw: string;
  routeSearch: string;
  routeOrder: string;
  routeActiveFilter: string;
  ctxSource: string;
};

type UseActionViewRoutePresetRuntimeOptions = {
  routeQueryMap: Ref<Record<string, unknown>>;
  pageText: (key: string, fallback: string) => string;
  showHud: Ref<boolean>;
  menuId: Ref<number | null>;
  actionId: Ref<number | null>;
  searchTerm: Ref<string>;
  sortValue: Ref<string>;
  filterValue: Ref<'all' | 'active' | 'archived'>;
  activeContractFilterKey: Ref<string>;
  activeSavedFilterKey: Ref<string>;
  activeGroupByField: Ref<string>;
  groupWindowOffset: Ref<number>;
  groupQueryFingerprint: Ref<string>;
  groupWindowId: Ref<string>;
  groupWindowDigest: Ref<string>;
  groupWindowIdentityKey: Ref<string>;
  listOffset: Ref<number>;
  activeGroupSummaryKey: Ref<string>;
  activeGroupSummaryDomain: Ref<unknown[]>;
  groupSampleLimit: Ref<number>;
  groupSort: Ref<string>;
  listProfile: Ref<SceneListProfile | null>;
  collapsedGroupKeys: Ref<string[]>;
  groupPageOffsets: Ref<Record<string, number>>;
  appliedPresetLabel: Ref<string>;
  routeContextSource: Ref<string>;
  lastTrackedPreset: Ref<string>;
  resolveWorkspaceContextQuery: () => Record<string, unknown>;
  replaceCurrentRouteQuery: (query: Dict, callerOwnsReload?: boolean) => Promise<ActionViewQueryNavigationResult>;
  trackUsageEvent: (event: string, payload: Dict) => Promise<unknown>;
  load: () => Promise<void>;
  resolveActionViewRouteSnapshot: (query: Record<string, unknown>) => RouteSnapshot;
  resolveRoutePresetSearchTerm: (input: Dict) => string;
  resolveRoutePresetAppliedLabel: (input: Dict) => string;
  resolveRoutePresetActiveFilterValue: (routeActiveFilter: string) => 'all' | 'active' | 'archived';
  resolveRoutePresetSavedFilterValue: (savedFilter: string) => string;
  resolveRoutePresetGroupWindowState: (input: Dict) => {
    activeGroupByField: string;
    groupWindowOffset: number;
    groupQueryFingerprint: string;
    groupWindowId: string;
    groupWindowDigest: string;
    groupWindowIdentityKey: string;
  };
  resolveRoutePresetGroupSummaryResetState: (groupValue: string) => {
    shouldReset: boolean;
    activeGroupSummaryKey: string;
    activeGroupSummaryDomain: unknown[];
  };
  resolveRoutePresetGroupVisualState: (input: Dict) => {
    groupSampleLimit: number;
    groupSort: string;
    collapsedList: string[];
  };
  parseGroupPageOffsets: (raw: string) => Record<string, number>;
  hasRoutePresetGroupPageStateChanged: (input: Dict) => boolean;
  resolveRoutePresetGroupPageState: (input: Dict) => { nextGroupPages: Record<string, number> };
  resolveRoutePresetTrackingState: (input: Dict) => { nextTrackedPreset: string; shouldTrackPresetApply: boolean };
  buildActionViewClearedPresetQuery: (query: Record<string, unknown>) => Record<string, unknown>;
  buildActionViewPatchedRouteQuery: (query: Record<string, unknown>, patch: Record<string, unknown>) => Record<string, unknown>;
  buildActionViewRouteSyncStatePayload: (input: Dict) => Record<string, unknown>;
  buildActionViewSyncedRouteQuery: (query: Record<string, unknown>, patch: Record<string, unknown>) => Record<string, unknown>;
  resolveRouteSyncExtra: (extra?: Record<string, unknown>) => Record<string, unknown>;
};

export function useActionViewRoutePresetRuntime(options: UseActionViewRoutePresetRuntimeOptions) {
  let appliedGroupValue = '';

  function applyRoutePreset(preserveDefaults = false) {
    const routeSnapshot = options.resolveActionViewRouteSnapshot(options.routeQueryMap.value);
    const preset = routeSnapshot.preset;
    const presetFilter = routeSnapshot.presetFilter;
    const savedFilter = routeSnapshot.savedFilter;
    const groupBy = routeSnapshot.groupBy;
    const groupValue = routeSnapshot.groupValue;
    const groupSampleLimitRaw = routeSnapshot.groupSampleLimitRaw;
    const groupSortRaw = routeSnapshot.groupSortRaw;
    const groupCollapsedRaw = routeSnapshot.groupCollapsedRaw;
    const groupPageRaw = routeSnapshot.groupPageRaw;
    const groupOffsetRaw = routeSnapshot.groupOffsetRaw;
    const groupFingerprintRaw = routeSnapshot.groupFingerprintRaw;
    const groupWindowIdRaw = routeSnapshot.groupWindowIdRaw;
    const groupWindowDigestRaw = routeSnapshot.groupWindowDigestRaw;
    const groupWindowIdentityKeyRaw = routeSnapshot.groupWindowIdentityKeyRaw;
    const routeSearch = routeSnapshot.routeSearch;
    const routeOrder = routeSnapshot.routeOrder;
    const routeActiveFilter = routeSnapshot.routeActiveFilter;
    const ctxSource = routeSnapshot.ctxSource;
    options.routeContextSource.value = ctxSource;
    let changed = false;
    const setIfDiff = <T>(target: { value: T }, next: T) => {
      if (target.value === next) return;
      target.value = next;
      changed = true;
    };

    const routeSearchTerm = options.resolveRoutePresetSearchTerm({
      routeSearch,
      preset,
      presetFilter,
      groupValue,
    });
    options.appliedPresetLabel.value = options.resolveRoutePresetAppliedLabel({
      preset,
      presetFilter,
      savedFilter,
      text: options.pageText,
    });
    setIfDiff(options.searchTerm, routeSearchTerm);
    if (routeOrder || !preserveDefaults) setIfDiff(options.sortValue, routeOrder);
    setIfDiff(options.filterValue, options.resolveRoutePresetActiveFilterValue(routeActiveFilter));
    const filterCleared = options.routeQueryMap.value.analysis_filters_cleared === '1';
    if (presetFilter || !preserveDefaults || filterCleared) {
      setIfDiff(options.activeContractFilterKey, filterCleared ? '' : presetFilter);
    }
    const savedFilterCleared = options.routeQueryMap.value.saved_filter_cleared === '1';
    if (savedFilter && !savedFilterCleared) {
      setIfDiff(options.activeSavedFilterKey, options.resolveRoutePresetSavedFilterValue(savedFilter));
    } else if (!preserveDefaults || savedFilterCleared) {
      setIfDiff(options.activeSavedFilterKey, '');
    }
    const groupWindowState = options.resolveRoutePresetGroupWindowState({
      groupBy: /^(true|1)$/.test(String(options.routeQueryMap.value.group_by_cleared))
        ? '' : groupBy || (preserveDefaults ? options.activeGroupByField.value : ''),
      groupOffsetRaw,
      groupFingerprintRaw,
      groupWindowIdRaw,
      groupWindowDigestRaw,
      groupWindowIdentityKeyRaw,
    });
    setIfDiff(options.activeGroupByField, groupWindowState.activeGroupByField);
    setIfDiff(options.groupWindowOffset, groupWindowState.groupWindowOffset);
    setIfDiff(options.groupQueryFingerprint, groupWindowState.groupQueryFingerprint);
    setIfDiff(options.groupWindowId, groupWindowState.groupWindowId);
    setIfDiff(options.groupWindowDigest, groupWindowState.groupWindowDigest);
    setIfDiff(options.groupWindowIdentityKey, groupWindowState.groupWindowIdentityKey);
    const groupSummaryResetState = options.resolveRoutePresetGroupSummaryResetState(groupValue);
    if (groupSummaryResetState.shouldReset || groupValue !== appliedGroupValue) {
      options.activeGroupSummaryKey.value = groupSummaryResetState.activeGroupSummaryKey;
      options.activeGroupSummaryDomain.value = groupSummaryResetState.activeGroupSummaryDomain;
    }
    appliedGroupValue = groupValue;
    const groupVisualState = options.resolveRoutePresetGroupVisualState({
      groupSampleLimitRaw,
      groupSortRaw,
      groupCollapsedRaw,
      sampleLimits: ((options.listProfile?.value?.grouping || {}).sample_limits || []) as number[],
      defaultSampleLimit: (options.listProfile?.value?.grouping || {}).default_sample_limit as number | undefined,
      sortDirections: (((options.listProfile?.value?.grouping || {}).sort || {}).directions || []) as string[],
      defaultSortDirection: ((options.listProfile?.value?.grouping || {}).sort || {}).default_direction as string | undefined,
    });
    setIfDiff(options.groupSampleLimit, groupVisualState.groupSampleLimit);
    setIfDiff(options.groupSort, groupVisualState.groupSort);
    setIfDiff(options.collapsedGroupKeys, groupVisualState.collapsedList);
    const parsedGroupPages = options.parseGroupPageOffsets(groupPageRaw);
    const currentGroupPages = options.groupPageOffsets.value;
    const hasGroupPageStateChanged = options.hasRoutePresetGroupPageStateChanged({
      parsedGroupPages,
      currentGroupPages,
    });
    const nextGroupPageState = options.resolveRoutePresetGroupPageState({
      parsedGroupPages,
      currentGroupPages,
    });
    if (hasGroupPageStateChanged) {
      options.groupPageOffsets.value = nextGroupPageState.nextGroupPages;
      changed = true;
    }
    const trackingState = options.resolveRoutePresetTrackingState({
      preset,
      presetFilter,
      savedFilter,
      groupBy,
      lastTrackedPreset: options.lastTrackedPreset.value,
    });
    options.lastTrackedPreset.value = trackingState.nextTrackedPreset;
    if (trackingState.shouldTrackPresetApply && preset) {
      void options.trackUsageEvent('workspace.preset.apply', { preset, view: 'action' }).catch(() => {});
    }
    return changed;
  }

  function clearRoutePreset() {
    options.appliedPresetLabel.value = '';
    options.routeContextSource.value = '';
    const nextQuery = options.buildActionViewClearedPresetQuery(options.routeQueryMap.value);
    void options.trackUsageEvent('workspace.preset.clear', { view: 'action' }).catch(() => {});
    void options.replaceCurrentRouteQuery(nextQuery);
  }

  async function applyRoutePatchAndReload(patch: Dict, applyCommittedState?: () => void) {
    const query = options.buildActionViewPatchedRouteQuery(options.routeQueryMap.value, patch);
    const result = await options.replaceCurrentRouteQuery(query, Boolean(applyCommittedState));
    if (result === 'failed') return;
    if (applyCommittedState || result === 'unchanged') {
      applyCommittedState?.();
      await options.load();
    }
  }

  function syncRoutePatch(patch: Dict) {
    const query = options.buildActionViewPatchedRouteQuery(options.routeQueryMap.value, patch);
    return options.replaceCurrentRouteQuery(query, true);
  }

  function syncRouteListState(extra?: Record<string, unknown>) {
    const query = options.buildActionViewSyncedRouteQuery(
      options.routeQueryMap.value,
      options.buildActionViewRouteSyncStatePayload({
        searchTerm: options.searchTerm.value,
        sortValue: options.sortValue.value,
        filterValue: options.filterValue.value,
        groupSampleLimit: options.groupSampleLimit.value,
        groupSort: options.groupSort.value,
        defaultGroupSampleLimit: options.listProfile.value?.grouping?.default_sample_limit,
        defaultGroupSort: options.listProfile.value?.grouping?.sort?.default_direction === 'asc'
          || options.listProfile.value?.grouping?.sort?.default_direction === 'desc'
          ? options.listProfile.value.grouping.sort.default_direction
          : undefined,
        collapsedGroupKeys: options.collapsedGroupKeys.value,
        groupPageOffsets: options.groupPageOffsets.value,
        activeGroupByField: options.activeGroupByField.value,
        groupWindowOffset: options.groupWindowOffset.value,
        groupQueryFingerprint: options.groupQueryFingerprint.value,
        groupWindowId: options.groupWindowId.value,
        groupWindowDigest: options.groupWindowDigest.value,
        groupWindowIdentityKey: options.groupWindowIdentityKey.value,
        listOffset: options.listOffset.value,
        extra: options.resolveRouteSyncExtra(extra),
      }),
    );
    void options.replaceCurrentRouteQuery(query, true);
  }

  function syncRouteStateAndReload(extra?: Record<string, unknown>) {
    syncRouteListState(extra);
    return options.load();
  }

  return {
    applyRoutePreset,
    clearRoutePreset,
    applyRoutePatchAndReload,
    syncRoutePatch,
    syncRouteListState,
    syncRouteStateAndReload,
  };
}
