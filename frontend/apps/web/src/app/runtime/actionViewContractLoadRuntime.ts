import { normalizeActionViewMode, resolveActionViewAvailableModes } from '../contracts/actionViewSurfaceContract';
import type { ContractV2NormalizedStore } from '../contracts/v2/types';

type SavedFilterChip = { key: string; isDefault?: boolean };
type GroupByChip = { field: string; isDefault?: boolean };

export function resolvePreferredActionViewMode(options: {
  contractViewTypeRaw: unknown;
  metaViewModesRaw: unknown;
  metaViewsRaw?: unknown;
  contract: ContractV2NormalizedStore;
  routeViewModeRaw: unknown;
  currentPreferredViewModeRaw: unknown;
}): string {
  const candidates = resolveActionViewAvailableModes({
    contractViewTypeRaw: options.contractViewTypeRaw,
    metaViewModesRaw: options.metaViewModesRaw,
    metaViewsRaw: options.metaViewsRaw,
    contract: options.contract,
  });
  const routeMode = normalizeActionViewMode(options.routeViewModeRaw);
  if (routeMode && candidates.includes(routeMode)) {
    return routeMode;
  }
  const currentMode = normalizeActionViewMode(options.currentPreferredViewModeRaw);
  if (currentMode && candidates.includes(currentMode)) {
    return currentMode;
  }
  return candidates[0] || '';
}

export function resolveRouteSelectionState(options: {
  routeFilterRaw: unknown;
  routeSavedFilterRaw: unknown;
  routeSavedFilterClearedRaw?: unknown;
  routeGroupByRaw: unknown;
  routeGroupClearedRaw?: unknown;
  routeGroupValueRaw?: unknown;
  activeContractFilterKey: string;
  activeSavedFilterKey: string;
  activeGroupByField: string;
  contractFiltersRaw: unknown;
  savedFilterChips: SavedFilterChip[];
  groupByChips: GroupByChip[];
}): {
  activeContractFilterKey: string;
  activeSavedFilterKey: string;
  activeGroupByField: string;
} {
  const routeFilter = String(options.routeFilterRaw || '').trim();
  const routeSavedFilter = String(options.routeSavedFilterRaw || '').trim();
  const savedFilterCleared = options.routeSavedFilterClearedRaw === '1';
  const routeGroupBy = String(options.routeGroupByRaw || '').trim();

  let activeContractFilterKey = String(options.activeContractFilterKey || '').trim();
  if (!activeContractFilterKey && routeFilter) {
    activeContractFilterKey = routeFilter;
  }
  if (activeContractFilterKey) {
    const hasFilter = Array.isArray(options.contractFiltersRaw)
      && options.contractFiltersRaw.some((row) => String((row as { key?: unknown })?.key || '') === activeContractFilterKey);
    if (!hasFilter) {
      activeContractFilterKey = '';
    }
  }

  let activeSavedFilterKey = savedFilterCleared ? '' : String(options.activeSavedFilterKey || '').trim();
  if (!savedFilterCleared && !activeSavedFilterKey && routeSavedFilter) {
    activeSavedFilterKey = routeSavedFilter;
  }
  if (activeSavedFilterKey) {
    const hasSavedFilter = options.savedFilterChips.some((row) => row.key === activeSavedFilterKey);
    if (!hasSavedFilter) {
      activeSavedFilterKey = '';
    }
  } else if (!savedFilterCleared) {
    const defaultSaved = options.savedFilterChips.find((row) => row.isDefault);
    if (defaultSaved) activeSavedFilterKey = defaultSaved.key;
  }

  let activeGroupByField = routeGroupBy;
  if (activeGroupByField) {
    const hasGroupBy = options.groupByChips.some((item) => item.field === activeGroupByField);
    if (!hasGroupBy) activeGroupByField = '';
  }

  return {
    activeContractFilterKey,
    activeSavedFilterKey,
    activeGroupByField,
  };
}
