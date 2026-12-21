import { ACTION_SURFACE_RENDERER_REGISTRY, resolveActionSurfaceRenderer } from '../src/app/renderers/actionSurfaceRendererRegistry';
import { resolveActionCollectionPresentation } from '../src/app/contracts/actionViewSurfaceContract';
import { resolveActivitySurfaceModel } from '../src/app/contracts/actionViewActivityContract';
import { resolveAnalysisSurfaceModel } from '../src/app/contracts/actionViewAnalysisContract';
import { resolveCalendarSurfaceModel } from '../src/app/contracts/actionViewCalendarContract';
import { decodeContractV2Snapshot } from '../src/app/contracts/v2/schema';
import { createContractV2Store } from '../src/app/contracts/v2/store';
import { useActionPageModel } from '../src/app/assemblers/action/useActionPageModel';

const analysisModes = ['pivot', 'graph'] as const;
const fallbackModes = ['gantt', 'dashboard'] as const;

function advancedPageEvidence(viewMode: string) {
  const { vm } = useActionPageModel({
    page: {
      title: 'Readable fallback', status: 'ok', statusLabel: '', subtitle: '', traceId: '', errorMessage: '',
      sceneKey: '', pageMode: '', viewMode, availableViewModes: [viewMode],
    },
    headerActions: [],
    routePreset: { label: '', source: '' },
    filters: { quickPrimary: [], quickOverflow: [], savedPrimary: [], savedOverflow: [], groupByPrimary: [], groupByOverflow: [] },
    focus: { surfaceIntent: null },
    groupSummary: { items: [] },
    actions: { primaryTier: [], overflowGroups: [] },
    content: {
      advancedTitle: 'Readable records',
      advancedHint: 'Fallback record projection', advancedRows: [{ key: 'record-7', title: 'Record 7', meta: 'id=7' }],
    },
    empty: { reasonText: '' },
    hud: { visible: false, entries: [] },
  });
  return {
    kind: vm.value.content.kind,
    rows: vm.value.content.advanced?.rows || [],
  };
}

const activityProfile = {
  activityTypeSlots: {}, deadlineSlots: {}, assigneeSlots: {},
  fieldOccurrences: [{
    name: 'x_subject', label: 'Subject', widget: '',
    native_locator: 'activity[1]/templates[1]/div[t-name=activity-box]/field[name=x_subject]',
    occurrence_index: 1, source_position: 3, attributes: { name: 'x_subject' }, text: '', tail: '',
    modifiers: '', decorations: [], field_type: '', currency_field: '', digits: [],
  }],
  nativeAttrs: { string: 'Activities' },
  nodeOccurrences: [
    { tag: 'activity', native_locator: 'activity[1]', occurrence_index: 1, source_position: 0, attributes: { string: 'Activities' }, text: '', tail: '' },
    { tag: 'templates', native_locator: 'activity[1]/templates[1]', occurrence_index: 1, source_position: 1, attributes: {}, text: '', tail: '' },
    { tag: 'div', native_locator: 'activity[1]/templates[1]/div[t-name=activity-box]', occurrence_index: 1, source_position: 2, attributes: { 't-name': 'activity-box' }, text: '', tail: '' },
    { tag: 'field', native_locator: 'activity[1]/templates[1]/div[t-name=activity-box]/field[name=x_subject]', occurrence_index: 1, source_position: 3, attributes: { name: 'x_subject' }, text: '', tail: '' },
  ],
  template: {
    native_locator: 'activity[1]/templates[1]', occurrence_index: 1, names: ['activity-box'],
    nodes: [{
      tag: 'div', native_locator: 'activity[1]/templates[1]/div[t-name=activity-box]', occurrence_index: 1,
      source_position: 2, attributes: { 't-name': 'activity-box' }, text: '', tail: '', children: [{
        tag: 'field', native_locator: 'activity[1]/templates[1]/div[t-name=activity-box]/field[name=x_subject]',
        occurrence_index: 1, source_position: 3, attributes: { name: 'x_subject' }, text: '', tail: '', children: [],
      }],
    }],
  },
  templateQwebPresent: true, actions: [], actionCount: 0,
  sourceAuthority: {
    kind: 'native_activity_view_projection',
    authorities: ['ir.ui.view', 'ir.model.fields', 'ir.actions.act_window'],
    projection_only: true, no_business_fact_authority: true,
    runtime_carrier: 'ui.contract.v2.layoutContract.activityProfile',
  },
};

const activityPayload = {
  pageInfo: {
    pageId: 'page.x.activity', sceneKey: 'x.activity', pageName: 'Activities', model: 'x.activity',
    viewType: 'activity', layoutType: 'activity', renderMode: 'governed', contractVersion: '2.7.0', clientType: 'web_pc',
  },
  layoutContract: {
    pageId: 'page.x.activity', layoutType: 'activity', adaptMode: 'pc', containerTree: [],
    layoutHints: {}, activityProfile,
  },
  statusContract: { globalStatus: {}, widgetStatus: [], buttonStatus: [], containerStatus: [], selectorStatus: [] },
  actionContract: { actionRuleList: [], dependencyGraph: {} },
  dataContract: { mainData: {}, tableRows: {}, relationRows: {}, dictData: {}, pagination: {}, dataSource: {}, dataMeta: {} },
  runtimeContract: { patchStrategy: 'full', cachePolicy: 'snapshot', optimistic: false, lazyContainer: [], virtualization: {}, retryPolicy: {} },
  meta: {
    etag: 'activity-etag', snapshotId: 'activity-snapshot', traceId: 'activity-trace', requestId: 'activity-request',
    sourceType: 'ui.contract', lifecycle: {
      lifecycleVersion: '1.0.0', stage: 'runtime_delivery',
      definition: {
        schemaId: 'smart_core.unified_page_contract_v2', schemaVersion: '2.7.0',
        schemaSha256: '1488cda2a497e4933d0f94c36521e202f6736dca2882f24a37a51e5a21b633bf',
        contractVersion: '2.7.0', normativeStatus: 'stable',
      },
      generation: {
        generator: 'view_type_render_coverage_probe', generatorVersion: '2.7.0', sourceType: 'ui.contract',
        sourceSha256: '44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a',
      },
      runtime: { requestId: 'activity-request', traceId: 'activity-trace', clientType: 'web_pc', traceSource: 'request_context' },
      integrity: { algorithm: 'sha256', contractSha256: 'c5e22672ab0e43d4aaf87378590a511b7132917bd7df3b6d2883d80dcae02526' },
      authority: { kind: 'coverage_probe', projection_only: true, no_business_fact_authority: true },
    },
  },
};

const decodedActivity = decodeContractV2Snapshot(activityPayload);
const activityStore = createContractV2Store(decodedActivity);
const activityModel = resolveActivitySurfaceModel(activityStore, [{ id: 7, x_subject: 'Review' }]);
const { activityProfile: omittedProfile, ...layoutWithoutProfile } = activityPayload.layoutContract;
void omittedProfile;
const missingStore = createContractV2Store(decodeContractV2Snapshot({ ...activityPayload, layoutContract: layoutWithoutProfile }));
const missingActivityModel = resolveActivitySurfaceModel(missingStore, []);
const calendarAuthority = {
  kind: 'native_calendar_view_projection',
  authorities: ['ir.ui.view', 'ir.model.fields', 'ir.actions.act_window'],
  projection_only: true, no_business_fact_authority: true,
  runtime_carrier: 'ui.contract.v2.layoutContract.calendarProfile',
};
const calendarProfile = {
  dateStart: 'date_start',
  dateStop: 'date_stop',
  color: 'user_id',
  defaultScale: 'month',
  eventOpenPopup: true,
  fieldNames: ['display_name', 'date_start', 'date_stop', 'user_id'],
  nativeAttrs: { date_start: 'date_start', date_stop: 'date_stop' },
  sourceAuthority: calendarAuthority,
};
const calendarPayload = {
  ...activityPayload,
  pageInfo: { ...activityPayload.pageInfo, viewType: 'calendar', layoutType: 'calendar' },
  layoutContract: {
    ...layoutWithoutProfile, layoutType: 'calendar', calendarProfile,
  },
};
const decodedCalendar = decodeContractV2Snapshot(calendarPayload);
const calendarStore = createContractV2Store(decodedCalendar);
const calendarModel = resolveCalendarSurfaceModel(calendarStore, [
  { id: 8, display_name: 'Kickoff', date_start: '2026-11-02 09:00:00', date_stop: '2026-11-02 10:00:00', user_id: [7, 'Alice'] },
]);
const { calendarProfile: omittedCalendarProfile, ...layoutWithoutCalendarProfile } = calendarPayload.layoutContract;
void omittedCalendarProfile;
const missingCalendarStore = createContractV2Store(decodeContractV2Snapshot({
  ...calendarPayload,
  layoutContract: layoutWithoutCalendarProfile,
}));
const missingCalendarModel = resolveCalendarSurfaceModel(missingCalendarStore, []);
const hierarchyPresentationConfig = {
  title: 'Organization',
  surface_aria: 'Organization hierarchy',
  tree_title: 'Organization',
  tree: {
    levels: [{ key: 'native', model: 'hr.employee', fields: ['id', 'name'], label_field: 'name', code_field: '', self_parent_field: 'parent_id', order: 'id asc' }],
  },
  list: { model: 'hr.employee', fields: ['id', 'name'], columns: [], bindings: { native: { field: 'parent_id', operator: '=' } }, order: 'id asc', page_size: 50, domain: [] },
  detail: { title: 'Details', sections: [] },
};
const hierarchyPayload = {
  ...activityPayload,
  pageInfo: { ...activityPayload.pageInfo, viewType: 'hierarchy', layoutType: 'hierarchy' },
  layoutContract: {
    ...layoutWithoutProfile,
    layoutType: 'hierarchy',
    listProfile: {
      collection_presentation: {
        semantic: 'hierarchy_browser',
        enabled: true,
        label: 'Organization',
        source: 'native_hierarchy_view',
        config: hierarchyPresentationConfig,
      },
    },
  },
};
const hierarchyStore = createContractV2Store(decodeContractV2Snapshot(hierarchyPayload));
const hierarchyPresentation = resolveActionCollectionPresentation(hierarchyStore, 'hierarchy');
const analysisAuthority = (viewType: 'pivot' | 'graph') => ({
  kind: `native_${viewType}_view_projection`,
  authorities: ['ir.ui.view', 'ir.model.fields', 'ir.actions.act_window'],
  projection_only: true, no_business_fact_authority: true,
  runtime_carrier: `ui.contract.v2.layoutContract.${viewType}Profile`,
});
const pivotProfile = {
  queryRevision: 'a'.repeat(64),
  measures: [{ name: 'amount', label: 'Amount', fieldType: 'monetary' }],
  dimensions: [{ name: 'date', label: 'Date', fieldType: 'date', axis: 'col' }],
  defaults: { rowGroupBy: [], columnGroupBy: ['date'], measures: ['amount'], disableLinking: false, order: '' }, sourceAuthority: analysisAuthority('pivot'),
};
const graphProfile = {
  queryRevision: 'a'.repeat(64),
  measures: [{ name: 'amount', label: 'Amount', fieldType: 'monetary' }],
  dimensions: [{ name: 'project_id', label: 'Project', fieldType: 'many2one' }],
  typeDefault: 'bar', defaults: { groupBy: ['project_id'], measure: 'amount', disableLinking: false, stacked: true, cumulated: false, cumulatedStart: false, order: '' }, sourceAuthority: analysisAuthority('graph'),
};
const decodedPivot = decodeContractV2Snapshot({
  ...activityPayload,
  pageInfo: { ...activityPayload.pageInfo, viewType: 'pivot', layoutType: 'pivot' },
  layoutContract: {
    ...layoutWithoutProfile, layoutType: 'pivot', pivotProfile,
  },
});
const decodedGraph = decodeContractV2Snapshot({
  ...activityPayload,
  pageInfo: { ...activityPayload.pageInfo, viewType: 'graph', layoutType: 'graph' },
  layoutContract: {
    ...layoutWithoutProfile, layoutType: 'graph', graphProfile,
  },
});
const aggregate = (profile: typeof pivotProfile | typeof graphProfile, value: unknown) => ({
  scope: 'filtered_dataset', dimensions: profile.dimensions, measures: profile.measures,
  groups: [{ key: 'group', values: [value], measures: { amount: 20 } }],
  totals: { measures: { amount: 231 }, recordCount: 21 }, nextOffset: null,
});
const request = { scene_key: 'entry.test', query_revision: 'a'.repeat(64), measures: ['amount'], context: {} };
const pivotModel = resolveAnalysisSurfaceModel(createContractV2Store(decodedPivot),
  { ...request, view_type: 'pivot', dimensions: ['date'], pivot_axes: { row: [], column: ['date'] }, intervals: { date: 'month' } }, {
    ...aggregate(pivotProfile, '2026-09'),
    dimensions: [{ ...pivotProfile.dimensions[0], interval: 'month', intervalOptions: ['year', 'quarter', 'month', 'week', 'day'] }],
    groups: [{ key: 'group', values: ['2026-09'], measures: { amount: 20 }, axisKeys: { row: 'all', column: 'month' } }],
    pivotMargins: { row: [{ key: 'all', measures: { amount: 231 } }], column: [{ key: 'month', measures: { amount: 20 } }] },
  });
const graphModel = resolveAnalysisSurfaceModel(createContractV2Store(decodedGraph),
  { ...request, view_type: 'graph', dimensions: ['project_id'] }, aggregate(graphProfile, [7, 'Project A']));

const evidence = {
  scope: 'view_type_render_coverage',
  deliveryClaims: { actionRouteProven: false, browserDeliveryProven: false },
  registrations: Object.fromEntries(
    [...analysisModes, ...fallbackModes, 'activity', 'calendar', 'hierarchy'].map((mode) => [
      mode,
      ACTION_SURFACE_RENDERER_REGISTRY[mode === 'hierarchy' ? 'hierarchy_browser' : mode],
    ]),
  ),
  fallback: Object.fromEntries(fallbackModes.map((mode) => {
    const presentation = resolveActionCollectionPresentation(null, mode);
    const descriptor = resolveActionSurfaceRenderer(presentation, mode);
    return [mode, { presentation, descriptor, page: advancedPageEvidence(mode) }];
  })),
  activity: {
    payload: activityPayload,
    decodedCarrier: decodedActivity.layoutContract.activityProfile?.sourceAuthority.runtime_carrier || '',
    storeCarrier: activityStore.snapshot.layoutContract.activityProfile?.sourceAuthority.runtime_carrier || '',
    model: {
      ok: activityModel.ok,
      reasonCode: activityModel.reasonCode,
      requestedFields: activityModel.requestedFields,
      recordCount: activityModel.records.length,
    },
    missingReasonCode: missingActivityModel.reasonCode,
  },
  calendar: {
    payload: calendarPayload,
    decodedCarrier: decodedCalendar.layoutContract.calendarProfile?.sourceAuthority.runtime_carrier || '',
    storeCarrier: calendarStore.snapshot.layoutContract.calendarProfile?.sourceAuthority.runtime_carrier || '',
    model: {
      ok: calendarModel.ok,
      reasonCode: calendarModel.reasonCode,
      eventCount: calendarModel.events.length,
      firstEvent: calendarModel.events[0]?.title || '',
    },
    missingReasonCode: missingCalendarModel.reasonCode,
  },
  hierarchy: {
    presentation: hierarchyPresentation,
  },
  analysisProfiles: {
    pivot: { profile: decodedPivot.layoutContract.pivotProfile, model: pivotModel },
    graph: { profile: decodedGraph.layoutContract.graphProfile, model: graphModel },
  },
};

process.stdout.write(`${JSON.stringify(evidence)}\n`);
