#!/usr/bin/env node
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');
const ts = require('../../frontend/apps/web/node_modules/typescript');

const ROOT = path.resolve(__dirname, '..', '..');
const APP_DIR = path.join(ROOT, 'frontend/apps/web/src/app');
const VUE = require(path.join(ROOT, 'frontend/apps/web/node_modules/vue'));
const cache = new Map();
let assertionCount = 0;

function loadTs(moduleName, importerDir = APP_DIR) {
  const unresolved = path.resolve(importerDir, moduleName);
  const sourcePath = unresolved.endsWith('.ts') ? unresolved : `${unresolved}.ts`;
  if (cache.has(sourcePath)) return cache.get(sourcePath).exports;
  const source = fs.readFileSync(sourcePath, 'utf8');
  const output = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText;
  const module = { exports: {} };
  cache.set(sourcePath, module);
  const localRequire = (request) => {
    // The form adapter re-exports the route adapter, whose browser bootstrap is
    // outside this pure identity test. Fail if the tested path invokes it.
    if (request === './pageIdentityRoute') {
      return { resolveRoutePageIdentity: () => { throw new Error('unexpected route resolution'); } };
    }
    if (sourcePath.endsWith('/pageIdentityRoute.ts')) {
      if (request === './menu') {
        return {
          findActionMeta: () => null,
          findActionMetaByMenu: () => null,
          findMenuNode: () => null,
        };
      }
      if (request === './resolvers/sceneRegistry') return { getSceneByKey: () => null };
    }
    if (request.startsWith('.')) return loadTs(request, path.dirname(sourcePath));
    if (request === 'vue') return VUE;
    if (request === 'vue-router') return require(path.join(ROOT, 'frontend/apps/web/node_modules/vue-router'));
    if (!request.startsWith('@')) return require(request);
    throw new Error(`unsupported lifecycle smoke import: ${request}`);
  };
  vm.runInNewContext(`(function(require,module,exports){${output}\n})`, { URLSearchParams }, { filename: sourcePath })(localRequire, module, module.exports);
  return module.exports;
}

function equal(actual, expected, label) {
  assertionCount += 1;
  const stable = (value) => {
    if (Array.isArray(value)) return value.map(stable);
    if (!value || typeof value !== 'object') return value;
    return Object.keys(value).sort().reduce((out, key) => {
      out[key] = stable(value[key]);
      return out;
    }, {});
  };
  if (JSON.stringify(stable(actual)) !== JSON.stringify(stable(expected))) {
    throw new Error(`${label}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`);
  }
}

function verifyCollectionContextNavigation() {
  const { collectionRouteAfterContextChange, holdRouteForContextNavigation, routeContextNavigationPending, routeRequiresScopeExit } =
    loadTs('./routeContextNavigation');
  const collection = {
    name: 'page', path: '/p/list', hash: '#records',
    query: {
      search: 'active', list_limit: '50', list_offset: '150', group_by: 'state', group_page: 'state%3Aopen:6',
      group_offset: '2', group_collapsed: 'old', group_fp: 'old', group_wid: 'old', group_wdg: 'old', group_wik: 'old',
      company_id: '9', permission: 'admin', focus_step: '2', open_list_search: '1', unknown_parameter: 'drop',
    },
  };
  equal(collectionRouteAfterContextChange(collection), {
    path: '/p/list', query: { search: 'active', list_limit: '50', group_by: 'state' }, hash: '#records', force: true,
  }, 'context change resets record-relative pagination while preserving query scope and fragment');
  equal(collectionRouteAfterContextChange({ ...collection, query: { record_id: '41' } }), undefined,
    'context pagination reset does not replace a record route');
  equal(collectionRouteAfterContextChange({ ...collection, query: { render_profile: 'create' } }), undefined,
    'context pagination reset does not replace a create draft route');
  equal(routeRequiresScopeExit(collection), false, 'collection stays open on company change');
  for (const query of [{ record_id: '41' }, { render_profile: 'create' }, { render_profile: 'edit' },
    { render_profile: 'readonly' }, { view_mode: 'form' }]) {
    equal(routeRequiresScopeExit({ ...collection, query }), true, 'form leaves before company or operation scope changes');
  }
  const first = holdRouteForContextNavigation();
  const second = holdRouteForContextNavigation();
  first();
  equal(routeContextNavigationPending.value, true, 'superseded context work cannot release a newer route barrier');
  second();
  equal(routeContextNavigationPending.value, false, 'the current context transaction releases the route barrier');

  const { nextRouteAuthorityRecordContext } = loadTs('routeAuthority');
  const current = {
    selected: { id: 501 }, company_id: 1, operation_strategy: 'build',
    request_context: { project_id: 501 }, clear_request_context: { company_id: 1 },
    options: [{ id: 502, company_id: 1, operation_strategy: 'build', request_context: { project_id: 502 } }],
  };
  const target = { selected: { id: 502 }, company_id: 1, operation_strategy: 'build' };
  equal(nextRouteAuthorityRecordContext(current, target)?.request_context, { project_id: 502 },
    'older activity uses the request context of the matching declared option');
  equal(nextRouteAuthorityRecordContext(current, { ...target, request_context: { project_id: 502, scope: 'approved' } })?.request_context,
    { project_id: 502, scope: 'approved' }, 'current activity uses its saved request context');
  equal(nextRouteAuthorityRecordContext(current, { ...target, selected: { id: 503 } }), undefined,
    'a missing activity context never inherits the previous record request');
  equal(nextRouteAuthorityRecordContext(current, { ...target, selected: null })?.request_context, { company_id: 1 },
    'an unselected activity uses the declared clear request context');
}

async function verifyContractViewReturn() {
  const pageSource = fs.readFileSync(path.join(APP_DIR, '../pages/ContractPageRoute.vue'), 'utf8');
  const script = pageSource.match(/<script setup lang="ts">([\s\S]*?)<\/script>/)?.[1] || '';
  const source = ts.createSourceFile('ContractPageRoute.ts', script, ts.ScriptTarget.ESNext, true);
  const observer = source.statements.find((statement) =>
    ts.isExpressionStatement(statement) && ts.isCallExpression(statement.expression)
    && statement.expression.expression.getText(source) === 'watch',
  );
  if (!observer) throw new Error('Scene view observer is missing');
  const pageIdentity = VUE.ref({ key: 'tree' });
  const loadedIdentity = VUE.ref('tree');
  const bootstrap = VUE.ref({ viewType: 'tree' });
  const loadedViews = [];
  let releasedReads = 0;
  const stop = vm.runInNewContext(observer.getText(source), {
    watch: VUE.watch,
    pageIdentity,
    loadedIdentity,
    bootstrap,
    reload: () => {
      loadedViews.push(pageIdentity.value.key);
      bootstrap.value = null;
    },
    releasePendingRead: () => { releasedReads += 1; },
  });
  equal(loadedViews, [], 'an already-renderable matching view reuses the issued bootstrap');
  pageIdentity.value = { key: 'kanban' };
  await VUE.nextTick();
  pageIdentity.value = { key: 'tree' };
  await VUE.nextTick();
  equal(loadedViews, ['kanban', 'tree'], 'returning while a view is pending reloads the original bootstrap');
  pageIdentity.value = null;
  await VUE.nextTick();
  equal(releasedReads, 1, 'losing the Scene identity releases the pending read');
  equal(loadedViews, ['kanban', 'tree'], 'losing the Scene identity cannot issue another read');
  stop();
}

async function verifyNavigationPublication() {
  const { createMemoryHistory, createRouter, isNavigationFailure, NavigationFailureType } =
    require(path.join(ROOT, 'frontend/apps/web/node_modules/vue-router'));
  const routerSource = fs.readFileSync(path.join(APP_DIR, '../router/index.ts'), 'utf8');
  const shellSource = fs.readFileSync(path.join(APP_DIR, '../App.vue'), 'utf8');
  equal(shellSource.includes('activityCacheKey(slotRoute)'), false, 'the shell shares a computed cache key between branches');
  equal(shellSource.includes('const activityCacheKey = computed('), true, 'the cache key is reactive to route and session state');

  const source = ts.createSourceFile('router.ts', routerSource, ts.ScriptTarget.ESNext, true);
  const registration = source.statements.find((statement) =>
    ts.isExpressionStatement(statement)
    && ts.isCallExpression(statement.expression)
    && statement.expression.expression.getText(source) === 'router.afterEach',
  );
  if (!registration) throw new Error('router publication hook is missing');
  const callback = registration.expression.arguments[0].getText(source);
  const router = createRouter({
    history: createMemoryHistory(),
    routes: ['initial', 'slow', 'fast', 'blocked'].map((name) => ({ path: `/${name}`, name, component: {} })),
  });
  const published = [];
  vm.runInNewContext(`router.afterEach(${callback})`, {
    router,
    useSessionStore: () => ({
      menuTree: [],
      pageContracts: {},
      setActionMeta: (meta) => published.push(`action:${meta.path}`),
    }),
    resolvePageRouteActionMeta: (route) => ({ path: route.path }),
    resolveRoutePageIdentity: () => ({}),
    shouldDeferActivityPageTitle: () => false,
    registerRouteActivity: (route, { actionMeta }) => published.push(`activity:${route.path}:${actionMeta.path}`),
    beginPageIdentity: (route) => published.push(`identity:${route}`),
  });

  let releaseSlow;
  let enterSlow;
  const slowGate = new Promise((resolve) => { releaseSlow = resolve; });
  const slowStarted = new Promise((resolve) => { enterSlow = resolve; });
  router.beforeEach((to) => {
    if (to.name === 'blocked') return false;
    if (to.name === 'slow') {
      enterSlow();
      return slowGate;
    }
  });

  await router.push('/initial');
  const slow = router.push('/slow');
  await slowStarted;
  await router.push('/fast');
  releaseSlow();
  equal(isNavigationFailure(await slow, NavigationFailureType.cancelled), true, 'earlier navigation is cancelled');
  equal(isNavigationFailure(await router.push('/blocked'), NavigationFailureType.aborted), true, 'a rejected route is aborted');
  equal(isNavigationFailure(await router.push('/fast'), NavigationFailureType.duplicated), true, 'the active route is a duplicate');
  equal(router.currentRoute.value.fullPath, '/fast', 'the successful destination remains the current route');
  equal(published, ['action:/initial', 'activity:/initial:/initial', 'identity:/initial', 'action:/fast', 'activity:/fast:/fast', 'identity:/fast'],
    'only successful navigation publishes action metadata, activity and page identity in order');
}

async function verifyActivityTargetScope() {
  const { routeAuthorityEntries } = loadTs('routeAuthority');
  const routerFile = path.join(APP_DIR, '../router/index.ts');
  const source = ts.createSourceFile(routerFile, fs.readFileSync(routerFile, 'utf8'), ts.ScriptTarget.ESNext, true);
  const names = new Set(['resolvePageRouteActionMeta', 'registerRouteActivity', 'resolveActivityRoute', 'buildActivityQuery',
    'resolveActivityTitle', 'routeTitle', 'routeQueryText', 'positiveInteger']);
  const declarations = source.statements.filter((statement) =>
    ts.isFunctionDeclaration(statement) && names.has(statement.name?.text),
  );
  if (declarations.length !== names.size) throw new Error('activity target projection is missing');
  const js = ts.transpileModule(declarations.map((declaration) => declaration.getText(source)).join('\n'), {
    compilerOptions: { target: ts.ScriptTarget.ES2020 },
  }).outputText;
  const registered = [];
  const session = {
    token: 'test', isReady: true, scenes: [{ key: 'declared', label: '项目资料' }],
    currentAction: { action_id: 777, menu_id: 888, model: 'previous.model' },
    routeAuthority: {
      primary_actions: [{ scene_key: 'declared', route_kind: 'PRIMARY_NAV', action_id: 41, menu_id: 31, model: 'declared.model' }],
      role_home_actions: [],
      contextual_actions: [],
      admin_actions: [],
      menu_containers: [],
      denied_actions: [{ scene_key: 'denied', route_kind: 'DENIED', action_id: 42, menu_id: 32, model: 'denied.model' }],
    },
    currentActivityRecordContextSnapshot: () => null,
    registerActivityPage: (page) => registered.push(page),
  };
  const { resolvePageRouteActionMeta, registerRouteActivity } = vm.runInNewContext(
    `${js}
({ resolvePageRouteActionMeta, registerRouteActivity })`,
    {
      useSessionStore: () => session,
      routeAuthorityEntries,
      ...loadTs('activityPageCacheIdentity'),
      ...loadTs('activityPageTitle'),
      ...loadTs('pageIdentityRoute'),
      getSceneByKey: () => null,
      ROUTE_STATE_TITLE_FALLBACKS: {},
      URLSearchParams,
    },
  );
  for (const sceneKey of ['declared', 'unbound', 'denied']) {
    const route = { name: 'page', path: `/p/${sceneKey}`, fullPath: `/p/${sceneKey}#records`, hash: '#records', params: { sceneKey }, query: {}, meta: {} };
    registerRouteActivity(route, { actionMeta: resolvePageRouteActionMeta(route, session), settling: false });
  }
  equal(registered.map((page) => [page.scene_key, page.action_id, page.menu_id, page.model]), [
    ['declared', 41, 31, 'declared.model'],
    ['unbound', null, null, null],
    ['denied', null, null, null],
  ], 'activity targets come only from the current Scene projection');
  equal(registered[0].route, '/p/declared#records', 'activity registration persists the route fragment');
  equal(registered[0].title, '项目资料', 'dynamic page keeps its runtime scene title');

  const { createMemoryHistory, createRouter } = require(path.join(ROOT, 'frontend/apps/web/node_modules/vue-router'));
  const sceneKey = 'my_approval.workspace';
  const entry = { scene_key: sceneKey, route: '/s/my_approval.workspace', label: '我的审批' };
  session.scenarioSurface = { centers: [{ entries: [], scenarios: [{ entries: [entry] }] }] };
  const routerSetup = source.statements.filter(ts.isVariableStatement)
    .flatMap(statement => statement.declarationList.declarations)
    .find(declaration => declaration.name.getText(source) === 'router');
  const sceneRoute = routerSetup.initializer.arguments[0].properties
    .find(property => property.name.getText(source) === 'routes').initializer.elements
    .find(row => row.getText(source).includes(entry.route));
  const routes = [
    { ...vm.runInNewContext('(' + sceneRoute.getText(source) + ')'), component: {} },
    { path: '/s/other', name: 'scene-other', meta: { sceneKey: 'other' }, component: {} },
    { path: '/p/:sceneKey', name: 'page', component: {} },
  ];
  const router = createRouter({ history: createMemoryHistory(), routes });
  session.scenes.push({ code: 'other', label: '其他事项' });
  registered.length = 0;
  router.afterEach((to, _from, failure) => {
    if (!failure) registerRouteActivity(to, { actionMeta: null, settling: false });
  });
  await router.push(entry.route);
  await router.push('/s/other');
  const returned = new Promise(resolve => {
    const unsubscribe = router.afterEach(() => { unsubscribe(); resolve(); });
  });
  router.back();
  await returned;
  await router.push('/p/my_approval.workspace?activity_scope=other&activity_title=wrong');
  equal(registered.map(page => page.title), ['我的审批', '其他事项', '我的审批', '我的审批'],
    'named scene uses the published entry on open, tab switch, return and alias');
  equal(registered[0].key, registered[2].key, 'return keeps the activity identity');
  equal(registered[0].key, registered[3].key, 'alias keeps the activity identity');
  entry.label = '审批办理';
  const refreshed = createRouter({ history: createMemoryHistory(), routes });
  await refreshed.push(registered[0].route);
  registerRouteActivity(refreshed.currentRoute.value, { actionMeta: null, settling: false });
  equal(registered.at(-1).title, '审批办理', 'refresh reads the current authorized label');
  session.scenarioSurface.centers = [{ entries: [
    { ...entry, scene_key: 'unrelated', label: '其他入口' },
    { ...entry, scene_key: '', label: '中心直达' },
  ], scenarios: [] }];
  registerRouteActivity(router.resolve('/p/my_approval.workspace'), { actionMeta: null, settling: false });
  equal(registered.at(-1).title, '中心直达', 'alias matches a direct entry by canonical path without borrowing another scene');
  session.scenarioSurface.centers = [];
  registerRouteActivity(router.resolve(entry.route), { actionMeta: null, settling: false });
  equal(registered.at(-1).title, '业务场景', 'an absent entry cannot reuse the previous label or a technical key');
  registerRouteActivity(router.resolve('/p/declared?activity_scope=record&activity_title=Scoped'), { actionMeta: null, settling: false });
  equal(registered.at(-1).title, 'Scoped', 'scoped dynamic pages retain their explicit title');
}

async function verifyActivityTransition() {
  const { createMemoryHistory, createRouter } = require(path.join(ROOT, 'frontend/apps/web/node_modules/vue-router'));
  const shell = fs.readFileSync(path.join(APP_DIR, '../layouts/AppShell.vue'), 'utf8');
  const script = shell.match(/<script setup lang="ts">([\s\S]*?)<\/script>/)?.[1];
  const source = ts.createSourceFile('AppShell.ts', script || '', ts.ScriptTarget.ESNext, true);
  const names = new Set(['pushActivityRoute', 'navigateToActivityPage', 'activateActivityPage', 'closeActivityPage']);
  const functions = source.statements.filter((node) => ts.isFunctionDeclaration(node) && names.has(node.name?.text));
  if (functions.length !== names.size) throw new Error('activity transition functions are missing');
  const js = ts.transpileModule(functions.map((fn) => fn.getText(source)).join('\n'), {
    compilerOptions: { target: ts.ScriptTarget.ES2020 },
  }).outputText;
  const router = createRouter({
    history: createMemoryHistory(),
    routes: ['source', 'next'].map((name) => ({ path: `/${name}`, name, component: {} })),
  });
  let blocked = true;
  router.beforeEach((to) => !(blocked && to.name === 'next'));
  await router.push('/source');
  const existing = { key: 'source', route: '/source', record_context: { selected: 1 } };
  const next = { key: 'next', route: '/next', record_context: { selected: 2 }, runtime_query: { search: 'saved' } };
  let context = existing.record_context;
  let contextEpoch = 0;
  const activeActivityPageKey = { value: existing.key };
  const session = {
    activityPages: [existing, next],
    currentActivityRecordContextSnapshot: () => context,
    applyActivityRecordContext: async (value) => {
      if (context === value) return true;
      context = value;
      contextEpoch += 1;
      return true;
    },
    markActivityPageActive: (key) => { activeActivityPageKey.value = key; },
    nextActivityPageAfterClose: () => next,
    closeActivityPage: (key) => { session.activityPages = session.activityPages.filter((page) => page.key !== key); },
  };
  const { activateActivityPage, closeActivityPage } = vm.runInNewContext(
    `let activityNavigationPending = false;
${js}
({ activateActivityPage, closeActivityPage })`,
    {
      router,
      route: { get fullPath() { return router.currentRoute.value.fullPath; } },
      session,
      activeActivityPageKey,
      currentContextEpoch: () => contextEpoch,
      isCurrentContextEpoch: (epoch) => epoch === contextEpoch,
      holdRouteForContextNavigation: loadTs('routeContextNavigation').holdRouteForContextNavigation,
      mergeActivityRuntimeRouteQuery: loadTs('activityRuntimeQuery').mergeActivityRuntimeRouteQuery,
    },
  );
  await activateActivityPage(next);
  equal(activeActivityPageKey.value, 'source', 'rejected activity switch retains selected tab');
  equal(context.selected, 1, 'rejected activity switch restores the context it changed');
  await closeActivityPage(existing);
  equal(session.activityPages.map((page) => page.key), ['source', 'next'], 'rejected successor preserves the closing tab');
  blocked = false;
  await closeActivityPage(existing);
  equal(router.currentRoute.value.fullPath, '/next?search=saved', 'successor restores its query before the old tab closes');
  equal(session.activityPages.map((page) => page.key), ['next'], 'successful successor retires the old tab');
}

async function verifyContractActivityOwner() {
  const { createMemoryHistory, createRouter } = require(path.join(ROOT, 'frontend/apps/web/node_modules/vue-router'));
  const { useOwnedPageContractActivityKey } = loadTs('contracts/v2/pageEntry');
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/p/:sceneKey', name: 'page', component: {} }],
  });
  const app = VUE.createApp({});
  app.use(router);
  const parent = VUE.ref({ activityKey: 'scene:first:all:record-context:2', actionId: 41 });
  const selected = VUE.ref(2);
  await router.push('/p/first');
  const owner = app.runWithContext(() => useOwnedPageContractActivityKey(parent, () => selected.value));
  equal(owner.value, parent.value.activityKey, 'issued scene publishes to its owned tab');
  await router.push('/p/first?search=next');
  equal(owner.value, parent.value.activityKey, 'runtime query changes retain the original activity owner');
  selected.value = 3;
  equal(owner.value, '', 'cached scene loses publication ownership after a context change');
  selected.value = 2;
  await router.push('/p/second');
  equal(owner.value, '', 'another scene cannot inherit ownership even with the same backend action');
}

async function main() {
  const { buildActionPageIdentity, buildContractFormPageIdentity } = loadTs('pageIdentityAdapters');
  const { resolveProductPageIdentity } = loadTs('pageIdentity');
  const sourceRecord = { id: 17, name: 'DOC-017', display_name: 'Document / Project / DOC-017' };
  const draft = { amount: 20, display_name: sourceRecord.display_name };
  const input = {
    action: { name: 'Document' },
    contract: { views: { form: { profile: { title_field: 'name' } } } },
    formData: draft, recordData: sourceRecord,
    isCreate: false, isEdit: false, recordMissing: false, renderError: false, status: 'ok',
  };
  const identity = (overrides = {}) => resolveProductPageIdentity(buildContractFormPageIdentity({ ...input, ...overrides }));
  equal(identity().title, 'DOC-017', 'body-omitted identity uses authorized contract data');
  const v2IdentityContract = { dataContract: { dataMeta: { recordIdentity: { source: 'native_model_rec_name', titleField: 'code' } } } };
  equal(identity({ contract: v2IdentityContract, recordData: { code: 'CODE-V2-017' } }).title,
    'CODE-V2-017', 'V2 declared non-name identity survives without legacy form profiles');
  equal(identity({ contract: v2IdentityContract, recordData: { code: 'CODE-V2-017' }, formData: { code: '' } }).title,
    'Document详情', 'cleared V2 identity is not backfilled from the source record');
  equal(identity().documentTitle.startsWith('DOC-017 - '), true, 'document title shares contract identity');
  equal(identity().breadcrumbs.slice(-1)[0].label, 'DOC-017', 'breadcrumb shares contract identity');
  equal(identity({ isEdit: true }).title, 'DOC-017', 'edit keeps body-omitted contract identity');
  equal(identity({ formData: { ...draft, name: 'DRAFT-017' } }).title, 'DRAFT-017', 'current draft identity outranks source snapshot');
  equal(identity({ formData: { ...draft, name: '' } }).title, 'Document详情', 'display_name does not backfill a cleared declared title');
  equal(identity({ recordData: { display_name: sourceRecord.display_name } }).title, 'Document详情', 'display_name alone is not a declared record identity');
  equal(identity({ recordData: { code: 'CODE-017' }, contract: { views: { form: { profile: { title_field: 'code' } } } } }).title, 'CODE-017', 'declared non-name identity remains authoritative');
  equal(identity({ formData: { name: false, display_name: sourceRecord.display_name } }).title, 'Document详情', 'false declared title does not fall back to display_name');
  equal(identity({ formData: { name: false, display_name: false }, recordData: {} }).title, 'Document详情', 'all false names preserve existing declared object identity');
  equal(identity({ formData: { name: 'false' }, recordData: {} }).title, 'false', 'literal business text false is not erased');
  equal(resolveProductPageIdentity({ kind: 'detail', actionName: 'Document', record: { name: false, display_name: false } }).title, 'Document详情', 'standalone false scalar cannot become record title');
  equal(identity({ isCreate: true }).title, '新建Document', 'create ignores prior record identity');
  equal(identity({ recordMissing: true }).title, '记录不存在', 'missing record suppresses snapshot identity');
  equal(draft, { amount: 20, display_name: sourceRecord.display_name }, 'identity does not add fields to writable draft');
  equal(sourceRecord.name, 'DOC-017', 'identity does not mutate authorized source');
  const { createPageIdentityCoordinator } = loadTs('pageIdentityCoordinator');
  const coordinator = createPageIdentityCoordinator();

  equal(coordinator.begin('/a/1', { kind: 'list', actionName: '付款申请' }).title, '付款申请', 'list route begins identity');
  equal(coordinator.begin('/r/payment.request/1', { kind: 'detail', actionName: '付款申请', state: 'loading' }).title, '付款申请 · 加载中', 'direct detail refresh loading identity');
  equal(coordinator.publish('/r/payment.request/1', { kind: 'detail', actionName: '付款申请', recordDisplayName: 'FE-A-PR-001' }).title, 'FE-A-PR-001', 'async detail publication');
  equal(coordinator.publish('/r/payment.request/1', { kind: 'edit', actionName: '付款申请', recordDisplayName: 'FE-A-PR-001' }).title, 'FE-A-PR-001', 'detail to edit keeps stable record identity');
  equal(coordinator.begin('/r/payment.request/2', { kind: 'detail', actionName: '付款申请', state: 'loading' }).title, '付款申请 · 加载中', 'fast record switch begins clean identity');
  equal(coordinator.publish('/r/payment.request/1', { kind: 'detail', recordDisplayName: 'STALE-PR-001' }), null, 'stale record publication rejected');
  equal(coordinator.publish('/r/payment.request/2', { kind: 'detail', recordDisplayName: 'FE-A-PR-002' }).title, 'FE-A-PR-002', 'active record publication accepted');
  equal(coordinator.begin('/company-b/a/1', { kind: 'list', actionName: '付款申请' }).title, '付款申请', 'company switch begins route identity');
  equal(coordinator.publish('/r/payment.request/2', { kind: 'detail', recordDisplayName: 'FE-A-PR-002' }), null, 'company switch rejects old record publication');
  equal(coordinator.begin('/project-member', { fallbackTitle: '角色首页' }).title, '角色首页', 'role switch replaces finance identity');
  equal(coordinator.clear().title, '工作台', 'logout clears business identity');
  equal(coordinator.currentKey(), '', 'logout clears active route key');

  const { resolveRoutePageIdentity } = loadTs('pageIdentityRoute');
  const routeIdentity = (name, pageContracts = {}) => resolveRoutePageIdentity({
    name,
    params: {},
    query: {},
    meta: {},
  }, [], pageContracts);
  const pageContracts = {
    home: { texts: { title: 'Declared Home' } },
    business_config: { texts: { title: 'Declared Business Config' } },
    workbench: { page_orchestration: { page: { title: 'Declared Recovery' } } },
  };
  equal(routeIdentity('home', pageContracts).fallbackTitle, 'Declared Home', 'home title comes from the page contract');
  equal(routeIdentity('business-config', pageContracts).fallbackTitle, 'Declared Business Config', 'admin title comes from the page contract');
  equal(routeIdentity('workbench', pageContracts).fallbackTitle, 'Declared Recovery', 'workbench falls back to its declared orchestration title');
  let missingTitle = '';
  try {
    routeIdentity('release-operator', pageContracts);
  } catch (error) {
    missingTitle = error.name;
  }
  equal(missingTitle, 'ContractGapError', 'missing page contract title stops instead of using a frontend title');
  equal(
    resolveProductPageIdentity(buildActionPageIdentity({
      action: {},
      legacyTitle: 'Legacy frontend title',
      status: 'ok',
    })).title,
    '业务列表',
    'legacy action title input cannot become page identity',
  );

  const { beginPageIdentity, clearPageIdentity, publishPageIdentity, usePageIdentityRuntime } = loadTs('pageIdentityRuntime');
  const { usePublishedPageIdentity } = loadTs('usePublishedPageIdentity');
  const routeKey = VUE.ref('/a/payment-request');
  const active = VUE.ref(true);
  const pageInput = VUE.ref({
    kind: 'list',
    actionName: '付款申请',
    breadcrumbs: [{ label: '资金管理', to: '/m/1' }],
  });
  beginPageIdentity(routeKey.value, { fallbackTitle: 'loading' });
  const publishedTabTitles = [];
  const composedIdentity = usePublishedPageIdentity(VUE.computed(() => pageInput.value), {
    routeKey: () => routeKey.value,
    active: () => active.value,
    onTitle: (title) => publishedTabTitles.push(title),
    immediate: true,
  });
  const runtimeIdentity = usePageIdentityRuntime();
  await VUE.nextTick();
  equal(
    {
      title: runtimeIdentity.identity.value.title,
      documentTitle: runtimeIdentity.identity.value.documentTitle,
      breadcrumbs: runtimeIdentity.identity.value.breadcrumbs,
      source: runtimeIdentity.identity.value.source,
    },
    {
      title: composedIdentity.value.title,
      documentTitle: composedIdentity.value.documentTitle,
      breadcrumbs: composedIdentity.value.breadcrumbs,
      source: composedIdentity.value.source,
    },
    'composable list publication preserves the resolved global identity',
  );
  equal(runtimeIdentity.identity.value.title, '付款申请', 'composable list publication does not fall back to workbench');

  pageInput.value = {
    kind: 'detail',
    actionName: '付款申请',
    recordDisplayName: '付款申请示例',
    breadcrumbs: [
      { label: '资金管理', to: '/m/1' },
      { label: '付款申请', to: '/a/payment-request' },
    ],
  };
  await VUE.nextTick();
  equal(runtimeIdentity.identity.value.title, '付款申请示例', 'reactive detail identity refreshes through the composable');
  equal(
    runtimeIdentity.identity.value.breadcrumbs,
    composedIdentity.value.breadcrumbs,
    'reactive detail breadcrumbs refresh through the composable',
  );
  equal(runtimeIdentity.identity.value.source, composedIdentity.value.source, 'detail publication preserves identity source');

  const countBeforeRejection = publishedTabTitles.length;
  beginPageIdentity('/unrelated-route', { fallbackTitle: '其他页面' });
  pageInput.value = { kind: 'detail', recordDisplayName: '无发布权限的旧页面' };
  await VUE.nextTick();
  equal(runtimeIdentity.identity.value.title, '其他页面', 'unowned page cannot replace current identity');
  equal(publishedTabTitles.length, countBeforeRejection, 'rejected identity does not publish an activity title');
  const queryRoute = `${routeKey.value}?filter=open`;
  beginPageIdentity(queryRoute, { fallbackTitle: '查询切换' });
  routeKey.value = queryRoute;
  await VUE.nextTick();
  equal(runtimeIdentity.identity.value.title, '无发布权限的旧页面', 'revalidated route key republishes its owned identity without a data change');
  equal(publishedTabTitles.at(-1), runtimeIdentity.identity.value.title, 'activity title follows only accepted identity');

  const retainedTitle = runtimeIdentity.identity.value.title;
  active.value = false;
  pageInput.value = {
    kind: 'detail',
    actionName: '付款申请',
    recordDisplayName: '失活期间不应发布',
  };
  await VUE.nextTick();
  equal(runtimeIdentity.identity.value.title, retainedTitle, 'inactive composable does not publish');
  active.value = true;
  await VUE.nextTick();
  equal(runtimeIdentity.identity.value.title, '失活期间不应发布', 'reactivated composable publishes the latest identity');

  routeKey.value = '/r/payment-request/2';
  beginPageIdentity(routeKey.value, { kind: 'detail', actionName: '付款申请', state: 'loading' });
  pageInput.value = {
    kind: 'detail',
    actionName: '付款申请',
    recordDisplayName: 'FE-A-PR-002',
  };
  await VUE.nextTick();
  equal(runtimeIdentity.identity.value.title, 'FE-A-PR-002', 'route switch publishes the new active identity');
  const currentIdentity = runtimeIdentity.identity.value;
  equal(
    publishPageIdentity('/a/payment-request', { kind: 'detail', actionName: '付款申请', recordDisplayName: 'STALE' }),
    false,
    'old route publication is rejected after a route switch',
  );
  equal(runtimeIdentity.identity.value, currentIdentity, 'rejected old route publication leaves global identity unchanged');
  clearPageIdentity();

  await verifyNavigationPublication();
  await verifyActivityTargetScope();
  await verifyActivityTransition();
  await verifyContractActivityOwner();
  verifyCollectionContextNavigation();
  await verifyContractViewReturn();

  console.log(`[frontend_page_identity_lifecycle_smoke] PASS assertions=${assertionCount}`);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
