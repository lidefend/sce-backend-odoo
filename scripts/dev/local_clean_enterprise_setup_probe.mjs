// P4 user-journey probe: initialize the disposable clean enterprise through the
// product's enterprise setup page and read back the committed center scope.
import fs from 'node:fs';
import path from 'node:path';
import { launchChromium } from '../verify/playwright_runtime.mjs';
import { matrixLoginUrl } from '../verify/business_entry_matrix_model.mjs';
import { fillLoginCredentials } from '../verify/frontend_authenticated_intent.mjs';
import { captureReleasedNavigation } from '../verify/released_navigation_target.mjs';
import {
  assertBusinessScopeReadback,
} from '../verify/enterprise_initialization_consumer_contract.mjs';

const BASE = String(
  process.env.SC_ACCEPTANCE_FRONTEND_URL || 'http://127.0.0.1:18083/t/clean',
).replace(/\/$/, '');
const LOGIN = String(
  process.env.CONFIGURATION_ADMIN_LOGIN || 'fixture_role_business_config_admin',
);
const PASSWORD = String(process.env.ACCEPTANCE_PASSWORD || '');
const TARGET_SHA = String(process.env.SC_ACCEPTANCE_TARGET_SHA || '');
const BUILD_SHA256 = String(process.env.SC_ACCEPTANCE_BUILD_SHA256 || '');
const OUTPUT_DIR = path.resolve(
  process.env.SC_ACCEPTANCE_OUTPUT_DIR
    || '.runtime/agent-runs/FE-CONSUMPTION-CLOSEOUT-20261126/local-clean-enterprise-setup',
);
if (!PASSWORD) throw new Error('ACCEPTANCE_PASSWORD is required');
fs.mkdirSync(OUTPUT_DIR, { recursive: true });

const report = {
  schema: 'local_clean.enterprise_setup.v1',
  pass: false,
  generated_at: new Date().toISOString(),
  runtime: {
    base: BASE,
    login: LOGIN,
    source_revision: TARGET_SHA,
    frontend_build_sha256: BUILD_SHA256,
  },
  requests: [],
  responses: [],
  intent_responses: [],
  contract_observations: [],
  failed_requests: [],
  scenario_activation_responses: [],
  scenario_catalog_payload: null,
  scenario_activation: null,
  navigations: [],
  readback: null,
  screenshots: [],
  assertions: [],
  console_errors: [],
};

function check(condition, assertion, facts = {}) {
  report.assertions.push({ assertion, pass: Boolean(condition), ...facts });
  if (!condition) throw new Error(`${assertion}: ${JSON.stringify(facts)}`);
}

function envelopeData(body) {
  return body?.data || body?.result?.data || body?.result || {};
}

function requestOf(response) {
  try {
    return JSON.parse(response.request().postData() || '{}');
  } catch {
    return {};
  }
}

function diagnosticParams(intent, params) {
  const value = params && typeof params === 'object' ? params : {};
  if (String(intent || '') === 'login') {
    return {
      login: String(value.login || ''),
      contract_mode: String(value.contract_mode || ''),
    };
  }
  return value;
}

async function shot(page, name) {
  const file = path.join(OUTPUT_DIR, `${name}.png`);
  await page.screenshot({ path: file, fullPage: true });
  report.screenshots.push({ name, file, url: page.url() });
}

function initializationPanel(page) {
  return page.locator(
    '[data-semantic-component="EnterpriseInitializationPanel"]'
    + '[data-state="ready"]',
  );
}

async function readInitializationDomain(page, domain) {
  const panel = initializationPanel(page);
  await panel.waitFor({ state: 'visible', timeout: 45000 });
  const domainPanel = panel.locator(`[data-domain-id="${domain.domain_id}"]`);
  await domainPanel.waitFor({ state: 'visible', timeout: 30000 });
  check(
    await domainPanel.getAttribute('data-domain-status') === domain.status,
    `enterprise initialization ${domain.domain_id} renders its effective status`,
    { status: domain.status },
  );
  const issueActionXmlids = await domainPanel.locator(
    '[data-issue-action]',
  ).evaluateAll(nodes => nodes.map(
    node => node.getAttribute('data-issue-action'),
  ));
  const expectedActions = (domain.issues || []).flatMap(
    issue => (issue.actions || []).map(
      action => action.target.action_xmlid,
    ),
  );
  check(
    JSON.stringify([...issueActionXmlids].sort())
      === JSON.stringify([...expectedActions].sort()),
    `enterprise initialization ${domain.domain_id} renders its declared next actions`,
    { expected: expectedActions, actual: issueActionXmlids },
  );
  const detail = {
    ...domain,
    domain: {
      domain_id: domain.domain_id,
      key: domain.key,
      label: domain.label,
      group_key: domain.group_key,
      group_label: domain.group_label,
      sequence: domain.sequence,
    },
  };
  return {
    panel,
    detail,
    issueActionXmlids,
  };
}

function initializationActionButton(panel, domainId, actionXmlid) {
  return panel.locator(
    `[data-domain-id="${domainId}"] [data-issue-action="${actionXmlid}"]`,
  ).first();
}

const browser = await launchChromium({ headless: true });
const context = await browser.newContext({
  viewport: { width: 1440, height: 1000 },
  locale: 'zh-CN',
});
const page = await context.newPage();
const navigation = captureReleasedNavigation(page);
page.setDefaultTimeout(30000);
if (process.env.SC_ACCEPTANCE_HUD === '1') {
  await page.addInitScript(() => localStorage.setItem('__HUD__', '1'));
}
page.on('framenavigated', (frame) => {
  if (frame === page.mainFrame()) report.navigations.push(frame.url());
});
page.on('pageerror', (error) => report.console_errors.push(`pageerror: ${error.message}`));
page.on('console', (message) => {
  if (message.type() === 'error' && !/favicon|ResizeObserver/i.test(message.text())) {
    report.console_errors.push(`console.error: ${message.text()}`.slice(0, 500));
  }
});
page.on('request', (request) => {
  const envelope = request.postDataJSON?.();
  if (!envelope || String(envelope.intent || '') !== 'scenario.activation.centers.set') return;
  report.requests.push(envelope);
});
page.on('response', async (response) => {
  if (!response.url().includes('/api/v1/intent')) return;
  const request = requestOf(response);
  const intent = String(request.intent || '');
  const body = await response.json().catch(() => ({}));
  const data = envelopeData(body);
  report.intent_responses.push({
    intent,
    status: response.status(),
    ok: body?.ok,
    code: body?.code || body?.reason_code || body?.error?.code || body?.error?.reason_code || '',
    error: body?.error || null,
    params: diagnosticParams(intent, request.params),
  });
  if (response.status() >= 400 || body?.ok === false) {
    report.failed_requests.push({
      intent,
      status: response.status(),
      request: diagnosticParams(intent, request.params),
      body,
    });
  }
  if (![
    'system.init',
    'scenario.activation.catalog.get',
    'enterprise.initialization.catalog.get',
    'enterprise.initialization.domain.get',
    'ui.contract.v2',
    'execute_button',
    'api.data',
  ].includes(intent)) return;
  if (intent === 'ui.contract.v2') {
    report.contract_observations.push({
      status: response.status(),
      ok: body?.ok,
      request: request.params || {},
      page_info: data?.pageInfo || null,
      permissions: data?.permissions || null,
      data_contract: {
        permissions: data?.dataContract?.permissions || null,
        access_policy: data?.dataContract?.accessPolicy || data?.dataContract?.access_policy || null,
      },
      action_contract: {
        permissions: data?.actionContract?.permissions || null,
        access_policy: data?.actionContract?.accessPolicy || data?.actionContract?.access_policy || null,
      },
      status_contract: data?.statusContract || null,
      error: body?.error || null,
      ...(process.env.SC_ACCEPTANCE_CAPTURE_RAW_CONTRACTS === '1' ? { raw_body: body } : {}),
    });
    return;
  }
  if (intent === 'scenario.activation.catalog.get' && body?.ok) {
    report.scenario_catalog_payload = data;
  }
  if (intent === 'scenario.activation.set') {
    report.scenario_activation_responses.push({
      status: response.status(),
      ok: body?.ok,
      payload: data,
    });
  }
  report.observations ||= [];
  report.observations.push({
    intent: request.intent,
    status: response.status(),
    ok: body?.ok,
    code: body?.code || body?.error?.code || '',
    reason_code: body?.reason_code || body?.error?.reason_code || '',
    error: body?.error || null,
    scene_ready_contract: data?.scene_ready_contract || null,
    scene_channel: data?.scene_channel || null,
    startup_capabilities: Array.isArray(data?.capabilities)
      ? data.capabilities
        .map((item) => ({
          key: String(item?.key || item || '').trim(),
          state: String(item?.state || '').trim(),
          capability_state: String(item?.capability_state || '').trim(),
          reason_code: String(item?.capability_state_reason || item?.reason_code || '').trim(),
          default_payload: item?.default_payload || null,
        }))
        .filter((item) => item.key)
      : [],
    route_authority_target: (() => {
      const routeAuthority = data?.navigation?.route_authority || data?.route_authority || {};
      const pending = Object.values(routeAuthority)
        .filter((value) => Array.isArray(value))
        .flat();
      return pending.find((item) => (
        Number(item?.action_id || 0) === 966
        || Number(item?.menu_id || 0) === 719
      )) || null;
    })(),
    navigation_candidates: (() => {
      const found = [];
      const visit = (value) => {
        if (Array.isArray(value)) {
          value.forEach(visit);
          return;
        }
        if (!value || typeof value !== 'object') return;
        const actionId = Number(
          value.action_id || value.actionId || value.action
          || value.meta?.action_id || value.meta?.actionId || 0,
        );
        const menuId = Number(value.menu_id || value.menuId || value.meta?.menu_id || 0);
        if ((actionId === 966 || menuId === 719)
          || String(value.menu_xmlid || value.meta?.menu_xmlid || '').includes('enterprise_initialization')) {
          found.push(value);
        }
        Object.values(value).forEach(visit);
      };
      visit(data?.nav || data?.nav_meta || data?.navigation?.nav || []);
      return found;
    })(),
    ...(process.env.SC_ACCEPTANCE_CAPTURE_RAW_CONTRACTS === '1' ? { raw_body: body } : {}),
  });
});

async function activateEnterpriseScenarios(page, scopeDomain) {
  const enterpriseUrl = page.url();
  const action = scopeDomain.detail.primary_action;
  check(
    Boolean(action?.target?.action_xmlid),
    'business scope domain exposes its next action',
    { domain: scopeDomain.detail.domain_id },
  );
  await initializationActionButton(
    scopeDomain.panel,
    scopeDomain.detail.domain_id,
    action.target.action_xmlid,
  ).click();
  await page.waitForURL(
    url => url.pathname.includes('/enterprise-initialization/business-scope'),
    { timeout: 45000 },
  );
  const panel = page.locator('#enterprise-scenario-activation[data-state="ready"]');
  await panel.waitFor({ state: 'visible', timeout: 45000 });
  for (let attempt = 0; attempt < 100; attempt += 1) {
    if (report.scenario_catalog_payload?.business_scenarios) break;
    await page.waitForTimeout(50);
  }
  let catalog = report.scenario_catalog_payload;
  check(Boolean(catalog && Array.isArray(catalog.business_scenarios)),
    'enterprise scenario catalog is available', { catalog });
  const applyLabel = catalog.center_activation.apply_label;
  const saveResponsePromise = page.waitForResponse((response) => (
    requestOf(response).intent === 'scenario.activation.centers.set'
  ), { timeout: 45000 });
  const refreshedCatalogPromise = page.waitForResponse((response) => (
    requestOf(response).intent === 'scenario.activation.catalog.get'
  ), { timeout: 45000 });
  await panel.getByRole('button', {
    name: applyLabel,
    exact: true,
  }).click();
  const saveResponse = await saveResponsePromise;
  const saveBody = await saveResponse.json().catch(() => ({}));
  check(
    saveResponse.status() === 200 && saveBody?.ok === true,
    'business scope confirmation saves the current center selection',
    {
      status: saveResponse.status(),
      body: saveBody,
    },
  );
  const refreshedCatalog = envelopeData(
    await (await refreshedCatalogPromise).json().catch(() => ({})),
  );
  check(
    refreshedCatalog?.center_activation?.selection_confirmed === true,
    'business scope confirmation is read back from the refreshed catalog',
    { center_activation: refreshedCatalog?.center_activation || null },
  );
  await shot(page, '01a-enterprise-scenarios');
  const refreshedInitializationPromise = page.waitForResponse((response) => (
    requestOf(response).intent === 'enterprise.initialization.catalog.get'
  ), { timeout: 45000 });
  await page.goto(enterpriseUrl, { waitUntil: 'domcontentloaded' });
  const refreshedInitialization = envelopeData(
    await (await refreshedInitializationPromise).json().catch(() => ({})),
  );
  let scopeFact = null;
  try {
    scopeFact = assertBusinessScopeReadback(
      refreshedCatalog,
      refreshedInitialization,
    );
  } catch (error) {
    check(false, 'saved business scope is re-read by the initialization D-12 diagnosis', {
      error: error instanceof Error ? error.message : String(error),
      scope_fact: scopeFact,
    });
  }
  report.scenario_activation = {
    mode: 'confirm_current_center_selection',
    center_keys: saveBody?.data?.center_keys || [],
    enabled_scene_count: saveBody?.data?.enabled_scene_count || 0,
    selection_confirmed: refreshedCatalog.center_activation.selection_confirmed,
    d12_business_scope_state: scopeFact.state,
  };
  await page.getByRole('heading', { name: /^企业初始化/ }).first()
    .waitFor({ state: 'visible', timeout: 45000 });
}

try {
  await page.goto(matrixLoginUrl(BASE), { waitUntil: 'networkidle' });
  await fillLoginCredentials(page, LOGIN, PASSWORD);
  await page.getByRole('button', { name: /^登录$/ }).click();
  const loginDeadline = Date.now() + 45000;
  while (new URL(page.url()).pathname.includes('/login') && Date.now() < loginDeadline) {
    await page.waitForTimeout(250);
  }
  check(!new URL(page.url()).pathname.includes('/login'), 'business configuration administrator logs in', {
    url: page.url(),
  });
  await navigation.ready();
  const enterpriseTarget = await navigation.targetByMenuXmlid(
    'smart_construction_core.menu_sc_enterprise_initialization',
    '',
    60000,
  );
  report.runtime.enterprise_target = enterpriseTarget;

  const productConfig = page.getByRole('button', { name: /^产品配置/ }).first();
  if (await productConfig.count()) await productConfig.click();
  const enterpriseEntry = page.getByRole('button', { name: /^企业初始化/ }).first();
  const releasedRoute = String(enterpriseTarget.entry_target?.route || enterpriseTarget.route || '').trim();
  const releasedPath = `${
    new URL(BASE).pathname.replace(/\/$/, '')
  }${releasedRoute}`;
  check(
    releasedRoute === '/admin/enterprise-initialization',
    'released navigation supplies the canonical initialization route',
    {
      route: releasedRoute,
      pathname: releasedPath,
    entry_target: enterpriseTarget.entry_target || null,
    },
  );
  const catalogResponsePromise = page.waitForResponse((response) => (
    response.url().includes('/api/v1/intent')
    && requestOf(response).intent
      === 'enterprise.initialization.catalog.get'
  ), { timeout: 45000 });
  if (await enterpriseEntry.count()) {
    await enterpriseEntry.click();
    await page.waitForURL(
      (url) => url.pathname === releasedPath,
      { timeout: 45000 },
    );
    check(new URL(page.url()).pathname === releasedPath, 'product entry consumes the released initialization route', {
      expected_route: releasedRoute,
      url: page.url(),
    });
  } else {
    await page.goto(
      `${BASE}${releasedRoute}`,
      {
        waitUntil: 'domcontentloaded',
      },
    );
  }
  const catalogResponse = await catalogResponsePromise;
  const catalogBody = await catalogResponse.json().catch(() => ({}));
  check(
    catalogResponse.status() === 200 && catalogBody?.ok === true,
    'enterprise initialization catalog reads',
    {
      status: catalogResponse.status(),
      body: catalogBody,
    },
  );
  const catalog = catalogBody?.data?.data ?? catalogBody?.data;
  const actualDomains = (catalog?.domains || []).map(
    domain => [domain.domain_id, domain.label],
  );
  check(
    catalog?.domains?.length === 12
      && new Set(catalog.domains.map(domain => domain.domain_id)).size === 12
      && catalog.domains.every(domain => (
        domain.status && Array.isArray(domain.facts) && Array.isArray(domain.issues)
      )),
    'enterprise initialization exposes evaluated domains from the catalog contract',
    {
      actual: actualDomains,
    },
  );
  await page.getByRole('heading', { name: /^企业初始化/ }).first()
    .waitFor({ state: 'visible', timeout: 45000 });
  await initializationPanel(page).waitFor({
    state: 'visible',
    timeout: 45000,
  });
  check(
    report.intent_responses.filter(
      row => row.intent === 'enterprise.initialization.domain.get',
    ).length === 0,
    'opening enterprise initialization does not issue domain reads',
  );
  const domains = {};
  for (const domain of catalog.domains) {
    domains[domain.domain_id] = await readInitializationDomain(page, domain);
  }
  const scopeDomain = domains['D-12'];
  report.readback = {
    page: 'enterprise_initialization',
    domains: actualDomains,
    issue_actions: Object.fromEntries(
      Object.entries(domains).map(([domainId, result]) => [
        domainId,
        result.issueActionXmlids,
      ]),
    ),
    readonly_record_id: page.url().includes('record_id=1') ? 1 : null,
  };
  await shot(page, '01-enterprise-setup-ready');
  await activateEnterpriseScenarios(page, scopeDomain);
  await shot(page, '01b-enterprise-scenarios-enabled');

  report.readback.maintenance_entry = {
    kind: 'not_applicable',
    reason: 'daily product configuration remains outside enterprise initialization',
  };

  await page.waitForFunction(
    () => !/正在加载场景/.test(document.body.innerText),
    null,
    { timeout: 45000 },
  );
  await shot(page, '03-enterprise-setup-complete');
  check(report.console_errors.length === 0, 'enterprise setup journey has no browser errors', {
    errors: report.console_errors,
  });
  report.pass = true;
} catch (error) {
  const routeError = page.locator('[data-route-error-kind]').first();
  const routeErrorState = await routeError.count()
    ? await routeError.evaluate((node) => ({
        kind: node.getAttribute('data-route-error-kind') || '',
        status: node.getAttribute('data-route-error-status') || '',
        traceId: node.getAttribute('data-trace-id') || '',
        text: String(node.textContent || '').trim(),
      })).catch(() => null)
    : null;
  const statusPanel = page.locator('.sc-state-panel').first();
  const statusPanelState = await statusPanel.count()
    ? await statusPanel.evaluate((node) => ({
        state: node.getAttribute('data-state') || '',
        errorKind: node.getAttribute('data-error-kind') || '',
        contractGap: node.getAttribute('data-contract-gap') || '',
        contractGapKind: node.getAttribute('data-contract-gap-kind') || '',
        contractGapLayer: node.getAttribute('data-contract-gap-layer') || '',
        text: String(node.textContent || '').trim(),
      })).catch(() => null)
    : null;
  report.error = {
    type: error instanceof Error ? error.name : typeof error,
    message: error instanceof Error ? error.message : String(error),
    url: page.url(),
    query: Object.fromEntries(new URL(page.url()).searchParams.entries()),
    route_error: routeErrorState,
    status_panel: statusPanelState,
    body_excerpt: String(await page.locator('#main-content').innerText().catch(() => '')).slice(0, 3000),
  };
  await shot(page, 'failure').catch(() => {});
} finally {
  const output = path.join(OUTPUT_DIR, 'receipt.json');
  fs.writeFileSync(output, `${JSON.stringify(report, null, 2)}\n`);
  console.log(JSON.stringify({
    pass: report.pass,
    output,
    error: report.error || null,
    requests: report.requests,
    responses: report.responses,
    assertions: report.assertions,
    intent_responses: report.intent_responses,
    readback: report.readback,
    navigations: report.navigations,
    console_errors: report.console_errors,
  }, null, 2));
  await context.close();
  await browser.close();
  if (!report.pass) process.exitCode = 1;
}
