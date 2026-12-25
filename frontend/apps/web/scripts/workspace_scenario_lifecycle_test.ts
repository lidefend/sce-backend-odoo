/* eslint-disable vue/one-component-per-file -- lifecycle probes intentionally compose multiple inline test components */
import assert from 'node:assert/strict';
import type { EnterpriseInitializationCatalog } from '../src/composables/useEnterpriseReadiness.ts';
import './browser_globals_shim.ts';
import './scenario_surface_parser_test.ts';
import { resolveActivityCacheKey } from '../src/app/activityPageCacheIdentity';
import { parseScenarioSurface } from '../src/app/scenarioSurface';
import { createPinia, setActivePinia } from 'pinia';
import {
  KeepAlive,
  createApp,
  createRenderer,
  computed,
  defineComponent,
  effectScope,
  h,
  nextTick,
  onActivated,
  onDeactivated,
  ref,
  watch,
} from 'vue';
import { routerKey } from 'vue-router';

setActivePinia(createPinia());
const { useSessionStore } = await import('../src/stores/session.ts');
const { beginContextTransition } = await import('../src/app/contextEpoch.ts');
const session = useSessionStore();
session.setToken('workspace-lifecycle-test-token');
session.sessionDb = 'sc_dev_demo';
session.initStatus = 'ready';

type Pending = { intent: string; params: Record<string, unknown>; settle: (data: unknown) => void; fail: (error: Error) => void };
const pending: Pending[] = [];
// Deliberately allow responses after abort: the store must also reject stale
// completions when transport cancellation arrives too late.
globalThis.fetch = ((_url: unknown, init: { body?: string }) => new Promise((resolve, reject) => {
  pending.push({
    intent: JSON.parse(String(init.body)).intent,
    params: JSON.parse(String(init.body)).params,
    settle: data => resolve(new Response(JSON.stringify({ ok: true, data, meta: {} }), {
      status: 200, headers: { 'content-type': 'application/json' },
    })),
    fail: reject,
  });
})) as typeof fetch;

function projection(key: string) {
  return { contract_version: 'workspace_scenario_projection.v3', rows: [{
    scene_key: key, name: key, product_released: true, effective_enabled: true,
    role_assigned: true, workspace_candidate: true,
  }], workspace_candidate_count: 1 };
}
async function nextRequest(start: () => Promise<unknown>) {
  const count = pending.length;
  const result = start();
  await Promise.resolve();
  assert.equal(pending.length, count + 1, 'must actually issue the request under test');
  return { result, request: pending[count] };
}
const load = () => nextRequest(() => session.loadWorkspaceScenarioProjection());
const startupResponse = () => ({
  product_version: '17.0.0',
  source_revision: 'a'.repeat(40),
  user: { id: 1, name: 'Startup test user' },
  capabilities: [],
  capability_groups: [],
  contract_mode: 'user',
  default_route: { scene_key: 'workspace.home', route: '/', reason: 'test' },
  dictionary_data_meta: {},
  edition_runtime: {},
  ext_facts: {},
  feature_flags: {},
  init_meta: {},
  intents: ['system.init'],
  nav_meta: {},
  page_contracts: {},
  role_surface: { role_code: '' },
  role_surface_map: {},
  role_surface_provider_meta: {},
  scene_action_surface_strategy: {},
  scene_channel: 'stable',
  scene_contract_ref: 'stable/LATEST.json',
  scene_ready_contract: {},
  scenes: [],
  version: {
    contract_version: '2.0.0',
    schema_version: '1.0.0',
    scene_version: 'v1',
  },
  workspace_home_ref: { loaded: false },
  record_context: {
    contract_version: '1.0.0',
    enabled: true,
    company_id: 7,
    company_name: 'Startup test company',
    selected: null,
    options: [],
  },
  navigation: {
    contract_version: '2.0.0',
    schema_version: '2.0.0',
    source: 'system_init.navigation',
    nav: [],
    integrity: {
      visible_action_count: 0,
      authorized_action_count: 0,
      missing_authority_count: 0,
    },
    route_authority: {
      contract_version: '2.0.0',
      schema_version: '2.0.0',
      source: 'delivery_engine.route_authority',
      principal_scope: { user_id: 1, company_id: 7, role_code: '' },
      primary_actions: [],
      role_home_actions: [],
      contextual_actions: [],
      admin_actions: [],
      denied_actions: [],
      menu_containers: [],
    },
  },
});

// A response that passes HTTP but fails contract decoding is still a failed
// initialization transaction and must expose a retry path.
const malformedStartup = await nextRequest(() => session.loadAppInit({ force: true }));
const malformedData = startupResponse();
delete (malformedData as Record<string, unknown>).capabilities;
malformedStartup.request.settle(malformedData);
await assert.rejects(malformedStartup.result, /system\.init 缺少顶层字段 capabilities/);
assert.equal(session.initStatus, 'error');
assert.match(session.initError || '', /system\.init 缺少顶层字段 capabilities/);
assert.equal(session.isReady, false);

const recoveredStartup = await nextRequest(() => session.loadAppInit({ force: true }));
recoveredStartup.request.settle(startupResponse());
await recoveredStartup.result;
assert.equal(session.initStatus, 'ready');
assert.equal(session.initError, null);
assert.equal(session.isReady, true);

// A valid envelope containing an invalid nested page contract must fail before
// the decoded page map is published to the session consumer.
const invalidNestedStartup = await nextRequest(() => session.loadAppInit({ force: true }));
const invalidNestedData = startupResponse();
(invalidNestedData as Record<string, unknown>).page_contracts = {
  pages: {
    home: {
      page_orchestration: {
        contract_version: '9.9.9',
        schema_version: '9.9.9',
      },
    },
  },
};
invalidNestedStartup.request.settle(invalidNestedData);
await assert.rejects(invalidNestedStartup.result, /page_orchestration/);
assert.equal(session.initStatus, 'error');
assert.equal(session.isReady, false);
assert.deepEqual(session.pageContracts, {});

// A superseded initialization cannot publish failure over the ready result
// that belongs to the newer context.
const staleStartup = await nextRequest(() => session.loadAppInit({ force: true }));
beginContextTransition();
const currentStartup = await nextRequest(() => session.loadAppInit({ force: true }));
currentStartup.request.settle(startupResponse());
await currentStartup.result;
assert.equal(session.initStatus, 'ready');
staleStartup.request.fail(new Error('stale bootstrap failed'));
await staleStartup.result;
assert.equal(session.initStatus, 'ready');
assert.equal(session.initError, null);
assert.equal(session.isReady, true);
console.log('[startup_transaction_test] PASS cases=4 store=actual transport=controlled');

// A committed create retires only after navigation has moved KeepAlive to the
// saved record. Retiring the old identity must not deactivate the new instance.
session.registerActivityPage({
  key: 'record:x.document:66',
  route: '/f/x.document/66',
  kind: 'record_form',
  model: 'x.document',
  record_id: '66',
  record_context: session.currentActivityRecordContextSnapshot(),
  dirty: true,
});
session.registerActivityPage({
  key: 'new:x.document:page:create-1',
  route: '/f/x.document/new?activity_page_id=create-1',
  kind: 'record_form',
  model: 'x.document',
  record_id: 'new',
  record_context: session.currentActivityRecordContextSnapshot(),
});
const lifecycleEvents: string[] = [];
const cacheKeyEvents: string[] = [];
const activeRoute = ref({
  name: 'model-form',
  params: { model: 'x.document', id: 'new' },
  query: { activity_page_id: 'create-1' },
  meta: {},
  fullPath: '/f/x.document/new?activity_page_id=create-1',
});
const activeRouteIdentity = () => ({
  routeName: activeRoute.value.name,
  params: activeRoute.value.params,
  query: activeRoute.value.query,
  meta: activeRoute.value.meta,
  selectedRecordId: session.recordContext?.selected?.id,
});
type HostNode = { children: HostNode[]; parent: HostNode | null; text?: string; type?: string };
const hostNode = (type?: string): HostNode => ({ children: [], parent: null, type });
const renderer = createRenderer<HostNode, HostNode>({
  patchProp: () => {},
  insert(child, parent, anchor) {
    child.parent = parent;
    const index = anchor ? parent.children.indexOf(anchor) : -1;
    if (index >= 0) parent.children.splice(index, 0, child);
    else parent.children.push(child);
  },
  remove(child) {
    if (!child.parent) return;
    const index = child.parent.children.indexOf(child);
    if (index >= 0) child.parent.children.splice(index, 1);
    child.parent = null;
  },
  createElement: type => hostNode(type),
  createText: text => ({ ...hostNode('text'), text }),
  createComment: text => ({ ...hostNode('comment'), text }),
  setText: (node, text) => { node.text = text; },
  setElementText: (node, text) => { node.text = text; },
  parentNode: node => node.parent,
  nextSibling(node) {
    if (!node.parent) return null;
    return node.parent.children[node.parent.children.indexOf(node) + 1] || null;
  },
  querySelector: () => null,
  setScopeId: () => {},
  cloneNode: node => ({ ...node, children: [...node.children], parent: null }),
  insertStaticContent: () => {
    const node = hostNode('static');
    return [node, node];
  },
});
const FormProbe = defineComponent({
  setup() {
    onActivated(() => lifecycleEvents.push('activate'));
    onDeactivated(() => lifecycleEvents.push('deactivate'));
    return () => h('div');
  },
});
const ActivityHost = defineComponent({
  setup() {
    const cacheKey = computed(() => resolveActivityCacheKey(
      activeRouteIdentity(),
      session.activityPageCacheEpochs,
      session.user?.id,
    ));
    watch(cacheKey, value => cacheKeyEvents.push(value), { immediate: true });
    return () => {
      const key = cacheKey.value;
      return h(KeepAlive, { max: 6 }, {
        default: () => h(FormProbe, { key }),
      });
    };
  },
});
const activityApp = renderer.createApp(ActivityHost);
activityApp.mount(hostNode('root'));
await nextTick();
assert.deepEqual(lifecycleEvents, ['activate']);
const createCacheKey = resolveActivityCacheKey(activeRouteIdentity(), session.activityPageCacheEpochs, session.user?.id);
session.registerActivityPage({
  key: 'record:x.document:88',
  route: '/f/x.document/88',
  kind: 'record_form',
  model: 'x.document',
  record_id: '88',
  record_context: session.currentActivityRecordContextSnapshot(),
});
activeRoute.value = {
  name: 'model-form',
  params: { model: 'x.document', id: '88' },
  query: {},
  meta: {},
  fullPath: '/f/x.document/88',
};
assert.notEqual(resolveActivityCacheKey(activeRouteIdentity(), session.activityPageCacheEpochs, session.user?.id), createCacheKey);
await nextTick();
await nextTick();
assert.equal(cacheKeyEvents.length, 2);
assert.notEqual(cacheKeyEvents[0], cacheKeyEvents[1]);
assert.deepEqual(lifecycleEvents, ['activate', 'deactivate', 'activate']);
assert.equal(session.completeCreatedActivityPage('new:x.document:page:create-1'), true);
await nextTick();
assert.deepEqual(lifecycleEvents, ['activate', 'deactivate', 'activate'], 'old-page retirement cannot deactivate the saved instance');
assert.equal(session.activityPages.some(page => page.key === 'new:x.document:page:create-1'), false);
assert.equal(session.activityPages.find(page => page.key === 'record:x.document:66')?.dirty, true);
assert.equal(session.activeActivityPageKey, 'record:x.document:88');
assert.equal(session.activityPageCacheEpochs['new:x.document:page:create-1'], 1);
activityApp.unmount();
console.log('[created_activity_keepalive_test] PASS cases=6 store=actual keepalive=actual');

// Concurrent forced bootstraps queue behind the actual successor. They must not
// let the later waiter snapshot the activity list the earlier waiter cleared.
session.registerActivityPage({
  key: 'record:x.document:77',
  route: '/f/x.document/77',
  kind: 'record_form',
  model: 'x.document',
  record_id: '77',
  record_context: session.currentActivityRecordContextSnapshot(),
});
const queuedFirst = await nextRequest(() => session.loadAppInit({ force: true }));
const pendingCount = pending.length;
const queuedSecond = session.loadAppInit({ force: true });
const queuedThird = session.loadAppInit({ force: true });
await Promise.resolve();
assert.equal(pending.length, pendingCount, 'queued forced refreshes wait for the first transaction');
queuedFirst.request.settle(startupResponse());
await queuedFirst.result;
await new Promise(resolve => setTimeout(resolve, 0));
assert.equal(pending.length, pendingCount + 1, 'the second refresh starts after the first');
pending.at(-1)!.settle(startupResponse());
await queuedSecond;
await new Promise(resolve => setTimeout(resolve, 0));
assert.equal(pending.length, pendingCount + 2, 'the third refresh waits for the second instead of racing it');
pending.at(-1)!.settle(startupResponse());
await queuedThird;
assert.equal(session.activityPages.some(page => page.key === 'record:x.document:77'), true);
assert.equal(session.activeActivityPageKey, 'record:x.document:77');
console.log('[queued_forced_bootstrap_retention_test] PASS cases=3 store=actual transport=controlled');

// A successful read consumes the server result without changing its decisions.
const initial = await load();
initial.request.settle(projection('initial'));
await initial.result;
assert.equal(session.workspaceScenarioProjection?.rows[0].scene_key, 'initial');

// Refresh failure must not leave the previous projection in the store.
const failing = await load();
assert.equal(session.workspaceScenarioProjection, null);
const rejected = assert.rejects(failing.result, /network unavailable/);
failing.request.fail(new Error('network unavailable'));
await rejected;
assert.equal(session.workspaceScenarioProjection, null);

// In one context, the newest request wins even when responses arrive reversed.
const older = await load();
const newer = await load();
newer.request.settle(projection('newer'));
await newer.result;
older.request.settle(projection('older'));
assert.equal(await older.result, null);
assert.equal(session.workspaceScenarioProjection?.rows[0].scene_key, 'newer');

// A company/context transition invalidates even a late successful response.
const oldCompany = await load();
beginContextTransition();
oldCompany.request.settle(projection('old-company'));
assert.equal(await oldCompany.result, null);
assert.equal(session.workspaceScenarioProjection, null);

// Forced bootstrap in the SAME epoch also invalidates outstanding projections.
const preBootstrap = await load();
const bootstrap = await nextRequest(() => session.loadAppInit({ force: true }));
assert.equal(session.workspaceScenarioProjection, null);
const bootstrapFailure = assert.rejects(bootstrap.result);
bootstrap.request.fail(new Error('bootstrap unavailable'));
await bootstrapFailure;
preBootstrap.request.settle(projection('pre-bootstrap'));
assert.equal(await preBootstrap.result, null);
assert.equal(session.workspaceScenarioProjection, null);

// Logout and credential replacement cannot be undone by an old response.
session.initStatus = 'ready';
const preLogout = await load();
session.clearSession();
preLogout.request.settle(projection('pre-logout'));
assert.equal(await preLogout.result, null);
assert.equal(session.workspaceScenarioProjection, null);
session.setToken('workspace-lifecycle-next-token');
session.initStatus = 'ready';
const preToken = await load();
session.setToken('workspace-lifecycle-replaced-token');
preToken.request.settle(projection('pre-token'));
assert.equal(await preToken.result, null);
assert.equal(session.workspaceScenarioProjection, null);

session.workspaceScenarioProjection = projection('before-restore');
session.restore();
assert.equal(session.workspaceScenarioProjection, null);

// Capability catalogue obeys the same session lifecycle as navigation.
const capability = (key: string) => ({ login_home: { blocks: [{
  key, label: key, required: true, available: true,
}] } });
session.initStatus = 'ready';
const oldCapability = await nextRequest(() => session.loadProductCapabilityCatalog(true));
const newCapability = await nextRequest(() => session.loadProductCapabilityCatalog(true));
newCapability.request.settle(capability('new'));
await newCapability.result;
oldCapability.request.settle(capability('old'));
assert.equal(await oldCapability.result, null);
assert.equal(session.productCapabilityCatalog?.login_home?.blocks[0].key, 'new');
const beforeCapabilityBootstrap = await nextRequest(() => session.loadProductCapabilityCatalog(true));
const capabilityBootstrap = await nextRequest(() => session.loadAppInit({ force: true }));
const capabilityBootstrapFailure = assert.rejects(capabilityBootstrap.result);
capabilityBootstrap.request.fail(new Error('catalog bootstrap unavailable'));
await capabilityBootstrapFailure;
beforeCapabilityBootstrap.request.settle(capability('before-bootstrap'));
assert.equal(await beforeCapabilityBootstrap.result, null);
assert.equal(session.productCapabilityCatalog, null);
session.initStatus = 'ready';
const beforeCapabilityToken = await nextRequest(() => session.loadProductCapabilityCatalog(true));
session.setToken('catalog-next-token');
beforeCapabilityToken.request.settle(capability('before-token'));
assert.equal(await beforeCapabilityToken.result, null);
assert.equal(session.productCapabilityCatalog, null);
const beforeCapabilityRestore = await nextRequest(() => session.loadProductCapabilityCatalog(true));
session.restore();
beforeCapabilityRestore.request.settle(capability('before-restore'));
assert.equal(await beforeCapabilityRestore.result, null);
assert.equal(session.productCapabilityCatalog, null);
console.log('[capability_catalog_lifecycle_test] PASS cases=4 store=actual transport=controlled');

// A forced bootstrap waiting for an older request must revalidate the epoch
// after waiting, before clearing the new company's already-ready navigation.
session.initStatus = 'ready';
const bootstrapInOldCompany = await nextRequest(() => session.loadAppInit({ force: true }));
const requestCountBeforeQueuedBootstrap = pending.length;
const queuedOldBootstrap = session.loadAppInit({ force: true });
beginContextTransition();
session.initStatus = 'ready';
session.menuTree = [{ id: 999, name: 'Current company', route: '/current-company' }];
bootstrapInOldCompany.request.fail(new Error('obsolete company bootstrap'));
await bootstrapInOldCompany.result;
await new Promise(resolve => setTimeout(resolve, 0));
assert.equal(pending.length, requestCountBeforeQueuedBootstrap, 'obsolete queued bootstrap must not send another request');
await queuedOldBootstrap;
assert.equal(session.initStatus, 'ready');
assert.equal(session.menuTree[0].id, 999);
console.log('[queued_bootstrap_context_test] PASS cases=1 store=actual transport=controlled');

// The actual workspace consumer must not expand shortcuts while the projection
// is unknown, failed, or invalidated. Its decisions still come from the server.
session.clearSession();
session.menuTree = [
  { id: 1, name: 'Allowed', scene_key: 'allowed', route: '/p/allowed' },
  { id: 2, name: 'Denied', scene_key: 'denied', route: '/p/denied' },
];
const { useWorkspaceHome } = await import('../src/composables/shared-surface/useWorkspaceHome.ts');
const app = createApp({});
app.provide(routerKey, { push: async () => undefined } as unknown as import('vue-router').Router);
const scope = effectScope();
const home = app.runWithContext(() => scope.run(() => useWorkspaceHome()))!;
assert.deepEqual(home.quickLinks.value, []);
session.workspaceScenarioProjection = projection('allowed');
assert.deepEqual(home.quickLinks.value.map(row => row.route), ['/p/allowed']);
session.workspaceScenarioProjection = { rows: [], workspace_candidate_count: 0 };
assert.deepEqual(home.quickLinks.value, []);
session.invalidateWorkspaceScenarioProjection();
assert.deepEqual(home.quickLinks.value, []);
// Standard business surface is authoritative even without a legacy scene row.
const nativeEntry = (id: number) => ({ menu_xmlid: `test.menu_${id}`, menu_id: id,
  action_id: id + 100, action_xmlid: `test.action_${id}`, model: 'test.model',
  view_modes: ['list'], scene_key: `business.${id}`, route: `/p/business.${id}`, label: `入口${id}`,
  intent: 'view', intent_label: '查看', configured: true });
const nativeScenario = (id: number) => ({ key: `business.${id}`, name: `业务场景${id}`, type: 'business',
  sequence: 10, entries: [nativeEntry(id)] });
session.workspaceScenarioProjection = { rows: [], workspace_candidate_count: 0 };
session.scenarioSurface = { centers: [{ key: 'business', name: '业务', sequence: 10,
  scenarios: Array.from({ length: 17 }, (_, index) => nativeScenario(index + 1)), entries: [] }] };
assert.equal(home.scenarioCandidateSceneKeys.value.length, 17);
assert.equal(home.quickLinks.value.length, 7, 'home retains existing seven-shortcut presentation limit');
assert.equal(home.quickLinks.value[0].label, '业务场景1');
assert.equal(home.quickLinks.value[0].route, nativeEntry(1).route);
// Each scenario is reachable when delivered, including later entries in the surface.
for (let id = 1; id <= 17; id += 1) {
  session.scenarioSurface.centers[0].scenarios = [nativeScenario(id)];
  assert.deepEqual(home.quickLinks.value.map(row => row.route), [nativeEntry(id).route]);
}
session.scenarioSurface = { centers: [{ key: 'business', name: '业务', sequence: 10, scenarios: [], entries: [nativeEntry(50)] }] };
assert.deepEqual(home.scenarioCandidateSceneKeys.value, []);
assert.deepEqual(home.quickLinks.value.map(row => row.route), [nativeEntry(50).route]);
// An authoritative empty surface never resurrects legacy menu entries.
session.scenarioSurface = parseScenarioSurface({ ok: true, tree: { centers: [] } });
assert.deepEqual(home.quickLinks.value, []);
session.scenarioSurface = null;
session.workspaceScenarioProjection = null;
assert.deepEqual(home.quickLinks.value, []);
console.log('[workspace_business_surface_test] PASS cases=4 consumer=actual transport=controlled');
scope.stop();
// The actual Vue watcher waits for readiness, including a same-token/company
// bootstrap. It must refill the projection that bootstrap invalidated.
session.setToken('workspace-readiness-token');
session.initStatus = 'loading';
session.workspaceScenarioProjection = projection('allowed');
const readinessScope = effectScope();
const requestCount = pending.length;
const readyHome = app.runWithContext(() => readinessScope.run(() => useWorkspaceHome()))!;
await nextTick();
assert.equal(pending.length, requestCount, 'no protected workspace reads before ready');
assert.equal(session.workspaceScenarioProjection, null);
assert.deepEqual(readyHome.quickLinks.value, []);

async function readyAndResolve() {
  const offset = pending.length;
  session.initStatus = 'ready';
  await nextTick();
  await Promise.resolve();
  const requests = pending.slice(offset);
  assert.equal(requests.filter(row => row.intent === 'workspace.scenario.projection.get').length, 1);
  const workspaceHomeRequests = requests.filter(row => (
    row.intent === 'system.init'
    && Array.isArray(row.params.with)
    && row.params.with.includes('workspace_home')
  ));
  assert.equal(workspaceHomeRequests.length, 1, 'home readiness must backfill the skipped workspace_home section');
  for (const request of requests) {
    request.settle(request.intent === 'workspace.scenario.projection.get' ? projection('allowed') : {});
  }
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.equal(session.workspaceScenarioProjection?.rows[0].scene_key, 'allowed');
  assert.deepEqual(readyHome.quickLinks.value.map(row => row.route), ['/p/allowed']);
}
await readyAndResolve();
// No token/company change: a fresh ready transition must still fetch again.
session.initStatus = 'loading';
await nextTick();
assert.equal(session.workspaceScenarioProjection, null);
assert.deepEqual(readyHome.quickLinks.value, []);
await readyAndResolve();
readinessScope.stop();

// An admitted scenario surface, including an empty one, already owns the home
// shortcuts. The fallback projection must not compete with its home requests.
for (const centers of [[], [{ key: 'business', name: '业务', sequence: 10,
  scenarios: [nativeScenario(1)], entries: [] }]]) {
  session.scenarioSurface = { centers };
  session.invalidateWorkspaceScenarioProjection();
  const nativeHomeScope = effectScope();
  const offset = pending.length;
  const nativeHome = app.runWithContext(() => nativeHomeScope.run(() => useWorkspaceHome()))!;
  await flushHome();
  const requests = pending.slice(offset);
  assert.ok(requests.some(row => row.intent === 'my.work.summary'));
  assert.ok(requests.every(row => !['workspace.scenario.projection.get', 'product.configuration.capability.catalog'].includes(row.intent)));
  assert.deepEqual(nativeHome.quickLinks.value.map(row => row.route), centers.length ? [nativeEntry(1).route] : []);
  nativeHomeScope.stop();
  for (const request of requests) request.settle({});
  await flushHome();
  assert.equal(pending.length, offset + requests.length, 'leaving home skips its queued catalogue read');
}
session.scenarioSurface = null;
// Home catalogue consumers must ignore obsolete success, failure and disposal.
session.invalidateProductCapabilityCatalog();
const catalogHomeScope = effectScope();
const homeRequestStart = pending.length;
const catalogHome = app.runWithContext(() => catalogHomeScope.run(() => useWorkspaceHome()))!;
await flushHome();
const homeRequests = pending.slice(homeRequestStart);
assert.ok(homeRequests.every(item => item.intent !== 'product.configuration.capability.catalog'));
for (const item of homeRequests) {
  item.settle(item.intent === 'workspace.scenario.projection.get' ? projection('allowed') : {});
}
await flushHome();
const oldHomeCatalog = pending.slice(homeRequestStart + homeRequests.length)
  .find(item => item.intent === 'product.configuration.capability.catalog')!;
assert.ok(oldHomeCatalog, 'home reads the secondary catalogue after its primary work settles');
assert.equal(oldHomeCatalog.params.projection, 'login_home');
assert.equal(session.productCapabilityCatalog, null, 'home results must not satisfy the full catalogue cache');
const newestHomeCatalog = await nextRequest(catalogHome.loadCatalog);
newestHomeCatalog.request.settle(capability('current-home'));
await newestHomeCatalog.result;
oldHomeCatalog.fail(new Error('obsolete catalog failure'));
await flushHome();
assert.equal(catalogHome.loginBlocks.value[0].key, 'current-home');
assert.equal(session.productCapabilityCatalog, null);
assert.ok(session.productCapabilityHomeCatalog);
assert.equal(catalogHome.catalogError.value, '');
const afterHomeCount = pending.length;
await catalogHome.loadCatalog();
assert.equal(pending.length, afterHomeCount, 'home declaration is retained for the same context');
const fullAfterHome = await nextRequest(() => session.loadProductCapabilityCatalog());
assert.equal(fullAfterHome.request.params?.projection, undefined, 'full catalogue keeps its default projection');
fullAfterHome.request.settle(capability('full-catalogue'));
await fullAfterHome.result;
assert.ok(session.productCapabilityCatalog, 'personal catalogue is loaded independently of home');

session.invalidateProductCapabilityCatalog();
const preHomeBootstrap = await nextRequest(catalogHome.loadCatalog);
session.initStatus = 'loading';
await nextTick();
preHomeBootstrap.request.settle(capability('obsolete-home'));
await preHomeBootstrap.result;
assert.deepEqual(catalogHome.loginBlocks.value, []);
assert.equal(catalogHome.catalogLoading.value, false);

session.initStatus = 'ready';
session.invalidateProductCapabilityCatalog();
await nextTick();
await flushHome();
const beforeDispose = await nextRequest(catalogHome.loadCatalog);
catalogHomeScope.stop();
beforeDispose.request.fail(new Error('disposed catalog failure'));
await beforeDispose.result;
assert.equal(catalogHome.catalogError.value, '');
// Drain requests started by the ready transition; disposed consumers stay inert.
for (const item of pending.slice(homeRequestStart)) item.settle({});
await flushHome();
assert.deepEqual(catalogHome.loginBlocks.value, []);
async function flushHome() { await new Promise(resolve => setTimeout(resolve, 0)); }
console.log('[workspace_catalog_consumer_test] PASS cases=3 consumer=actual transport=controlled');
console.log('[workspace_scenario_lifecycle_test] PASS cases=11 transport=controlled store=actual consumer=actual');

// Actual business management consumer: server-declared actions, explicit company
// scope, refresh after commit and stale transport completion rejection.
const {
  groupScenariosByCenter,
  requireScenarioCenterReadback,
  requireScenarioReadback,
  useScenarioActivation,
} = await import('../src/composables/useScenarioActivation.ts');
const validReadback = (enabled: boolean, sceneKey = 'project.management') => ({
  scene_key: sceneKey,
  stored_scene_key: `business.v1:${sceneKey}`,
  enablement_scope: 'business.v1',
  enabled,
  target_scope: {
    kind: 'enterprise_scenario_enablement',
    company_id: 1,
    company_name: 'Company 1',
    is_global_product_release: false,
    source: 'res.company + ir.config_parameter',
    target_role_scope: {
      mode: 'not_role_scoped',
      target_role_key: '',
      reason_code: 'SCENARIO_ENABLEMENT_COMPANY_SCOPED',
      meaning: 'company scoped',
    },
  },
  catalog_readback: {
    company_id: 1,
    scene_key: sceneKey,
    configured_enabled: enabled,
    effective_enabled: enabled,
    effective_business_scene_count: enabled ? 1 : 0,
  },
  readback: {
    enabled,
    company_id: 1,
    requested_scene_key: sceneKey,
    stored_scene_key: `business.v1:${sceneKey}`,
    enablement_scope: 'business.v1',
    target_state: enabled,
    source: 'ir.config_parameter',
    storage_key: `sc.scene.tenant.enablement.1.business.v1:${sceneKey}`,
    write_committed: true,
    access_granted: false,
  },
});
const disabledReadback = requireScenarioReadback(validReadback(false), {
  companyId: 1, sceneKey: 'project.management', enablementScope: 'business.v1', targetState: false,
});
assert.equal(disabledReadback.readback.target_state, false);
assert.throws(
  () => requireScenarioReadback(validReadback(true), {
    companyId: 1, sceneKey: 'project.management', enablementScope: 'business.v1', targetState: false,
  }),
  /回读.*不一致/,
  'target-state mismatch never reports success',
);
assert.throws(
  () => requireScenarioReadback({
    ...validReadback(true),
    readback: { ...validReadback(true).readback, storage_key: '' },
  }, {
    companyId: 1, sceneKey: 'project.management', enablementScope: 'business.v1', targetState: true,
  }),
  /回读.*不一致/,
  'missing storage identity is a contract gap',
);
session.initStatus = 'ready';
session.recordContext = { ...session.recordContext, company_id: 1 } as NonNullable<typeof session.recordContext>;
const managementScope = effectScope();
const management = managementScope.run(() => useScenarioActivation())!;
const catalogResponse = (company = 1, actions = true) => ({
  contract_version: 'scenario_activation_catalog.v7',
  published_page_count: 132,
  published_snapshot: {
    snapshot_id: 9,
    version: 'v9',
    fingerprint: 'fingerprint-v9',
    applied: true,
  },
  catalog_status: 'ready',
  catalog_blockers: [],
  catalog_presentation: {
    title: '企业业务中心启用',
    summary: '已发布产品页面 132 项 · 可选业务中心 10 个 · 页面均已纳入办理场景',
    empty_label: '当前没有可启停业务场景。',
  },
  catalog_cardinality: {
    published_page_count: 132,
    scenario_bound_page_count: 132,
    unscenarioized_published_page_count: 0,
    center_count: 11,
    business_scenario_count: 1,
    configured_business_scenario_count: 1,
    effective_business_scenario_count: 0,
    placement_scenario_count: 1,
    actionable_business_scenario_count: actions ? 1 : 0,
  },
  company_id: company,
  actor: {
    user_id: 9,
    login: 'config.admin',
    name: 'Config Admin',
    can_manage_enterprise_configuration: true,
    platform_admin: false,
    read_only_notice: '',
    source: 'res.users',
  },
  target_scope: {
    kind: 'enterprise_scenario_enablement',
    company_id: company,
    company_name: `Company ${company}`,
    is_global_product_release: false,
    source: 'res.company',
    target_role_scope: {
      mode: 'not_role_scoped',
      target_role_key: '',
      reason_code: 'SCENARIO_ENABLEMENT_COMPANY_SCOPED',
      meaning: 'company scoped',
    },
  },
  business_scenarios: [{
    scene_key: 'project.management', name: '项目管理', enablement_scope: 'business.v1',
    status_label: '已配置启用，全部所属业务中心已停用', release_label: '已发布',
    configured_enabled: true, effective_enabled: false,
    placements: [{
      center_key: 'construction.center.project',
      center_label: '项目中心',
      center_sequence: 2,
      menus: [{
        menu_xmlid: 'test.project.management',
        enablement_scope: 'business.menu.v1',
        label: '项目台账',
        sequence: 1,
        configured_enabled: true,
        effective_enabled: false,
        status_label: '所属业务中心已停用',
        actions: [{ key: 'disable', label: '停用菜单', enabled: false }],
      }],
      released_menu_count: 1,
      effective_menu_count: 0,
      effective_enabled: false,
      status_label: '所属业务中心已停用',
    }],
    center_keys: ['construction.center.project'],
    cross_center: false,
    cross_center_label: '',
    scenario_sequence: 20,
    product_qualification: {
      status: 'qualified',
      label: '成立',
      reason_code: 'PRODUCT_QUALIFIED',
      evidence: { version: 'v9', snapshot_id: 9, source: 'sc.edition.release.snapshot' },
    },
    enablement_blockers: [],
    enable_allowed: true,
    actions: actions ? [
      { key: 'enable', label: '启用', enabled: true },
      { key: 'disable', label: '停用', enabled: false },
    ] : [],
  }],
  business_centers: [{
    key: 'construction.center.project',
    name: '项目中心',
    sequence: 2,
    scene_keys: ['project.management'],
    scene_count: 1,
    enabled_scene_count: 0,
    configured_enabled: false,
    status: 'not_enabled',
    status_label: '未启用',
    recommended: true,
    enable_allowed: true,
  }],
  center_activation: {
    contract_version: 'scenario_center_activation.v3',
    title: '最后一步：选择企业业务中心',
    description: '请先完成企业信息、部门、岗位、人员与账号、业务角色与允许公司。推荐标记仅表示建议；保存时，勾选的中心启用，原有场景和菜单设置继续生效。',
    selection_label: '已选择业务中心',
    selection_count_label: '个业务中心',
    scene_count_label: '个业务场景',
    apply_label: '保存业务中心设置',
    advanced_label: '高级：单独选择业务场景',
    intent: 'scenario.activation.centers.set',
    selection_confirmed: false,
    recommended_center_keys: ['construction.center.project'],
  },
});
const centerStateCatalog = (enabled: boolean) => ({
  ...catalogResponse(),
  business_scenarios: catalogResponse().business_scenarios.map(row => ({
    ...row,
    status_label: enabled ? '本企业已启用' : '未启用',
    effective_enabled: enabled,
    placements: row.placements.map(placement => ({
      ...placement,
      menus: placement.menus.map(menu => ({
        ...menu,
        effective_enabled: enabled,
        status_label: enabled ? '本企业已启用' : '所属业务中心已停用',
      })),
      effective_menu_count: enabled ? placement.released_menu_count : 0,
      effective_enabled: enabled && placement.released_menu_count > 0,
      status_label: enabled ? '本企业已启用' : '本中心暂无启用菜单',
    })),
    actions: enabled
      ? [{ key: 'disable', label: '停用', enabled: false }]
      : [{ key: 'enable', label: '启用', enabled: true }],
  })),
  business_centers: catalogResponse().business_centers.map(center => ({
    ...center,
    enabled_scene_count: enabled ? center.scene_count : 0,
    configured_enabled: enabled,
    status: enabled ? 'enabled' : 'not_enabled',
    status_label: enabled ? '已启用' : '未启用',
  })),
  center_activation: {
    ...catalogResponse().center_activation,
    selection_confirmed: true,
  },
  catalog_cardinality: {
    ...catalogResponse().catalog_cardinality,
    effective_business_scenario_count: enabled ? 1 : 0,
  },
});
const flush = () => new Promise(resolve => setTimeout(resolve, 0));
const managementCatalogRequest = pending.at(-1)!;
async function assertCatalogContractRejected(catalog: unknown, label: string) {
  const scope = effectScope();
  const probe = scope.run(() => useScenarioActivation())!;
  await flush();
  assert.equal(pending.at(-1)?.intent, 'scenario.activation.catalog.get', label);
  pending.at(-1)!.settle(catalog);
  await flush();
  assert.equal(probe.state.value, 'error', label);
  assert.match(probe.errorMessage.value, /业务场景目录契约不完整/, label);
  assert.deepEqual(probe.rows.value, [], label);
  scope.stop();
}

const missingMenuDetailCatalog = catalogResponse();
const missingMenusPlacement = missingMenuDetailCatalog.business_scenarios[0].placements[0];
missingMenusPlacement.menus = [];
missingMenusPlacement.effective_menu_count = 0;
missingMenusPlacement.effective_enabled = false;
missingMenusPlacement.status_label = '本中心菜单均已停用';
missingMenuDetailCatalog.business_scenarios[0].effective_enabled = false;
missingMenuDetailCatalog.business_scenarios[0].status_label = '已配置启用，全部菜单已停用';
await assertCatalogContractRejected(
  missingMenuDetailCatalog,
  'released menu count cannot exceed returned menu details',
);

const inconsistentEffectiveMenuCount = centerStateCatalog(true);
inconsistentEffectiveMenuCount.business_scenarios[0].placements[0].menus[0].effective_enabled = false;
inconsistentEffectiveMenuCount.business_scenarios[0].placements[0].menus[0].status_label =
  '已配置启用，当前无启用菜单';
await assertCatalogContractRejected(
  inconsistentEffectiveMenuCount,
  'effective menu count must equal effective menu details',
);
console.log('[business_scenario_catalog_contract_test] PASS cases=2 consumer=actual');

managementCatalogRequest.settle(catalogResponse());
await flush();
assert.equal(management.rows.value[0].enablement_scope, 'business.v1');
assert.equal(management.actor.value?.login, 'config.admin');
assert.equal(management.targetScope.value?.company_id, 1);
assert.equal(management.rows.value[0].product_qualification.status, 'qualified');
assert.equal(management.catalogCardinality.value?.published_page_count, 132);
assert.equal(management.catalogCardinality.value?.business_scenario_count, 1);
assert.deepEqual(
  management.selectedCenterKeys.value,
  [],
  'a recommendation must not masquerade as an enabled or checked center',
);
assert.equal(management.businessCenters.value[0].status, 'not_enabled');
assert.deepEqual(
  groupScenariosByCenter(management.rows.value, management.businessCenters.value).map(group => [
    group.center.key,
    group.scenarios.map(item => item.row.scene_key),
  ]),
  [['construction.center.project', ['project.management']]],
);
const financeCenter = {
  ...management.businessCenters.value[0],
  key: 'construction.center.finance',
  name: '财务中心',
  sequence: 3,
};
const crossPlacement = management.rows.value[0].placements[0];
const crossScene = {
  ...management.rows.value[0],
  placements: [
    crossPlacement,
    {
      ...crossPlacement,
      center_key: 'construction.center.finance',
      center_label: '财务中心',
      center_sequence: 3,
      menus: crossPlacement.menus.map(menu => ({
        ...menu,
        menu_xmlid: 'test.finance.management',
      })),
    },
  ],
  center_keys: ['construction.center.project', 'construction.center.finance'],
  cross_center: true,
  cross_center_label: '场景开关同时影响 2 个业务中心：项目中心、财务中心',
};
assert.deepEqual(
  groupScenariosByCenter([crossScene], [management.businessCenters.value[0], financeCenter])
    .map(group => [
      group.center.key,
      group.scenarios.map(item => [
        item.row.scene_key,
        item.placement.menus.map(menu => menu.menu_xmlid),
      ]),
    ]),
  [
    ['construction.center.project', [['project.management', ['test.project.management']]]],
    ['construction.center.finance', [['project.management', ['test.finance.management']]]],
  ],
  'a cross-center scene appears at each published placement without duplicating its scene fact',
);
type CenterUpdate = {
  center_key: string;
  configured_enabled: boolean;
  scene_count: number;
  enabled_scene_count: number;
};
const validCenterReadback = (
  updateMode: 'center' | 'bulk',
  centerKeys: string[],
  affectedCenterKeys: string[],
  centerUpdates: CenterUpdate[],
  sceneKeys: string[],
) => ({
  contract_version: 'scenario_center_activation.v3',
  company_id: 1,
  update_mode: updateMode,
  center_keys: centerKeys,
  affected_center_keys: affectedCenterKeys,
  center_updates: centerUpdates,
  scene_keys: sceneKeys,
  enabled_scene_count: sceneKeys.length,
  readback: {
    company_id: 1,
    update_mode: updateMode,
    center_keys: centerKeys,
    affected_center_keys: affectedCenterKeys,
    center_updates: centerUpdates,
    scene_keys: sceneKeys,
    enabled_scene_count: sceneKeys.length,
    source: 'ir.config_parameter',
    write_committed: true,
    access_granted: false,
  },
});
const projectUpdate = (enabled: boolean): CenterUpdate => ({
  center_key: 'construction.center.project',
  configured_enabled: enabled,
  scene_count: 1,
  enabled_scene_count: enabled ? 1 : 0,
});
assert.equal(
  requireScenarioCenterReadback(
    validCenterReadback(
      'bulk',
      ['construction.center.project'],
      ['construction.center.project'],
      [projectUpdate(true)],
      ['project.management'],
    ),
    {
      companyId: 1,
      updateMode: 'bulk',
      centerKeys: ['construction.center.project'],
      knownCenterKeys: ['construction.center.project'],
      allowedSceneKeys: ['project.management'],
    },
  ).enabled_scene_count,
  1,
);
assert.throws(
  () => requireScenarioCenterReadback(
    validCenterReadback(
      'bulk',
      ['construction.center.project'],
      ['construction.center.project'],
      [projectUpdate(true)],
      ['wrong.scene'],
    ),
    {
      companyId: 1,
      updateMode: 'bulk',
      centerKeys: ['construction.center.project'],
      knownCenterKeys: ['construction.center.project'],
      allowedSceneKeys: ['project.management'],
    },
  ),
  /回读.*不一致/,
);

const originalCenterBootstrap = session.loadAppInit;
let centerBootstraps = 0;
session.loadAppInit = async () => {
  centerBootstraps += 1;
  session.initStatus = 'loading';
  await nextTick();
  session.initStatus = 'ready';
  await nextTick();
};
const centerApplyRequest = await nextRequest(
  () => management.setCenterEnabled('construction.center.project', true),
);
assert.deepEqual(management.selectedCenterKeys.value, ['construction.center.project']);
assert.equal(centerApplyRequest.request.intent, 'scenario.activation.centers.set');
assert.deepEqual(centerApplyRequest.request.params, {
  company_id: 1,
  update_mode: 'center',
  center_key: 'construction.center.project',
  enabled: true,
});
centerApplyRequest.request.settle(
  validCenterReadback(
    'center',
    ['construction.center.project'],
    ['construction.center.project'],
    [projectUpdate(true)],
    ['project.management'],
  ),
);
await flush();
assert.equal(management.centerReadback.value?.enabled_scene_count, 1);
assert.equal(centerBootstraps, 1);
pending.at(-1)!.settle(centerStateCatalog(true));
await centerApplyRequest.result;
session.loadAppInit = originalCenterBootstrap;
assert.deepEqual(management.selectedCenterKeys.value, ['construction.center.project']);

management.selectedCenterKeys.value = [];
const clearBootstrap = session.loadAppInit;
session.loadAppInit = async () => {
  session.initStatus = 'loading';
  await nextTick();
  session.initStatus = 'ready';
  await nextTick();
};
const clearRequest = await nextRequest(() => management.applyCenters());
assert.deepEqual(clearRequest.request.params, {
  company_id: 1,
  update_mode: 'bulk',
  center_keys: [],
});
clearRequest.request.settle(validCenterReadback(
  'bulk',
  [],
  ['construction.center.project'],
  [projectUpdate(false)],
  [],
));
await flush();
assert.equal(management.centerReadback.value?.enabled_scene_count, 0);
assert.equal(pending.at(-1)!.intent, 'scenario.activation.catalog.get');
pending.at(-1)!.settle(centerStateCatalog(false));
await clearRequest.result;
session.loadAppInit = clearBootstrap;
assert.deepEqual(
  management.selectedCenterKeys.value,
  [],
  'a cleared center must remain unchecked after the authoritative reread',
);
const failedCenter = await nextRequest(
  () => management.setCenterEnabled('construction.center.project', true),
);
failedCenter.request.fail(new Error('center denied'));
await failedCenter.result;
assert.equal(management.state.value, 'ready');
assert.deepEqual(management.selectedCenterKeys.value, [], 'a failed center write restores the prior switch state');
assert.match(management.errorMessage.value, /业务中心启用失败，已恢复原状态.*center denied/);

// The client never constructs an action absent from the server contract.
const beforeInvented = pending.length;
await management.execute(management.rows.value[0], { key: 'invented', label: '启用', enabled: true });
assert.equal(pending.length, beforeInvented);
const originalBootstrap = session.loadAppInit;
let bootstraps = 0;
session.loadAppInit = async () => {
  bootstraps += 1;
  session.initStatus = 'loading';
  await nextTick();
  session.initStatus = 'ready';
  await nextTick();
};
const row = management.rows.value[0];
const mutationRequest = await nextRequest(() => management.execute(row, row.actions[0]));
assert.equal(mutationRequest.request.intent, 'scenario.activation.set');
assert.deepEqual(mutationRequest.request.params, { company_id: 1, scene_key: 'project.management',
  enablement_scope: 'business.v1', enabled: true });
const countDuringMutation = pending.length;
await management.execute(row, row.actions[0]);
assert.equal(pending.length, countDuringMutation, 'double-click cannot submit twice');
mutationRequest.request.settle(validReadback(true));
await flush();
assert.equal(management.readback.value?.readback.access_granted, false);
assert.equal(bootstraps, 1);
assert.equal(pending.at(-1)!.intent, 'scenario.activation.catalog.get');
pending.at(-1)!.settle(centerStateCatalog(true));
await mutationRequest.result;
assert.equal(management.state.value, 'ready');
assert.equal(management.targetScope.value?.company_id, 1);

// A failed mutation does not claim success or retain enabled controls.
const failedRow = management.rows.value[0];
const failedMutation = await nextRequest(() => management.execute(failedRow, failedRow.actions[0]));
failedMutation.request.fail(new Error('mutation denied'));
await failedMutation.result;
assert.equal(management.state.value, 'ready');
assert.equal(management.rows.value.length, 1, 'an unconfirmed write restores the authoritative row');
assert.match(management.errorMessage.value, /失败，已恢复原状态.*mutation denied/);
assert.equal(bootstraps, 1);

// The old legacy catalog is a contract gap, never silently an empty success.
const legacy = await nextRequest(management.load);
legacy.request.settle({ rows: [] });
await legacy.result;
assert.equal(management.state.value, 'error');
assert.match(management.errorMessage.value, /契约/);
const reload = await nextRequest(management.load);
reload.request.settle(catalogResponse());
await reload.result;

// Changing company blocks a click immediately, even before Vue flushes watches.
const previousRow = management.rows.value[0];
session.recordContext = { ...session.recordContext, company_id: 2 } as NonNullable<typeof session.recordContext>;
const beforeStaleClick = pending.length;
await management.execute(previousRow, previousRow.actions[0]);
assert.equal(pending.slice(beforeStaleClick).filter(item => item.intent === 'scenario.activation.set').length, 0);
await nextTick();
pending.at(-1)!.settle(catalogResponse(2));
await flush();
assert.equal(management.state.value, 'ready');
const companyTwoRow = management.rows.value[0];
const oldMutation = await nextRequest(() => management.execute(companyTwoRow, companyTwoRow.actions[0]));
session.recordContext = { ...session.recordContext, company_id: 1 } as NonNullable<typeof session.recordContext>;
await nextTick();
oldMutation.request.settle({ enabled: true });
await oldMutation.result;
assert.equal(bootstraps, 1, 'old-company commit must not rebootstrap the new company');
pending.at(-1)!.settle(catalogResponse(1, false));
await flush();
assert.deepEqual(management.rows.value[0].actions, []);

// Out-of-order catalog responses cannot restore the previous state.
const olderCatalog = await nextRequest(management.load);
const newerCatalog = await nextRequest(management.load);
newerCatalog.request.settle(catalogResponse(1, false));
await newerCatalog.result;
olderCatalog.request.settle(catalogResponse(1, true));
await olderCatalog.result;
assert.deepEqual(management.rows.value[0].actions, []);
// Commit acknowledgement and navigation recovery are separate operations.
const recoveryCatalog = await nextRequest(management.load);
recoveryCatalog.request.settle(catalogResponse());
await recoveryCatalog.result;
const failBootstrap = async () => {
  bootstraps += 1;
  session.initStatus = 'loading';
  await nextTick();
  session.initStatus = 'error';
  await nextTick();
  throw new Error('navigation unavailable');
};
session.loadAppInit = failBootstrap;
const committedRow = management.rows.value[0];
const committed = await nextRequest(() => management.execute(committedRow, committedRow.actions[0]));
committed.request.settle(validReadback(true));
await committed.result;
assert.equal(management.state.value, 'error');
assert.match(management.errorMessage.value, /状态已保存.*导航刷新失败/);
assert.equal(management.readback.value?.readback.enabled, true);
assert.deepEqual(management.rows.value, []);
const writesAfterCommit = pending.filter(item => item.intent === 'scenario.activation.set').length;

// A failed retry remains recoverable and never repeats the committed write.
await management.refresh();
assert.equal(management.state.value, 'error');
assert.equal(management.busy.value, false);
assert.equal(pending.filter(item => item.intent === 'scenario.activation.set').length, writesAfterCommit);
let releaseBootstrap!: () => void;
session.loadAppInit = async () => {
  bootstraps += 1;
  session.initStatus = 'loading';
  await new Promise<void>(resolve => { releaseBootstrap = resolve; });
  session.initStatus = 'ready';
  await nextTick();
};
const recovering = management.refresh();
await nextTick();
const retryBootstraps = bootstraps;
await management.refresh();
await management.execute(committedRow, committedRow.actions[0]);
assert.equal(bootstraps, retryBootstraps, 'duplicate refresh cannot bootstrap twice');
releaseBootstrap();
await flush();
assert.equal(pending.at(-1)!.intent, 'scenario.activation.catalog.get');
pending.at(-1)!.settle(centerStateCatalog(true));
await recovering;
assert.equal(management.state.value, 'ready');
assert.equal(management.busy.value, false);
assert.equal(pending.filter(item => item.intent === 'scenario.activation.set').length, writesAfterCommit);

// Company changes also invalidate an in-flight recovery.
session.initStatus = 'error';
await nextTick();
const obsoleteRecovery = management.refresh();
await nextTick();
session.recordContext = { ...session.recordContext, company_id: 2 } as NonNullable<typeof session.recordContext>;
await nextTick();
releaseBootstrap();
await obsoleteRecovery;
await flush();
assert.equal(pending.at(-1)!.params.company_id, 2);
pending.at(-1)!.settle(catalogResponse(2, false));
await flush();
assert.equal(management.state.value, 'ready');
assert.deepEqual(management.rows.value[0].actions, []);
// A global bootstrap uses the actual store, not the management mutation
// wrapper. Its failure must terminate loading and invalidate pending reads.
session.loadAppInit = originalBootstrap;
const catalogBeforeGlobalRefresh = await nextRequest(management.load);
const globalBootstrap = await nextRequest(() => session.loadAppInit({ force: true }));
const globalFailure = assert.rejects(globalBootstrap.result, /global bootstrap unavailable/);
await nextTick();
assert.deepEqual(management.rows.value, []);
globalBootstrap.request.fail(new Error('global bootstrap unavailable'));
await globalFailure;
await nextTick();
assert.equal(management.state.value, 'error', 'failed global bootstrap cannot leave an infinite spinner');
assert.equal(management.errorMessage.value, session.initError);
catalogBeforeGlobalRefresh.request.settle(catalogResponse(2, true));
await catalogBeforeGlobalRefresh.result;
assert.equal(management.state.value, 'error', 'old catalogue cannot clear session failure');
assert.deepEqual(management.rows.value, []);

// The same refresh control retries the actual bootstrap, with no scenario write.
const writesBeforeGlobalRetry = pending.filter(item => item.intent === 'scenario.activation.set').length;
const globalRetry = await nextRequest(management.refresh);
assert.equal(globalRetry.request.intent, 'system.init');
globalRetry.request.fail(new Error('global retry unavailable'));
await globalRetry.result;
assert.equal(management.state.value, 'error');
assert.equal(management.busy.value, false);
assert.equal(pending.filter(item => item.intent === 'scenario.activation.set').length, writesBeforeGlobalRetry);
managementScope.stop();
session.loadAppInit = originalBootstrap;
console.log('[business_scenario_management_test] PASS cases=15 consumer=actual transport=controlled');

const previousDiagnosticsCompanyId = session.recordContext?.company_id;
session.initStatus = 'ready';
session.initError = '';
session.recordContext = {
  ...session.recordContext,
  company_id: 1,
} as NonNullable<typeof session.recordContext>;
const diagnosticsScope = effectScope();
const diagnostics = diagnosticsScope.run(() => useScenarioActivation())!;
await flush();
pending.at(-1)!.settle({
  ...catalogResponse(),
  published_page_count: 0,
  published_snapshot: {
    snapshot_id: 0,
    version: '',
    fingerprint: '',
    applied: false,
  },
  catalog_status: 'blocked',
  catalog_blockers: ['ACTIVE_RELEASE_SNAPSHOT_NOT_FOUND'],
  catalog_presentation: {
    title: '企业业务中心启用',
    summary: '当前没有已发布的正式产品页面',
    empty_label: '当前没有已发布的正式产品页面，ACTIVE_RELEASE_SNAPSHOT_NOT_FOUND。',
  },
  catalog_cardinality: {
    published_page_count: 0,
    scenario_bound_page_count: 0,
    unscenarioized_published_page_count: 0,
    center_count: 0,
    business_scenario_count: 0,
    configured_business_scenario_count: 0,
    effective_business_scenario_count: 0,
    placement_scenario_count: 0,
    actionable_business_scenario_count: 0,
  },
  business_scenarios: [],
  business_centers: [{
    key: 'construction.center.project',
    name: '项目中心',
    sequence: 2,
    scene_keys: [],
    scene_count: 0,
    enabled_scene_count: 0,
    configured_enabled: false,
    status: 'blocked',
    status_label: '产品未就绪',
    recommended: true,
    enable_allowed: false,
  }],
  center_activation: {
    ...catalogResponse().center_activation,
    recommended_center_keys: [],
  },
});
await flush();
assert.equal(diagnostics.state.value, 'ready', diagnostics.errorMessage.value);
assert.deepEqual(diagnostics.rows.value, []);
assert.equal(diagnostics.catalogCardinality.value?.published_page_count, 0);
assert.equal(diagnostics.catalogStatus.value, 'blocked');
assert.deepEqual(diagnostics.catalogBlockers.value, ['ACTIVE_RELEASE_SNAPSHOT_NOT_FOUND']);
diagnosticsScope.stop();
session.recordContext = {
  ...session.recordContext,
  company_id: previousDiagnosticsCompanyId,
} as NonNullable<typeof session.recordContext>;
console.log('[business_scenario_catalog_diagnostics_test] PASS cases=6 consumer=actual transport=controlled');

// An unavailable scene still preserves the enterprise's saved enablement and
// exposes only the server-declared disable action. The action target false is
// not a disabled button; it is the state written by the real consumer.
const previousUnavailableCompanyId = session.recordContext?.company_id;
session.initStatus = 'ready';
session.recordContext = {
  ...session.recordContext,
  company_id: 1,
} as NonNullable<typeof session.recordContext>;
const unavailableScope = effectScope();
const unavailable = unavailableScope.run(() => useScenarioActivation())!;
await flush();
const unavailableCatalog = (disabled: boolean) => ({
  contract_version: 'scenario_activation_catalog.v7',
  published_page_count: 1,
  published_snapshot: {
    snapshot_id: 9,
    version: 'v9',
    fingerprint: 'fingerprint-v9',
    applied: true,
  },
  catalog_status: 'blocked',
  catalog_blockers: ['PRODUCT_NOT_RELEASED'],
  catalog_presentation: {
    title: '企业业务中心启用',
    summary: '已发布产品页面 1 项 · 可选业务中心 1 个 · 页面均已纳入办理场景',
    empty_label: '当前没有可启停业务场景。',
  },
  catalog_cardinality: {
    published_page_count: 1,
    scenario_bound_page_count: 1,
    unscenarioized_published_page_count: 0,
    center_count: 1,
    business_scenario_count: 1,
    configured_business_scenario_count: disabled ? 0 : 1,
    effective_business_scenario_count: 0,
    placement_scenario_count: 1,
    actionable_business_scenario_count: disabled ? 0 : 1,
  },
  company_id: 1,
  actor: {
    user_id: 9,
    login: 'config.admin',
    name: 'Config Admin',
    can_manage_enterprise_configuration: true,
    platform_admin: false,
    read_only_notice: '',
    source: 'res.users',
  },
  target_scope: {
    kind: 'enterprise_scenario_enablement',
    company_id: 1,
    company_name: 'Company 1',
    is_global_product_release: false,
    source: 'res.company',
    target_role_scope: {
      mode: 'not_role_scoped',
      target_role_key: '',
      reason_code: 'SCENARIO_ENABLEMENT_COMPANY_SCOPED',
      meaning: 'company scoped',
    },
  },
  business_scenarios: [{
    scene_key: 'project.management',
    name: '项目管理',
    enablement_scope: 'business.v1',
    scenario_sequence: 20,
    product_released: false,
    configured_enabled: !disabled,
    effective_enabled: false,
    placements: [{
      center_key: 'construction.center.project',
      center_label: '项目中心',
      center_sequence: 2,
      menus: [],
      released_menu_count: 0,
      effective_menu_count: 0,
      effective_enabled: false,
      status_label: '产品未发布，当前不可启用',
    }],
    center_keys: ['construction.center.project'],
    cross_center: false,
    cross_center_label: '',
    status_label: disabled ? '产品未发布，不可启用' : '已保存启用，产品未发布',
    release_label: '未发布',
    product_qualification: {
      status: 'not_qualified',
      label: '不成立',
      reason_code: 'PRODUCT_NOT_RELEASED',
      evidence: { version: 'v9', snapshot_id: 9, applied: true },
    },
    enablement_blockers: ['PRODUCT_NOT_RELEASED'],
    enable_allowed: false,
    actions: disabled ? [] : [{ key: 'disable', label: '停用', enabled: false }],
  }],
  business_centers: [{
    key: 'construction.center.project',
    name: '项目中心',
    sequence: 2,
    scene_keys: ['project.management'],
    scene_count: 1,
    enabled_scene_count: 0,
    configured_enabled: false,
    status: 'blocked',
    status_label: disabled ? '未启用' : '部分场景已启用',
    recommended: true,
    enable_allowed: false,
  }],
  center_activation: {
    contract_version: 'scenario_center_activation.v3',
    title: '最后一步：选择企业业务中心',
    description: '请先完成企业信息、部门、岗位、人员与账号、业务角色与允许公司。推荐标记仅表示建议；保存时，勾选的中心启用，原有场景和菜单设置继续生效。',
    selection_label: '已选择业务中心',
    selection_count_label: '个业务中心',
    scene_count_label: '个业务场景',
    apply_label: '保存业务中心设置',
    advanced_label: '高级：单独选择业务场景',
    intent: 'scenario.activation.centers.set',
    selection_confirmed: false,
    recommended_center_keys: ['construction.center.project'],
  },
});
pending.at(-1)!.settle(unavailableCatalog(false));
await flush();
assert.equal(unavailable.state.value, 'ready');
assert.equal(unavailable.rows.value[0].status_label, '已保存启用，产品未发布');
assert.equal(unavailable.rows.value[0].enable_allowed, false);
assert.deepEqual(unavailable.rows.value[0].enablement_blockers, ['PRODUCT_NOT_RELEASED']);
assert.deepEqual(unavailable.rows.value[0].actions, [
  { key: 'disable', label: '停用', enabled: false },
]);

const previousUnavailableBootstrap = session.loadAppInit;
let unavailableBootstraps = 0;
session.loadAppInit = async () => {
  unavailableBootstraps += 1;
  session.initStatus = 'loading';
  await nextTick();
  session.initStatus = 'ready';
  await nextTick();
};
const unavailableRow = unavailable.rows.value[0];
const unavailableMutation = await nextRequest(
  () => unavailable.execute(unavailableRow, unavailableRow.actions[0]),
);
assert.equal(unavailableMutation.request.intent, 'scenario.activation.set');
assert.deepEqual(unavailableMutation.request.params, {
  company_id: 1,
  scene_key: 'project.management',
  enablement_scope: 'business.v1',
  enabled: false,
});
unavailableMutation.request.settle(validReadback(false));
await flush();
assert.equal(unavailableBootstraps, 1);
assert.equal(pending.at(-1)!.intent, 'scenario.activation.catalog.get');
pending.at(-1)!.settle(unavailableCatalog(true));
await unavailableMutation.result;
assert.equal(unavailable.readback.value?.readback.enabled, false);
assert.equal(unavailable.state.value, 'ready');
assert.equal(unavailable.rows.value[0].effective_enabled, false);
assert.equal(unavailable.rows.value[0].configured_enabled, false);
assert.equal(unavailable.rows.value[0].status_label, '产品未发布，不可启用');
assert.deepEqual(unavailable.rows.value[0].actions, []);
assert.equal(
  unavailable.rows.value[0].actions.some(action => action.key === 'disable'),
  false,
  'the pre-disable action cannot survive the authoritative catalog reread',
);
unavailableScope.stop();
session.loadAppInit = previousUnavailableBootstrap;
session.recordContext = {
  ...session.recordContext,
  company_id: previousUnavailableCompanyId,
} as NonNullable<typeof session.recordContext>;
console.log('[business_scenario_unavailable_disable_test] PASS cases=5 consumer=actual transport=controlled');

// A later unconfirmed write cannot reuse the previous mutation's success.
session.initStatus = 'ready';
const previousReadbackCompanyId = session.recordContext?.company_id;
session.recordContext = { ...session.recordContext, company_id: 1 } as NonNullable<typeof session.recordContext>;
const staleReadbackScope = effectScope();
const staleReadback = staleReadbackScope.run(() => useScenarioActivation())!;
await flush();
pending.at(-1)!.settle(catalogResponse());
await flush();
const staleBootstrap = session.loadAppInit;
let staleBootstraps = 0;
session.loadAppInit = async () => {
  staleBootstraps += 1;
  session.initStatus = 'loading';
  await nextTick();
  session.initStatus = 'ready';
  await nextTick();
};
const firstMutation = await nextRequest(() => staleReadback.execute(
  staleReadback.rows.value[0],
  staleReadback.rows.value[0].actions.find(action => action.key === 'enable')!,
));
firstMutation.request.settle(validReadback(true));
await flush();
pending.at(-1)!.settle(centerStateCatalog(true));
await firstMutation.result;
assert.equal(staleReadback.readback.value?.readback.enabled, true);
const disableAction = staleReadback.rows.value[0].actions.find(action => action.key === 'disable')!;
const secondMutation = await nextRequest(() => staleReadback.execute(staleReadback.rows.value[0], disableAction));
secondMutation.request.settle({ enabled: false });
await secondMutation.result;
assert.equal(staleReadback.state.value, 'error');
assert.equal(staleReadback.readback.value, null, 'old success receipt cannot survive an unconfirmed later write');
assert.match(staleReadback.errorMessage.value, /尚未确认/);
assert.equal(staleBootstraps, 1, 'unconfirmed response must not trigger navigation refresh');
staleReadbackScope.stop();
session.loadAppInit = staleBootstrap;
session.recordContext = {
  ...session.recordContext,
  company_id: previousReadbackCompanyId,
} as NonNullable<typeof session.recordContext>;
console.log('[business_scenario_mutation_receipt_isolation_test] PASS cases=4');

const retainedBootstrap = session.loadAppInit;
session.initStatus = 'ready';
session.recordContext = { ...session.recordContext, company_id: 1 } as NonNullable<typeof session.recordContext>;
const retainedScope = effectScope();
const retained = retainedScope.run(() => useScenarioActivation())!;
await flush();
pending.at(-1)!.settle(catalogResponse());
await flush();
let releaseRetainedBootstrap!: () => void;
session.loadAppInit = async () => {
  session.initStatus = 'loading';
  await nextTick();
  await new Promise<void>(resolve => { releaseRetainedBootstrap = resolve; });
  session.initStatus = 'ready';
};
const retainedAction = retained.rows.value[0].actions[0];
const retainedMutation = await nextRequest(() => retained.execute(
  retained.rows.value[0],
  retainedAction,
));
retainedMutation.request.settle(validReadback(retainedAction.enabled));
await flush();
assert.equal(session.initStatus, 'loading');
assert.equal(retained.readback.value?.readback.enabled, retainedAction.enabled);
retainedScope.stop();
const retainedRemountScope = effectScope();
const retainedRemount = retainedRemountScope.run(() => useScenarioActivation())!;
assert.equal(
  retainedRemount.readback.value?.readback.enabled,
  retainedAction.enabled,
  'same-account company receipt survives the authoritative shell refresh',
);
session.initStatus = 'ready';
await nextTick();
await flush();
assert.equal(pending.at(-1)!.intent, 'scenario.activation.catalog.get');
pending.at(-1)!.settle(centerStateCatalog(true));
await flush();
assert.equal(retainedRemount.readback.value?.readback.enabled, retainedAction.enabled);
releaseRetainedBootstrap();
await retainedMutation.result;
retainedRemountScope.stop();
session.loadAppInit = retainedBootstrap;
session.initStatus = 'ready';

const retentionGuardCases = [
  { label: 'scene with unknown company', kind: 'scene', invalidation: 'company' },
  { label: 'menu with unknown company', kind: 'menu', invalidation: 'company' },
  { label: 'center with unknown company', kind: 'center', invalidation: 'company' },
  { label: 'scene after context epoch change', kind: 'scene', invalidation: 'epoch' },
  { label: 'center after context epoch change', kind: 'center', invalidation: 'epoch' },
] as const;
const guardBootstrap = session.loadAppInit;
for (const retentionCase of retentionGuardCases) {
  session.initStatus = 'ready';
  session.recordContext = {
    ...session.recordContext,
    company_id: 1,
    selected: null,
  } as NonNullable<typeof session.recordContext>;
  const guardedScope = effectScope();
  const guarded = guardedScope.run(() => useScenarioActivation())!;
  await flush();
  pending.at(-1)!.settle(catalogResponse());
  await flush();
  let releaseGuardBootstrap!: () => void;
  session.loadAppInit = async () => {
    session.initStatus = 'loading';
    await nextTick();
    await new Promise<void>(resolve => { releaseGuardBootstrap = resolve; });
    session.initStatus = 'ready';
  };
  let guardMutation;
  if (retentionCase.kind === 'center') {
    const centerKey = guarded.businessCenters.value[0].key;
    guardMutation = await nextRequest(() => guarded.setCenterEnabled(centerKey, true));
    guardMutation.request.settle(validCenterReadback(
      'center',
      [centerKey],
      [centerKey],
      [projectUpdate(true)],
      [],
    ));
  } else {
    const row = guarded.rows.value[0];
    if (retentionCase.kind === 'menu') {
      const menu = row.placements[0].menus[0];
      const action = menu.actions[0];
      const storedKey = `business.menu.v1:${row.scene_key}:${menu.menu_xmlid}`;
      const menuReadback = validReadback(action.enabled, row.scene_key);
      guardMutation = await nextRequest(() => guarded.execute(row, action, menu));
      guardMutation.request.settle({
        ...menuReadback,
        menu_xmlid: menu.menu_xmlid,
        stored_scene_key: storedKey,
        enablement_scope: 'business.menu.v1',
        readback: {
          ...menuReadback.readback,
          menu_xmlid: menu.menu_xmlid,
          stored_scene_key: storedKey,
          enablement_scope: 'business.menu.v1',
        },
        catalog_readback: {
          ...menuReadback.catalog_readback,
          menu_xmlid: menu.menu_xmlid,
        },
      });
    } else {
      const action = row.actions[0];
      guardMutation = await nextRequest(() => guarded.execute(row, action));
      guardMutation.request.settle(validReadback(action.enabled, row.scene_key));
    }
  }
  await flush();
  assert.equal(session.initStatus, 'loading', retentionCase.label);
  assert.equal(
    Boolean(guarded.readback.value || guarded.centerReadback.value),
    true,
    `${retentionCase.label} establishes a receipt before unmount`,
  );
  guardedScope.stop();

  if (retentionCase.invalidation === 'company') {
    session.recordContext = {
      ...session.recordContext,
      company_id: 0,
      selected: null,
    } as NonNullable<typeof session.recordContext>;
  } else {
    beginContextTransition();
  }
  const remountScope = effectScope();
  const remounted = remountScope.run(() => useScenarioActivation())!;
  assert.equal(remounted.readback.value, null, `${retentionCase.label} hides scene receipt`);
  assert.equal(remounted.centerReadback.value, null, `${retentionCase.label} hides center receipt`);

  session.initStatus = 'ready';
  await nextTick();
  await flush();
  assert.equal(pending.at(-1)!.intent, 'scenario.activation.catalog.get');
  pending.at(-1)!.settle(catalogResponse(
    retentionCase.invalidation === 'company' ? 2 : 1,
    false,
  ));
  await flush();
  assert.equal(remounted.readback.value, null);
  assert.equal(remounted.centerReadback.value, null);
  releaseGuardBootstrap();
  await guardMutation.result;
  remountScope.stop();
  session.loadAppInit = guardBootstrap;
  session.initStatus = 'ready';
  session.recordContext = {
    ...session.recordContext,
    company_id: 1,
    selected: null,
  } as NonNullable<typeof session.recordContext>;
}

session.initStatus = 'ready';
session.recordContext = {
  ...session.recordContext,
  company_id: 1,
  selected: null,
} as NonNullable<typeof session.recordContext>;
const actorGuardScope = effectScope();
const actorGuarded = actorGuardScope.run(() => useScenarioActivation())!;
await flush();
pending.at(-1)!.settle(catalogResponse());
await flush();
let releaseActorBootstrap!: () => void;
session.loadAppInit = async () => {
  session.initStatus = 'loading';
  await nextTick();
  await new Promise<void>(resolve => { releaseActorBootstrap = resolve; });
  session.initStatus = 'ready';
};
const actorAction = actorGuarded.rows.value[0].actions[0];
const actorMutation = await nextRequest(() => actorGuarded.execute(
  actorGuarded.rows.value[0],
  actorAction,
));
actorMutation.request.settle(validReadback(actorAction.enabled));
await flush();
actorGuardScope.stop();
const actorRemountScope = effectScope();
const actorRemounted = actorRemountScope.run(() => useScenarioActivation())!;
assert.equal(actorRemounted.readback.value?.readback.enabled, actorAction.enabled);
session.initStatus = 'ready';
await nextTick();
await flush();
assert.equal(pending.at(-1)!.intent, 'scenario.activation.catalog.get');
const actorMismatchCatalog = catalogResponse();
actorMismatchCatalog.actor = { ...actorMismatchCatalog.actor, user_id: 10 };
pending.at(-1)!.settle(actorMismatchCatalog);
await flush();
assert.equal(actorRemounted.readback.value, null);
releaseActorBootstrap();
await actorMutation.result;
actorRemountScope.stop();
session.loadAppInit = guardBootstrap;
session.initStatus = 'ready';

session.recordContext = {
  ...session.recordContext,
  company_id: 1,
  selected: null,
} as NonNullable<typeof session.recordContext>;
const receiptFreshnessBootstrap = session.loadAppInit;

const sceneDisabledBefore = catalogResponse();
const sceneDisabledRow = sceneDisabledBefore.business_scenarios[0];
sceneDisabledRow.configured_enabled = false;
sceneDisabledRow.effective_enabled = false;
sceneDisabledRow.status_label = '本企业未启用';
sceneDisabledRow.actions = [{ key: 'enable', label: '启用', enabled: true }];
sceneDisabledBefore.catalog_cardinality.configured_business_scenario_count = 0;

const menuDisabledBefore = catalogResponse();
const menuDisabled = menuDisabledBefore.business_scenarios[0].placements[0].menus[0];
menuDisabled.configured_enabled = false;
menuDisabled.effective_enabled = false;
menuDisabled.status_label = '本企业未启用';
menuDisabled.actions = [{ key: 'enable', label: '启用菜单', enabled: true }];

const centerSelectedNoScene = centerStateCatalog(true);
const centerSelectedScene = centerSelectedNoScene.business_scenarios[0];
centerSelectedScene.configured_enabled = false;
centerSelectedScene.effective_enabled = false;
centerSelectedScene.status_label = '本企业未启用';
centerSelectedScene.actions = [{ key: 'enable', label: '启用', enabled: true }];
const centerSelectedPlacement = centerSelectedScene.placements[0];
centerSelectedPlacement.effective_enabled = false;
centerSelectedPlacement.effective_menu_count = 0;
centerSelectedPlacement.status_label = '本中心暂无启用菜单';
centerSelectedPlacement.menus = centerSelectedPlacement.menus.map(menu => ({
  ...menu,
  configured_enabled: false,
  effective_enabled: false,
  status_label: '本企业未启用',
  actions: [{ key: 'enable', label: '启用菜单', enabled: true }],
}));
centerSelectedNoScene.business_centers[0].enabled_scene_count = 0;
centerSelectedNoScene.business_centers[0].status = 'selected';
centerSelectedNoScene.business_centers[0].status_label = '本企业已启用，当前无启用场景';
centerSelectedNoScene.catalog_cardinality.configured_business_scenario_count = 0;
centerSelectedNoScene.catalog_cardinality.effective_business_scenario_count = 0;

const sceneSavedWithoutEffect = {
  ...validReadback(true),
  catalog_readback: {
    ...validReadback(true).catalog_readback,
    effective_enabled: false,
    effective_business_scene_count: 0,
  },
};
const menuStoredKey = `business.menu.v1:project.management:${menuDisabled.menu_xmlid}`;
const menuSavedWithoutEffect = {
  ...validReadback(true),
  menu_xmlid: menuDisabled.menu_xmlid,
  stored_scene_key: menuStoredKey,
  enablement_scope: 'business.menu.v1',
  catalog_readback: {
    ...validReadback(true).catalog_readback,
    menu_xmlid: menuDisabled.menu_xmlid,
    effective_enabled: false,
    effective_business_scene_count: 0,
  },
  readback: {
    ...validReadback(true).readback,
    menu_xmlid: menuDisabled.menu_xmlid,
    stored_scene_key: menuStoredKey,
    enablement_scope: 'business.menu.v1',
  },
};
const scenarioReloadCases = [
  {
    label: 'center enabled elsewhere after ineffective scene save',
    initial: sceneDisabledBefore,
    menuXmlid: undefined,
    response: sceneSavedWithoutEffect,
    reloaded: centerStateCatalog(true),
  },
  {
    label: 'center enabled elsewhere after ineffective menu save',
    initial: menuDisabledBefore,
    menuXmlid: menuDisabled.menu_xmlid,
    response: menuSavedWithoutEffect,
    reloaded: centerStateCatalog(true),
  },
  {
    label: 'center disabled elsewhere after effective scene save',
    initial: centerSelectedNoScene,
    menuXmlid: undefined,
    response: validReadback(true),
    reloaded: centerStateCatalog(false),
  },
] as const;

for (const reloadCase of scenarioReloadCases) {
  const scope = effectScope();
  const consumer = scope.run(() => useScenarioActivation())!;
  await flush();
  pending.at(-1)!.settle(reloadCase.initial);
  await flush();
  session.loadAppInit = async () => {
    session.initStatus = 'loading';
    await nextTick();
    session.initStatus = 'ready';
    await nextTick();
  };
  const row = consumer.rows.value[0];
  const menu = reloadCase.menuXmlid
    ? row.placements.flatMap(placement => placement.menus)
      .find(item => item.menu_xmlid === reloadCase.menuXmlid)
    : undefined;
  const action = (menu ?? row).actions.find(item => item.key === 'enable')!;
  const mutation = await nextRequest(() => consumer.execute(row, action, menu));
  mutation.request.settle(reloadCase.response);
  await flush();
  assert.ok(consumer.readback.value, reloadCase.label);
  assert.equal(pending.at(-1)?.intent, 'scenario.activation.catalog.get', reloadCase.label);
  pending.at(-1)!.settle(reloadCase.reloaded);
  await mutation.result;
  assert.equal(
    consumer.readback.value,
    null,
    `${reloadCase.label} clears the stale scenario/menu receipt`,
  );
  scope.stop();
}

session.initStatus = 'ready';
const centerReceiptScope = effectScope();
const centerReceiptConsumer = centerReceiptScope.run(() => useScenarioActivation())!;
await flush();
pending.at(-1)!.settle(catalogResponse());
await flush();
session.loadAppInit = async () => {
  session.initStatus = 'loading';
  await nextTick();
  session.initStatus = 'ready';
  await nextTick();
};
const centerKey = centerReceiptConsumer.businessCenters.value[0].key;
const centerMutation = await nextRequest(
  () => centerReceiptConsumer.setCenterEnabled(centerKey, true),
);
centerMutation.request.settle(validCenterReadback(
  'center',
  [centerKey],
  [centerKey],
  [projectUpdate(true)],
  ['project.management'],
));
await flush();
assert.ok(centerReceiptConsumer.centerReadback.value);
assert.equal(pending.at(-1)?.intent, 'scenario.activation.catalog.get');
pending.at(-1)!.settle(centerSelectedNoScene);
await centerMutation.result;
assert.equal(
  centerReceiptConsumer.centerReadback.value,
  null,
  'center receipt clears when its effective scene count no longer matches the latest catalog',
);
centerReceiptScope.stop();

const twoCenterBefore = centerStateCatalog(true);
const twoCenterScene = twoCenterBefore.business_scenarios[0];
const twoCenterProject = twoCenterScene.placements[0];
const twoCenterFinance = {
  ...structuredClone(twoCenterProject),
  center_key: 'construction.center.finance',
  center_label: '财务中心',
  center_sequence: 3,
  menus: twoCenterProject.menus.map(menu => ({
    ...menu,
    menu_xmlid: 'test.finance.management',
  })),
};
twoCenterProject.effective_enabled = false;
twoCenterProject.effective_menu_count = 0;
twoCenterProject.status_label = '所属业务中心已停用';
twoCenterProject.menus = twoCenterProject.menus.map(menu => ({
  ...menu,
  effective_enabled: false,
  status_label: '所属业务中心已停用',
}));
twoCenterScene.placements = [twoCenterProject, twoCenterFinance];
twoCenterScene.center_keys = [
  'construction.center.project',
  'construction.center.finance',
];
twoCenterScene.cross_center = true;
twoCenterScene.cross_center_label = '场景开关同时影响 2 个业务中心：项目中心、财务中心';
const twoCenterProjectCenter = twoCenterBefore.business_centers[0];
twoCenterProjectCenter.configured_enabled = false;
twoCenterProjectCenter.enabled_scene_count = 0;
twoCenterProjectCenter.status = 'not_enabled';
twoCenterProjectCenter.status_label = '本企业已停用';
twoCenterBefore.business_centers = [
  twoCenterProjectCenter,
  {
    ...structuredClone(twoCenterProjectCenter),
    key: 'construction.center.finance',
    name: '财务中心',
    sequence: 3,
    configured_enabled: true,
    enabled_scene_count: 1,
    status: 'enabled',
    status_label: '本企业已启用',
  },
];
twoCenterBefore.catalog_cardinality.center_count = 2;
twoCenterBefore.catalog_cardinality.placement_scenario_count = 2;

const projectOnlyCatalog = structuredClone(twoCenterBefore);
const projectOnlyScene = projectOnlyCatalog.business_scenarios[0];
const projectOnlyProject = projectOnlyScene.placements.find(
  placement => placement.center_key === 'construction.center.project',
)!;
projectOnlyProject.effective_enabled = true;
projectOnlyProject.effective_menu_count = 1;
projectOnlyProject.status_label = '本企业已启用';
projectOnlyProject.menus = projectOnlyProject.menus.map(menu => ({
  ...menu,
  effective_enabled: true,
  status_label: '本企业已启用',
  actions: [{ key: 'disable', label: '停用菜单', enabled: false }],
}));
const projectOnlyFinance = projectOnlyScene.placements.find(
  placement => placement.center_key === 'construction.center.finance',
)!;
projectOnlyFinance.effective_enabled = false;
projectOnlyFinance.effective_menu_count = 0;
projectOnlyFinance.status_label = '所属业务中心已停用';
projectOnlyFinance.menus = projectOnlyFinance.menus.map(menu => ({
  ...menu,
  effective_enabled: false,
  status_label: '所属业务中心已停用',
}));
projectOnlyCatalog.business_centers = projectOnlyCatalog.business_centers.map(center => ({
  ...center,
  configured_enabled: center.key === 'construction.center.project',
  enabled_scene_count: center.key === 'construction.center.project' ? 1 : 0,
  status: center.key === 'construction.center.project' ? 'enabled' : 'not_enabled',
  status_label: center.key === 'construction.center.project' ? '本企业已启用' : '本企业已停用',
}));

session.initStatus = 'ready';
const centerSelectionScope = effectScope();
const centerSelectionConsumer = centerSelectionScope.run(() => useScenarioActivation())!;
await flush();
pending.at(-1)!.settle(twoCenterBefore);
await flush();
session.loadAppInit = async () => {
  session.initStatus = 'loading';
  await nextTick();
  session.initStatus = 'ready';
  await nextTick();
};
const centerSelectionMutation = await nextRequest(
  () => centerSelectionConsumer.setCenterEnabled('construction.center.project', true),
);
centerSelectionMutation.request.settle(validCenterReadback(
  'center',
  ['construction.center.finance', 'construction.center.project'],
  ['construction.center.project'],
  [projectUpdate(true)],
  ['project.management'],
));
await flush();
assert.ok(centerSelectionConsumer.centerReadback.value);
assert.equal(pending.at(-1)?.intent, 'scenario.activation.catalog.get');
pending.at(-1)!.settle(projectOnlyCatalog);
await centerSelectionMutation.result;
assert.equal(
  centerSelectionConsumer.centerReadback.value,
  null,
  'center receipt clears when the latest selected-center set changes',
);
centerSelectionScope.stop();

session.loadAppInit = receiptFreshnessBootstrap;
session.initStatus = 'ready';
console.log('[business_scenario_receipt_freshness_test] PASS catalog-conflict cases=4 selection-conflict cases=1 consumer=actual');

// Enterprise setup entries preserve the originating company/page and return path.
const { withEnterpriseSetupReturnTarget } = await import('../src/app/enterpriseSetupNavigation.ts');
const setupSourceQuery = { scene_key: 'enterprise.setup', ctx: 'company-1' };
const setupReturnQuery = withEnterpriseSetupReturnTarget(setupSourceQuery, {
  sourceSceneKey: 'enterprise.setup',
  sourcePath: '/p/enterprise.setup?company_id=1',
  sourceLabel: '企业初始化',
});
assert.deepEqual(setupReturnQuery, {
  scene_key: 'enterprise.setup',
  ctx: 'company-1',
  return_url: '/p/enterprise.setup?company_id=1',
});
assert.deepEqual(setupSourceQuery, { scene_key: 'enterprise.setup', ctx: 'company-1' });
assert.equal(
  'return_url' in withEnterpriseSetupReturnTarget({}, {
    sourceSceneKey: 'workspace.home',
    sourcePath: '/s/workspace.home',
    sourceLabel: '工作台',
  }),
  false,
);
for (const entryKey of [
  'smart_construction_core.action_sc_enterprise_company',
  'smart_construction_core.action_sc_organization_department',
  'smart_construction_core.action_sc_product_job_management_v1',
  'smart_construction_core.action_sc_runtime_user_management',
  'smart_construction_core.action_sc_product_data_permission_v1',
]) {
  const query = withEnterpriseSetupReturnTarget({ entry_key: entryKey }, {
    sourceSceneKey: 'enterprise.setup',
    sourcePath: `/p/enterprise.setup?entry_key=${entryKey}`,
    sourceLabel: '企业初始化',
  });
  assert.equal(query.return_url, `/p/enterprise.setup?entry_key=${entryKey}`);
  assert.equal(query.return_label, undefined);
}

// Initialization reads one evaluated catalog and remains company-isolated.
const {
  useEnterpriseReadiness,
  requireEnterpriseInitializationCatalog,
} = await import('../src/composables/useEnterpriseReadiness.ts');
session.initStatus = 'ready';
session.recordContext = {
  ...session.recordContext,
  company_id: 2,
} as NonNullable<typeof session.recordContext>;
let diagnosis!: ReturnType<typeof useEnterpriseReadiness>;
const DiagnosisProbe = defineComponent({
  setup() {
    diagnosis = useEnterpriseReadiness();
    return () => h('div');
  },
});
const catalogueResponse = (
  company: number,
  startReady = false,
): EnterpriseInitializationCatalog => ({
  contract_version: 'enterprise_initialization.v1',
  company: { id: company, name: `Company ${company}` },
  domains: [{
      domain_id: 'D-12',
      key: 'scenario.entry',
      label: '业务范围与入口',
      group_key: 'business_scope',
      group_label: '业务范围',
      sequence: 20,
      read_intent: 'enterprise.initialization.domain.get',
      status: 'not_configured',
      status_label: startReady ? '已就绪' : '待配置',
      summary: '核对当前企业选择使用的业务。',
      facts: [{
        fact_id: 'company_enabled_scenes',
        label: '当前公司已启用业务',
        state: startReady ? 'satisfied' : 'missing',
        state_label: startReady ? '已满足' : '尚未配置',
        observed: startReady ? 1 : 0,
        observed_label: startReady ? '已启用 1 项业务' : '尚未选择业务',
        requirement: '请选择企业准备使用的业务中心。',
        source_ref: 'sc.scene.company.enablement',
        action_key: 'scenario.enablement',
        required_for_start: true,
      }],
      facts_toggle_label: '查看当前配置（1 项）',
      issues: startReady ? [] : [{
        code: 'INITIALIZATION_FACT_MISSING',
        title: '尚未选择企业业务范围',
        severity: 'warning',
        severity_label: '提醒',
        blocking: true,
        blocking_label: '必须处理',
        blocking_reason: '企业需要明确选择准备使用的业务范围。',
        message: '请选择企业准备使用的业务中心。',
        fact_id: 'company_enabled_scenes',
        action_key: 'scenario.enablement',
        actions: [],
      }],
      actions: [],
      primary_action: null,
  }],
  blocking_issue_count: startReady ? 0 : 1,
  start_ready: startReady,
  presentation: {
    title: '企业初始化',
    description: '按顺序确认配置。',
    company_context: `当前公司：Company ${company}。`,
    refresh_label: '重新检查',
    rechecking_label: '正在重新检查…',
    loading_label: '正在检查企业配置…',
    error_label: '企业配置检查失败',
    retry_label: '重试',
    forbidden_label: '当前账号无权查看企业初始化配置。',
    issues_label: '需要处理的问题',
    blocking_notice: startReady ? '' : '开始使用前，还有 1 项必须处理。',
    start: {
      label: '开始使用系统',
      title: startReady ? '已具备开始使用条件' : '暂时还不能开始使用',
      description: startReady
        ? '企业基础配置已可支持首次使用。'
        : '请先处理必须事项。',
    },
  },
  evaluated_at: '2026-12-17 00:00:00',
});
const catalogBase = pending.length;
const diagnosisApp = renderer.createApp(DiagnosisProbe);
diagnosisApp.mount(hostNode('root'));
await flush();
const initialCatalog = pending.at(-1)!;
assert.equal(initialCatalog.intent, 'enterprise.initialization.catalog.get');
assert.equal('company_id' in initialCatalog.params, false);
initialCatalog.settle(catalogueResponse(2));
await flush();
requireEnterpriseInitializationCatalog(diagnosis.catalog.value);
assert.equal(diagnosis.catalog.value?.company.id, 2);
assert.equal(diagnosis.catalog.value?.start_ready, false);
assert.equal(
  pending.length,
  catalogBase + 1,
  'catalog load must evaluate everything in one request',
);

session.recordContext = {
  ...session.recordContext,
  company_id: 1,
} as NonNullable<typeof session.recordContext>;
await flush();
const switchedCatalog = pending.at(-1)!;
assert.equal(switchedCatalog.intent, 'enterprise.initialization.catalog.get');
assert.equal('company_id' in switchedCatalog.params, false);
initialCatalog.settle(catalogueResponse(2));
switchedCatalog.settle(catalogueResponse(1));
await flush();
assert.equal(diagnosis.catalog.value?.company.id, 1);

const afterUnmount = await nextRequest(() => diagnosis.loadCatalog());
diagnosisApp.unmount();
afterUnmount.request.settle(catalogueResponse(1, true));
await afterUnmount.result;
assert.equal(diagnosis.catalog.value, null);
assert.equal(
  'return_url' in withEnterpriseSetupReturnTarget({}, {
    sourceSceneKey: 'enterprise.setup',
    sourcePath: '//unsafe',
    sourceLabel: '企业初始化',
  }),
  false,
);
console.log('[enterprise_readiness_lifecycle_test] PASS catalog-context, stale-response and unmount cases=5');
