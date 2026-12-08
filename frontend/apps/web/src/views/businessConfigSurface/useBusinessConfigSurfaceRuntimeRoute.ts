import { computed, type ComputedRef, type Ref } from 'vue';
import type { Router } from 'vue-router';
import type { BusinessConfigCoverageScanItem } from '../../api/businessConfig';
import { buildPagePath, resolveScenePageKey } from '../../app/contracts/v2/pageEntry';

type RuntimeTarget = { path: string; query: Record<string, string>; sceneKey: string };

type UseBusinessConfigSurfaceRuntimeRouteOptions = {
  router: Router;
  selectedRuntimeRoute: Ref<BusinessConfigCoverageScanItem['runtime_route'] | null>;
};

/**
 * The "open the real page" target. The workbench only ever links to the
 * record's own Scene page; when the scan has no effective Scene identity the
 * target stays empty instead of falling back to a native Action route.
 */
export function useBusinessConfigSurfaceRuntimeRoute(options: UseBusinessConfigSurfaceRuntimeRouteOptions) {
  const runtimeRouteTarget: ComputedRef<RuntimeTarget> = computed(() => {
    const runtimeRoute = options.selectedRuntimeRoute.value || {};
    const runtimePath = String(runtimeRoute.path || '').trim();
    const runtimeQuery = runtimeRoute.query || {};
    const sceneKey = String(runtimeRoute.scene_key || resolveScenePageKey(runtimePath)).trim();
    if (sceneKey) {
      return { path: buildPagePath(sceneKey, runtimeQuery), query: runtimeQuery, sceneKey };
    }
    if (runtimePath && !runtimePath.startsWith('/admin/business-config')) {
      return { path: runtimePath, query: runtimeQuery, sceneKey: '' };
    }
    return { path: '', query: {}, sceneKey: '' };
  });
  const runtimeRouteHref = computed(() => (
    runtimeRouteTarget.value.path
      ? options.router.resolve({ path: runtimeRouteTarget.value.path, query: runtimeRouteTarget.value.query }).href
      : ''
  ));

  return { runtimeRouteTarget, runtimeRouteHref };
}
