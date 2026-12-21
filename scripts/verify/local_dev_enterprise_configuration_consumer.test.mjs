import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {
  ENTERPRISE_INITIALIZATION_ACTIONS,
  assertInitializationActionAbsent,
  assertInitializationActionProjection,
  assertBusinessScopeReadback,
  businessScopeNeedsConfirmation,
  requireInitializationAction,
} from './enterprise_initialization_consumer_contract.mjs';

// Exercise the probe's actual request classifier without launching a browser.
const source = fs.readFileSync(new URL('./local_dev_enterprise_configuration_consumer.mjs', import.meta.url), 'utf8');
const declarations = source.slice(source.indexOf('function intentBody('), source.indexOf('async function login('));
const {
  isBusinessWrite,
  isRetiredInitializationIntent,
} = new Function(
  `${declarations}; return { isBusinessWrite, isRetiredInitializationIntent };`,
)();
const request = body => ({ postData: () => JSON.stringify(body) });

for (const intent of ['scenario.activation.set', 'scenario.center.activation.set', 'user.role.assign', 'workflow.execute', 'release.publish', 'data.rollback']) {
  test(`read-only initialization blocks ${intent}`, () => {
    assert.equal(isBusinessWrite(request({ intent, params: {} })), true);
  });
}
for (const op of ['create', 'write', 'unlink']) {
  test(`read-only initialization blocks api.data ${op}`, () => {
    assert.equal(isBusinessWrite(request({ intent: 'api.data', params: { op } })), true);
  });
}
for (const body of [
  { intent: 'login' },
  { intent: 'system.init' },
  { intent: 'ui.contract.v2', params: { op: 'action_open' } },
  { intent: 'api.data', params: { op: 'read' } },
  { intent: 'api.data', params: { op: 'search_read' } },
  { intent: 'enterprise.initialization.catalog.get' },
  { intent: 'enterprise.initialization.domain.get', params: { domain_id: 'D-01' } },
  { intent: 'scenario.activation.catalog.get' },
]) {
  test(`read-only initialization permits ${body.intent} ${body.params?.op || ''}`, () => {
    assert.equal(isBusinessWrite(request(body)), false);
  });
}

test('the retired readiness diagnosis intent is blocked by the read-only consumer', () => {
  assert.equal(
    isRetiredInitializationIntent(request({
      intent: 'enterprise.readiness.diagnosis.get',
    })),
    true,
  );
  assert.equal(
    isRetiredInitializationIntent(request({
      intent: 'enterprise.initialization.catalog.get',
    })),
    false,
  );
});

const diagnosisAction = actionXmlid => ({
  key: actionXmlid,
  label: actionXmlid,
  target: { action_xmlid: actionXmlid },
});

test('shared diagnosis actions remain valid when rendered once per issue', () => {
  const employee = ENTERPRISE_INITIALIZATION_ACTIONS.employeeManagement;
  const user = ENTERPRISE_INITIALIZATION_ACTIONS.userManagement;
  const detail = {
    domain: { domain_id: 'D-04' },
    actions: [diagnosisAction(employee), diagnosisAction(user)],
    issues: [
      { actions: [diagnosisAction(employee)] },
      { actions: [diagnosisAction(employee)] },
      { actions: [diagnosisAction(user)] },
    ],
  };
  assert.doesNotThrow(() => assertInitializationActionProjection(
    detail,
    {
      issueActionXmlids: [employee, employee, user],
      maintenanceActionXmlids: [],
    },
  ));
  assert.throws(() => assertInitializationActionProjection(
    detail,
    {
      issueActionXmlids: [employee, user],
      maintenanceActionXmlids: [],
    },
  ), /issue actions must match/);
});

test('maintenance actions are checked separately from issue-local actions', () => {
  const employee = ENTERPRISE_INITIALIZATION_ACTIONS.employeeManagement;
  const user = ENTERPRISE_INITIALIZATION_ACTIONS.userManagement;
  const detail = {
    domain: { domain_id: 'D-04' },
    actions: [diagnosisAction(employee), diagnosisAction(user)],
    issues: [{ actions: [diagnosisAction(employee)] }],
  };
  assert.doesNotThrow(() => assertInitializationActionProjection(
    detail,
    {
      issueActionXmlids: [employee],
      maintenanceActionXmlids: [user],
    },
  ));
  assert.throws(() => assertInitializationActionProjection(
    detail,
    {
      issueActionXmlids: [employee],
      maintenanceActionXmlids: [],
    },
  ), /maintenance actions must match/);
});

test('empty project scope does not deliver the project-member permission action', () => {
  const permission = ENTERPRISE_INITIALIZATION_ACTIONS.productDataPermission;
  const detail = {
    domain: { domain_id: 'D-11' },
    actions: [
      diagnosisAction('smart_construction_core.action_project_initiation_quick'),
    ],
    issues: [],
  };
  assert.doesNotThrow(() => assertInitializationActionAbsent(
    detail,
    permission,
  ));
  detail.actions.push(diagnosisAction(permission));
  assert.throws(
    () => assertInitializationActionAbsent(detail, permission),
    /must not deliver/,
  );
});

test('initialization entry lookup requires both domain and action identity', () => {
  const company = ENTERPRISE_INITIALIZATION_ACTIONS.company;
  const detail = {
    domain: { domain_id: 'D-01' },
    actions: [diagnosisAction(company)],
  };
  assert.equal(
    requireInitializationAction(detail, 'D-01', company).key,
    company,
  );
  assert.throws(
    () => requireInitializationAction(detail, 'D-02', company),
    /domain D-02 response identity mismatch/,
  );
  assert.throws(
    () => requireInitializationAction(
      detail,
      'D-01',
      ENTERPRISE_INITIALIZATION_ACTIONS.userRoleAssignment,
    ),
    /must deliver/,
  );
});

const repositoryFile = relative => fs.readFileSync(
  new URL(`../../${relative}`, import.meta.url),
  'utf8',
);

test('standard browser inventory compares authorization identities', () => {
  const script = repositoryFile(
    'frontend/apps/web/scripts/standard_bootstrap_inventory.mjs',
  );
  for (const expected of [
    '[data-domain-id=',
    'domain.issues',
    'expectedIssueActions',
    'embedded_catalog_domains',
    '/admin/enterprise-initialization',
    '/admin/enterprise-initialization/business-scope',
    'scopeDomain?.primary_action',
  ]) {
    assert.ok(script.includes(expected), expected);
  }
  assert.doesNotMatch(script, /data-maintenance-action/);
  assert.doesNotMatch(script, /\/s\/enterprise\.setup/);
});

test('enterprise reconstruction enters account and role actions by identity', () => {
  const script = repositoryFile(
    'scripts/verify/enterprise_reconstruction_browser.mjs',
  );
  for (const expected of [
    'catalog.domains.find',
    '[data-domain-id=',
    'detail.issues',
    'expectedIssueActions',
    'assertInitializationActionAbsent',
    'li[data-center-key=',
    'center_activation.selection_confirmed',
    'd12_business_scope_state',
    'scenarioCatalogFromInitialization',
    '/admin/enterprise-initialization/business-scope',
  ]) {
    assert.ok(script.includes(expected), expected);
  }
  assert.doesNotMatch(script, /data-maintenance-action/);
  assert.doesNotMatch(script, /article\[data-center-key/);
  assert.doesNotMatch(script, /\/s\/enterprise\.setup/);
});

test('local dev consumer enters business scope through D-12 action', () => {
  const script = repositoryFile(
    'scripts/verify/local_dev_enterprise_configuration_consumer.mjs',
  );
  for (const expected of [
    '/admin/enterprise-initialization',
    '/admin/enterprise-initialization/business-scope',
    'scopeDomain?.primary_action',
    'data-domain-id="D-12"',
  ]) {
    assert.ok(script.includes(expected), expected);
  }
  assert.doesNotMatch(script, /\/s\/enterprise\.setup/);
});

test('local clean probe uses domains and defers project member scope', () => {
  const script = repositoryFile(
    'scripts/dev/local_clean_enterprise_setup_probe.mjs',
  );
  for (const expected of [
    'catalog.domains',
    '[data-domain-id=',
    'expectedActions',
    'scenario.activation.centers.set',
    'confirm_current_center_selection',
    'assertBusinessScopeReadback',
    'd12_business_scope_state',
    'daily product configuration remains outside enterprise initialization',
  ]) {
    assert.ok(script.includes(expected), expected);
  }
  assert.doesNotMatch(script, /data-maintenance-action/);
  assert.doesNotMatch(script, /\/s\/enterprise\.setup/);
});

test('all enabled centers still require explicit business scope confirmation', () => {
  const catalog = {
    center_activation: { selection_confirmed: false },
    business_centers: [{ key: 'project', status: 'enabled' }],
  };
  assert.equal(businessScopeNeedsConfirmation(catalog), true);
  assert.equal(
    businessScopeNeedsConfirmation({
      ...catalog,
      center_activation: { selection_confirmed: true },
    }),
    false,
  );
  assert.throws(
    () => assertBusinessScopeReadback(catalog, {
      domains: [{
        domain_id: 'D-12',
        facts: [{
          fact_id: 'company_enabled_scenes',
          state: 'satisfied',
        }],
        issues: [],
      }],
    }),
    /explicitly confirmed/,
  );
  assert.equal(
    assertBusinessScopeReadback({
      ...catalog,
      center_activation: { selection_confirmed: true },
    }, {
      domains: [{
        domain_id: 'D-12',
        facts: [{
          fact_id: 'company_enabled_scenes',
          state: 'satisfied',
        }],
        issues: [],
      }],
    }).state,
    'satisfied',
  );
});

test('current business-scope route mounts the reused center selector', () => {
  const router = repositoryFile('frontend/apps/web/src/router/index.ts');
  const view = repositoryFile(
    'frontend/apps/web/src/views/EnterpriseInitializationView.vue',
  );
  for (const path of [
    '/admin/enterprise-initialization',
    '/admin/enterprise-initialization/business-scope',
  ]) {
    assert.ok(router.includes(`path: '${path}'`), path);
  }
  assert.match(view, /route\.name === 'enterprise-initialization-business-scope'/);
  assert.match(view, /<ScenarioActivationPanel v-if="showBusinessScope"/);
});
