import { computed, shallowRef } from 'vue';
import type { RouteLocationNormalizedLoaded } from 'vue-router';

const pendingNavigation = shallowRef<symbol>();
export const routeContextNavigationPending = computed(() => pendingNavigation.value !== undefined);

export function holdRouteForContextNavigation(): () => void {
  const navigation = Symbol();
  pendingNavigation.value = navigation;
  return () => {
    if (pendingNavigation.value === navigation) pendingNavigation.value = undefined;
  };
}

export function collectionRouteAfterContextChange(route: Pick<RouteLocationNormalizedLoaded, 'name' | 'path' | 'query' | 'hash'>) {
  const profile = String(route.query.render_profile || '');
  if (route.name !== 'page' || route.query.record_id || ['create', 'edit', 'readonly'].includes(profile)) return;
  const query = { ...route.query };
  for (const key of ['list_offset', 'group_offset', 'group_page', 'group_collapsed', 'group_fp', 'group_wid', 'group_wdg', 'group_wik']) {
    delete query[key];
  }
  // A context switch can select another activity at the same URL.
  return { path: route.path, query, hash: route.hash, force: true };
}
