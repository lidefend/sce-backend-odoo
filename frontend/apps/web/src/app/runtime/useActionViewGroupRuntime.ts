import type { Ref } from 'vue';
import {
  buildClearGroupSummaryPatch,
  buildGroupSummaryPickPatch,
  buildGroupSummaryPickState,
  buildGroupWindowMovePatch,
  buildOpenGroupedRowsPatch,
  resolveGroupCollapsedTransition,
  resolveGroupSampleLimitTransition,
  resolveGroupSortTransition,
  resolveGroupWindowMoveTarget,
} from './actionViewGroupDrilldownRuntime';
import type { GroupSummaryItem } from './actionViewGroupRuntimeState';
import type { SceneListProfile } from '../resolvers/sceneRegistry';

type SyncRouteFn = (patch: Record<string, unknown>) => void;

export function useActionViewGroupRuntime(options: {
  activeGroupSummaryKey: Ref<string>;
  activeGroupSummaryDomain: Ref<unknown[]>;
  listLimitOverride: Ref<number>;
  contractLimit: Ref<number>;
  groupWindowPrevOffset: Ref<number | null>;
  groupWindowNextOffset: Ref<number | null>;
  listProfile: Ref<SceneListProfile | null>;
  syncRoutePatch: SyncRouteFn;
  applyRoutePatchAndReload: (patch: Record<string, unknown>, applyCommittedState?: () => void) => void;
}): {
  handleGroupSummaryPick: (item: GroupSummaryItem) => void;
  handleOpenGroupedRows: (group: { key: string; label: string; count: number; domain?: unknown[] }) => void;
  clearGroupSummaryDrilldown: () => void;
  handleGroupWindowPrev: () => void;
  handleGroupWindowNext: () => void;
  handleGroupSampleLimitChange: (limit: number) => void;
  handleGroupSortChange: (next: 'asc' | 'desc') => void;
  handleGroupCollapsedChange: (keys: string[]) => void;
} {
  const handleGroupSummaryPick = (item: GroupSummaryItem) => {
    if (!item) return;
    const nextState = buildGroupSummaryPickState(item);
    options.applyRoutePatchAndReload(buildGroupSummaryPickPatch(nextState.searchTerm, item.label), () => {
      options.activeGroupSummaryKey.value = nextState.activeGroupSummaryKey;
      options.activeGroupSummaryDomain.value = nextState.activeGroupSummaryDomain;
    });
  };

  const handleOpenGroupedRows = (group: { key: string; label: string; count: number; domain?: unknown[] }) => {
    const nextState = buildGroupSummaryPickState(group);
    const drilldownLimit = Math.min(200, Math.max(20, Math.trunc(Number(group.count || 0))));
    options.applyRoutePatchAndReload(buildOpenGroupedRowsPatch(group.label), () => {
      options.activeGroupSummaryKey.value = nextState.activeGroupSummaryKey;
      options.activeGroupSummaryDomain.value = nextState.activeGroupSummaryDomain;
      options.listLimitOverride.value = drilldownLimit;
      options.contractLimit.value = drilldownLimit;
    });
  };

  const clearGroupSummaryDrilldown = () => {
    options.applyRoutePatchAndReload(buildClearGroupSummaryPatch());
  };

  const handleGroupWindowMove = (direction: 'prev' | 'next') => {
    const nextOffset = resolveGroupWindowMoveTarget({
      prevOffset: options.groupWindowPrevOffset.value,
      nextOffset: options.groupWindowNextOffset.value,
      direction,
    });
    if (nextOffset === null) return;
    options.applyRoutePatchAndReload(buildGroupWindowMovePatch(nextOffset));
  };

  const handleGroupSampleLimitChange = (limit: number) => {
    const transition = resolveGroupSampleLimitTransition(limit, {
      sampleLimits: options.listProfile.value?.grouping?.sample_limits,
      defaultSampleLimit: options.listProfile.value?.grouping?.default_sample_limit,
    });
    if (transition.patch) options.applyRoutePatchAndReload(transition.patch);
  };

  const handleGroupSortChange = (next: 'asc' | 'desc') => {
    const transition = resolveGroupSortTransition(next, {
      sortDirections: options.listProfile.value?.grouping?.sort?.directions,
      defaultSort: options.listProfile.value?.grouping?.sort?.default_direction === 'asc'
        || options.listProfile.value?.grouping?.sort?.default_direction === 'desc'
        ? options.listProfile.value.grouping.sort.default_direction
        : undefined,
    });
    options.syncRoutePatch(transition.patch);
  };

  const handleGroupCollapsedChange = (keys: string[]) => {
    const transition = resolveGroupCollapsedTransition(keys);
    options.syncRoutePatch(transition.patch);
  };

  return {
    handleGroupSummaryPick,
    handleOpenGroupedRows,
    clearGroupSummaryDrilldown,
    handleGroupWindowPrev: () => handleGroupWindowMove('prev'),
    handleGroupWindowNext: () => handleGroupWindowMove('next'),
    handleGroupSampleLimitChange,
    handleGroupSortChange,
    handleGroupCollapsedChange,
  };
}
