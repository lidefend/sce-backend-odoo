import assert from 'node:assert/strict';

export const ENTERPRISE_INITIALIZATION_ACTIONS = Object.freeze({
  company: 'smart_construction_core.action_sc_enterprise_company',
  organizationDepartment:
    'smart_construction_core.action_sc_organization_department',
  jobManagement:
    'smart_construction_core.action_sc_product_job_management_v1',
  employeeManagement:
    'smart_construction_core.action_sc_employee_management',
  userManagement:
    'smart_construction_core.action_sc_runtime_user_management',
  businessRole:
    'smart_construction_core.action_business_role',
  userRoleAssignment:
    'smart_construction_core.action_user_role_assignment',
  productDataPermission:
    'smart_construction_core.action_sc_product_data_permission_v1',
});

function actionIdentities(actions) {
  return (actions || []).map((action) => (
    action?.target?.action_xmlid
    || action?.action_xmlid
    || ''
  )).filter(Boolean);
}

export function requireInitializationAction(
  detail,
  domainId,
  actionXmlid,
) {
  assert.equal(
    detail?.domain?.domain_id || detail?.domain_id,
    domainId,
    `domain ${domainId} response identity mismatch`,
  );
  const action = [
    ...(detail.actions || []),
    ...(detail.issues || []).flatMap(issue => issue.actions || []),
  ].find(
    row => row?.target?.action_xmlid === actionXmlid,
  );
  assert.ok(
    action,
    `${domainId} must deliver ${actionXmlid}`,
  );
  return action;
}

export function assertInitializationActionAbsent(
  detail,
  actionXmlid,
) {
  const action = [
    ...(detail.actions || []),
    ...(detail.issues || []).flatMap(issue => issue.actions || []),
  ].find(
    row => row?.target?.action_xmlid === actionXmlid,
  );
  assert.equal(
    action,
    undefined,
    `${detail?.domain?.domain_id || 'domain'} must not deliver ${actionXmlid}`,
  );
}

export function assertInitializationActionProjection(
  detail,
  {
    issueActionXmlids,
    maintenanceActionXmlids,
  },
) {
  const domainId = detail?.domain?.domain_id || 'unknown';
  const declared = actionIdentities(detail?.actions);
  const issueExpected = (detail?.issues || []).flatMap(
    issue => actionIdentities(issue.actions),
  );
  const issueKeys = new Set(issueExpected);
  const maintenanceExpected = [...new Set(declared)].filter(
    actionXmlid => !issueKeys.has(actionXmlid),
  );
  assert.deepEqual(
    [...(issueActionXmlids || [])].sort(),
    [...issueExpected].sort(),
    `${domainId} issue actions must match the diagnosis exactly`,
  );
  assert.deepEqual(
    [...new Set(maintenanceActionXmlids || [])].sort(),
    maintenanceExpected.sort(),
    `${domainId} maintenance actions must match the diagnosis exactly`,
  );
  assert.deepEqual(
    [...new Set([
      ...(issueActionXmlids || []),
      ...(maintenanceActionXmlids || []),
    ])].sort(),
    [...new Set(declared)].sort(),
    `${domainId} rendered action identities must match the authorized actions`,
  );
}

export function businessScopeNeedsConfirmation(scenarioCatalog) {
  const centers = scenarioCatalog?.business_centers;
  assert.ok(Array.isArray(centers), 'scenario catalog must expose business centers');
  return scenarioCatalog?.center_activation?.selection_confirmed !== true
    || centers.some(center => center?.status !== 'enabled');
}

export function assertBusinessScopeReadback(
  scenarioCatalog,
  initializationCatalog,
) {
  assert.equal(
    scenarioCatalog?.center_activation?.selection_confirmed,
    true,
    'saved business scope must be explicitly confirmed by the refreshed catalog',
  );
  const scopeDomain = (initializationCatalog?.domains || []).find(
    domain => domain.domain_id === 'D-12',
  );
  assert.ok(scopeDomain, 'D-12 must be present in the initialization catalog');
  const scopeFact = (scopeDomain.facts || []).find(
    fact => fact.fact_id === 'company_enabled_scenes',
  );
  assert.equal(
    scopeFact?.state,
    'satisfied',
    'D-12 must observe the saved enterprise business scope',
  );
  assert.equal(
    (scopeDomain.issues || []).some(
      issue => issue.fact_id === 'company_enabled_scenes',
    ),
    false,
    'confirmed business scope must not retain a missing-scope issue',
  );
  return scopeFact;
}
