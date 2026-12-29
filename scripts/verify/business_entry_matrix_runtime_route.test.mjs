#!/usr/bin/env node
import assert from 'node:assert/strict';
import { declaredPresentations, detectPresentation, readScenarioCatalog } from './business_entry_matrix_browser.mjs';

import {
  applyReleasedNavigationTarget,
  findReleasedNavigationTargetByMenuXmlid,
  findReleasedNavigationTargetBySceneKey,
} from './released_navigation_target.mjs';
import {
  declaredRowSceneNavigation,
  deniedRoleCandidatesFor,
  entryFingerprint,
  loadDeclaredSceneEntries,
  loadOverlay,
  loadMatrix,
  selectEntries,
  matrixSucceeded,
  negativePlanByCandidate,
  observedContractIdentity,
  recordedEntryStatus,
  releasedEntryMatchesUrl,
  runtimeRoleSceneTarget,
  sceneBehaviour,
  sceneNavigationMatchesUrl,
  summarizeNegativeCoverage,
} from './business_entry_matrix_model.mjs';

let cases = 0;
const check = (actual, expected, label) => {
  assert.deepEqual(actual, expected, label);
  cases += 1;
};

const action = 'smart_construction_core.action_shared';
const nav = [{
  menu_xmlid: 'smart_construction_core.menu_scene_first',
  menu_id: 10,
  action_id: 0,
  route: '/s/entry.first',
  scene_key: 'entry.first',
  entry_target: { type: 'scene', scene_key: 'entry.first', route: '/s/entry.first' },
  children: [],
}, {
  menu_xmlid: 'smart_construction_core.menu_action_one',
  menu_id: 11,
  action_id: 200,
  action_xmlid: action,
  route: '/a/200?menu_id=11',
  meta: {
    action_xmlid: action,
    menu_xmlid: 'smart_construction_core.menu_action_one',
    entry_target: { type: 'action', route: '/a/200?menu_id=11' },
  },
  children: [],
}, {
  menu_xmlid: 'smart_construction_core.menu_action_two',
  menu_id: 12,
  action_id: 200,
  action_xmlid: action,
  route: '/a/200?menu_id=12',
  meta: {
    action_xmlid: action,
    menu_xmlid: 'smart_construction_core.menu_action_two',
    entry_target: { type: 'compatibility', route: '/a/200?menu_id=12' },
  },
  children: [],
}];

check(
  findReleasedNavigationTargetByMenuXmlid(nav, 'smart_construction_core.menu_scene_first'),
  {
    action_id: 0,
    menu_id: 10,
    route: '/s/entry.first',
    scene_key: 'entry.first',
    entry_target: { type: 'scene', scene_key: 'entry.first', route: '/s/entry.first' },
    entry_target_type: 'scene',
    action_xmlid: '',
    menu_xmlid: 'smart_construction_core.menu_scene_first',
  },
  'a no-action scene preserves its declared runtime route and scene identity',
);

check(
  findReleasedNavigationTargetByMenuXmlid(nav, 'smart_construction_core.menu_action_two', action)?.route,
  '/a/200?menu_id=12',
  'the same action is addressed through the selected menu, not the first action occurrence',
);

check(
  findReleasedNavigationTargetByMenuXmlid(nav, 'smart_construction_core.menu_action_two', 'other.action'),
  null,
  'a menu identity cannot borrow another action identity',
);

check(
  findReleasedNavigationTargetBySceneKey([{
    menu_xmlid: 'scene.contract.workspace_home',
    menu_id: 42,
    action_id: 0,
    route: '/s/workspace.home',
    scene_key: 'workspace.home',
  }, ...nav], 'workspace.home')?.menu_xmlid,
  'scene.contract.workspace_home',
  'a released actionless scene carrier is resolved by its scene identity when the catalogue XMLID aliases it',
);
check(
  findReleasedNavigationTargetBySceneKey([{
    menu_xmlid: 'smart_construction_core.menu_action_scene',
    menu_id: 43,
    action_id: 201,
    route: '/s/entry.action_scene',
    scene_key: 'entry.action_scene',
  }], 'entry.action_scene'),
  null,
  'an action-bearing scene cannot be accepted as the actionless carrier',
);

const sceneListIdentity = observedContractIdentity(
  { source_type: 'scene_contract', scene_key: 'entry.project.list' },
  {
    pageInfo: { pageId: 'project.project.list', sceneKey: 'project.project.list', model: 'project.project', viewType: 'list' },
    sceneEnvelope: {
      nativeTarget: { actionId: 591, menuId: 382, model: 'project.project' },
    },
    statusContract: { globalStatus: { effectiveRecordCapabilities: { create: false, write: true } } },
  },
);
check(sceneListIdentity.action_id, 591, 'a scene list contract supplies its native action identity');
check(sceneListIdentity.menu_id, 382, 'a scene list contract supplies its native menu identity');
check(sceneListIdentity.model, 'project.project', 'a scene list contract supplies its model identity');
check(sceneListIdentity.op, 'action_open', 'a scene list contract is classified without a flat request op');

const sceneFormIdentity = observedContractIdentity(
  { source_type: 'scene_contract', scene_key: 'entry.project.initiation' },
  {
    pageInfo: { pageId: 'project.project.form', sceneKey: 'project.project.form', model: 'project.project', viewType: 'form' },
    sceneEnvelope: {
      nativeTarget: { actionId: 796, menuId: 379, model: 'project.project' },
    },
    dataContract: {
      dataMeta: {
        sourceContext: { renderProfile: 'create', context: { default_manager_id: 48 } },
      },
    },
  },
);
check(sceneFormIdentity.action_id, 796, 'a scene form contract supplies its native action identity');
check(sceneFormIdentity.model, 'project.project', 'a scene form contract supplies its model identity');
check(sceneFormIdentity.view_type, 'form', 'a scene form contract supplies its view identity');
check(sceneFormIdentity.render_profile, 'create', 'a scene form contract supplies its render profile');
check(sceneFormIdentity.op, 'model', 'a scene form contract is classified as a model contract');

const contextualScene = declaredRowSceneNavigation([{
  action_id: 676,
  rowRules: [{
    target: {
      route: '/s/project.management',
      scene_key: 'project.management',
      query: { project_id: '${id}' },
    },
  }],
}], 676, 130);
check(contextualScene?.scene_key, 'project.management', 'a declared contextual row scene is recognized');
check(contextualScene?.query.project_id, '130', 'the row identity materializes into declared scene query');
check(
  sceneNavigationMatchesUrl(
    contextualScene,
    'http://fixture.invalid/s/project.management?scene_key=project.management&project_id=130',
  ),
  true,
  'the resulting scene route carries every declared query identity',
);
check(
  sceneNavigationMatchesUrl(
    contextualScene,
    'http://fixture.invalid/s/project.management?project_id=130',
  ),
  true,
  'a declared tenant route is sufficient when the product route does not duplicate scene_key in the query',
);
check(
  sceneNavigationMatchesUrl(
    contextualScene,
    'http://fixture.invalid/t/demo/s/project.management?scene_key=project.management&project_id=130',
    'http://fixture.invalid/t/demo',
  ),
  true,
  'the tenant namespace prefix is bound to the declared product route',
);
check(
  sceneNavigationMatchesUrl(
    contextualScene,
    'http://fixture.invalid/other/s/project.management?scene_key=project.management&project_id=130',
    'http://fixture.invalid/t/demo',
  ),
  false,
  'a scene outside the acting tenant namespace is not accepted',
);
check(
  sceneNavigationMatchesUrl(
    contextualScene,
    'http://fixture.invalid/s/project.management?scene_key=project.management',
  ),
  false,
  'a scene route without the selected project is not accepted',
);

const releasedScene = { entry_target_type: 'scene', scene_key: 'my_work.workspace' };
const releasedUrl = new URL('http://fixture.invalid/t/demo/s/my_work.workspace?company_id=8&menu_id=11');
for (const [path, expected, label] of [
  ['/t/demo/s/my_work.workspace?company_id=8&menu_id=11', true, 'designed scene'],
  ['/t/demo/p/my_work.workspace?company_id=8&menu_id=11', true, 'canonical page for the same scene'],
  ['/t/demo/p/my_work.workspace?company_id=9&menu_id=11', false, 'different company'],
  ['/t/demo/p/my_work.workspace?company_id=8', false, 'missing menu identity'],
  ['/t/demo/p/my_work.workspace?company_id=8&company_id=9&menu_id=11', false, 'conflicting company identity'],
  ['/other/s/my_work.workspace?company_id=8&menu_id=11', false, 'different tenant path'],
  ['https://elsewhere.invalid/t/demo/s/my_work.workspace?company_id=8&menu_id=11', false, 'different origin'],
]) {
  check(releasedEntryMatchesUrl(releasedScene, releasedUrl, new URL(path, releasedUrl)), expected, label);
}
check(
  releasedEntryMatchesUrl({ ...releasedScene, entry_target_type: 'action' }, releasedUrl,
    new URL('/t/demo/p/my_work.workspace?company_id=8&menu_id=11', releasedUrl)),
  false,
  'native action entries do not accept the scene page alias',
);

const targets = { entry: {} };
applyReleasedNavigationTarget(targets, ['entry'], findReleasedNavigationTargetByMenuXmlid(
  nav,
  'smart_construction_core.menu_action_one',
  action,
));
check(targets.entry.route, '/a/200?menu_id=11', 'the released route is copied with entry identity');
check(targets.entry.menu_id, 11, 'the selected menu identity is copied');
check(targets.entry.entry_target_type, 'action', 'the runtime entry target type is preserved');

const negativePlan = negativePlanByCandidate([{
  row: {
    menu_xmlid: 'smart_construction_core.menu_sc_my_work',
    action_xmlid: 'smart_construction_core.action_sc_my_work',
    role_authority: JSON.stringify({ action_groups: ['base.group_user'] }),
  },
  behaviour: {
    negative_authority: 'not_applicable_internal_workspace',
    negative_authority_reason: 'No internal-user navigation denial is legitimate.',
  },
}], ['fixture_role_read'], new Map([
  ['fixture_role_read', {
    role: 'fixture_role_read',
    eligible: true,
    missing: false,
    roleXmlids: ['base.group_user'],
    releasedTargets: 4,
    company: 1,
  }],
]));
check(negativePlan.byCandidate.size, 0, 'an inapplicable internal workspace opens no fake denial candidate');
check(negativePlan.undecidable.length, 0, 'an explicitly inapplicable denial is not misreported as undecidable');
check(negativePlan.notApplicable[0].kind, 'not_applicable_internal_workspace',
  'the workspace data-boundary responsibility is preserved explicitly');

const representativeNegativeCoverage = summarizeNegativeCoverage({
  selected: 3,
  checked: 2,
  explicitNotApplicable: 0,
  noLegalCandidate: 1,
});
check(representativeNegativeCoverage.closed, true,
  'one exercised denied closure plus an explicitly inapplicable entry closes representative coverage');
check(representativeNegativeCoverage.representative_verified, true,
  'representative coverage records that the negative mechanism actually ran');
check(representativeNegativeCoverage.uncovered_entries, 0,
  'a no-legal-candidate entry is accounted without being fabricated as denied');

const unprovenNegativeCoverage = summarizeNegativeCoverage({
  selected: 1,
  checked: 0,
  explicitNotApplicable: 0,
  noLegalCandidate: 1,
});
check(unprovenNegativeCoverage.closed, false,
  'inapplicable entries alone do not prove the negative-authority mechanism');
check(unprovenNegativeCoverage.representative_verified, false,
  'an unexecuted negative closure remains visibly unproven');

const incompleteNegativeCoverage = summarizeNegativeCoverage({
  selected: 3,
  checked: 1,
  explicitNotApplicable: 0,
  noLegalCandidate: 1,
});
check(incompleteNegativeCoverage.uncovered_entries, 1,
  'an unaccounted selected entry still fails closed');
check(incompleteNegativeCoverage.closed, false,
  'representative proof does not hide an unaccounted entry');

const scenes = loadDeclaredSceneEntries('config/frontend/role_surface_exposure_declarations_v1.json');
check(scenes.length, 1, 'the declared no-action delivery carrier is represented separately from action CSV rows');
check(scenes[0].menu_xmlid, 'smart_construction_core.menu_sc_workspace_home',
  'the no-action carrier retains its menu identity');
check(scenes[0].route, '/s/workspace.home', 'the no-action carrier retains its declared scene route');

const overlay = loadOverlay('scripts/verify/business_entry_matrix_overlay.json');
check(deniedRoleCandidatesFor(overlay, '').includes('fixture_role_project_a_member'), true,
  'the default fixture profile keeps its declared candidate identities');
check(deniedRoleCandidatesFor(overlay, 'daily').includes('demo_role_project_a_member'), true,
  'the daily profile resolves actual demo identities without changing the default profile');
check(deniedRoleCandidatesFor(overlay, 'daily').includes('fixture_role_project_a_member'), false,
  'the daily profile does not claim fixture identities that are absent from the demo tenant');

const sceneRow = scenes[0];
const runtimeScene = runtimeRoleSceneTarget({
  role_home_menu_xmlids: [sceneRow.menu_xmlid],
  landing_entry_target: { type: 'scene', scene_key: sceneRow.scene_key, route: sceneRow.route },
}, sceneRow);
check(runtimeScene.route, sceneRow.route, 'a declared runtime landing target supplies the executable scene route');
check(runtimeRoleSceneTarget({
  role_home_menu_xmlids: [sceneRow.menu_xmlid],
}, sceneRow), null, 'the local declaration cannot substitute for a missing runtime landing target');
check(runtimeRoleSceneTarget({
  role_home_menu_xmlids: [sceneRow.menu_xmlid],
  landing_entry_target: { scene_key: 'other.scene', route: '/s/other.scene' },
}, sceneRow), null, 'a mismatched runtime scene identity is refused');

check(recordedEntryStatus({ assertions: { collection: 'error' } }), 'collection_failed',
  'an assertion error cannot fold as checked');
check(recordedEntryStatus({ status: 'form-error', assertions: { collection: 'error' } }), 'form-error',
  'an explicit form failure keeps its non-success status');
check(recordedEntryStatus({ assertions: { detail: 'passed' } }), 'checked',
  'a successful entry still folds as checked');
check(matrixSucceeded({
  completeness: 'complete',
  problems: [],
  entries: [{ status: 'exception' }],
}), false, 'an unrecovered route exception makes the aggregate result fail');
check(matrixSucceeded({
  completeness: 'complete',
  problems: [],
  entries: [{ assertions: { detail: 'passed' } }],
}), true, 'a complete problem-free entry set succeeds');

const sceneOverlay = {
  defaults: { detail: true, expect_write: null },
  entries: {
    [sceneRow.menu_xmlid]: { presentation: 'workspace' },
  },
};
const changedSceneOverlay = {
  defaults: { detail: true, expect_write: null },
  entries: {
    [sceneRow.menu_xmlid]: { presentation: 'table' },
  },
};
const sceneFingerprint = (behaviour) => entryFingerprint({
  row: sceneRow,
  behaviour,
  environment: { login: 'reviewer' },
  surfaceInputs: { scope: 'whole_artifact', sha256: 'a'.repeat(64) },
  derived: { candidate: null },
  permissionContext: null,
  modelRevision: 'model',
  probeRevision: 'probe',
});
assert.notEqual(
  sceneFingerprint(sceneBehaviour(sceneOverlay, sceneRow.menu_xmlid)),
  sceneFingerprint(sceneBehaviour(changedSceneOverlay, sceneRow.menu_xmlid)),
  'a changed scene overlay assertion invalidates its unit',
);
cases += 1;

const matrix = loadMatrix('docs/product/frontend_business_entry_acceptance_v1.csv');
for (const skipPassed of [true, false]) {
  const selected = selectEntries(matrix, overlay, { skipPassed });
  const expected = matrix.filter(row => skipPassed || row.acceptance_status !== 'passed');
  check(selected.length, expected.length, 'the selector must not drop any action declaration');
  const incompatible = selected.filter(({ row, behaviour }) => {
    const kinds = declaredPresentations(row.rendering_path);
    return !kinds.length || (behaviour.presentation && !kinds.includes(behaviour.presentation));
  });
  check(incompatible.map(({ row }) => row.menu_xmlid), [], 'all selected entries have a compatible adapter');
  console.log(`[matrix-presentation] scope=${skipPassed ? 'all' : 'pending'} compatible=${selected.length} incompatible=0`);
}

const scope = matrix.find(row => row.action_xmlid === 'smart_construction_core.action_sc_product_scenario_business_scope');
check(declaredPresentations(scope.rendering_path), ['enterprise_business_scope'], 'scope has no record adapter');
const route = '/admin/enterprise-initialization/business-scope';
const node = {
  menu_xmlid: scope.menu_xmlid, action_xmlid: scope.action_xmlid, menu_id: 7, action_id: 8, route,
  entry_target: { type: 'admin_surface', surface: 'enterprise_business_scope', route },
};
const shared = { ...node, action_xmlid: 'smart_construction_core.action_sc_product_scenario' };
check(findReleasedNavigationTargetByMenuXmlid([shared], scope.menu_xmlid, scope.action_xmlid), null,
  'the shared maintenance action cannot satisfy the enterprise declaration');
check(findReleasedNavigationTargetByMenuXmlid([node], shared.menu_xmlid, shared.action_xmlid), null,
  'the enterprise action cannot satisfy shared maintenance');
const target = findReleasedNavigationTargetByMenuXmlid([node], scope.menu_xmlid, scope.action_xmlid);
const page = {
  locator: selector => ({
    count: async () => Number(selector.includes('ScenarioActivationPanel')),
    getAttribute: async key => key === 'data-state' ? 'ready' : null,
    locator: () => ({ evaluateAll: async () => [['finance', 'partial']] }),
  }),
};
const catalog = {
  company_id: 3, catalog_status: 'ready',
  target_scope: { company_id: 3, is_global_product_release: false },
  business_centers: [{ key: 'finance', status: 'partial' }, { key: 'unused', status: 'blocked' }],
  business_scenarios: [{ placements: [{ center_key: 'finance' }] }],
};
const request = (data, ok = true) => ({
  response: async () => ({ status: () => 200, json: async () => ({ ok, data }) }),
});
check((await detectPresentation(page)).presentation, 'enterprise_business_scope', 'panel needs no generic admin mode');
check(await readScenarioCatalog(page, target, request({ data: catalog }), 3),
  { company_id: 3, centers: 1, scenarios: 1 }, 'only centers with scenario placements are rendered');
for (const [source, response, company] of [
  [{ ...target, entry_target: { type: 'compatibility' } }, request(catalog), 3],
  [target, null, 3],
  [target, request(catalog, false), 3],
  [target, request(catalog), 4],
  [target, request({ ...catalog, target_scope: { company_id: 3, is_global_product_release: true } }), 3],
  [target, request({ ...catalog, catalog_status: 'blocked' }), 3],
  [target, request({ ...catalog, business_centers: [{ key: 'finance', status: 'enabled' }] }), 3],
]) {
  await assert.rejects(readScenarioCatalog(page, source, response, company), /target|catalog/);
  cases += 1;
}
for (const status of ['loading', 'error']) {
  const unavailable = { locator: () => ({ count: async () => 1, getAttribute: async () => status }) };
  await assert.rejects(readScenarioCatalog(unavailable, target, request(catalog), 3), /not ready/);
  cases += 1;
}

console.log(`[business_entry_matrix_runtime_route_test] PASS cases=${cases}`);
