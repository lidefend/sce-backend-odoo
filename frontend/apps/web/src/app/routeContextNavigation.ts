import { computed, shallowRef } from 'vue';
import type { RouteLocationNormalizedLoaded } from 'vue-router';
import { hasRecordPageRequest, normalizeScenePageViewType } from './contracts/v2/pageEntry';
import { pickCurrentPageContractNavQuery } from './navigationContext';
import { ROUTE_CONTEXT_RESET_KEYS } from './routeStateTaxonomy';

const pendingNavigation = shallowRef<symbol>();
export const routeContextNavigationPending = computed(() => pendingNavigation.value !== undefined);

export function holdRouteForContextNavigation(): () => void {
  const navigation = Symbol();
  pendingNavigation.value = navigation;
  return () => {
    if (pendingNavigation.value === navigation) pendingNavigation.value = undefined;
  };
}

export function routeRequiresScopeExit(route: Pick<RouteLocationNormalizedLoaded, 'name' | 'query'>): boolean {
  return ['record', 'model-form', 'action', 'scene'].includes(String(route.name || ''))
    || (route.name === 'page' && (
      hasRecordPageRequest(route.query) || normalizeScenePageViewType(route.query.view_mode) === 'form'
    ));
}

export function collectionRouteAfterContextChange(route: Pick<RouteLocationNormalizedLoaded, 'name' | 'path' | 'query' | 'hash'>) {
  if (route.name !== 'page' || routeRequiresScopeExit(route)) return;
  const query = pickCurrentPageContractNavQuery(route.query as Record<string, unknown>);
  for (const key of ROUTE_CONTEXT_RESET_KEYS) {
    delete query[key];
  }
  // A context switch can select another activity at the same URL.
  return { path: route.path, query, hash: route.hash, force: true };
}
