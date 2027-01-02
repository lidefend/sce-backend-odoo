#!/usr/bin/env node
'use strict';

const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const ts = require('../../frontend/apps/web/node_modules/typescript');
const { watch, nextTick } = require('../../frontend/apps/web/node_modules/vue');
const vueRouter = require('../../frontend/apps/web/node_modules/vue-router');

const ROOT = path.resolve(__dirname, '..', '..');
const SOURCE = path.join(
  ROOT,
  'frontend/apps/web/src/app/runtime/actionViewRouteRuntime.ts',
);

function loadRuntime(sourcePath = SOURCE) {
  const source = fs.readFileSync(sourcePath, 'utf8');
  const transpiled = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2020,
      esModuleInterop: true,
    },
  }).outputText;
  const module = { exports: {} };
  const sandbox = {
    module,
    URLSearchParams,
    exports: module.exports,
    require: (name) => {
      if (name === 'vue-router') return vueRouter;
      if (name.endsWith('actionViewSurfaceContract')) return {};
      if (name.endsWith('actionViewGroupDrilldownRuntime')) {
        return loadRuntime(path.join(ROOT, 'frontend/apps/web/src/app/runtime/actionViewGroupDrilldownRuntime.ts'));
      }
      if (name.endsWith('navigationContext')) {
        return loadRuntime(path.join(ROOT, 'frontend/apps/web/src/app/navigationContext.ts'));
      }
      if (name.endsWith('routeStateTaxonomy')) {
        return loadRuntime(path.join(ROOT, 'frontend/apps/web/src/app/routeStateTaxonomy.ts'));
      }
      if (name.endsWith('workspaceContext')) {
        return { stripWorkspaceContext: (query) => ({ ...(query || {}) }) };
      }
      if (name.endsWith('actionViewGroupWindowRuntime')) {
        return { serializeGroupPageOffsets: () => '' };
      }
      if ([
        './actionViewGroupRouteSyncRuntime', './actionViewLoadRequestRuntime', '../contract/contractGap',
        '../app/activityPageRetention', '../app/activityRuntimeQuery',
      ].includes(name)) {
        return loadRuntime(path.resolve(path.dirname(sourcePath), `${name}.ts`));
      }
      if (name.endsWith('contracts/v2/pageEntry')) {
        return {
          buildPageRouteTarget: (sceneKey, query = {}) => ({
            name: 'page',
            params: { sceneKey },
            query,
          }),
        };
      }
      throw new Error(`unexpected require: ${name}`);
    },
  };
  vm.runInNewContext(transpiled, sandbox, { filename: sourcePath });
  return module.exports;
}

function assertDeepEqual(actual, expected, label) {
  const stable = (value) => {
    if (Array.isArray(value)) return value.map(stable);
    if (!value || typeof value !== 'object') return value;
    return Object.keys(value).sort().reduce((out, key) => {
      out[key] = stable(value[key]);
      return out;
    }, {});
  };
  const actualJson = JSON.stringify(stable(actual));
  const expectedJson = JSON.stringify(stable(expected));
  if (actualJson !== expectedJson) {
    throw new Error(`${label}: expected ${expectedJson}, got ${actualJson}`);
  }
}

function assertUrlEqual(actual, expected, label) {
  const normalized = (raw) => {
    const url = new URL(raw, 'https://test.invalid');
    return {
      pathname: url.pathname,
      query: Array.from(url.searchParams.entries()).sort(([left], [right]) => left.localeCompare(right)),
      hash: url.hash,
    };
  };
  assertDeepEqual(normalized(actual), normalized(expected), label);
}

function verifyListControlQuery(runtime) {
  const { resolveRoutePresetActiveFilterValue } = loadRuntime(
    path.join(ROOT, 'frontend/apps/web/src/app/runtime/actionViewRoutePresetRuntime.ts'),
  );
  const current = {
    order: 'name asc',
    search: 'old',
    list_offset: '40',
    group_offset: '2',
    group_fp: 'fingerprint',
    group_wid: 'window',
    group_wdg: 'digest',
    group_wik: 'identity',
    list_limit: '50',
    group_by: 'project_id',
    saved_filter: 'mine',
  };
  const searchQuery = runtime.buildActionViewPatchedRouteQuery(current, runtime.buildActionViewListControlPatch({ search: 'new' }));
  assert.deepEqual({ ...searchQuery }, {
    search: 'new',
    order: 'name asc',
    list_limit: '50',
    group_by: 'project_id',
    saved_filter: 'mine',
  }, 'a search resets pagination without dropping the current sort, group and saved filter');
  const legacyQuery = runtime.buildActionViewPatchedRouteQuery({ sort: 'name desc', search: 'old' }, runtime.buildActionViewListControlPatch({
    search: undefined,
    field_filter: 'encoded-filter',
  }));
  assert.deepEqual({ ...legacyQuery }, {
    order: 'name desc',
    field_filter: 'encoded-filter',
  }, 'legacy sort is carried into the canonical order key and clearing search removes it');
  assertDeepEqual(['active', 'archived', '', 'invalid'].map(resolveRoutePresetActiveFilterValue),
    ['active', 'archived', 'all', 'all'], 'active-state selection follows the committed query, including its absence');
}

function verifyGroupedListControls(runtime) {
  const modulePath = (file) => path.join(ROOT, 'frontend/apps/web/src/app/runtime', file);
  const groupWindowRuntime = loadRuntime(modulePath('actionViewGroupWindowRuntime.ts'));
  const {
    buildGroupWindowRouteSyncPlan,
    mergeGroupWindowSyncPatches,
    parseGroupPageOffsets,
    serializeGroupPageOffsets,
  } = groupWindowRuntime;
  const pageOffsets = { 'name:a': 3, 'name:50%': 9, 'name:a:b': 6 };
  assert.deepEqual({ ...parseGroupPageOffsets(serializeGroupPageOffsets(pageOffsets)) }, pageOffsets,
    'stored offsets restore the original group keys without encoded aliases');
  assert.deepEqual({ ...parseGroupPageOffsets('name:50%:9') }, { 'name:50%': 9 },
    'unescaped percent in a legacy group key does not break the rest of the route');
  const { resolveRouteSelectionState } = loadRuntime(modulePath('actionViewContractLoadRuntime.ts'));
  const { useActionViewGroupRuntime } = loadRuntime(modulePath('useActionViewGroupRuntime.ts'));
  const { mergeActivityRuntimeRouteQuery } = loadRuntime(path.join(ROOT, 'frontend/apps/web/src/app/activityRuntimeQuery.ts'));
  const cleared = runtime.buildActionViewPatchedRouteQuery({
    search: 'old', order: 'name asc', active_filter: 'active', field_filter: 'encoded', preset: 'recommended',
    preset_filter: 'open', saved_filter: 'mine', list_offset: '40', group_by: 'project_id', group_value: 'Project',
    group_sort: 'asc', group_collapsed: 'old', group_page: 'old:1', group_sample_limit: '6', group_offset: '8',
    group_fp: 'fingerprint', group_wid: 'window', group_wdg: 'digest', group_wik: 'identity', ctx_source: 'workspace',
  }, runtime.buildActionViewClearListConditionsPatch());
  assert.equal(cleared.order, 'name asc', 'clear-all preserves current order');
  assert.equal(cleared.ctx_source, 'workspace', 'clear-all preserves navigation context');
  assert.equal(cleared.saved_filter_cleared, '1');
  assert.equal(cleared.group_by_cleared, '1');
  assert.equal(cleared.analysis_filters_cleared, '1', 'clear-all clears list and analysis filters together');
  assert.equal(cleared.analysis_panel, '{}', 'clear-all clears the dependent analysis panel selection');
  assert.equal(cleared.preset_filter, undefined);
  assert.equal(cleared.analysis_filters, undefined);
  const reopened = new URL(mergeActivityRuntimeRouteQuery('/p/list#board', cleared), 'https://test.invalid');
  assert.equal(reopened.searchParams.get('saved_filter_cleared'), '1');
  assert.equal(reopened.searchParams.get('analysis_filters_cleared'), '1');
  assert.equal(reopened.hash, '#board');
  const savedFilterInput = { activeSavedFilterKey: 'mine', savedFilterChips: [{ key: 'mine', isDefault: true }] };
  assert.equal(resolveRouteSelectionState(savedFilterInput).activeSavedFilterKey, 'mine');
  assert.equal(resolveRouteSelectionState({ ...savedFilterInput, routeSavedFilterClearedRaw: '1', routeSavedFilterRaw: 'mine' }).activeSavedFilterKey, '');

  const nativeDefaults = {
    useNativeDefaults: true,
    savedFilterChips: [],
    contractFiltersRaw: [{ key: 'open', default: true }, { key: 'late' }],
    groupByChips: [{ field: 'state', isDefault: true }, { field: 'project_id', isDefault: true }],
  };
  assert.deepEqual({ ...resolveRouteSelectionState(nativeDefaults) }, {
    activeContractFilterKey: 'open', activeSavedFilterKey: '', activeGroupByField: 'state',
  }, 'the first list load uses the named filter and highest-priority grouping');
  assert.deepEqual({
    ...resolveRouteSelectionState({ ...nativeDefaults, routeFilterRaw: 'late', routeGroupByRaw: 'project_id' }),
  }, { activeContractFilterKey: 'late', activeSavedFilterKey: '', activeGroupByField: 'project_id' });
  assert.deepEqual({
    ...resolveRouteSelectionState({ ...nativeDefaults, routeFilterClearedRaw: '1', routeGroupClearedRaw: '1' }),
  }, { activeContractFilterKey: '', activeSavedFilterKey: '', activeGroupByField: '' },
  'cleared controls suppress defaults on reload');
  const { buildDurableSessionSnapshot, decodeDurableSessionSnapshot } = loadRuntime(
    path.join(ROOT, 'frontend/apps/web/src/stores/sessionPersistence.ts'),
  );
  const savedSnapshot = buildDurableSessionSnapshot({
    activityPages: [{ key: 'list', kind: 'menu_action', route: '/p/list#board', runtime_query: cleared }],
  });
  const restoredPage = decodeDurableSessionSnapshot(JSON.stringify(savedSnapshot)).snapshot.activityPages[0];
  const reloaded = new URL(mergeActivityRuntimeRouteQuery(restoredPage.route, restoredPage.runtime_query), reopened.origin);
  const { resolveFilterDomain, mergeSceneDomain } = loadRuntime(modulePath('actionViewRequestRuntime.ts'));
  const { resolveLoadListDomainState } = loadRuntime(modulePath('actionViewLoadRouteRequestRuntime.ts'));
  const actionDomain = [['direction', '=', 'in']];
  const filterChips = [{ key: 'open', domain: [['state', '=', 'posted']] }];
  const domainInputs = {
    metaDomainRaw: actionDomain,
    sceneFiltersRaw: [],
    mergeSceneDomainFn: mergeSceneDomain,
    mergeActiveFilterDomainFn: (domain) => domain,
  };
  for (const route of [null, reopened, reloaded]) {
    const selection = resolveRouteSelectionState({
      ...nativeDefaults,
      routeFilterClearedRaw: route?.searchParams.get('analysis_filters_cleared'),
    });
    assert.equal(selection.activeContractFilterKey, route ? '' : 'open', 'returning to or reloading an activity preserves the explicit clear');
    const { activeDomain } = resolveLoadListDomainState({
      ...domainInputs,
      effectiveFilterDomain: resolveFilterDomain(filterChips, selection.activeContractFilterKey),
    });
    assertDeepEqual(activeDomain, route ? actionDomain : [['state', '=', 'posted'], ...actionDomain],
      'the default narrows the fixed Action domain and clearing it preserves the fixed condition');
  }
  assert.deepEqual({
    ...resolveRouteSelectionState({ ...nativeDefaults, ...savedFilterInput }),
  }, { activeContractFilterKey: '', activeSavedFilterKey: 'mine', activeGroupByField: '' },
  'a default favorite owns the saved selection');

  const key = { value: 'old-group' };
  const domain = { value: [['name', '=', 'Old']] };
  let commit;
  const patches = [];
  const displayPatches = [];
  const controls = useActionViewGroupRuntime({
    activeGroupSummaryKey: key,
    activeGroupSummaryDomain: domain,
    groupWindowPrevOffset: { value: null },
    groupWindowNextOffset: { value: 8 },
    listProfile: { value: { grouping: { sample_limits: [3, 6], default_sample_limit: 3 } } },
    applyRoutePatchAndReload: (patch, applyCommittedState) => {
      patches.push(patch);
      commit = applyCommittedState;
    },
    syncRoutePatch: (patch) => displayPatches.push(patch),
  });
  controls.handleOpenGroupedRows({ key: 'new-group', label: 'New', count: 50, domain: [['name', '=', 'New']] });
  assert.equal(key.value, 'old-group', 'group drilldown only replaces the domain after commitment');
  commit();
  assert.equal(key.value, 'new-group');
  assert.deepEqual(domain.value, [['name', '=', 'New']]);
  controls.handleGroupWindowNext();
  controls.handleGroupSampleLimitChange(6);
  controls.handleGroupSortChange('asc');
  controls.handleGroupCollapsedChange(['a', 'b']);
  assert.equal(patches[1].group_offset, 8);
  assert.equal(patches[2].group_sample_limit, 6);
  assert.ok(Object.hasOwn(patches[2], 'group_page') && patches[2].group_page === undefined);
  assert.equal(displayPatches[0].group_sort, 'asc');
  assert.equal(displayPatches[1].group_collapsed, 'a,b');

  const groupIdentityKeys = ['group_fp', 'group_wid', 'group_wdg', 'group_wik'];
  const responseGroupWindow = {
    groupQueryFingerprint: 'response-fingerprint',
    groupWindowId: 'response-window',
    groupWindowDigest: 'response-digest',
    groupWindowIdentityKey: 'response-key',
  };
  const groupedListOptions = {
    searchTerm: '',
    sortValue: 'name asc',
    filterValue: 'all',
    groupSampleLimit: 3,
    groupSort: 'desc',
    collapsedGroupKeys: [],
    activeGroupByField: 'project_id',
    ...responseGroupWindow,
  };
  const firstWindowPatch = runtime.buildActionViewListStatePatch({
    ...groupedListOptions,
    groupPage: '',
    groupWindowOffset: 0,
  });
  for (const key of groupIdentityKeys) {
    assert.equal(firstWindowPatch[key], undefined, `${key} must be omitted from the first grouped window`);
  }
  const staleGroupedQuery = {
    group_by: 'project_id',
    group_offset: '8',
    group_fp: 'stale-fingerprint',
    group_wid: 'stale-window',
    group_wdg: 'stale-digest',
    group_wik: 'stale-key',
  };
  const firstWindowQuery = runtime.buildActionViewSyncedRouteQuery(staleGroupedQuery, {
    ...groupedListOptions,
    groupPageOffsets: {},
    groupWindowOffset: 0,
  });
  assert.equal(firstWindowQuery.group_by, 'project_id');
  assert.equal(firstWindowQuery.group_offset, undefined);
  for (const key of groupIdentityKeys) {
    assert.equal(Object.hasOwn(firstWindowQuery, key), false, `${key} must be cleared when returning to the first window`);
  }
  const listControlQuery = runtime.buildActionViewPatchedRouteQuery(staleGroupedQuery,
    runtime.buildActionViewListControlPatch({ search: 'changed' }));
  for (const key of groupIdentityKeys) {
    assert.equal(Object.hasOwn(listControlQuery, key), false, `${key} must be cleared when a list query resets pagination`);
  }

  const laterWindowQuery = runtime.buildActionViewSyncedRouteQuery({}, {
    ...groupedListOptions,
    groupPageOffsets: {},
    groupWindowOffset: 8,
  });
  assert.equal(laterWindowQuery.group_offset, 8);
  assert.equal(laterWindowQuery.group_fp, responseGroupWindow.groupQueryFingerprint);
  assert.equal(laterWindowQuery.group_wid, responseGroupWindow.groupWindowId);
  assert.equal(laterWindowQuery.group_wdg, responseGroupWindow.groupWindowDigest);
  assert.equal(laterWindowQuery.group_wik, responseGroupWindow.groupWindowIdentityKey);

  const planOptions = {
    activeGroupByField: 'project_id',
    responseGroupFingerprint: 'response-fingerprint',
    groupWindowId: 'response-window',
    groupWindowDigest: 'response-digest',
    groupWindowIdentityKey: 'response-key',
    routeGroupFingerprint: '',
    routeGroupWindowId: '',
    routeGroupWindowDigest: '',
    routeGroupWindowIdentityKey: '',
  };
  assertDeepEqual(buildGroupWindowRouteSyncPlan({
    ...planOptions,
    effectiveGroupOffset: 0,
  }), {
    resetPatch: null,
    syncPatches: [],
  }, 'the first window does not synchronize response identities into the URL');
  assertDeepEqual(buildGroupWindowRouteSyncPlan({
    ...planOptions,
    activeGroupByField: '',
    effectiveGroupOffset: 0,
    routeGroupFingerprint: 'stale-fingerprint',
    routeGroupWindowId: 'stale-window',
    routeGroupWindowDigest: 'stale-digest',
    routeGroupWindowIdentityKey: 'stale-key',
  }).syncPatches, [{
    group_fp: undefined,
    group_wid: undefined,
    group_wdg: undefined,
    group_wik: undefined,
  }], 'legacy first-window identities are cleared when no group field is active');

  const staleFirstWindowPlan = buildGroupWindowRouteSyncPlan({
    ...planOptions,
    effectiveGroupOffset: 0,
    routeGroupFingerprint: 'stale-fingerprint',
    routeGroupWindowId: 'stale-window',
    routeGroupWindowDigest: 'stale-digest',
    routeGroupWindowIdentityKey: 'stale-key',
  });
  const staleFirstWindowPatch = mergeGroupWindowSyncPatches(staleFirstWindowPlan.syncPatches);
  const clearedFirstWindowQuery = runtime.buildActionViewPatchedRouteQuery(staleGroupedQuery, staleFirstWindowPatch);
  for (const key of groupIdentityKeys) {
    assert.equal(Object.hasOwn(clearedFirstWindowQuery, key), false, `${key} must not survive a first-window refresh`);
  }

  const laterWindowPlan = buildGroupWindowRouteSyncPlan({
    ...planOptions,
    effectiveGroupOffset: 8,
  });
  const laterWindowPatch = mergeGroupWindowSyncPatches(laterWindowPlan.syncPatches);
  const synchronizedLaterWindowQuery = runtime.buildActionViewPatchedRouteQuery({
    group_by: 'project_id',
    group_offset: '8',
  }, laterWindowPatch);
  assert.equal(synchronizedLaterWindowQuery.group_fp, planOptions.responseGroupFingerprint);
  assert.equal(synchronizedLaterWindowQuery.group_wid, planOptions.groupWindowId);
  assert.equal(synchronizedLaterWindowQuery.group_wdg, planOptions.groupWindowDigest);
  assert.equal(synchronizedLaterWindowQuery.group_wik, planOptions.groupWindowIdentityKey);

  const mismatchedWindowPlan = buildGroupWindowRouteSyncPlan({
    ...planOptions,
    effectiveGroupOffset: 8,
    routeGroupFingerprint: 'stale-fingerprint',
    routeGroupWindowId: 'stale-window',
    routeGroupWindowDigest: 'stale-digest',
    routeGroupWindowIdentityKey: 'stale-key',
  });
  assert.ok(mismatchedWindowPlan.resetPatch, 'a mismatched later window resets to a legal first window');
  const resetMismatchedWindowQuery = runtime.buildActionViewPatchedRouteQuery({
    ...staleGroupedQuery,
    group_page: 'project_id:3',
    group_collapsed: 'project_id:1',
  }, mismatchedWindowPlan.resetPatch);
  assert.equal(resetMismatchedWindowQuery.group_by, 'project_id');
  for (const key of ['group_offset', 'group_page', 'group_collapsed', ...groupIdentityKeys]) {
    assert.equal(Object.hasOwn(resetMismatchedWindowQuery, key), false, `${key} must be cleared by an identity reset`);
  }

  const { buildGroupWindowMovePatch } = loadRuntime(modulePath('actionViewGroupDrilldownRuntime.ts'));
  assert.equal(buildGroupWindowMovePatch(0).group_fp, undefined, 'moving back to the first window clears group_fp before reload');
}

async function verifyListQueryNavigation() {
  const { createActionViewQueryNavigation } = loadRuntime(
    path.join(ROOT, 'frontend/apps/web/src/app/runtime/actionViewNavigationApplyRuntime.ts'),
  );
  const router = vueRouter.createRouter({
    history: vueRouter.createMemoryHistory(),
    routes: [{ path: '/p/:sceneKey', component: {} }],
  });
  await router.push('/p/list?search=initial#list');
  const { replaceQuery, consumeCallerOwnedReload } = createActionViewQueryNavigation(router);
  const watcherLoads = [];
  const stopWatch = watch(
    () => router.currentRoute.value.fullPath,
    (fullPath) => {
      if (!consumeCallerOwnedReload(fullPath)) watcherLoads.push(fullPath);
    },
  );
  router.beforeEach((to) => {
    if (to.query.search === 'denied') return false;
    if (to.query.search === 'error') throw new Error('guard rejected the query');
    if (to.query.search === 'redirect') return '/p/list?search=redirected#list';
  });
  router.onError(() => {});

  assertDeepEqual(await replaceQuery({ search: 'owned' }, true), 'committed', 'caller-owned query is committed');
  assertDeepEqual(router.currentRoute.value.fullPath, '/p/list?search=owned#list', 'query replacement preserves the fragment');
  assertDeepEqual(watcherLoads, [], 'successful caller-owned query does not load twice');
  assertDeepEqual(await replaceQuery({ search: 'owned' }, true), 'unchanged', 'duplicate replacement reports an unchanged query');
  await router.push('/p/list?search=external#list');
  assertDeepEqual(watcherLoads.splice(0), ['/p/list?search=external#list'], 'duplicate replacement does not swallow the next route load');

  assertDeepEqual(await replaceQuery({ search: 'denied' }, true), 'failed', 'aborted query is reported as failed');
  assertDeepEqual(await replaceQuery({ search: 'error' }, true), 'failed', 'guard error is reported as failed');
  const superseded = replaceQuery({ search: 'latest' }, true);
  const latest = replaceQuery({ search: 'latest' }, true);
  assertDeepEqual(await superseded, 'failed', 'superseded same-target sync is reported as failed');
  assertDeepEqual(await latest, 'committed', 'latest same-target sync retains ownership');
  assertDeepEqual(watcherLoads, [], 'superseded cleanup does not allow a duplicate load');

  assertDeepEqual(await replaceQuery({ search: 'redirect' }, true), 'failed', 'redirect did not commit the requested query');
  assertDeepEqual(await replaceQuery({ search: 'patched' }), 'committed', 'route-owned patch commits');
  await nextTick();
  assertDeepEqual(watcherLoads, ['/p/list?search=redirected#list', '/p/list?search=patched#list'], 'redirect and route-owned patch are loaded by the watcher');
  stopWatch();
}

async function verifyRouteStateNavigationLifecycle(runtime) {
  const navigation = loadRuntime(path.join(
    ROOT,
    'frontend/apps/web/src/app/navigationContext.ts',
  ));
  const router = vueRouter.createRouter({
    history: vueRouter.createMemoryHistory(),
    routes: [{ path: '/p/:sceneKey', name: 'page', component: {} }],
  });
  const identityKeys = ['group_fp', 'group_wid', 'group_wdg', 'group_wik'];
  const responseGroupWindow = {
    groupQueryFingerprint: 'response-fingerprint',
    groupWindowId: 'response-window',
    groupWindowDigest: 'response-digest',
    groupWindowIdentityKey: 'response-key',
  };
  const listOptions = {
    searchTerm: 'open',
    sortValue: 'name asc',
    filterValue: 'all',
    groupSampleLimit: 3,
    groupSort: 'desc',
    collapsedGroupKeys: [],
    activeGroupByField: 'state',
    listOffset: 40,
    ...responseGroupWindow,
  };
  await router.push({
    name: 'page',
    params: { sceneKey: 'plan' },
    query: {
      search: 'open',
      group_by: 'state',
      list_limit: '50',
      company_id: '9',
      focus_step: '2',
    },
  });
  await router.replace({
    ...router.currentRoute.value,
    query: runtime.buildActionViewSyncedRouteQuery(router.currentRoute.value.query, {
      ...listOptions,
      groupPageOffsets: {},
      groupWindowOffset: 0,
    }),
  });
  const firstWindowPath = router.currentRoute.value.fullPath;
  assert.equal(router.currentRoute.value.query.company_id, undefined, 'first-window URL drops authorization facts');
  assert.equal(router.currentRoute.value.query.focus_step, undefined, 'first-window URL drops temporary focus');
  assert.equal(router.currentRoute.value.query.group_by, 'state');

  await router.push({
    name: 'page',
    params: { sceneKey: 'plan' },
    query: runtime.buildActionViewSyncedRouteQuery(router.currentRoute.value.query, {
      ...listOptions,
      groupPageOffsets: {},
      groupWindowOffset: 8,
    }),
  });
  const laterWindowPath = router.currentRoute.value.fullPath;
  assert.equal(router.currentRoute.value.query.group_offset, '8');
  assert.equal(router.currentRoute.value.query.list_offset, '40');
  for (const key of identityKeys) {
    assert.equal(router.currentRoute.value.query[key], responseGroupWindow[
      key === 'group_fp' ? 'groupQueryFingerprint'
        : key === 'group_wid' ? 'groupWindowId'
          : key === 'group_wdg' ? 'groupWindowDigest' : 'groupWindowIdentityKey'
    ], `${key} is retained on a later grouped window`);
  }

  router.back();
  await nextTick();
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(router.currentRoute.value.fullPath, firstWindowPath, 'browser back restores the identity-free first window');
  router.forward();
  await nextTick();
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(router.currentRoute.value.fullPath, laterWindowPath, 'browser forward restores the later grouped window');

  const copiedLinkRouter = vueRouter.createRouter({
    history: vueRouter.createMemoryHistory(),
    routes: [{ path: '/p/:sceneKey', name: 'page', component: {} }],
  });
  await copiedLinkRouter.push(laterWindowPath);
  for (const key of ['group_offset', 'group_fp', 'group_wid', 'group_wdg', 'group_wik', 'list_offset']) {
    assert.equal(copiedLinkRouter.currentRoute.value.query[key], router.currentRoute.value.query[key],
      `copied link and new-tab restoration retain ${key}`);
  }

  const crossSceneQuery = navigation.pickContractNavQuery({
    ...copiedLinkRouter.currentRoute.value.query,
    company_id: '9',
    focus_step: '2',
    panel_open: '1',
  });
  assert.equal(crossSceneQuery.search, 'open');
  assert.equal(crossSceneQuery.group_by, 'state');
  for (const key of ['group_offset', 'group_fp', 'group_wid', 'group_wdg', 'group_wik', 'list_offset',
    'company_id', 'focus_step', 'panel_open']) {
    assert.equal(Object.hasOwn(crossSceneQuery, key), false, `cross-scene navigation excludes ${key}`);
  }
  await copiedLinkRouter.push({
    name: 'page',
    params: { sceneKey: 'contract' },
    query: crossSceneQuery,
  });
  assert.equal(copiedLinkRouter.currentRoute.value.params.sceneKey, 'contract');

  await router.push({
    name: 'page',
    params: { sceneKey: 'plan' },
    query: {
      record_id: '17',
      render_profile: 'readonly',
      view_id: '31',
      company_id: '9',
      focus_step: '2',
    },
  });
  await router.replace({
    ...router.currentRoute.value,
    query: navigation.pickCurrentPageContractNavQuery(router.currentRoute.value.query, {
      render_profile: 'edit',
    }),
  });
  assert.equal(router.currentRoute.value.query.record_id, '17', 'same-page edit retains record identity');
  assert.equal(router.currentRoute.value.query.render_profile, 'edit');
  assert.equal(router.currentRoute.value.query.view_id, '31');
  assert.equal(router.currentRoute.value.query.company_id, undefined, 'same-page edit never restores authorization facts');
  assert.equal(router.currentRoute.value.query.focus_step, undefined, 'same-page edit never restores temporary focus');
}

async function main() {
  const runtime = loadRuntime();
  verifyListControlQuery(runtime);
  verifyGroupedListControls(runtime);
  const activityQuery = loadRuntime(path.join(ROOT, 'frontend/apps/web/src/app/activityRuntimeQuery.ts'));
  const normalize = activityQuery.normalizeActivityRuntimeRouteQuery;
  if (typeof normalize !== 'function') {
    throw new Error('normalizeActivityRuntimeRouteQuery must be exported');
  }

  assertDeepEqual(
    normalize({
      search: '  abc  ',
      active_filter: 'active',
      saved_filter: 'mine',
      group_by: 'project_id',
      group_sort: 'DESC',
      group_page: ['  a:1 ', '', 'b:2'],
      preset: 'recommended',
      view_mode: 'pivot',
      analysis_filters: 'labor',
      analysis_periods: '{"report_date":["last_month"]}',
      company_id: '9',
      focus_step: '2',
      open_list_search: '1',
      ignored: 'drop',
    }),
    {
      search: 'abc',
      active_filter: 'active',
      saved_filter: 'mine',
      group_by: 'project_id',
      group_sort: 'DESC',
      group_page: ['a:1', 'b:2'],
      preset: 'recommended',
      analysis_filters: 'labor',
      analysis_periods: '{"report_date":["last_month"]}',
    },
    'whitelist and trim route query',
  );

  assertDeepEqual(
    normalize({
      q: '  free text ',
      active_filter: 'deleted',
      group_sort: 'sideways',
      group_offset: 5,
      group_fp: ' fp ',
    }),
    {
      q: 'free text',
      group_offset: '5',
      group_fp: 'fp',
    },
    'drop invalid active filter and group sort',
  );

  assertDeepEqual(
    normalize({
      search: '',
      group_collapsed: [' ', 'group-a'],
      group_wid: null,
      group_wdg: undefined,
      group_wik: ' key ',
    }),
    {
      group_collapsed: ['group-a'],
      group_wik: 'key',
    },
    'drop empty scalar and array values',
  );

  const query = normalize({
    field_filter: '{"field":"name","value":"北区"}',
    order: 'name asc',
    list_offset: 40,
    group_by_cleared: true,
    preset_filter: 'ready',
    context_raw: '{"company_id":9}',
    menu_id: 12,
    record_id: 99,
    preview_token: 'not-retained',
    q: { not: 'a scalar' },
  });
  assertDeepEqual(query, {
    order: 'name asc',
    field_filter: '{"field":"name","value":"北区"}',
    preset_filter: 'ready',
    list_offset: '40',
    group_by_cleared: 'true',
  }, 'keep route presentation state and exclude route identity and authority');
  assertDeepEqual(activityQuery.readActivityListOffset(['40', '20']), 40, 'restore the active page offset');
  assertDeepEqual(activityQuery.readActivityListOffset('invalid'), 0, 'malformed pagination never sends a non-finite offset');
  const restored = activityQuery.mergeActivityRuntimeRouteQuery(
    '/p/project.list?record_id=17&order=id+desc&company_id=9&focus_step=2#notes#part',
    { ...query, record_id: '99', preview_token: 'not-retained' },
  );
  assertUrlEqual(restored,
    '/p/project.list?record_id=17&order=name+asc&field_filter=%7B%22field%22%3A%22name%22%2C%22value%22%3A%22%E5%8C%97%E5%8C%BA%22%7D&preset_filter=ready&list_offset=40&group_by_cleared=true#notes#part',
    'restore only runtime fields while preserving record identity and the complete fragment');
  assertDeepEqual(normalize({ view_mode: 'form', group_sort: 'invalid' }), undefined, 'a query without runtime state produces no snapshot');

  assertDeepEqual(
    runtime.buildScenePageRouteTarget({
      sceneKey: 'portal.user_admin',
      query: { record_id: '16', render_profile: 'edit' },
    }),
    {
      name: 'page',
      params: { sceneKey: 'portal.user_admin' },
      query: { record_id: '16', render_profile: 'edit' },
    },
    'continue processing keeps the effective Scene identity and record context',
  );

  await verifyListQueryNavigation();
  await verifyRouteStateNavigationLifecycle(runtime);
  console.log('[action_view_route_runtime_smoke] PASS');
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
