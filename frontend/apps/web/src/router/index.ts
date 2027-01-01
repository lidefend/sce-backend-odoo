import {
  createRouter,
  createWebHistory,
  type LocationQueryRaw,
  type RouteLocationNormalized,
} from 'vue-router';
import { useSessionStore } from '../stores/session';
import LoginView from '../views/LoginView.vue';
import { PUBLIC_AUTH_PATHS } from '../app/publicAuthPaths';
import { isEmbeddedRelationDialog, resolveStandardShellComposition } from '../app/presentation/standardShellComposition';
import { loadAppShell } from '../layouts/loadAppShell';
import { buildEntryTargetRouteTarget, normalizeEmbeddedSceneQuery, normalizeLegacyWorkbenchPath } from '../app/routeQuery';
import { getSceneByKey } from '../app/resolvers/sceneRegistry';
import { resolveCreateFormActivityRedirect } from '../app/recordFormActivityRoute';
import { findActionNodeByModel } from '../app/menu';
import { BUSINESS_CONFIG_MODELS } from '../app/businessConfigBoundaries';
import { beginPageIdentity } from '../app/pageIdentityRuntime';
import { resolveRouteContractTitle, resolveRoutePageIdentity } from '../app/pageIdentityRoute';
import type { NavMeta } from '@sc/schema';
import type { PageContract } from '../stores/session';
import { findRouteAuthority, routeAuthorityEntries, validateRouteAuthorityContext } from '../app/routeAuthority';
import { resolveAuthorizedConfigurationRoute } from '../services/actionRoutePolicy';
import {
  resolveSceneActivityTitle,
  shouldDeferActivityPageTitle,
} from '../app/activityPageTitle';
import { intentRequest } from '../api/intents';
import { isAdminRouteAccessDenied } from '../app/adminRouteAccess';
import { resolveEntryBasePath } from '../services/entryNamespace';
import { activityScope, resolveActivityRouteKey, scopedActivityTitle } from '../app/activityPageCacheIdentity';
import { routeFailureRedirect } from '../app/routeFailure';
import {
  buildPageRouteTarget,
  resolveSceneRendererWarmHint,
  pageContractQueryHasLegacyIdentity,
  sanitizePageContractQuery,
} from '../app/contracts/v2/pageEntry';
import { warmPageRenderer } from '../app/contracts/v2/pageRenderers';
import { startSceneNavigationRead } from '../app/contracts/v2/pageNavigationRead';
import { routeContextNavigationPending } from '../app/routeContextNavigation';

const ROUTE_STATE_TITLE_FALLBACKS: Record<string, string> = {
  'access-denied': '无权访问',
  'route-error': '请求未完成',
};

function routeTitle(
  routeName: string | symbol | null | undefined,
  pageContracts: Record<string, PageContract>,
): string {
  const name = typeof routeName === 'string' ? routeName : '';
  return resolveRouteContractTitle(name, pageContracts) || ROUTE_STATE_TITLE_FALLBACKS[name] || '系统';
}

function splitRoutePath(rawPath: string) {
  const [path, queryString = ''] = String(rawPath || '').split('?', 2);
  const query: Record<string, string> = {};
  if (queryString) {
    new URLSearchParams(queryString).forEach((value, key) => {
      query[key] = value;
    });
  }
  return { path, query };
}

function positiveInteger(value: unknown): number {
  const parsed = Number(value || 0);
  if (!Number.isFinite(parsed) || parsed <= 0) return 0;
  return Math.trunc(parsed);
}

function routeQueryText(value: unknown): string {
  if (Array.isArray(value)) return String(value[0] || '').trim();
  return String(value || '').trim();
}

function buildActivityQuery(to: RouteLocationNormalized, allowedKeys: string[]): string {
  const params = new URLSearchParams();
  allowedKeys.forEach((key) => {
    const raw = to.query[key];
    const values = Array.isArray(raw) ? raw : [raw];
    values.forEach((value) => {
      const text = String(value ?? '').trim();
      if (text) params.append(key, text);
    });
  });
  const text = params.toString();
  return text ? `?${text}` : '';
}

function createActivityInstanceId(): string {
  return `ap_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
}

function resolveActivityRoute(to: RouteLocationNormalized): string {
  if (to.name === 'page' || String(to.name || '').startsWith('scene-')) {
    const query = buildActivityQuery(to, [
      'record_id',
      'render_profile',
      'view_mode',
      'activity_page_id',
      'entry_intent',
      'project_id',
      'scene_intent',
      ...(activityScope(to.query.activity_scope) ? ['activity_scope', 'activity_title', 'domain_raw', 'context_raw'] : []),
    ]);
    return `${to.path}${query}${to.hash || ''}`;
  }
  if (to.name === 'my-work') return '/my-work';
  return String(to.path || to.fullPath || '').trim();
}

function resolveRouteAuthorityEntry(
  to: RouteLocationNormalized,
  session: ReturnType<typeof useSessionStore>,
) {
  const actionId = positiveInteger(to.params.actionId || to.query.action_id);
  const menuId = positiveInteger(to.params.menuId || to.query.menu_id);
  if (actionId <= 0 && menuId <= 0) return null;
  return findRouteAuthority(session.routeAuthority, {
    actionId,
    menuId,
    query: to.query as Record<string, unknown>,
    companyId: Number(session.recordContext?.company_id || session.recordContext?.selected?.company_id || 0) || null,
    selectedRecordId: Number(session.recordContext?.selected?.id || 0) || null,
  });
}

function resolvePageRouteActionMeta(
  to: RouteLocationNormalized,
  session: ReturnType<typeof useSessionStore>,
): (NavMeta & { entry_target?: Record<string, unknown> }) | null {
  if (to.name !== 'page') return null;
  const sceneKey = routeQueryText(to.params.sceneKey);
  const entry = routeAuthorityEntries(session.routeAuthority).find((row) => (
    row.scene_key === sceneKey
    || String(row.entry_target?.scene_key || '').trim() === sceneKey
  ));
  if (!entry) return null;
  return {
    action_id: entry.action_id,
    menu_id: entry.menu_id || undefined,
    menu_xmlid: entry.menu_xmlid,
    name: entry.name,
    model: entry.model,
    view_modes: entry.view_modes,
    view_id: entry.view_id,
    domain: entry.domain,
    context: entry.context,
    scene_key: sceneKey,
    entry_target: entry.entry_target,
  };
}

function resolveActivityTitle(to: RouteLocationNormalized, session: ReturnType<typeof useSessionStore>): string {
  if (to.name === 'home' || to.name === 'scene-home') return '角色首页';
  if (to.name === 'my-work' || to.name === 'scene-my-work') return '我的工作';
  const namedSceneKey = String(to.name || '').startsWith('scene-') ? routeQueryText(to.meta?.sceneKey) : '';
  if (to.name === 'page' || namedSceneKey) {
    const scopedTitle = to.name === 'page' ? scopedActivityTitle(to.query) : '';
    if (scopedTitle) return scopedTitle;
    const sceneKey = routeQueryText(to.params.sceneKey) || namedSceneKey;
    // Named scenes can be published directly in navigation without a dynamic page contract.
    const entries = namedSceneKey ? session.scenarioSurface?.centers.flatMap(center =>
      [...center.entries, ...center.scenarios.flatMap(scenario => scenario.entries)]) : undefined;
    const entry = entries?.find(row => row.scene_key === sceneKey)
      || entries?.find(row => !row.scene_key && row.route === (to.matched.at(-1)?.aliasOf?.path || to.path));
    const registeredScene = sceneKey ? getSceneByKey(sceneKey) : null;
    const runtimeScene = sceneKey
      ? session.scenes.find((item) => (
        String(item.key || '').trim() === sceneKey
        || String(item.code || '').trim() === sceneKey
      ))
      : null;
    return resolveSceneActivityTitle({
      sceneKey,
      runtimeLabel: entry?.label || runtimeScene?.label,
      registeredLabel: registeredScene?.label,
    });
  }
  return routeTitle(to.name, session.pageContracts);
}

function registerRouteActivity(
  to: RouteLocationNormalized,
  options: { actionMeta: NavMeta | null; settling: boolean },
): string {
  const session = useSessionStore();
  if (!session.token || !session.isReady) return '';
  if (to.meta.publicAuth === true) return '';
  if (to.name === 'menu') return '';
  if (to.name === 'home' || to.name === 'scene-home') return '';
  if (String(to.path || '').startsWith('/admin/')) return '';
  if (to.meta?.adminOnly) return '';
  const fullPath = String(to.fullPath || '').trim();
  if (!fullPath) return '';
  let key = '';
  let kind: 'scene' | 'workspace' | 'custom' = 'custom';
  let recordId = '';
  let sceneKey = '';
  let activityRoute = '';
  const activityKey = resolveActivityRouteKey({
    routeName: to.name,
    params: to.params,
    query: to.query,
    meta: to.meta,
    selectedRecordId: session.recordContext?.selected?.id,
  });
  if (to.name === 'page' || String(to.name || '').startsWith('scene-')) {
    sceneKey = routeQueryText(to.params.sceneKey || to.meta?.sceneKey);
    key = activityKey || `scene:${sceneKey || String(to.name || 'scene')}`;
    kind = sceneKey === 'workspace.home' || to.name === 'scene-home' ? 'workspace' : 'scene';
    recordId = routeQueryText(to.query.record_id);
    if (to.name === 'page' && !recordId && routeQueryText(to.query.render_profile) === 'create') {
      recordId = 'new';
    }
  } else if (to.name === 'my-work') {
    key = `workspace:${String(to.name)}`;
    kind = 'workspace';
  } else {
    key = `route:${String(to.name || to.path)}:${fullPath}`;
  }
  activityRoute = resolveActivityRoute(to);
  session.registerActivityPage({
    key,
    title: resolveActivityTitle(to, session),
    route: activityRoute || fullPath,
    kind,
    model: options.actionMeta?.model || undefined,
    action_id: positiveInteger(options.actionMeta?.action_id) || undefined,
    menu_id: positiveInteger(options.actionMeta?.menu_id) || undefined,
    record_id: recordId || undefined,
    scene_key: sceneKey || undefined,
    record_context: session.currentActivityRecordContextSnapshot(),
    supersedes_entry_action: false,
    settling: Boolean(options.settling),
  });
  return key;
}

const router = createRouter({
  history: createWebHistory(resolveEntryBasePath()),
  routes: [
    { path: PUBLIC_AUTH_PATHS.login, name: 'login', component: LoginView, meta: { publicAuth: true } },
    { path: PUBLIC_AUTH_PATHS.platformAdminLogin, name: 'platform-admin-login', component: LoginView, meta: { publicAuth: true } },
    { path: '/platform-admin', redirect: { path: '/', query: { platform_admin: '1' } } },
    { path: PUBLIC_AUTH_PATHS.accountActivation, name: 'account-activation', component: () => import('../views/AccountActivationView.vue'), meta: { publicAuth: true } },
    { path: PUBLIC_AUTH_PATHS.passwordRecovery, name: 'password-recovery', component: () => import('../views/PasswordRecoveryView.vue'), meta: { publicAuth: true } },
    { path: '/', name: 'home', component: () => import('../views/HomeView.vue'), meta: { layout: 'shell', sceneKey: 'workspace.home', shellDensity: 'minimal', pageHeadingOwner: 'content' } },
    { path: '/s/workspace.home', name: 'scene-home', component: () => import('../views/HomeView.vue'), meta: { layout: 'shell', sceneKey: 'workspace.home', shellDensity: 'minimal', pageHeadingOwner: 'content' } },
    { path: '/my-work', redirect: '/s/my_work.workspace' },
    { path: '/my-capabilities', name: 'my-capabilities', component: () => import('../views/MyCapabilitiesView.vue'), meta: { layout: 'shell', shellDensity: 'minimal', pageHeadingOwner: 'content' } },
    { path: '/s/my_approval.workspace', alias: '/p/my_approval.workspace', name: 'scene-my-approval', component: () => import('../views/ApprovalView.vue'), meta: { layout: 'shell', sceneKey: 'my_approval.workspace', shellDensity: 'minimal', pageHeadingOwner: 'content' } },
    { path: '/s/my_work.workspace', alias: '/p/my_work.workspace', name: 'scene-my-work', component: () => import('../views/MyWorkView.vue'), meta: { layout: 'shell', sceneKey: 'my_work.workspace', shellDensity: 'minimal', pageHeadingOwner: 'content' } },
    { path: '/p/:sceneKey', name: 'page', component: () => import('../pages/ContractPageRoute.vue'), meta: { layout: 'shell', pageHeadingOwner: 'content' } },
    { path: '/m/:menuId', name: 'menu', component: () => import('../views/MenuView.vue'), meta: { layout: 'shell' } },
    { path: '/access-denied', name: 'access-denied', component: () => import('../views/AccessDeniedView.vue'), meta: { layout: 'shell' } },
    { path: '/route-error', name: 'route-error', component: () => import('../views/RouteErrorView.vue'), meta: { layout: 'shell', pageHeadingOwner: 'content' } },
    // Diagnostic-only surface; must not be used as product navigation.
    { path: '/workbench', name: 'workbench', component: () => import('../views/WorkbenchView.vue'), meta: { layout: 'shell' } },
    { path: '/admin/scene-health', name: 'scene-health', component: () => import('../views/SceneHealthView.vue'), meta: { layout: 'shell', adminOnly: true } },
    { path: '/admin/scene-packages', name: 'scene-packages', component: () => import('../views/ScenePackagesView.vue'), meta: { layout: 'shell', adminOnly: true } },
    { path: '/admin/usage-analytics', name: 'usage-analytics', component: () => import('../views/UsageAnalyticsView.vue'), meta: { layout: 'shell', adminOnly: true } },
    { path: '/admin/release-operator', name: 'release-operator', component: () => import('../views/ReleaseOperatorView.vue'), meta: { layout: 'shell', adminOnly: true, platformAdminOnly: true } },
    { path: '/admin/capability-explorer', name: 'capability-explorer', component: () => import('../views/PlatformCapabilityExplorerView.vue'), meta: { layout: 'shell', managementAdminOnly: true, pageHeadingOwner: 'content' } },
    { path: '/platform', name: 'platform-duty', component: () => import('../views/PlatformDutyView.vue'), meta: { layout: 'shell', adminOnly: true, platformAdminOnly: true } },
    { path: '/admin/business-config', name: 'business-config', component: () => import('../views/BusinessConfigSurfaceView.vue'), meta: { layout: 'shell' } },
    {
      path: '/admin/enterprise-initialization',
      redirect: {
        name: 'page',
        params: { sceneKey: 'entry.smart_construction_core.menu_sc_enterprise_initialization' },
      },
    },
    { path: '/admin/enterprise-initialization/business-scope', name: 'enterprise-initialization-business-scope', component: () => import('../views/EnterpriseInitializationView.vue'), meta: { layout: 'shell' } },
    { path: '/admin/system-parameters', name: 'system-parameters', component: () => import('../views/systemParameter/SystemParameterCatalogView.vue'), meta: { layout: 'shell' } },
    { path: '/admin/menu-config', name: 'menu-config', component: () => import('../views/MenuConfigView.vue'), meta: { layout: 'shell' } },
    { path: '/admin/form-field-config', name: 'form-field-config', component: () => import('../views/ActionViewShell.vue'), meta: { layout: 'shell' } },
    { path: '/account/api-keys', name: 'api-key-management', component: () => import('../views/ApiKeyManagementView.vue'), meta: { layout: 'shell', pageHeadingOwner: 'content' } },
    { path: '/:pathMatch(.*)*', name: 'not-found', component: () => import('../views/NotFoundView.vue'), meta: { layout: 'shell', pageHeadingOwner: 'content' } },
  ],
});

let scenePageRouteLoaded = false;

router.beforeEach(async (to) => {
  const session = useSessionStore();
  if (to.name === 'page' && pageContractQueryHasLegacyIdentity(to.query as Record<string, unknown>)) {
    return {
      name: 'page',
      params: to.params,
      query: sanitizePageContractQuery(to.query as Record<string, unknown>) as LocationQueryRaw,
      hash: to.hash,
      replace: true,
    };
  }
  const isLoginRoute = to.meta.publicAuth === true;
  const wantsPlatformAdminEntry = to.path.startsWith('/platform-admin') || String(to.query.platform_admin || '') === '1';
  if (!isLoginRoute && !session.token) {
    return wantsPlatformAdminEntry
      ? { name: 'platform-admin-login', query: { redirect: to.fullPath } }
      : { name: 'login', query: { redirect: to.fullPath } };
  }
  if (!isLoginRoute && session.token && !session.isReady) {
    try {
      await session.ensureReady();
    } catch (err) {
      return routeFailureRedirect(err, to.fullPath);
    }
    if (!session.isReady || !session.routeAuthority) return false;
  }
  if (to.name === 'page' && !to.query.record_id && !to.query.render_profile) {
    const entryTarget = resolvePageRouteActionMeta(to, session)?.entry_target;
    if (entryTarget?.record_entry) {
      return buildEntryTargetRouteTarget(entryTarget, { query: to.query });
    }
    if (to.redirectedFrom?.path === '/admin/enterprise-initialization') {
      return { name: 'access-denied', query: { from: to.fullPath, reason: 'NAVIGATION_AUTHORITY_DENIED' } };
    }
  }
  if (!isLoginRoute && to.name !== 'access-denied') {
    const normalizedEmbeddedQuery = normalizeEmbeddedSceneQuery(to.query);
    if (normalizedEmbeddedQuery.changed) {
      return { path: to.path, query: normalizedEmbeddedQuery.query };
    }
  }
  const createFormActivityRedirect = resolveCreateFormActivityRedirect({
    routeName: to.name,
    routeParams: to.params,
    query: to.query,
    hash: to.hash,
    createActivityInstanceId,
  });
  if (createFormActivityRedirect) return createFormActivityRedirect as never;
  // Scene page admission belongs to its Contract V2 request. Navigation
  // projection supplies optional metadata for the committed route.
  if (to.name === 'page') {
    if (!scenePageRouteLoaded && !routeContextNavigationPending.value) startSceneNavigationRead(to);
    // Warm the renderer while the route component downloads. The admitted
    // Page Contract still selects the renderer after the navigation commits.
    const viewType = resolveSceneRendererWarmHint(to.query)
      || resolvePageRouteActionMeta(to, session)?.view_modes?.[0];
    warmPageRenderer(viewType);
    return true;
  }
  if (!isLoginRoute && to.name !== 'access-denied' && session.isReady) {
    if (to.name === 'menu') {
      const actionId = positiveInteger(to.query.action_id);
      const menuId = positiveInteger(to.params.menuId || to.query.menu_id);
      const routeAuthority = actionId > 0 || menuId > 0 ? findRouteAuthority(session.routeAuthority, {
        actionId,
        menuId,
        query: to.query as Record<string, unknown>,
        companyId: Number(session.recordContext?.company_id || session.recordContext?.selected?.company_id || 0) || null,
        selectedRecordId: Number(session.recordContext?.selected?.id || 0) || null,
      }) : null;
      let runtimeRouteAuthorized = Boolean(routeAuthority);
      let routeAuthorityFailure: unknown = null;
      if (routeAuthority && Array.isArray(routeAuthority.context_requirements.required_query)
        && routeAuthority.context_requirements.required_query.length > 0) {
        try {
          runtimeRouteAuthorized = await validateRouteAuthorityContext({
            actionId,
            menuId,
            authority: routeAuthority,
            query: to.query as Record<string, unknown>,
            request: (params) => intentRequest<{ allowed?: boolean }>({
              intent: 'route.authority.validate',
              params,
            }),
          });
        } catch (error) {
          routeAuthorityFailure = error;
          runtimeRouteAuthorized = false;
        }
      }
      if ((actionId > 0 || menuId > 0) && !runtimeRouteAuthorized) {
        if (routeAuthorityFailure) return routeFailureRedirect(routeAuthorityFailure, to.fullPath);
        return {
          name: 'access-denied',
          query: { from: to.fullPath, reason: 'NAVIGATION_AUTHORITY_DENIED' },
        };
      }
      const configurationTarget = resolveAuthorizedConfigurationRoute({
        routeName: 'menu',
        authority: routeAuthority ? { ...routeAuthority } : null,
        authorized: runtimeRouteAuthorized,
        query: to.query,
      });
      if (configurationTarget) return configurationTarget as never;
    }
  }
  if (to.name === 'form-field-config') {
    const node = findActionNodeByModel(session.menuTree, BUSINESS_CONFIG_MODELS.formFieldPolicy);
    const actionId = positiveInteger(node?.meta?.action_id);
    const entryTarget = node?.meta?.entry_target && typeof node.meta.entry_target === 'object'
      ? node.meta.entry_target as Record<string, unknown>
      : {};
    const sceneKey = String(
      node?.meta?.scene_key
      || node?.meta?.sceneKey
      || entryTarget.scene_key
      || '',
    ).trim();
    if (actionId && sceneKey) {
      return buildPageRouteTarget(sceneKey) as never;
    }
  }
  const normalizedWorkbenchPath = normalizeLegacyWorkbenchPath(to.fullPath);
  if (normalizedWorkbenchPath !== to.fullPath && normalizedWorkbenchPath !== to.path) {
    return splitRoutePath(normalizedWorkbenchPath);
  }
  if (isAdminRouteAccessDenied(to.meta, session.user)) {
    return { path: session.resolveLandingPath('/') };
  }
  return true;
});

// Once the admission guard has accepted navigation, start shell and page assets
// in parallel. The App handles any shell load failure when it renders.
router.beforeEach((to) => {
  const composition = resolveStandardShellComposition({
    layout: to.meta.layout,
    embeddedRelationDialog: isEmbeddedRelationDialog(to.query),
  });
  if (composition.adopted) void loadAppShell().catch(() => undefined);
});

router.afterEach((to, _from, failure) => {
  if (failure) return;
  if (to.name === 'page') scenePageRouteLoaded = true;
  const session = useSessionStore();
  const actionMeta = resolvePageRouteActionMeta(to, session);
  if (actionMeta) session.setActionMeta(actionMeta);
  const routeIdentity = resolveRoutePageIdentity(to, session.menuTree, session.pageContracts);
  const isCreateForm = to.name === 'page' && routeQueryText(to.query.render_profile) === 'create';
  const authority = isCreateForm ? resolveRouteAuthorityEntry(to, session) : null;
  const deferUntilPageIdentity = shouldDeferActivityPageTitle({
    routeName: to.name,
    recordId: to.params.id,
  });
  registerRouteActivity(to, { actionMeta, settling: deferUntilPageIdentity });
  // Register the route-owned activity instance before publishing identity.
  // Identity consumers update the active activity title immediately; reversing
  // this order can rename the page the user was previously working in.
  beginPageIdentity(to.fullPath, authority?.action_name
    ? { ...routeIdentity, actionName: authority.action_name }
    : routeIdentity);
});

export default router;
