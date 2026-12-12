import { isNavigationFailure, type LocationQueryRaw, type Router } from 'vue-router';
import { pickContractNavQuery } from '../../app/navigationContext';
import { buildPageRouteTarget } from '../../app/contracts/v2/pageEntry';

export function useFormNavigationActionsRuntime(params: {
  sceneKey: () => string;
  currentQuery: () => Record<string, unknown>;
  isIntakeCreateMode: () => boolean;
  resolveLandingPath: (fallback: string) => string;
  resolveWorkspaceContextQuery: () => LocationQueryRaw;
  router: Router;
}) {
  async function cancelIntake() {
    if (!params.isIntakeCreateMode()) return;
    const target = params.resolveLandingPath('/');
    await params.router.replace({ path: target, query: params.resolveWorkspaceContextQuery() });
  }

  async function returnToIntakeList(createdId: number | string, navigate?: (target: Parameters<Router['replace']>[0]) => Promise<boolean>) {
    if (String(params.sceneKey() || '').trim()) {
      const target = buildPageRouteTarget(params.sceneKey(), {
        ...pickContractNavQuery(params.currentQuery(), {
          record_id: String(createdId),
          view_mode: 'tree',
        }),
      }) as never;
      return navigate ? await navigate(target) : !isNavigationFailure(await params.router.replace(target));
    }
    return false;
  }

  return {
    cancelIntake,
    returnToIntakeList,
  };
}
