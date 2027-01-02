import type { Ref } from 'vue';
import type { ApiDataListRequest } from '@sc/schema';
import type { SceneListProfile } from '../resolvers/sceneRegistry';
import { normalizeGroupPageOffset, serializeGroupPageOffsets } from '../runtime/actionViewGroupWindowRuntime';
import { buildGroupedRowsListRequest, buildGroupedRowsPatchedState, resolveGroupedPageFields } from '../runtime/actionViewGroupedRowsRuntime';
import type { GroupSummaryItem, GroupedRow } from '../runtime/actionViewGroupRuntimeState';
import { resolveGroupedRowsPageChangeTarget, resolveGroupedRowsPagePayloadRows } from '../runtime/actionViewGroupedRowsInteractionRuntime';
import type { ActionViewQueryNavigationResult } from '../runtime/actionViewNavigationApplyRuntime';
import { hasGroupedRouteOffsetChanged, normalizeGroupedRouteCollections } from '../runtime/actionViewGroupedRouteNormalizeRuntime';
import {
  resolveGroupedRouteLocalState,
  resolveGroupedRouteSyncPlan,
} from '../runtime/actionViewGroupedRouteStateRuntime';
import { resolveActionViewRouteSnapshot } from '../runtime/actionViewRouteRuntime';

type Dict = Record<string, unknown>;

type UseActionViewGroupedRowsRuntimeOptions = {
  activeGroupByField: Ref<string>;
  groupWindowOffset: Ref<number>;
  collapsedGroupKeys: Ref<string[]>;
  groupPageOffsets: Ref<Record<string, number>>;
  groupedRows: Ref<GroupedRow[]>;
  groupSummaryItems: Ref<GroupSummaryItem[]>;
  activeGroupSummaryKey: Ref<string>;
  activeGroupSummaryDomain: Ref<unknown[]>;
  groupSampleLimit: Ref<number>;
  columns: Ref<string[]>;
  listProfile: Ref<SceneListProfile | null>;
  sortValue: Ref<string>;
  routeQueryMap: Ref<Record<string, unknown>>;
  resolvedModelRef: Ref<string>;
  modelRef: Ref<string>;
  resolveListContext: () => Pick<ApiDataListRequest, 'context' | 'context_raw' | 'filter_context'>;
  syncRouteListState: (extra?: Record<string, unknown>) => void;
  syncRoutePatch: (patch: Dict) => Promise<ActionViewQueryNavigationResult>;
  isPageActive: () => boolean;
  loadGeneration: () => number;
  collectionReadScope?: (model: string) => { context: Dict } | null;
  listRecordsRaw: (payload: Dict) => Promise<{ data?: unknown }>;
};

export function useActionViewGroupedRowsRuntime(options: UseActionViewGroupedRowsRuntimeOptions) {
  function findGroup(key: string) {
    return options.groupedRows.value.find((row) => row.key === key);
  }

  function updateGroupPageOffset(key: string, offset: number) {
    const offsets = { ...options.groupPageOffsets.value };
    if (offset > 0) offsets[key] = offset;
    else delete offsets[key];
    return options.syncRoutePatch({ group_page: serializeGroupPageOffsets(offsets) || undefined });
  }

  async function loadGroupPage(row: GroupedRow, offset: number, limit: number) {
    const model = options.resolvedModelRef.value || options.modelRef.value;
    if (!options.isPageActive() || !model || !row.domain?.length || row.loading || findGroup(row.key) !== row
      || (options.groupPageOffsets.value[row.key] || 0) !== offset) return;
    const generation = options.loadGeneration();
    row.loading = true;
    const ownsVisiblePage = () => options.isPageActive()
      && options.loadGeneration() === generation
      && findGroup(row.key) === row
      && (options.groupPageOffsets.value[row.key] || 0) === offset;
    try {
      const sharedScope = options.collectionReadScope?.(model);
      const listContext = sharedScope ? { context: sharedScope.context } : options.resolveListContext();
      const result = await options.listRecordsRaw({
        ...buildGroupedRowsListRequest({
          model,
          fields: resolveGroupedPageFields({
            contractFields: options.columns.value,
            profile: options.listProfile.value,
            fallbackColumns: options.columns.value,
          }),
          domain: row.domain,
          context: listContext.context ?? {},
          contextRaw: listContext.context_raw ?? '',
          limit,
          offset,
          order: options.sortValue.value,
        }),
        filter_context: listContext.filter_context,
      });
      if (!ownsVisiblePage()) return;
      options.groupedRows.value = options.groupedRows.value.map((item) => item === row
        ? buildGroupedRowsPatchedState({
          base: row,
          rows: resolveGroupedRowsPagePayloadRows(result.data),
          offset,
          limit,
          count: row.count,
        })
        : item);
      return true;
    } catch {
      if (ownsVisiblePage()) return false;
    } finally {
      if (findGroup(row.key) === row) row.loading = false;
    }
  }

  async function handleGroupedRowsPageChange(group: { key: string; offset: number; limit: number }) {
    if (!options.isPageActive()) return;
    const { found, pageLimit, nextOffset, shouldSkip } = resolveGroupedRowsPageChangeTarget({
      rows: options.groupedRows.value,
      groupKey: group.key,
      requestedOffset: group.offset,
      requestedLimit: group.limit,
      sampleLimitFallback: options.groupSampleLimit.value,
      normalizeOffset: normalizeGroupPageOffset,
    });
    if (!found?.domain?.length || found.loading || shouldSkip) return;
    const previousOffset = options.groupPageOffsets.value[group.key] || 0;
    const generation = options.loadGeneration();
    const result = await updateGroupPageOffset(group.key, nextOffset);
    if (result === 'failed' || generation !== options.loadGeneration()) return;
    const loaded = await loadGroupPage(found, nextOffset, pageLimit);
    if (loaded === false && nextOffset !== previousOffset && generation === options.loadGeneration()
      && options.isPageActive() && (options.groupPageOffsets.value[group.key] || 0) === nextOffset) {
      await updateGroupPageOffset(group.key, previousOffset);
    }
  }

  async function hydrateGroupedRowsByOffset() {
    await Promise.all(options.groupedRows.value.map((row) => {
      const desiredOffset = options.groupPageOffsets.value[row.key] || 0;
      if (desiredOffset !== row.pageOffset) return loadGroupPage(row, desiredOffset, row.pageLimit);
      return undefined;
    }));
  }

  function normalizeGroupedRouteState() {
    if (!options.activeGroupByField.value) {
      if (options.groupWindowOffset.value || options.collapsedGroupKeys.value.length || Object.keys(options.groupPageOffsets.value).length) {
        options.groupWindowOffset.value = 0;
        options.collapsedGroupKeys.value = [];
        options.groupPageOffsets.value = {};
        options.syncRouteListState({
          group_offset: undefined,
          group_collapsed: undefined,
          group_page: undefined,
          group_fp: undefined,
          group_wid: undefined,
          group_wdg: undefined,
          group_wik: undefined,
        });
      }
      return;
    }
    const routeSnapshot = resolveActionViewRouteSnapshot(options.routeQueryMap.value);
    const routeGroupValue = routeSnapshot.groupValue;
    const normalizeInput = {
      groupedRows: options.groupedRows.value,
      groupSummaryItems: options.groupSummaryItems.value,
      collapsedGroupKeys: options.collapsedGroupKeys.value,
      groupPageOffsets: options.groupPageOffsets.value,
      routeGroupValue,
      groupSampleLimit: options.groupSampleLimit.value,
    };
    const {
      normalizedCollapsed,
      normalizedGroupPages,
      collapsedChanged,
      groupPageChanged,
      groupValueExists,
    } = normalizeGroupedRouteCollections(normalizeInput);
    const localState = resolveGroupedRouteLocalState({
      groupValueExists,
      currentActiveGroupSummaryKey: options.activeGroupSummaryKey.value,
      currentActiveGroupSummaryDomain: options.activeGroupSummaryDomain.value,
      normalizedCollapsed,
      normalizedGroupPages,
    });
    options.activeGroupSummaryKey.value = localState.activeGroupSummaryKey;
    options.activeGroupSummaryDomain.value = localState.activeGroupSummaryDomain;
    options.collapsedGroupKeys.value = localState.collapsedGroupKeys;
    options.groupPageOffsets.value = localState.groupPageOffsets;
    const syncPlan = resolveGroupedRouteSyncPlan({
      normalizedCollapsed,
      normalizedGroupPages,
      groupWindowOffset: options.groupWindowOffset.value,
      groupValueExists,
      collapsedChanged,
      groupPageChanged,
      routeGroupOffsetRaw: String(routeSnapshot.groupOffsetRaw || ''),
      hasOffsetChanged: hasGroupedRouteOffsetChanged,
    });
    if (syncPlan.shouldSync) {
      options.syncRouteListState(syncPlan.nextState);
    }
  }

  return {
    handleGroupedRowsPageChange,
    hydrateGroupedRowsByOffset,
    normalizeGroupedRouteState,
  };
}
