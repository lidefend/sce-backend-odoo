import assert from 'node:assert/strict';
import { computed, ref } from 'vue';
import {
  buildCanonicalSceneRouteTarget,
  normalizeEmbeddedSceneQuery,
  stripCanonicalSceneIdentityQuery,
} from '../src/app/routeQuery';
import { pickContractNavQuery, pickCurrentPageContractNavQuery } from '../src/app/navigationContext';
import {
  readRouteTransientState,
  ROUTE_TRANSIENT_STATE_KEY,
  routeTransientHistoryState,
} from '../src/app/routeTransientState';
import { useBusinessConfigNavigation } from '../src/views/businessConfigSurface/useBusinessConfigNavigation';
import { resolveRoutePresetAppliedLabel } from '../src/app/runtime/actionViewRoutePresetRuntime';
import {
  buildActionViewFilterPatch,
  buildActionViewModeSwitchState,
  resolveActionViewFilterSelection,
} from '../src/app/runtime/actionViewRouteRuntime';

assert.deepEqual(
  pickContractNavQuery({ view_mode: 'pivot', analysis_group: 'group_project', search: 'labor' }, { view_mode: 'graph' }),
  { view_mode: 'graph', analysis_group: 'group_project', search: 'labor' },
);
assert.deepEqual(
  pickContractNavQuery({ analysis_group: 'group_project' }, { analysis_group: undefined, analysis_group_cleared: '1' }),
  { analysis_group_cleared: '1' },
);
const pivotFilter = pickContractNavQuery({}, buildActionViewFilterPatch(['labor']));
assert.deepEqual(pivotFilter, { preset_filter: 'labor' });
assert.deepEqual(resolveActionViewFilterSelection(pivotFilter), ['labor']);
const multiFilter = pickContractNavQuery(pivotFilter, buildActionViewFilterPatch(['labor', 'subcontract']));
assert.deepEqual(multiFilter, { analysis_filters: ['labor', 'subcontract'] });
assert.deepEqual(resolveActionViewFilterSelection(multiFilter), ['labor', 'subcontract']);
const graphSwitch = buildActionViewModeSwitchState(multiFilter, 'graph');
assert.deepEqual(
  pickContractNavQuery(multiFilter, graphSwitch.patch),
  { analysis_filters: ['labor', 'subcontract'], view_mode: 'graph' },
  'pivot and graph share the full analysis filter combination',
);
assert.deepEqual(
  buildActionViewModeSwitchState(multiFilter, 'tree'),
  { blocked: true, patch: {} },
  'a multi-filter analysis selection cannot silently become an unfiltered list',
);
const listFromPivot = pickContractNavQuery(
  pivotFilter,
  buildActionViewModeSwitchState(pivotFilter, 'tree').patch,
);
assert.deepEqual(
  listFromPivot,
  { preset_filter: 'labor', view_mode: 'tree' },
  'a single pivot filter is delivered unchanged to the list',
);
const listSelection = pickContractNavQuery(multiFilter, buildActionViewFilterPatch(['subcontract']));
assert.deepEqual(listSelection, { preset_filter: 'subcontract' });
assert.deepEqual(resolveActionViewFilterSelection(listSelection), ['subcontract']);
const analysisSwitch = buildActionViewModeSwitchState(listSelection, 'pivot');
assert.deepEqual(
  pickContractNavQuery(listSelection, analysisSwitch.patch),
  { preset_filter: 'subcontract', view_mode: 'pivot' },
  'the latest list filter is delivered unchanged back to pivot',
);
const clearedFilter = pickContractNavQuery(listSelection, buildActionViewFilterPatch([]));
assert.deepEqual(clearedFilter, { analysis_filters_cleared: '1' });
assert.deepEqual(resolveActionViewFilterSelection(clearedFilter), []);
for (const [key, value] of [
  ['analysis_periods', JSON.stringify({ report_date: ['last_month'] })],
  ['analysis_panel', JSON.stringify({ project_id: [7] })],
] as const) {
  assert.deepEqual(
    buildActionViewModeSwitchState({ [key]: value }, 'tree'),
    { blocked: true, patch: {} },
    `${key} cannot become an unfiltered list`,
  );
}
const emptyAnalysisCarrierSwitch = buildActionViewModeSwitchState(
  { analysis_panel: '{}', analysis_periods: '{}' },
  'tree',
);
assert.equal(emptyAnalysisCarrierSwitch.blocked, false, 'empty analysis filter carriers do not block the list view');
assert.deepEqual(
  pickContractNavQuery({ analysis_panel: '{}', analysis_periods: '{}' }, emptyAnalysisCarrierSwitch.patch),
  { analysis_panel: '{}', analysis_periods: '{}', view_mode: 'tree' },
);
assert.deepEqual(
  buildActionViewModeSwitchState({}, 'tree', true),
  { blocked: true, patch: {} },
  'an effective date or panel selection derived from the contract cannot silently disappear',
);
const analysisCarrierSwitch = buildActionViewModeSwitchState(
  { analysis_panel: JSON.stringify({ project_id: [7] }), analysis_periods: JSON.stringify({ report_date: ['last_month'] }) },
  'graph',
);
assert.equal(analysisCarrierSwitch.blocked, false, 'pivot and graph retain native analysis filter carriers');
assert.deepEqual(
  pickContractNavQuery(
    { analysis_panel: JSON.stringify({ project_id: [7] }), analysis_periods: JSON.stringify({ report_date: ['last_month'] }) },
    analysisCarrierSwitch.patch,
  ),
  {
    analysis_panel: JSON.stringify({ project_id: [7] }),
    analysis_periods: JSON.stringify({ report_date: ['last_month'] }),
    view_mode: 'graph',
  },
);

const malformedActionQuery = normalizeEmbeddedSceneQuery({
  menu_id: '379&action_id=506&view_mode=tree',
});
assert.equal(malformedActionQuery.changed, true);
assert.deepEqual(malformedActionQuery.query, {
  menu_id: '379',
  action_id: '506',
  view_mode: 'tree',
});

const encodedMalformedActionQuery = normalizeEmbeddedSceneQuery({
  menu_id: '379%26action_id=506%26view_mode=tree',
});
assert.equal(encodedMalformedActionQuery.changed, true);
assert.deepEqual(encodedMalformedActionQuery.query, {
  menu_id: '379',
  action_id: '506',
  view_mode: 'tree',
});

const explicitValuesWin = normalizeEmbeddedSceneQuery({
  menu_id: '379&action_id=999&view_mode=tree',
  action_id: '506',
});
assert.deepEqual(explicitValuesWin.query, {
  menu_id: '379',
  action_id: '506',
  view_mode: 'tree',
});

const canonicalQuery = normalizeEmbeddedSceneQuery({
  menu_id: '379',
  action_id: '506',
  view_mode: 'tree',
});
assert.equal(canonicalQuery.changed, false);
assert.deepEqual(canonicalQuery.query, {
  menu_id: '379',
  action_id: '506',
  view_mode: 'tree',
});

const canonicalSceneRoute = buildCanonicalSceneRouteTarget('projects.ledger', {
  scene: {
    label: 'Project ledger',
    target: { menu_id: 3, action_id: 4 },
  },
  query: {
    scene: 'projects.ledger',
    scene_key: 'projects.ledger',
    scene_label: 'Project ledger',
    record_id: '17',
    render_profile: 'edit',
    group_offset: '8',
    group_fp: 'fingerprint',
    list_offset: '40',
    company_id: '9',
    search: 'risk',
  },
});
assert.deepEqual(canonicalSceneRoute, {
  name: 'page',
  params: { sceneKey: 'projects.ledger' },
  query: { search: 'risk' },
});
assert.deepEqual(pickCurrentPageContractNavQuery({
  record_id: '17',
  render_profile: 'readonly',
  view_id: '31',
  search: 'risk',
  group_offset: '8',
  group_fp: 'fingerprint',
  list_offset: '40',
  company_id: '9',
  focus_step: '2',
}, { render_profile: 'edit' }), {
  search: 'risk',
  record_id: '17',
  render_profile: 'edit',
  view_id: '31',
  group_offset: '8',
  group_fp: 'fingerprint',
  list_offset: '40',
}, 'same-page route patches retain record identity while dropping excluded facts');
const transientHistoryState = routeTransientHistoryState({
  open_pages: '1',
  open_list_search: true,
  workbench_scroll: 180,
  company_id: '9',
});
assert.deepEqual(transientHistoryState, {
  [ROUTE_TRANSIENT_STATE_KEY]: {
    open_pages: '1',
    open_list_search: '1',
    workbench_scroll: '180',
  },
});
assert.deepEqual(readRouteTransientState(transientHistoryState), {
  open_pages: '1',
  open_list_search: '1',
  workbench_scroll: '180',
}, 'transient panel and scroll state lives in history state without authorization facts');

const originalWindow = globalThis.window;
const fakeWindow = {
  scrollY: 180,
  history: { state: {} },
};
Object.defineProperty(globalThis, 'window', {
  value: fakeWindow,
  configurable: true,
});
try {
  const pushed: Array<Record<string, unknown>> = [];
  const navigation = useBusinessConfigNavigation({
    route: {
      query: {
        menu_id: '12',
        root_menu_xmlid: 'smart_construction_core.menu_project',
      },
      path: '/admin/business-config',
      fullPath: '/admin/business-config?menu_id=12',
    } as never,
    router: {
      push: (target: unknown) => {
        pushed.push(target as Record<string, unknown>);
        return Promise.resolve();
      },
    } as never,
    session: { menuTree: [] } as never,
    runtimeRouteTarget: computed(() => ({
      path: '/p/projects',
      query: { search: 'active' },
      sceneKey: 'projects',
    })),
    currentModel: computed(() => 'project.project'),
    selectedPageLabel: ref('项目台账'),
    scopeAction: computed(() => 41),
    scopeView: computed(() => 51),
    scopeRole: computed(() => 'project_manager'),
    pageSearch: ref(''),
    pageTypeFilter: ref('all'),
    configStatusFilter: ref('all'),
    activeConfigSectionKey: ref('form'),
    listSearchPanelOpen: ref(true),
    analysisPanelOpen: ref(true),
    activeListSearchEditor: ref('filter'),
    activeAnalysisEditor: ref('pivotDimension'),
    canOpenDesigner: computed(() => true),
    ensureChangeSetToken: async () => '',
  });
  await navigation.openCurrentEffectivePage();
  const target = pushed[0] as { query: Record<string, unknown>; state: Record<string, unknown> };
  for (const key of [
    'open_pages', 'open_list_search', 'open_analysis', 'list_search_tab', 'analysis_tab', 'workbench_scroll',
  ]) {
    assert.equal(Object.hasOwn(target.query, key), false, `${key} is not written into the navigation URL`);
  }
  assert.deepEqual(readRouteTransientState(target.state), {
    open_pages: '1',
    open_list_search: '1',
    open_analysis: '1',
    list_search_tab: 'filter',
    analysis_tab: 'pivotDimension',
    workbench_scroll: '180',
  }, 'panel and scroll restoration stays in per-history-entry state');
} finally {
  if (originalWindow === undefined) Reflect.deleteProperty(globalThis, 'window');
  else Object.defineProperty(globalThis, 'window', { value: originalWindow, configurable: true });
}
assert.deepEqual(stripCanonicalSceneIdentityQuery({
  scene_key: 'workspace.home',
  scene_label: 'Role home',
  menu_id: '3',
}), { menu_id: '3' });
assert.deepEqual(pickContractNavQuery({
  scene: 'workspace.home',
  scene_key: 'workspace.home',
  scene_label: 'Role home',
  menu_id: '3',
  action_id: '4',
  domain_raw: '[]',
  context_raw: '{}',
  return_url: '/s/projects.ledger',
}), {
  menu_id: '3',
  action_id: '4',
  scene_key: 'workspace.home',
  domain_raw: '[]',
  context_raw: '{}',
  return_url: '/s/projects.ledger',
});
const pageText = (_key: string, fallback: string) => fallback;
assert.equal(
  resolveRoutePresetAppliedLabel({
    preset: '',
    presetFilter: 'filter_draft',
    presetFilterLabel: '草稿',
    savedFilter: '',
    text: pageText,
  }),
  '配置筛选: 草稿',
  'contract filter identity is presented through its declared label',
);
assert.equal(
  resolveRoutePresetAppliedLabel({
    preset: '',
    presetFilter: '',
    savedFilter: 'saved-a',
    savedFilterLabel: '本月项目',
    text: pageText,
  }),
  '保存筛选: 本月项目',
  'saved-filter identity is presented through its declared label',
);
assert.equal(
  resolveRoutePresetAppliedLabel({
    preset: '',
    presetFilter: 'technical_filter_key',
    savedFilter: '',
    text: pageText,
  }),
  '已应用配置筛选',
  'an unresolved contract label never exposes the technical key',
);
assert.equal(
  resolveRoutePresetAppliedLabel({
    preset: '',
    presetFilter: '',
    savedFilter: 'technical_saved_key',
    text: pageText,
  }),
  '已应用保存筛选',
  'an unresolved saved-filter label never exposes the technical key',
);

console.log('[route-query-normalization] PASS');
