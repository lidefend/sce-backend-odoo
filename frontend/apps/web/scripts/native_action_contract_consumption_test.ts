/**
 * Native Action Contract consumption boundary.
 *
 * The backend owns the Action/Search/View facts. The custom frontend owns two
 * separate obligations: reject contradictory contract carriers while decoding,
 * and refuse a Native Action View Set that cannot provide an ordered view.
 */
import assert from 'node:assert/strict';

import {
  resolveActionViewAvailableModes,
  resolveActionViewDefaultMode,
  resolveNativeCollectionViewOptions,
} from '../src/app/contracts/actionViewSurfaceContract';
import { decodeContractV2Snapshot } from '../src/app/contracts/v2/schema';
import { createContractV2Store } from '../src/app/contracts/v2/store';
import { buildPageRouteTarget, pageContractQueryHasLegacyIdentity, resolveScenePageView } from '../src/app/contracts/v2/pageEntry';
import { isContractGapError } from '../src/app/contract/contractGap';

let cases = 0;
const check = (run: () => void) => {
  run();
  cases += 1;
};

function nativeActionView(viewType: string, overrides: Record<string, unknown> = {}) {
  return {
    viewType,
    viewId: viewType === 'tree' ? 11 : 12,
    viewXmlId: `demo.${viewType}`,
    actionViewSequence: viewType === 'tree' ? 1 : 2,
    surfaceRole: viewType === 'form' ? 'record_detail' : 'collection',
    selectable: viewType !== 'form',
    projectionStatus: 'ready',
    rendererStatus: 'ready',
    reasonCode: '',
    profile: viewType,
    ...overrides,
  };
}

function actionContractPayload() {
  return {
    pageInfo: {
      pageId: 'page.project.project',
      sceneKey: 'project.project',
      pageName: '项目',
      model: 'project.project',
      viewType: 'tree',
      layoutType: 'tree',
      renderMode: 'governed',
      contractVersion: '2.7.0',
      clientType: 'web_pc',
    },
    layoutContract: {
      pageId: 'page.project.project',
      layoutType: 'tree',
      adaptMode: 'pc',
      containerTree: [],
      layoutHints: {},
      listProfile: {},
    },
    statusContract: {
      globalStatus: {},
      widgetStatus: [],
      buttonStatus: [],
      containerStatus: [],
      selectorStatus: [],
    },
    actionContract: { actionRuleList: [], dependencyGraph: {} },
    dataContract: {
      mainData: {},
      tableRows: {},
      relationRows: {},
      dictData: {},
      pagination: {},
      dataSource: {},
      dataMeta: {},
    },
    runtimeContract: {
      patchStrategy: 'full',
      cachePolicy: 'snapshot',
      optimistic: false,
      lazyContainer: [],
      virtualization: {},
      retryPolicy: {},
    },
    searchContract: {
      nativeIdentity: {
        model: 'project.project',
        actionId: 31,
        viewId: 21,
        viewXmlId: 'demo.project_search',
        authority: 'action_search_view',
        sourceLocator: 'ir.actions.act_window.search_view_id',
      },
    },
    nativeActionContract: {
      schemaVersion: '1.0.0',
      identity: {
        actionType: 'ir.actions.act_window',
        actionId: 31,
        actionXmlId: 'demo.project_action',
        model: 'project.project',
      },
      entryRefs: [{ kind: 'menu', menuId: 41, menuXmlId: 'demo.project_menu' }],
      actionScope: {
        domainRaw: "[]",
        domain: [],
        contextRaw: "{}",
        context: {},
        sourceAuthority: { kind: 'ir.actions.act_window' },
      },
      projectionAvailability: {
        status: 'available',
        reasonCode: '',
        authorityRef: 'existing_action_access_projection',
      },
      search: {
        viewId: 21,
        viewXmlId: 'demo.project_search',
        authority: 'action_search_view',
        profileRef: 'searchContract',
      },
      viewSet: {
        orderAuthority: 'ir.actions.act_window.views',
        defaultViewType: 'tree',
        activeViewType: 'tree',
        orderedViews: [nativeActionView('tree'), nativeActionView('form')],
      },
      readiness: {
        backendContract: { status: 'ready', reasonCodes: [] },
        clientRenderer: { status: 'ready', reasonCodes: [] },
        businessExecution: { status: 'not_applicable', reasonCodes: [] },
      },
      capabilities: ['action_view_set.v1', 'search_identity.v1'],
      sourceAuthority: {
        kind: 'native_action_contract_projection',
        projectionOnly: true,
        noBusinessFactAuthority: true,
      },
    },
    meta: {
      etag: 'native-action-consumption',
      snapshotId: 'native-action-consumption',
      traceId: 'native-action-consumption',
      requestId: 'native-action-consumption',
      sourceType: 'ui.contract',
      lifecycle: {
        lifecycleVersion: '1',
        stage: 'sealed',
        definition: {
          schemaId: 'unified_page_contract_v2',
          schemaVersion: '2.7.0',
          schemaSha256: 'schema',
          contractVersion: '2.7.0',
          normativeStatus: 'active',
        },
        generation: {
          generator: 'test',
          generatorVersion: '1',
          sourceType: 'ui.contract',
          sourceSha256: 'source',
        },
        runtime: {
          requestId: 'native-action-consumption',
          traceId: 'native-action-consumption',
          clientType: 'web_pc',
          traceSource: 'test',
        },
        integrity: { algorithm: 'sha256', contractSha256: 'contract' },
        authority: {},
      },
    },
  };
}

check(() => {
  const decoded = decodeContractV2Snapshot(actionContractPayload());
  assert.equal(decoded.nativeActionContract?.search?.viewXmlId, 'demo.project_search');
  const store = createContractV2Store(decoded);
  assert.deepEqual(resolveActionViewAvailableModes({
    contractViewTypeRaw: 'tree,form',
    metaViewModesRaw: 'tree,kanban,graph',
    contract: store,
  }), ['tree']);
  assert.equal(resolveActionViewDefaultMode(store), 'tree');
});

check(() => {
  const payload = actionContractPayload();
  const tree = decodeContractV2Snapshot(payload);
  assert.deepEqual(resolveScenePageView(tree, 'list'), { viewType: 'tree', renderKind: 'collection' });
  assert.throws(() => resolveScenePageView(tree, 'kanban'), /视图与当前入口请求不一致/);
  payload.nativeActionContract.viewSet.orderedViews[0] = nativeActionView('tree', {
    rendererStatus: 'unsupported', reasonCode: 'TERMINAL_VIEW_MISSING',
  });
  const unsupported = decodeContractV2Snapshot(payload);
  assert.throws(() => resolveScenePageView(unsupported), {
    name: 'FrontendCapabilityGapError',
    message: /TERMINAL_VIEW_MISSING/,
  });
  payload.nativeActionContract.viewSet.orderedViews[0] = nativeActionView('tree', {
    rendererStatus: 'fallback', reasonCode: 'TERMINAL_REDUCED_RENDERER',
  });
  assert.deepEqual(resolveScenePageView(decodeContractV2Snapshot(payload)), {
    viewType: 'tree', renderKind: 'collection',
  });
});

check(() => {
  assert.deepEqual(buildPageRouteTarget('projects.list', { view_mode: 'kanban' }).query, { view_mode: 'kanban' });
  const recordQuery = { view_mode: 'kanban', record_id: '12', render_profile: 'edit' };
  assert.equal(pageContractQueryHasLegacyIdentity(recordQuery), true);
  assert.deepEqual(buildPageRouteTarget('projects.list', recordQuery).query, {
    record_id: '12', render_profile: 'edit',
  });
  assert.deepEqual(buildPageRouteTarget('projects.list', { view_mode: 'kanban', render_profile: 'create' }).query, {
    render_profile: 'create',
  });
});

check(() => {
  const payload = actionContractPayload();
  payload.nativeActionContract.viewSet.orderedViews = [
    nativeActionView('tree'),
    nativeActionView('gantt', { viewId: 13, rendererStatus: 'fallback', reasonCode: 'RENDERER_GANTT_PLANNED' }),
    nativeActionView('kanban', { viewId: 14, projectionStatus: 'unresolved', reasonCode: 'MISSING_PROFILE' }),
    nativeActionView('calendar', {
      viewId: 21,
      projectionStatus: 'unresolved',
      reasonCode: 'ACTION_VIEW_PROJECTION_DEFERRED',
    }),
    nativeActionView('pivot', {
      viewId: 22,
      projectionStatus: 'unresolved',
      rendererStatus: 'unsupported',
      reasonCode: 'ACTION_VIEW_PROJECTION_DEFERRED',
    }),
    nativeActionView('form'),
  ];
  const store = createContractV2Store(decodeContractV2Snapshot(payload));
  assert.deepEqual(resolveNativeCollectionViewOptions(store), [
    { mode: 'tree', available: true, fallback: false, reasonCode: '' },
    { mode: 'gantt', available: true, fallback: true, reasonCode: 'RENDERER_GANTT_PLANNED' },
    { mode: 'kanban', available: false, fallback: false, reasonCode: 'MISSING_PROFILE' },
    { mode: 'calendar', available: true, fallback: false, reasonCode: 'ACTION_VIEW_PROJECTION_DEFERRED' },
    { mode: 'pivot', available: false, fallback: false, reasonCode: 'ACTION_VIEW_PROJECTION_DEFERRED' },
  ]);
  assert.deepEqual(resolveActionViewAvailableModes({
    contractViewTypeRaw: 'tree',
    metaViewModesRaw: 'tree,kanban,graph',
    contract: store,
  }), ['tree', 'gantt', 'calendar'], 'the displayed View Set preserves disabled entries without allowing a switch');
});

for (const [label, mutate] of [
  ['viewId', (contract: unknown) => { (contract as { search: Record<string, unknown> }).search.viewId = 22; }],
  ['viewXmlId', (contract: unknown) => { (contract as { search: Record<string, unknown> }).search.viewXmlId = 'demo.other_search'; }],
  ['authority', (contract: unknown) => { (contract as { search: Record<string, unknown> }).search.authority = 'model_default_search_view'; }],
] as const) {
  check(() => {
    const payload = actionContractPayload();
    mutate(payload.nativeActionContract);
    assert.throws(() => decodeContractV2Snapshot(payload), /must agree with searchContract\.nativeIdentity/, label);
  });
}

check(() => {
  const payload = actionContractPayload();
  delete (payload.nativeActionContract as Record<string, unknown>).search;
  assert.throws(
    () => decodeContractV2Snapshot(payload),
    /nativeActionContract\.search is required when searchContract\.nativeIdentity is present/,
  );
});

check(() => {
  const payload = actionContractPayload();
  delete (payload.searchContract as Record<string, unknown>).nativeIdentity;
  assert.throws(
    () => decodeContractV2Snapshot(payload),
    /nativeActionContract\.search requires searchContract\.nativeIdentity as its profile/,
  );
});

check(() => {
  const payload = actionContractPayload();
  payload.nativeActionContract.viewSet.orderedViews = [];
  const store = createContractV2Store(decodeContractV2Snapshot(payload));
  for (const run of [
    () => resolveActionViewAvailableModes({
      contractViewTypeRaw: 'tree',
      metaViewModesRaw: 'tree,kanban',
      contract: store,
    }),
    () => resolveActionViewDefaultMode(store),
  ]) {
    assert.throws(run, (error) => isContractGapError(error)
      && error.defect.missing === 'nativeActionContract.viewSet.orderedViews');
  }
});

console.log(`[native_action_contract_consumption_test] PASS cases=${cases}`);
