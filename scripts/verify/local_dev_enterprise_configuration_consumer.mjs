import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { launchChromium } from './playwright_runtime.mjs';
import { assertInitializationActionProjection } from './enterprise_initialization_consumer_contract.mjs';

const BASE_URL = String(process.env.FRONTEND_URL || '');
const LOGIN = String(process.env.CONFIG_ADMIN_LOGIN || '');
const USER_ID = Number(process.env.CONFIG_ADMIN_USER_ID || 0);
const COMPANY_ID = Number(process.env.CONFIG_COMPANY_ID || 0);
const PASSWORD = String(process.env.E2E_PASSWORD || '');
const CANDIDATE_SHA = String(process.env.CANDIDATE_GIT_HEAD || '');
const TEST_TOOL_GIT_HEAD = String(process.env.TEST_TOOL_GIT_HEAD || '');
const READ_ONLY = process.env.ENTERPRISE_READ_ONLY === '1';
const HUD = process.env.ENTERPRISE_HUD === '1';
const COMPANY_ONLY = ['1', 'true', 'yes'].includes(
  String(process.env.ENTERPRISE_COMPANY_ONLY || '').trim().toLowerCase(),
);
const SCENARIO_ONLY = ['1', 'true', 'yes'].includes(
  String(process.env.C02_SCENARIO_ONLY || '').trim().toLowerCase(),
);
const EXPECTED_DATABASE = String(process.env.EXPECTED_DATABASE || 'sc_dev_demo');
const ENTERPRISE_COMPANY_ACTION_XMLID =
  'smart_construction_core.action_sc_enterprise_company';
const ENTERPRISE_MENU_XMLID =
  'smart_construction_core.menu_sc_enterprise_initialization';
const ENTERPRISE_INITIALIZATION_SCENE_KEY =
  'entry.smart_construction_core.menu_sc_enterprise_initialization';
const ENTERPRISE_INITIALIZATION_PATH =
  '/admin/enterprise-initialization';
const OUTPUT = path.resolve(
  process.env.ARTIFACT_DIR
    || '.runtime/agent-runs/SCENE-PRODUCT-02-ENTERPRISE-CONFIG-JOURNEY-20261120/enterprise-configuration-consumer',
);

if (READ_ONLY || COMPANY_ONLY) {
  assert.equal(new URL(BASE_URL).pathname.replace(/\/$/, ''), '/t/demo');
} else {
  assert.equal(BASE_URL, 'http://127.0.0.1:5176');
}
assert.match(CANDIDATE_SHA, /^[0-9a-f]{40}$/);
assert.match(TEST_TOOL_GIT_HEAD, /^[0-9a-f]{40}$/);
assert.ok(LOGIN);
assert.ok(USER_ID > 0);
assert.ok(COMPANY_ID > 0);
assert.ok(PASSWORD);
assert.equal(SCENARIO_ONLY && COMPANY_ONLY, false);
fs.mkdirSync(OUTPUT, { recursive: true });

const report = {
  schema: 'local_dev_enterprise_configuration_consumer.v1',
  status: 'failed',
  candidate_sha: CANDIDATE_SHA,
  test_tool_git_head: TEST_TOOL_GIT_HEAD,
  identity: { login: LOGIN, user_id: USER_ID, company_id: COMPANY_ID },
  scenario_only: SCENARIO_ONLY,
  company_only: COMPANY_ONLY,
  read_only: READ_ONLY,
  entry_feedback: null,
  scenario_catalog: null,
  writes: [],
  errors: [],
  console_errors: [],
};
let enterpriseSetupRoute = '';
let enterpriseSetupPath = '';
let enterpriseSetupUrl = '';

function intentBody(request) {
  try {
    const body = JSON.parse(request.postData() || '{}');
    return body?.params?.intent ? body.params : body;
  } catch {
    return {};
  }
}

function isBusinessWrite(request) {
  const body = intentBody(request);
  if (/(?:^|\.)(?:set|save|write|create|unlink|delete|assign|execute|publish|rollback|activate|deactivate)$/.test(String(body?.intent || ''))) return true;
  return body?.intent === 'api.data'
    && ['create', 'write', 'unlink'].includes(String(body?.params?.op || ''));
}

function isRetiredInitializationIntent(request) {
  return intentBody(request).intent
    === 'enterprise.readiness.diagnosis.get';
}

function findMenuNode(value, menuXmlid) {
  if (Array.isArray(value)) {
    for (const item of value) {
      const node = findMenuNode(item, menuXmlid);
      if (node) return node;
    }
    return null;
  }
  if (!value || typeof value !== 'object') return null;
  if (value.menu_xmlid === menuXmlid && typeof value.route === 'string') {
    return value;
  }
  for (const item of Object.values(value)) {
    const node = findMenuNode(item, menuXmlid);
    if (node) return node;
  }
  return null;
}

async function login(page) {
  await page.goto(`${BASE_URL}/login`, { waitUntil: 'domcontentloaded', timeout: 45000 });
  await page.locator('#login-username, input[autocomplete="username"]').first().fill(LOGIN);
  await page.locator('#login-password, input[autocomplete="current-password"]').first().fill(PASSWORD);
  const loginResponsePromise = page.waitForResponse(response => (
    response.url().includes('/api/v1/intent')
    && intentBody(response.request()).intent === 'login'
  ), { timeout: 30000 });
  const systemInitResponsePromise = page.waitForResponse(response => (
    response.url().includes('/api/v1/intent')
    && intentBody(response.request()).intent === 'system.init'
  ), { timeout: 60000 });
  await page.getByRole('button', { name: /^登录$/ }).click();
  const loginResponse = await loginResponsePromise;
  const loginPayload = await loginResponse.json();
  report.login_response = {
    status: loginResponse.status(),
    ok: loginPayload?.ok === true,
    error: loginPayload?.error || null,
  };
  const systemInitResponse = await systemInitResponsePromise;
  const systemInitPayload = await systemInitResponse.json();
  const enterpriseSetupNode = findMenuNode(systemInitPayload, ENTERPRISE_MENU_XMLID);
  enterpriseSetupRoute = ENTERPRISE_INITIALIZATION_PATH;
  enterpriseSetupPath = ENTERPRISE_INITIALIZATION_PATH;
  report.enterprise_setup_route = enterpriseSetupRoute;
  report.enterprise_setup_navigation_route = String(
    enterpriseSetupNode?.route || '',
  );
  report.enterprise_setup_meta = enterpriseSetupNode?.meta || enterpriseSetupNode;
  await page.waitForFunction(() => !location.pathname.includes('/login'), null, { timeout: 60000 });
}

async function openEnterpriseSetup(page) {
  const catalogResponsePromise = page.waitForResponse(response => (
    response.url().includes('/api/v1/intent')
    && intentBody(response.request()).intent
      === 'enterprise.initialization.catalog.get'
  ), { timeout: 45000 });
  await page.goto(`${BASE_URL}${ENTERPRISE_INITIALIZATION_PATH}`, {
    waitUntil: 'domcontentloaded',
    timeout: 45000,
  });
  const panel = page.locator(
    '[data-semantic-component="EnterpriseInitializationPanel"][data-state="ready"]',
  );
  await panel.waitFor({ timeout: 45000 });
  const catalogResponse = await catalogResponsePromise;
  const catalog = await catalogBodyFrom(catalogResponse);
  enterpriseSetupUrl = page.url();
  enterpriseSetupPath = new URL(enterpriseSetupUrl).pathname;
  assert.equal(enterpriseSetupPath, ENTERPRISE_INITIALIZATION_PATH);
  return { catalog, panel };
}

async function catalogBodyFrom(response) {
  const body = await response.json();
  assert.equal(response.status(), 200);
  assert.equal(body?.ok, true);
  return body?.data?.data ?? body?.data;
}

async function toggleScenario(page, catalog, sceneKey) {
  const before = (catalog.business_scenarios || []).find((row) => row.scene_key === sceneKey);
  assert.ok(before, `scenario ${sceneKey} must be in the business catalog`);
  const action = before.actions[0];
  assert.ok(action, `scenario ${sceneKey} must expose an action`);
  const panel = page.locator('#enterprise-scenario-activation[data-state="ready"]');
  await panel.waitFor({ timeout: 30000 });
  const row = panel.locator(`li[data-scenario-key="${sceneKey}"]`);

  const setResponsePromise = page.waitForResponse((response) => (
    response.url().includes('/api/v1/intent')
    && intentBody(response.request()).intent === 'scenario.activation.set'
  ), { timeout: 30000 });
  const refreshResponsePromise = page.waitForResponse((response) => (
    response.url().includes('/api/v1/intent')
    && intentBody(response.request()).intent === 'scenario.activation.catalog.get'
  ), { timeout: 30000 });
  await row.getByRole('button', { name: action.label, exact: true }).click();
  const setBody = await (await setResponsePromise).json();
  assert.equal(setBody?.ok, true, JSON.stringify(setBody?.error || {}));
  const readback = setBody?.data?.data ?? setBody?.data;
  assert.equal(readback.scene_key, sceneKey);
  assert.equal(readback.enabled, action.enabled);
  assert.equal(readback.target_scope.company_id, COMPANY_ID);
  assert.equal(readback.readback.company_id, COMPANY_ID);
  assert.equal(readback.readback.requested_scene_key, sceneKey);
  assert.equal(readback.readback.target_state, action.enabled);
  assert.equal(readback.readback.write_committed, true);
  assert.equal(readback.readback.access_granted, false);
  const refreshed = await catalogBodyFrom(await refreshResponsePromise);
  assert.equal(refreshed.company_id, COMPANY_ID);
  const refreshedRow = (refreshed.business_scenarios || []).find((row) => row.scene_key === sceneKey);
  assert.ok(refreshedRow, `scenario ${sceneKey} must remain in the refreshed business catalog`);
  assert.equal(refreshedRow.tenant_enabled, action.enabled);
  await panel.waitFor({ timeout: 30000 });
  assert.equal(await panel.getAttribute('data-state'), 'ready');
  return { before, action, readback, refreshed };
}

function companyReadIntent(request, recordId) {
  const body = intentBody(request);
  return body?.intent === 'api.data'
    && body?.params?.op === 'read'
    && body?.params?.model === 'res.company'
    && Array.isArray(body?.params?.ids)
    && body.params.ids.includes(recordId);
}

function companyStreet2WriteIntent(request, recordId) {
  const body = intentBody(request);
  return body?.intent === 'api.data'
    && body?.params?.op === 'write'
    && body?.params?.model === 'res.company'
    && Array.isArray(body?.params?.ids)
    && body.params.ids.includes(recordId)
    && Object.hasOwn(body?.params?.vals || {}, 'street2');
}

async function saveCompanyStreet2(page, recordId, value) {
  const field = page.locator('input[placeholder="请输入详细地址"]');
  await field.waitFor({ timeout: 30000 });
  await field.fill(value);
  const writeResponsePromise = page.waitForResponse(
    response => response.url().includes('/api/v1/intent')
      && companyStreet2WriteIntent(response.request(), recordId),
    { timeout: 30000 },
  );
  const readResponsePromise = page.waitForResponse(
    response => response.url().includes('/api/v1/intent')
      && companyReadIntent(response.request(), recordId),
    { timeout: 30000 },
  );
  await page.locator('button[data-action-ref="form.save"]:visible').click();
  const writeResponse = await writeResponsePromise;
  const writeBody = await writeResponse.json();
  assert.equal(writeResponse.status(), 200);
  assert.equal(writeBody?.ok, true, JSON.stringify(writeBody?.error || {}));
  assert.deepEqual(writeBody?.data?.ids, [recordId]);
  const readResponse = await readResponsePromise;
  const readBody = await readResponse.json();
  assert.equal(readResponse.status(), 200);
  assert.equal(readBody?.ok, true, JSON.stringify(readBody?.error || {}));
  const record = (readBody?.data?.records || [])[0];
  assert.ok(record, 'company readback must contain the saved record');
  assert.equal(record.id, recordId);
  assert.equal(record.street2, value);
  return {
    submitted: value,
    record,
    recordVersion: writeBody?.data?.record_version || '',
    writeStatus: writeResponse.status(),
    readStatus: readResponse.status(),
  };
}

async function returnToEnterpriseSetup(page, listLocation) {
  await page.getByRole('button', { name: '返回', exact: true }).click();
  await page.waitForFunction(
    expected => location.pathname === expected.pathname && location.search === expected.search,
    listLocation,
    { timeout: 30000 },
  );
  const catalogResponsePromise = page.waitForResponse(
    response => response.url().includes('/api/v1/intent')
      && intentBody(response.request()).intent
        === 'enterprise.initialization.catalog.get',
    { timeout: 45000 },
  );
  const setupTab = page.locator('button[aria-label="切换至企业初始化"]:visible');
  await setupTab.waitFor({ timeout: 30000 });
  await setupTab.click();
  await page.waitForFunction(
    expected => location.pathname === expected,
    enterpriseSetupPath,
    { timeout: 30000 },
  );
  await page.getByRole('heading', { name: '企业初始化' }).waitFor({ timeout: 30000 });
  const catalog = await catalogBodyFrom(await catalogResponsePromise);
  assert.equal(catalog.company.id, COMPANY_ID);
  const domain = catalog.domains.find(row => row.domain_id === 'D-01');
  assert.ok(domain, 'D-01 must be present in the initialization catalog');
  const domainResponsePromise = page.waitForResponse(
    response => response.url().includes('/api/v1/intent')
      && intentBody(response.request()).intent
        === 'enterprise.initialization.domain.get',
    { timeout: 45000 },
  );
  await page.locator(
    '[data-semantic-component="EnterpriseInitializationPanel"][data-state="ready"]',
  ).getByRole('button', { name: domain.label, exact: true }).click();
  const domainResponse = await domainResponsePromise;
  const domainBody = await domainResponse.json();
  assert.equal(domainResponse.status(), 200);
  assert.equal(domainBody?.ok, true, JSON.stringify(domainBody?.error || {}));
  const diagnosis = domainBody?.data?.data ?? domainBody?.data;
  assert.equal(diagnosis.company.id, COMPANY_ID);
  assert.equal(diagnosis.domain.domain_id, 'D-01');
  assert.equal(diagnosis.contract_version, 'enterprise_initialization.v1');
  return { url: page.url(), catalog, diagnosis };
}

async function walkInitializationReadOnly(page) {
  const opened = await openEnterpriseSetup(page);
  const { catalog } = opened;
  let { panel } = opened;
  assert.equal(catalog.company.id, COMPANY_ID);
  assert.equal(catalog.domains.length, 12);
  report.scenario_catalog = {
    mode: 'canonical_initialization_catalog',
    business_scenario_count: 0,
    domain_count: catalog.domains.length,
    writes: 'not_run',
  };
  report.initialization_entries = [];
  await page.screenshot({ path: path.join(OUTPUT, 'initialization.png'), fullPage: true });
  for (const domain of catalog.domains) {
    const domainResponsePromise = page.waitForResponse(response => (
      response.url().includes('/api/v1/intent')
      && intentBody(response.request()).intent
        === 'enterprise.initialization.domain.get'
      && intentBody(response.request()).params?.domain_id
        === domain.domain_id
    ), { timeout: 30000 });
    await panel.getByRole('button', {
      name: domain.label,
      exact: true,
    }).click();
    const domainResponse = await domainResponsePromise;
    const domainPayload = await domainResponse.json();
    assert.equal(domainResponse.status(), 200);
    assert.equal(
      domainPayload?.ok,
      true,
      JSON.stringify(domainPayload?.error || {}),
    );
    const detail = domainPayload?.data?.data ?? domainPayload?.data;
    await panel.locator('.enterprise-initialization__summary').waitFor({ timeout: 30000 });
    const issueActionXmlids = await panel.locator(
      '[data-issue-action]',
    ).evaluateAll(nodes => nodes.map(
      node => node.getAttribute('data-issue-action'),
    ));
    const maintenanceActionXmlids = await panel.locator(
      '[data-maintenance-action]',
    ).evaluateAll(nodes => nodes.map(
      node => node.getAttribute('data-maintenance-action'),
    ));
    assertInitializationActionProjection(
      detail,
      {
        issueActionXmlids,
        maintenanceActionXmlids,
      },
    );
    if (!detail.actions.length) continue;
    const firstAction = detail.actions[0];
    const actionButton = panel.locator(
      `[data-issue-action="${firstAction.target.action_xmlid}"], `
      + `[data-maintenance-action="${firstAction.target.action_xmlid}"]`,
    ).first();
    await actionButton.click();
    await page.waitForFunction(
      expected => location.pathname !== expected,
      enterpriseSetupPath,
      { timeout: 30000 },
    );
    assert.ok(
      !page.url().includes('/access-denied'),
      `${firstAction.label}: entry denied`,
    );
    await page.waitForFunction(() => [
      ...document.querySelectorAll(
        '[data-semantic-component="ActionView"], '
        + '[data-semantic-component="ContractFormPage"]',
      ),
    ].some(node => (
      node.getClientRects().length
      && ['ok', 'empty', 'ready'].includes(
        node.getAttribute('data-collection-state')
        || node.getAttribute('data-state'),
      )
    )), null, { timeout: 45000 });
    assert.equal(await page.locator('[data-contract-gap]:visible').count(), 0);
    report.initialization_entries.push({
      domain_id: domain.domain_id,
      label: domain.label,
      action_key: firstAction.key,
      action_xmlid: firstAction.target.action_xmlid,
      url: page.url(),
      status: 'passed',
    });
    await page.goto(enterpriseSetupUrl, {
      waitUntil: 'domcontentloaded',
      timeout: 45000,
    });
    const refreshedPanel = page.locator(
      '[data-semantic-component="EnterpriseInitializationPanel"]'
      + '[data-state="ready"]',
    );
    await refreshedPanel.waitFor({ timeout: 45000 });
    panel = refreshedPanel;
  }
  report.entry_feedback = {
    kind: 'condensed_read_only_initialization_domains',
    count: report.initialization_entries.length,
  };
}

const browser = await launchChromium({ headless: true });
const requests = [];
const responses = [];
let page;
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, locale: 'zh-CN' });
  if (READ_ONLY) {
    const response = await context.request.get(`${BASE_URL}/api/runtime-version`);
    assert.equal(response.status(), 200);
    report.runtime = await response.json();
    assert.equal(report.runtime.source_revision, CANDIDATE_SHA);
    assert.equal(report.runtime.database, EXPECTED_DATABASE);
    assert.match(report.runtime.frontend_build_sha256, /^[0-9a-f]{64}$/);
    await context.route('**/api/v1/intent', route => (
      isBusinessWrite(route.request())
      || isRetiredInitializationIntent(route.request())
    )
      ? route.abort('blockedbyclient') : route.continue());
  }
  page = await context.newPage();
  if (HUD) await page.addInitScript(() => localStorage.setItem('__HUD__', '1'));
  page.on('pageerror', (error) => report.errors.push(error.message));
  page.on('console', (message) => {
    if (message.type() === 'error') report.console_errors.push(message.text());
  });
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().includes('/api/v1/intent')) requests.push(request);
  });
  page.on('response', async (response) => {
    if (!response.url().includes('/api/v1/intent')) return;
    const body = intentBody(response.request());
    if (!body?.intent) return;
    let payload = null;
    try { payload = await response.json(); } catch {}
    responses.push({
      intent: body.intent,
      status: response.status(),
      scene_key: body.params?.scene_key || '',
      action_id: body.params?.action_id || '',
      menu_id: body.params?.menu_id || '',
      view_type: body.params?.view_type || '',
      ok: payload?.ok ?? null,
      error: payload?.error || null,
      reason_code: payload?.data?.statusContract?.globalStatus?.reasonCode || '',
      global_status: body.intent === 'ui.contract.v2'
        ? payload?.data?.statusContract?.globalStatus || null
        : null,
      contract_payload: body.intent === 'ui.contract.v2' ? payload?.data || null : null,
    });
  });
  await login(page);

  if (READ_ONLY) {
    await walkInitializationReadOnly(page);
    assert.equal(requests.filter(isBusinessWrite).length, 0, 'read-only walkthrough must not attempt business writes');
  } else {
  let initializationOpened = null;
  if (COMPANY_ONLY) {
    initializationOpened = await openEnterpriseSetup(page);
    report.scenario_catalog = {
      contract_version: '',
      row_count: 0,
      business_scenario_count: 0,
      actionable_count: 0,
      blocker_counts: {},
      panel_text: '',
      mode: 'not_run_company_only',
      company_only_skip: true,
    };
    report.initialization_catalog = {
      contract_version: initializationOpened.catalog.contract_version,
      company: initializationOpened.catalog.company,
      domains: initializationOpened.catalog.domains.map(
        domain => domain.domain_id,
      ),
    };
  } else {
    const catalogResponsePromise = page.waitForResponse((response) => (
      response.url().includes('/api/v1/intent')
      && intentBody(response.request()).intent === 'scenario.activation.catalog.get'
    ), { timeout: 45000 });
    await page.goto(`${BASE_URL}/s/enterprise.setup`, {
      waitUntil: 'domcontentloaded',
      timeout: 45000,
    });
    let catalog = await catalogBodyFrom(await catalogResponsePromise);
    await page.getByRole('heading', { name: '企业初始化' }).first().waitFor({ timeout: 45000 });
    assert.equal(catalog.company_id, COMPANY_ID);
    assert.equal(catalog.actor.user_id, USER_ID);
    assert.equal(catalog.actor.login, LOGIN);
    assert.equal(catalog.actor.platform_admin, false);
    assert.equal(catalog.target_scope.company_id, COMPANY_ID);
    assert.equal(catalog.target_scope.is_global_product_release, false);

    const panel = page.locator('#enterprise-scenario-activation[data-state="ready"]');
    await panel.waitFor({ timeout: 30000 });
    const catalogRows = Array.isArray(catalog.rows) ? catalog.rows : [];
    const businessRows = Array.isArray(catalog.business_scenarios) ? catalog.business_scenarios : [];
    const actionable = businessRows.find((row) => Array.isArray(row.actions) && row.actions.length);
    const blockerCounts = {};
    for (const row of catalogRows) {
      for (const blocker of row.enablement_blockers || []) {
        blockerCounts[blocker] = (blockerCounts[blocker] || 0) + 1;
      }
    }
    report.scenario_catalog = {
      contract_version: catalog.contract_version,
      row_count: catalog.row_count,
      business_scenario_count: businessRows.length,
      actionable_count: businessRows.filter((row) => Array.isArray(row.actions) && row.actions.length).length,
      blocker_counts: blockerCounts,
      panel_text: await panel.innerText(),
      mode: actionable
        ? 'executed'
        : 'blocked_by_declared_qualification',
    };
    if (!actionable) {
      assert.ok(catalogRows.length > 0, 'blocked scenario catalog must expose its source rows');
      assert.ok(Object.keys(blockerCounts).length > 0, 'blocked scenario catalog must expose reasons');
      assert.match(await panel.innerText(), new RegExp(`场景目录共 ${catalog.row_count} 项`));
      for (const blocker of Object.keys(blockerCounts)) {
        assert.ok((await panel.innerText()).includes(blocker));
      }
    } else {
      const selected = actionable.scene_key;
      const first = await toggleScenario(page, catalog, selected);
      catalog = first.refreshed;
      const restored = await toggleScenario(page, catalog, selected);
      assert.equal(restored.action.enabled, first.before.tenant_enabled);
      assert.equal(restored.readback.readback.enabled, first.before.tenant_enabled);
      report.scenario_catalog.selection_readback = first.readback;
      report.scenario_catalog.restore_readback = restored.readback;
    }
  }

  if (SCENARIO_ONLY) {
    assert.equal(report.scenario_catalog.mode, 'executed');
    assert.ok(report.scenario_catalog.selection_readback);
    assert.ok(report.scenario_catalog.restore_readback);
    report.entry_feedback = { kind: 'not_run', reason: 'scenario_only' };
  } else {
    initializationOpened ||= await openEnterpriseSetup(page);
    const initializationCatalog = initializationOpened.catalog;
    let initializationPanel = initializationOpened.panel;
    assert.equal(initializationCatalog.company.id, COMPANY_ID);
    assert.equal(initializationCatalog.domains.length, 12);
    const companyDomain = initializationCatalog.domains.find(
      row => row.domain_id === 'D-01',
    );
    assert.ok(companyDomain, 'D-01 must be present in the initialization catalog');
    const companyDomainResponsePromise = page.waitForResponse((response) => (
      response.url().includes('/api/v1/intent')
      && intentBody(response.request()).intent
        === 'enterprise.initialization.domain.get'
      && intentBody(response.request()).params?.domain_id === 'D-01'
    ), { timeout: 30000 });
    await initializationPanel.getByRole('button', {
      name: companyDomain.label,
      exact: true,
    }).click();
    const companyDomainResponse = await companyDomainResponsePromise;
    const companyDomainPayload = await companyDomainResponse.json();
    assert.equal(companyDomainResponse.status(), 200);
    assert.equal(
      companyDomainPayload?.ok,
      true,
      JSON.stringify(companyDomainPayload?.error || {}),
    );
    const companyDiagnosis = (
      companyDomainPayload?.data?.data ?? companyDomainPayload?.data
    );
    assert.equal(companyDiagnosis.domain.domain_id, 'D-01');
    await initializationPanel.locator('.enterprise-initialization__summary').waitFor({ timeout: 30000 });
    const businessWritesBeforeEntry = requests.filter(isBusinessWrite).length;
    const entry = initializationPanel.locator(
      `[data-issue-action="${ENTERPRISE_COMPANY_ACTION_XMLID}"], `
      + `[data-maintenance-action="${ENTERPRISE_COMPANY_ACTION_XMLID}"]`,
    ).first();
    await entry.waitFor({ timeout: 30000 });
    const urlBefore = page.url();
    await entry.click();
    await page.waitForFunction(
      expected => location.pathname !== expected,
      enterpriseSetupPath,
      { timeout: 30000 },
    );
    assert.notEqual(
      new URL(page.url()).pathname,
      new URL(urlBefore).pathname,
      'diagnosis action must leave the initialization page',
    );
    assert.equal(
      requests.filter(isBusinessWrite).length,
      businessWritesBeforeEntry,
      'opening a configuration entry must not issue a business write',
    );
    assert.notEqual(new URL(page.url()).pathname, '/access-denied');
    assert.match(new URL(page.url()).pathname, /^\/a\/\d+$/);
    report.entry_feedback = { kind: 'resolved_target', path: page.url() };
    const companyName = initializationCatalog.company.name || '';
    assert.ok(companyName, 'resolved company entry must expose the target company name');
    const listLocation = {
      pathname: new URL(page.url()).pathname,
      search: new URL(page.url()).search,
    };
      await page.locator(
        'tr[data-record-key] button[data-semantic-cell-kind="primary"]:visible',
      ).first().click();
      await page.waitForFunction(
        () => /^\/f\/res\.company\/\d+$/.test(location.pathname),
        null,
        { timeout: 30000 },
      );
      const companyRecordId = Number(new URL(page.url()).pathname.split('/').pop());
      assert.ok(Number.isInteger(companyRecordId) && companyRecordId > 0);
      const street2 = page.locator('[data-field-name="street2"] input');
      await street2.waitFor({ timeout: 30000 });
      const originalStreet2 = await street2.inputValue();
      const marker = `C02-01-${Date.now()}`;
      report.c02_01 = {
        company_id: COMPANY_ID,
        company_record_id: companyRecordId,
        company_name: companyName,
        original_street2: originalStreet2,
        submitted_street2: marker,
      };
      try {
        const saved = await saveCompanyStreet2(page, companyRecordId, marker);
        report.c02_01.write = saved;
        report.c02_01.readback = saved.record;
      } finally {
        const restore = await saveCompanyStreet2(page, companyRecordId, originalStreet2);
        report.c02_01.restore = restore;
      }
      const returned = await returnToEnterpriseSetup(page, listLocation);
      report.c02_01.return_url = returned.url;
      report.c02_01.diagnosis = {
        contract_version: returned.diagnosis.contract_version,
        company_id: returned.diagnosis.company.id,
        company_name: returned.diagnosis.company.name,
        status: returned.diagnosis.status,
        summary: returned.diagnosis.summary,
        facts: returned.diagnosis.facts,
      };
      assert.equal(
        report.c02_01.restore.record.street2,
        originalStreet2,
        'C02-01 must restore the original company detail address',
      );
  }

  }

  report.writes = requests.filter(isBusinessWrite).map((request) => intentBody(request));
  assert.equal(
    requests.filter(isRetiredInitializationIntent).length,
    0,
    'enterprise initialization must not consume the retired readiness intent',
  );
  if (SCENARIO_ONLY) {
    assert.ok(
      report.writes.some((body) => body?.intent === 'scenario.activation.set'),
      'scenario-only execution must record its actual enable/restore writes',
    );
  }
  assert.deepEqual(report.errors, []);
  report.status = 'passed';
  fs.writeFileSync(path.join(OUTPUT, 'report.json'), JSON.stringify(report, null, 2));
  console.log(`[enterprise_configuration_consumer] PASS entry=${report.entry_feedback.kind} catalog=${report.scenario_catalog.mode} scenarios=${report.scenario_catalog.business_scenario_count} scenario_only=${SCENARIO_ONLY}`);
  await context.close();
} catch (error) {
  report.failure = error instanceof Error ? error.stack || error.message : String(error);
  try {
    report.failure_page = await page.evaluate(() => {
      const semanticComponents = [...document.querySelectorAll('[data-semantic-component]')]
        .map(node => ({
          component: node.getAttribute('data-semantic-component'),
          state: node.getAttribute('data-state'),
          routeErrorKind: node.getAttribute('data-route-error-kind'),
          routeErrorStatus: node.getAttribute('data-route-error-status'),
          traceId: node.getAttribute('data-trace-id'),
        }));
      const statusSurfaces = [...document.querySelectorAll('[data-semantic-state-surface="page"]')]
        .map(node => ({
          text: node.innerText || '',
          state: node.getAttribute('data-state'),
          errorKind: node.getAttribute('data-error-kind'),
          contractGap: node.getAttribute('data-contract-gap'),
          contractGapKind: node.getAttribute('data-contract-gap-kind'),
          contractGapLayer: node.getAttribute('data-contract-gap-layer'),
        }));
      return {
        url: location.href,
        pathname: location.pathname,
        search: location.search,
        title: document.title,
        bodyText: document.body?.innerText || '',
        semanticComponents,
        statusSurfaces,
      };
    });
  } catch {}
  report.request_log = requests.map((request) => ({
    url: request.url(),
    intent: intentBody(request)?.intent || '',
  }));
  report.response_log = responses;
  await page.screenshot({ path: path.join(OUTPUT, 'failure.png'), fullPage: true }).catch(() => {});
  fs.writeFileSync(path.join(OUTPUT, 'report.json'), JSON.stringify(report, null, 2));
  console.error(`[enterprise_configuration_consumer] FAIL ${report.failure}`);
  process.exitCode = 1;
} finally {
  await browser.close();
}
