import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createPinia, setActivePinia } from 'pinia';
import { ref } from 'vue';
import { createMemoryHistory, createRouter } from 'vue-router';
import { usePublishedPageHeaderActions } from '../src/app/action_runtime/usePublishedPageHeaderActions';
import { usePageContract } from '../src/app/pageContract';
import { useSessionStore } from '../src/stores/session';

const refresh = { key: 'refresh_page', label: '已发布的刷新', intent: 'api.data' };
const landing = { key: 'open_workbench', label: '返回首页', intent: 'ui.contract' };

function fixture(pageKey = 'scene_health', onRefresh: () => void | Promise<void> = () => {}) {
  const pinia = createPinia();
  setActivePinia(pinia);
  const session = useSessionStore(pinia);
  const component = { render: () => null };
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component },
      { path: '/my-work', component },
      { path: '/p/:sceneKey', name: 'page', component },
    ],
  });
  const query = ref({ preset: 'recent' });
  const loading = ref(false);
  const runtime = usePublishedPageHeaderActions({
    pageKey,
    pageContract: usePageContract(pageKey),
    router,
    onRefresh,
    isBusy: () => loading.value,
    query: () => query.value,
  });

  function publish(globalActions: Array<typeof refresh> | undefined, actions: Record<string, unknown>) {
    session.pageContracts = {
      [pageKey]: {
        page_orchestration: {
          contract_version: '2.0.0',
          schema_version: '2.0.0',
          page: { global_actions: globalActions },
          action_schema: { actions },
        },
      },
    };
  }
  return { ...runtime, router, session, publish, query, loading };
}

test('a published refresh runs exactly once on each utility page', async () => {
  for (const page of ['menu', 'scene_health', 'usage_analytics', 'scene_packages']) {
    let reads = 0;
    const view = fixture(page, () => { reads += 1; });
    view.publish([refresh], { refresh_page: { target: { kind: 'page.refresh' } } });
    assert.deepEqual(view.headerActions.value, [{ key: refresh.key, label: refresh.label }]);
    await view.executeHeaderAction(refresh.key);
    assert.equal(reads, 1, page);
    assert.equal(view.headerActionDefect.value, null);
  }
});

test('missing, empty and hidden declarations do not offer or run refresh', async () => {
  let reads = 0;
  const view = fixture('scene_health', () => { reads += 1; });
  const action = { target: { kind: 'page.refresh' } };
  await view.executeHeaderAction(refresh.key);
  assert.deepEqual(view.headerActions.value, []);

  view.publish([], { refresh_page: action });
  await view.executeHeaderAction(refresh.key);
  assert.deepEqual(view.headerActions.value, []);
  assert.equal(view.headerActionDefect.value, null);

  view.publish([refresh], { refresh_page: { ...action, visibility: { capabilities: ['health.report'] } } });
  await view.executeHeaderAction(refresh.key);
  assert.deepEqual(view.headerActions.value, []);
  assert.equal(view.headerActionDefect.value, null);
  assert.equal(reads, 0);

  view.session.capabilities = ['health.report'];
  await view.executeHeaderAction(refresh.key);
  assert.equal(reads, 1);
  view.session.capabilities = [];
  await view.executeHeaderAction(refresh.key);
  assert.equal(reads, 1);

  view.publish(undefined, { refresh_page: action });
  assert.match(view.headerActionDefect.value?.missing || '', /page\.global_actions$/);
});

test('declared actions with missing or malformed targets expose the precise contract defect without execution', async () => {
  let reads = 0;
  const view = fixture('menu', () => { reads += 1; });
  view.publish([refresh, landing], { open_workbench: { target: { scene_key: 'workspace.home' } } });
  assert.deepEqual(view.headerActions.value, []);
  assert.match(view.headerActionDefect.value?.missing || '', /refresh_page\.target$/);
  await view.executeHeaderAction(refresh.key);
  await view.executeHeaderAction(landing.key);
  assert.equal(reads, 0);
  assert.equal(view.router.currentRoute.value.name, undefined);

  view.publish([landing], { open_workbench: { target: { kind: 'route.path', path: '//elsewhere' } } });
  assert.match(view.headerActionDefect.value?.missing || '', /open_workbench\.target\.path$/);
  assert.deepEqual(view.headerActions.value, []);
});

test('duplicate declarations disable only the ambiguous action and keep the declared scene destination', async () => {
  const view = fixture();
  view.publish([refresh, refresh, landing], {
    refresh_page: { target: { kind: 'page.refresh' } },
    open_workbench: { target: { kind: 'scene.key', scene_key: 'workspace.home' } },
  });
  assert.deepEqual(view.headerActions.value, [{ key: landing.key, label: landing.label }]);
  assert.match(view.headerActionDefect.value?.missing || '', /global_actions\[refresh_page\]/);
  await view.executeHeaderAction(landing.key);
  assert.equal(view.router.currentRoute.value.fullPath, '/p/workspace.home?preset=recent');
});

test('route targets use the current page context and independent action names', async () => {
  let reads = 0;
  const view = fixture('menu', () => { reads += 1; });
  view.publish([refresh], { refresh_page: { target: { kind: 'route.path', path: '/my-work' } } });
  view.query.value = { preset: 'assigned' };
  await view.executeHeaderAction(refresh.key);
  assert.equal(reads, 0);
  assert.equal(view.router.currentRoute.value.fullPath, '/my-work?preset=assigned');
});

test('header dispatch ignores reentry and respects the page loader busy state', async () => {
  let reads = 0;
  let release = () => {};
  const work = new Promise<void>((resolve) => { release = resolve; });
  const view = fixture('scene_packages', () => { reads += 1; return work; });
  view.publish([refresh], { refresh_page: { target: { kind: 'page.refresh' } } });
  view.loading.value = true;
  await view.executeHeaderAction(refresh.key);
  assert.equal(reads, 0);
  view.loading.value = false;

  const operation = view.executeHeaderAction(refresh.key);
  assert.equal(view.headerActionBusy.value, true);
  await view.executeHeaderAction(refresh.key);
  assert.equal(reads, 1);
  release();
  await operation;
  assert.equal(view.headerActionBusy.value, false);
});

test('a valid target without a page header implementation reports a capability gap', async () => {
  const view = fixture();
  view.publish([landing], { open_workbench: { target: { kind: 'menu.first_reachable' } } });
  assert.deepEqual(view.headerActions.value, []);
  assert.equal(view.headerActionDefect.value?.kind, 'frontend_capability_gap');
  await view.executeHeaderAction(landing.key);
  assert.equal(view.router.currentRoute.value.fullPath, '/');
});
