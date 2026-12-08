import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { isContractGapError } from '../src/app/contract/contractGap';
import { classifyRouteFailure, routeFailureRedirect } from '../src/app/routeFailure';
import { parseIntentEnvelope } from '../src/api/envelope';
import {
  buildRouteAuthorityValidationParams,
  findRouteAuthority,
  normalizeRouteAuthorityContract,
  routeAuthorityContextAllowed,
  routeAuthorityForPrincipal,
  validateRouteAuthorityContext,
} from '../src/app/routeAuthority';

function assertGap(run: () => unknown) {
  assert.throws(run, (error: unknown) => isContractGapError(error));
}

const raw = {
  contract_version: '2.0.0',
  schema_version: '2.0.0',
  source: 'delivery_engine.route_authority',
  principal_scope: { user_id: 7, company_id: 3, role_code: 'pm' },
  primary_actions: [],
  role_home_actions: [],
  contextual_actions: [{
    action_xmlid: 'x.contract_execution',
    route_kind: 'CONTEXTUAL_ROUTE',
    menu_id: 0,
    action_id: 41,
    model: 'x.execution',
    allowed_operation: 'read',
    required_capability: 'contract_read',
    context_requirements: {
      required_query: ['company_id', 'project_id', 'contract_id'],
      company_query: 'company_id',
      project_query: 'project_id',
      record_query: 'contract_id',
    },
  }],
  admin_actions: [{
    action_xmlid: 'x.user_management',
    route_kind: 'ADMIN_ROUTE',
    menu_id: 0,
    action_id: 51,
    model: 'res.users',
    allowed_operation: 'read',
    required_capability: 'business_config_admin',
    context_requirements: {},
  }],
  denied_actions: [],
  menu_containers: [],
};

const contract = normalizeRouteAuthorityContract(raw);
assert.ok(contract);
assertGap(() => normalizeRouteAuthorityContract({ ...raw, contract_version: 'route_authority.v1' }));
assertGap(() => normalizeRouteAuthorityContract({ ...raw, schema_version: '1.0.0' }));
assertGap(() => normalizeRouteAuthorityContract({ ...raw, source: 'test' }));
assertGap(() => normalizeRouteAuthorityContract({ ...raw, primary_actions: ['not-an-entry'] }));
try {
  normalizeRouteAuthorityContract({
    ...raw,
    primary_actions: [{ route_kind: 'PRIMARY_NAV', menu_id: 0, action_id: 41 }],
  });
  assert.fail('malformed entry must report a contract gap');
} catch (error) {
  assert.ok(isContractGapError(error));
  assert.equal((error as { defect: { missing: string } }).defect.missing, 'route_authority.primary_actions[0].action_xmlid');
}
const deniedUndefinedContract = normalizeRouteAuthorityContract({
  ...raw,
  denied_actions: [{
    action_xmlid: 'x.declared_but_undefined',
    route_kind: 'DENIED',
    menu_id: 0,
    action_id: 0,
    reason_code: 'PRODUCT_ENTRY_NOT_DEFINED',
  }],
});
assert.ok(deniedUndefinedContract);
assert.equal(deniedUndefinedContract.denied_actions.length, 1, 'explicit denial records are not silently dropped');
// The backend also publishes menu-only denials: a declared menu carrier that is
// not delivered has action_id 0 and no action_xmlid, but keeps its menu
// identity (role_surface.declared.not_delivered).  That is a legitimate denial
// record and must not abort the whole system.init consumption.
const deniedMenuOnlyContract = normalizeRouteAuthorityContract({
  ...raw,
  denied_actions: [{
    action_xmlid: '',
    route_kind: 'DENIED',
    menu_id: 1004,
    menu_xmlid: 'smart_construction_core.menu_sc_workspace_home',
    action_id: 0,
    reason_code: 'PRODUCT_ENTRY_NOT_VISIBLE',
  }],
});
assert.ok(deniedMenuOnlyContract);
assert.equal(deniedMenuOnlyContract.denied_actions.length, 1);
assert.equal(deniedMenuOnlyContract.denied_actions[0].action_xmlid, '');
assert.equal(deniedMenuOnlyContract.denied_actions[0].menu_xmlid, 'smart_construction_core.menu_sc_workspace_home');
// An entry filtered out by product publication keeps the identity of the
// original bucket entry; the backend republishes it with route_kind DENIED.
const unpublishedEntryContract = normalizeRouteAuthorityContract({
  ...raw,
  denied_actions: [{
    action_xmlid: 'x.unreleased',
    route_kind: 'DENIED',
    menu_id: 507,
    menu_xmlid: 'x.menu_507',
    action_id: 655,
    model: 'plan',
    reason_code: 'PRODUCT_ENTRY_NOT_RELEASED',
  }],
});
assert.equal(unpublishedEntryContract?.denied_actions[0].action_id, 655);
// A denial record with no identity at all is still a contract gap: strict
// validation is preserved, never replaced by silent filtering.
assertGap(() => normalizeRouteAuthorityContract({
  ...raw,
  denied_actions: [{
    action_xmlid: '',
    route_kind: 'DENIED',
    menu_id: 0,
    menu_xmlid: '',
    action_id: 0,
    reason_code: 'PRODUCT_ENTRY_NOT_VISIBLE',
  }],
}));
const contextual = contract.contextual_actions[0];
assert.equal(routeAuthorityContextAllowed(contextual, {}, { companyId: 3, projectId: 9 }), false);
assert.equal(routeAuthorityContextAllowed(
  contextual,
  { company_id: '3', project_id: '9', contract_id: '12' },
  { companyId: 3, projectId: 9 },
), true);
assert.equal(routeAuthorityContextAllowed(
  contextual,
  { company_id: '4', project_id: '9', contract_id: '12' },
  { companyId: 3, projectId: 9 },
), false);
assert.equal(findRouteAuthority(contract, {
  actionId: 41,
  menuId: 0,
  query: { company_id: '3', project_id: '9', contract_id: '12' },
  companyId: 3,
  projectId: 9,
})?.action_xmlid, 'x.contract_execution');
assert.equal(findRouteAuthority(contract, {
  actionId: 51,
  menuId: 0,
  query: {},
  companyId: 3,
  projectId: 9,
})?.route_kind, 'ADMIN_ROUTE');
assert.equal(findRouteAuthority(contract, {
  actionId: 999,
  menuId: 0,
  query: {},
}), null);

const discoveredContract = normalizeRouteAuthorityContract({
  ...raw,
  primary_actions: [{
    action_xmlid: 'x.project_ledger',
    route_kind: 'DISCOVERED_PRIMARY_NAV',
    menu_id: 379,
    action_id: 506,
    model: 'sc.project',
    allowed_operation: 'read',
    required_capability: 'model_read_acl',
    context_requirements: {},
  }],
});
assert.ok(discoveredContract);
assert.equal(discoveredContract.primary_actions.length, 1);
assert.equal(findRouteAuthority(discoveredContract, {
  actionId: 506,
  menuId: 379,
  query: { menu_id: '379', action_id: '506', view_mode: 'tree' },
})?.route_kind, 'DISCOVERED_PRIMARY_NAV');

const menuBoundValidationAuthority = normalizeRouteAuthorityContract({
  ...raw,
  primary_actions: [{
    action_xmlid: 'test.shared_action',
    route_kind: 'PRIMARY_NAV',
    menu_id: 805,
    menu_xmlid: 'test.menu_805',
    action_id: 862,
    model: 'x.shared',
    context_requirements: {
      required_query: ['company_id', 'project_id'],
      company_query: 'company_id',
      project_query: 'project_id',
    },
  }],
})?.primary_actions[0];
assert.ok(menuBoundValidationAuthority);
const validationParams = buildRouteAuthorityValidationParams({
  actionId: 862,
  menuId: 805,
  authority: menuBoundValidationAuthority,
  query: {
    action_id: '862',
    menu_id: '805',
    company_id: '3',
    project_id: '17',
  },
});
assert.deepEqual(validationParams, {
  company_id: '3',
  project_id: '17',
  action_id: 862,
  menu_id: 805,
});
let observedValidationParams: Record<string, unknown> | null = null;
void validateRouteAuthorityContext({
  actionId: 862,
  menuId: 805,
  authority: menuBoundValidationAuthority,
  query: { company_id: '3', project_id: '17' },
  request: async (params) => {
    observedValidationParams = params;
    return { allowed: true };
  },
}).then((allowed) => {
  assert.equal(allowed, true);
  assert.deepEqual(observedValidationParams, validationParams);
  console.log('[shared_action_multi_menu_validation] PASS menu/action identity preserved with required query');
});

const menuBoundActionWithoutActionXmlid = normalizeRouteAuthorityContract({
  ...raw,
  primary_actions: [{
    action_xmlid: '',
    menu_xmlid: 'smart_construction_core.menu_sc_salary_registration_legacy_tenant_fixture_formal',
    route_kind: 'DISCOVERED_PRIMARY_NAV',
    menu_id: 805,
    action_id: 862,
    model: 'sc.hr.payroll.document',
    allowed_operation: 'read',
    required_capability: 'menu_action_read',
    context_requirements: {},
  }],
});
assert.ok(menuBoundActionWithoutActionXmlid);
assert.equal(findRouteAuthority(menuBoundActionWithoutActionXmlid, {
  actionId: 862,
  menuId: 805,
  query: {},
})?.menu_xmlid, 'smart_construction_core.menu_sc_salary_registration_legacy_tenant_fixture_formal');

const shellOnly = {
  ...raw,
  principal_scope: { user_id: 8, company_id: 3, role_code: 'executive' },
  contextual_actions: [],
  admin_actions: [],
};
const shellOnlyContract = routeAuthorityForPrincipal(
  shellOnly,
  { userId: 8, companyId: 3, roleCode: 'executive' },
);
assert.ok(shellOnlyContract);
assert.equal(findRouteAuthority(shellOnlyContract, {
  actionId: 41,
  menuId: 0,
  query: {},
}), null);
assert.equal(routeAuthorityForPrincipal(
  shellOnly,
  { userId: 9, companyId: 3, roleCode: 'executive' },
), null);
assert.equal(routeAuthorityForPrincipal(
  shellOnly,
  { userId: 8, companyId: 4, roleCode: 'executive' },
), null);
assert.equal(routeAuthorityForPrincipal(
  shellOnly,
  { userId: 8, companyId: 3, roleCode: 'pm' },
), null);

const envelopeFailure = parseIntentEnvelope({
  ok: false,
  data: null,
  error: { code: 403, reason_code: 'PERMISSION_DENIED', message: 'denied' },
});
assert.equal(envelopeFailure.error?.code, 403, 'numeric intent error status is preserved');
assert.equal(classifyRouteFailure({ status: 503, reasonCode: 'TRANSIENT_TRANSPORT_FAILURE', traceId: 'trace-503' }).kind, 'service');
assert.equal(classifyRouteFailure({ status: 403, reasonCode: 'PERMISSION_DENIED' }).kind, 'forbidden');
assert.equal(classifyRouteFailure({ status: 0, kind: 'network', reasonCode: 'NETWORK_ERROR' }).kind, 'network');
assert.deepEqual(routeFailureRedirect({ status: 503, reasonCode: 'TRANSIENT_TRANSPORT_FAILURE', traceId: 'trace-503' }, '/a/42'), {
  name: 'route-error',
  query: {
    from: '/a/42',
    kind: 'service',
    reason: 'TRANSIENT_TRANSPORT_FAILURE',
    status: '503',
    trace_id: 'trace-503',
  },
});
assert.deepEqual(routeFailureRedirect({ status: 403, reasonCode: 'PERMISSION_DENIED' }, '/a/42'), {
  name: 'access-denied',
  query: { from: '/a/42', kind: 'forbidden', reason: 'PERMISSION_DENIED', status: '403' },
});
assert.deepEqual(routeFailureRedirect({ status: 401, reasonCode: 'AUTH_401', traceId: 'trace-401' }, '/a/42'), {
  name: 'login',
  query: {
    from: '/a/42',
    kind: 'authentication',
    reason: 'AUTH_401',
    status: '401',
    trace_id: 'trace-401',
    redirect: '/a/42',
  },
});
assert.deepEqual(routeFailureRedirect({ status: 404, reasonCode: 'NOT_FOUND', traceId: 'trace-404' }, '/a/42'), {
  name: 'not-found',
  query: { from: '/a/42', kind: 'not_found', reason: 'NOT_FOUND', status: '404', trace_id: 'trace-404' },
});
assert.deepEqual(routeFailureRedirect({ status: 409, reasonCode: 'CONTEXT_CONFLICT', traceId: 'trace-409' }, '/a/42'), {
  name: 'route-error',
  query: { from: '/a/42', kind: 'conflict', reason: 'CONTEXT_CONFLICT', status: '409', trace_id: 'trace-409' },
});
assert.deepEqual(routeFailureRedirect({ status: 0, kind: 'network', reasonCode: 'NETWORK_ERROR', traceId: 'trace-net' }, '/a/42'), {
  name: 'route-error',
  query: { from: '/a/42', kind: 'network', reason: 'NETWORK_ERROR', trace_id: 'trace-net' },
});
const routeErrorSource = readFileSync(resolve('frontend/apps/web/src/views/RouteErrorView.vue'), 'utf8');
assert.match(routeErrorSource, /<ScErrorState title="请求处理结果"/);
assert.match(routeErrorSource, /:disabled="!from"/);
console.log('[route_failure_classification] PASS transport/auth/scope separation');

console.log('[route-authority-guard] PASS');

// Dedicated configuration routes must retain the same authority gate on every entry.
import { resolveAuthorizedConfigurationRoute, resolveActionWebRoute } from '../src/services/actionRoutePolicy';
const configAuthority = {
  action_id: 737,
  menu_id: 431,
  model: 'ui.business.config.contract',
  context: "{'sc_web_route': '/admin/business-config'}",
  entry_target: {
    type: 'admin_surface',
    surface: 'business_config',
    route: '/admin/business-config',
    root_menu_xmlid: 'product.root',
  },
};
for (const routeName of ['menu', 'action', 'model-form', 'record']) {
  const target = resolveAuthorizedConfigurationRoute({ routeName, routeModel: configAuthority.model, authority: configAuthority, authorized: true, query: { activity_page_id: 'old-instance' } });
  assert.equal(target?.path, '/admin/business-config');
  assert.equal(target?.query.action_id, '737');
  assert.equal(target?.query.root_menu_xmlid, 'product.root');
  assert.equal(target?.query.activity_page_id, undefined);
}
assert.equal(resolveAuthorizedConfigurationRoute({ routeName: 'action', authority: configAuthority, authorized: false, query: {} }), null);
assert.equal(resolveAuthorizedConfigurationRoute({ routeName: 'action', authority: null, authorized: true, query: {} }), null);
assert.equal(resolveAuthorizedConfigurationRoute({ routeName: 'business-config', authority: configAuthority, authorized: true, query: {} }), null, 'no redirect loop');
assert.equal(resolveAuthorizedConfigurationRoute({ routeName: 'model-form', routeModel: 'sc.document.admin.document', authority: configAuthority, authorized: true, query: { config_mode: 'form_field_configuration' } }), null);
assert.equal(resolveAuthorizedConfigurationRoute({ routeName: 'model-form', routeModel: 'sc.document.admin.document', authority: { action_id: 666, model: 'sc.document.admin.document' }, authorized: true, query: { config_mode: 'form_field_configuration' } }), null, 'business form settings remain embedded');
assert.equal(resolveActionWebRoute({ ...configAuthority, entry_target: undefined }), '', 'frontend never parses the Odoo context string');
assertGap(() => resolveActionWebRoute({ ...configAuthority, entry_target: { type: 'admin_surface', surface: 'business_config' } }));
// A partial declaration must stay a gap, not degrade to compatibility: the
// backend projects it as admin_surface with the missing field empty.
assertGap(() => resolveActionWebRoute({ ...configAuthority, entry_target: { type: 'admin_surface', surface: '', route: '/admin/business-config' } }));
assertGap(() => resolveActionWebRoute({ ...configAuthority, entry_target: { type: 'admin_surface', surface: 'business_config', route: '' } }));
assertGap(() => resolveActionWebRoute({ ...configAuthority, entry_target: { type: 'admin_surface', surface: 'unknown_surface', route: '/admin/unknown' } }));
assert.equal(resolveActionWebRoute({ ...configAuthority, entry_target: { type: 'admin_surface', surface: 'menu_config', route: '/admin/menu-config' } }), '/admin/menu-config');
assert.equal(resolveActionWebRoute({ ...configAuthority, entry_target: { type: 'admin_surface', surface: 'enterprise_initialization', route: '/s/enterprise.setup' } }), '/s/enterprise.setup');
console.log('[configuration_entry_routing] PASS cases=10');

import { buildLowCodeReturnQuery } from '../src/pages/contractForm/formConfigHelpers';
const configReturn = buildLowCodeReturnQuery({ routeQuery: { menu_id: '356', config_host_menu_id: '431', view_id: '1703' }, modelName: 'test.document', actionId: 666, openPagesFlag: 'open_pages' });
assert.equal(configReturn.menu_id, '431');
assert.equal(configReturn.action_id, '666');
assert.equal(configReturn.view_id, '1703');
assert.equal(buildLowCodeReturnQuery({ routeQuery: { menu_id: '356' }, modelName: 'test.document', actionId: 666, openPagesFlag: 'open_pages' }).menu_id, '356');
console.log('[route_authority_guard_test] host/target return cases=2 PASS');

import { isRecordWorkItemNavigation } from '../src/services/actionRoutePolicy';
const reviewParams = { model: 'sc.payment.execution', id: '201' };
const reviewQuery = { work_item_source: 'tier.review', work_item_id: '505' };
assert.equal(isRecordWorkItemNavigation('record', reviewParams, reviewQuery), true);
assert.equal(isRecordWorkItemNavigation('model-form', reviewParams, reviewQuery), true);
assert.equal(isRecordWorkItemNavigation('action', reviewParams, reviewQuery), false);
for (const id of ['new', '0', '-1', '1.5', ''])
  assert.equal(isRecordWorkItemNavigation('record', { ...reviewParams, id }, reviewQuery), false);
assert.equal(isRecordWorkItemNavigation('record', reviewParams, {}), false);
assert.equal(isRecordWorkItemNavigation('record', reviewParams, { ...reviewQuery, work_item_source: 'anything' }), false);
assert.equal(isRecordWorkItemNavigation('record', reviewParams, { ...reviewQuery, work_item_id: '0' }), false);
assert.equal(isRecordWorkItemNavigation('record', { ...reviewParams, model: '' }, reviewQuery), false);
console.log('[work_item_empty_menu_shell] PASS cases=12 authorization=backend');


import { isAuthorizedSceneNavigation } from '../src/services/actionRoutePolicy';
const sceneGrant = { ...contract.admin_actions[0], scene_key: 'custom.scene', route: '/p/custom.scene' };
const sceneAuthority = { ...contract, admin_actions: [sceneGrant] };
const sceneInput = { routeName: 'page', sceneKey: 'custom.scene', authority: sceneAuthority, query: {}, companyId: 3 };
assert.equal(isAuthorizedSceneNavigation(sceneInput), true);
assert.equal(isAuthorizedSceneNavigation({ ...sceneInput, authority: null }), false);
assert.equal(isAuthorizedSceneNavigation({ ...sceneInput, sceneKey: 'unknown.scene' }), false);
assert.equal(isAuthorizedSceneNavigation({ ...sceneInput, routeName: 'action' }), false);
assert.equal(isAuthorizedSceneNavigation({ ...sceneInput, sceneKey: ['custom.scene'] }), false);
assert.equal(isAuthorizedSceneNavigation({ ...sceneInput, query: { action_id: '999' } }), false);
assert.equal(isAuthorizedSceneNavigation({ ...sceneInput, query: { menu_id: '999' } }), false);
assert.equal(isAuthorizedSceneNavigation({ ...sceneInput, authority: { ...sceneAuthority, admin_actions: [], denied_actions: [sceneGrant] } }), false);
assert.equal(isAuthorizedSceneNavigation({ ...sceneInput, authority: { ...sceneAuthority, admin_actions: [{ ...sceneGrant, allowed_operation: '' }] } }), false);
assert.equal(isAuthorizedSceneNavigation({ ...sceneInput, authority: { ...sceneAuthority, admin_actions: [{ ...sceneGrant, scene_key: 'other.scene' }] } }), false);
const scopedScene = { ...sceneGrant, context_requirements: { required_query: ['company_id'], company_query: 'company_id' } };
const scopedInput = { ...sceneInput, authority: { ...sceneAuthority, admin_actions: [scopedScene] } };
assert.equal(isAuthorizedSceneNavigation(scopedInput), false);
assert.equal(isAuthorizedSceneNavigation({ ...scopedInput, query: { company_id: '4' } }), false);
assert.equal(isAuthorizedSceneNavigation({ ...scopedInput, query: { company_id: '3' } }), false);
assert.equal(isAuthorizedSceneNavigation({ ...sceneInput, authority: { ...sceneAuthority, admin_actions: [{ ...sceneGrant, scene_key: undefined, route: '', entry_target: { scene_key: 'custom.scene' } }] } }), true);
assert.equal(isAuthorizedSceneNavigation({ ...sceneInput, authority: { ...sceneAuthority, admin_actions: [{ ...sceneGrant, scene_key: undefined }] } }), false);
assert.equal(isAuthorizedSceneNavigation({ ...sceneInput, authority: { ...sceneAuthority, admin_actions: [{ ...sceneGrant, context_requirements: { record_query: 'record_id' } }] }, query: { record_id: '999' } }), false);
console.log('[scene_empty_menu_shell] PASS cases=16 authority=final_route_contract');

// Login-return targets must be consumed against the *current* released route
// authority, exactly like the router guard. A replayed target that the guard
// would deny (retired/unified entry, mismatched menu binding, missing context)
// must be dropped so the caller falls back to the contract-declared landing,
// instead of landing the user on the access-denied page right after login.
import { authorityBoundTargetResolvable } from '../src/app/routeAuthority';
const landingScope = { companyId: 3, selectedRecordId: null };
assert.equal(authorityBoundTargetResolvable(contract, '/s/projects.list', landingScope), true, 'scene routes are not authority-bound');
assert.equal(authorityBoundTargetResolvable(contract, '/', landingScope), true, 'root is not authority-bound');
assert.equal(authorityBoundTargetResolvable(contract, '/f/sc.project/12', landingScope), true, 'model form without action/menu is not authority-bound');
assert.equal(authorityBoundTargetResolvable(contract, '/r/sc.project/12', landingScope), true, 'record routes keep the relation-read intent path');
assert.equal(authorityBoundTargetResolvable(contract, '/a/51?action_id=51', landingScope), true, 'admin route resolves in the surface');
assert.equal(authorityBoundTargetResolvable(contract, '/a/41?company_id=3&project_id=9&contract_id=12', landingScope), true, 'contextual route resolves with its declared context');
assert.equal(authorityBoundTargetResolvable(contract, '/a/41?company_id=3&project_id=9', landingScope), false, 'contextual route without its required record query is dropped');
assert.equal(authorityBoundTargetResolvable(contract, '/a/999', landingScope), false, 'unknown action target is dropped');
assert.equal(authorityBoundTargetResolvable(contract, '/a/1176?menu_id=969&action_id=1176', landingScope), false, 'retired unified-entry target is dropped');
assert.equal(authorityBoundTargetResolvable(discoveredContract, '/f/sc.project/12?action_id=506&menu_id=379', landingScope), true, 'menu-bound action-form target resolves');
assert.equal(authorityBoundTargetResolvable(discoveredContract, '/f/sc.project/12?action_id=506&menu_id=805', landingScope), false, 'mismatched menu binding is dropped');
assert.equal(authorityBoundTargetResolvable(null, '/a/51', landingScope), false, 'an absent contract cannot authorize an authority-bound target');
assert.equal(authorityBoundTargetResolvable(null, '/', landingScope), true, 'an absent contract still allows a non-authority-bound landing');
// A contract-declared scene entry carries no business action, so the backend
// publishes it in role_home_actions with action_id 0 and an explicit
// entry_target.  The normalizer must admit exactly that shape.
const declaredTargetContract = normalizeRouteAuthorityContract({
  ...raw,
  role_home_actions: [{
    route_kind: 'ROLE_HOME_ACTION',
    menu_id: 1004,
    menu_xmlid: 'smart_construction_core.menu_sc_workspace_home',
    action_id: 0,
    name: '角色首页',
    scene_key: 'workspace.home',
    route: '/s/workspace.home',
    entry_target: { type: 'scene', scene_key: 'workspace.home', route: '/s/workspace.home' },
    allowed_operation: 'read',
    required_capability: 'menu_container_visible',
    context_requirements: {},
    source: 'nav.declared_entry',
  }],
});
assert.ok(declaredTargetContract);
assert.equal(declaredTargetContract.role_home_actions.length, 1);
assert.equal(declaredTargetContract.role_home_actions[0].menu_id, 1004);
assert.equal(declaredTargetContract.role_home_actions[0].action_id, 0);
assert.equal(declaredTargetContract.role_home_actions[0].scene_key, 'workspace.home');
assert.equal(declaredTargetContract.role_home_actions[0].route, '/s/workspace.home');

// An actionless role-home row without any declared target stays rejected, so the
// admission cannot be widened into "any menu id is authorized".
assertGap(() => normalizeRouteAuthorityContract({
  ...raw,
  role_home_actions: [{ route_kind: 'ROLE_HOME_ACTION', menu_id: 1004, action_id: 0, route: '/x' }],
}));

console.log('[login_return_authority] PASS cases=16 source=contract_route_authority');

// Consume the actual Python qualification projection, including cross-bucket
// references. This catches producer/consumer schema drift before ORM startup.
const nativeEntry = { action_id: 77, action_xmlid: 'test.shared', model: 'x.execution', allowed_operation: 'read' };
const sharedRaw = { ...raw, admin_actions: [],
  primary_actions: [
    { ...nativeEntry, menu_id: 1, route_kind: 'PRIMARY_NAV' },
    { ...nativeEntry, menu_id: 2, route_kind: 'PRIMARY_NAV' },
  ],
  contextual_actions: [
    { ...nativeEntry, menu_id: 1, route_kind: 'CONTEXTUAL_ROUTE', scene_key: 'A', item_key: 'open' },
    { ...nativeEntry, menu_id: 1, route_kind: 'CONTEXTUAL_ROUTE', scene_key: 'B', item_key: 'open' },
  ],
};
const projected = JSON.parse(execFileSync('python3', ['-c', `
import importlib.util,json,sys
spec=importlib.util.spec_from_file_location('authority',sys.argv[1])
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
print(json.dumps(module.coalesce_effective_route_authority(json.load(sys.stdin))))
`, resolve('addons/smart_core/delivery/runtime_route_authority.py')], {
  input: JSON.stringify(sharedRaw), encoding: 'utf8',
}));
const sharedContract = normalizeRouteAuthorityContract(projected);
assert.ok(sharedContract);
assert.equal(sharedContract.contextual_actions.length, 1);
assert.equal(sharedContract.primary_actions.length, 1);
for (const menuId of [0, 1, 2]) {
  assert.ok(findRouteAuthority(sharedContract, { actionId: 77, menuId, query: {}, companyId: 3 }));
}
console.log('[effective_delivery] PASS actual Python projection -> strict frontend normalization and direct lookup');
