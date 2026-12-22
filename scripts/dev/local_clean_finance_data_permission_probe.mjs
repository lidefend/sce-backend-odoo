// P4 user-journey probe: business configuration administrator opens the
// published Data Permission page and follows its native role-assignment action.
import fs from 'node:fs';
import path from 'node:path';
import { launchChromium } from '../verify/playwright_runtime.mjs';
import { matrixLoginUrl } from '../verify/business_entry_matrix_model.mjs';
import { fillLoginCredentials } from '../verify/frontend_authenticated_intent.mjs';
import { captureReleasedNavigation } from '../verify/released_navigation_target.mjs';

const BASE = String(
  process.env.SC_ACCEPTANCE_FRONTEND_URL || 'http://127.0.0.1:18083/t/clean',
).replace(/\/$/, '');
const LOGIN = String(
  process.env.CONFIGURATION_ADMIN_LOGIN || 'fixture_role_business_config_admin',
);
const TARGET_LOGIN = String(process.env.FINANCE_LOGIN || 'fixture_role_finance');
const PASSWORD = String(process.env.ACCEPTANCE_PASSWORD || '');
const TARGET_SHA = String(process.env.SC_ACCEPTANCE_TARGET_SHA || '');
const BUILD_SHA256 = String(process.env.SC_ACCEPTANCE_BUILD_SHA256 || '');
const OUTPUT_DIR = path.resolve(
  process.env.SC_ACCEPTANCE_OUTPUT_DIR
    || '.runtime/agent-runs/FE-CONSUMPTION-CLOSEOUT-20261126/local-clean-finance-data-permission',
);
if (!PASSWORD) throw new Error('ACCEPTANCE_PASSWORD is required');
fs.mkdirSync(OUTPUT_DIR, { recursive: true });

function releasedRoute(target) {
  const sceneKey = String(
    target?.entry_target?.scene_key || target?.scene_key || '',
  ).trim();
  if (sceneKey) return `/p/${sceneKey}`;
  return String(target?.entry_target?.route || target?.route || '').trim();
}

const report = {
  schema: 'local_clean.finance_data_permission.v1',
  pass: false,
  generated_at: new Date().toISOString(),
  runtime: {
    base: BASE,
    administrator: LOGIN,
    target_login: TARGET_LOGIN,
    source_revision: TARGET_SHA,
    frontend_build_sha256: BUILD_SHA256,
  },
  requests: [],
  assertions: [],
  screenshots: [],
  console_errors: [],
  failed_requests: [],
  button_responses: [],
};

function check(condition, assertion, facts = {}) {
  report.assertions.push({ assertion, pass: Boolean(condition), ...facts });
  if (!condition) throw new Error(`${assertion}: ${JSON.stringify(facts)}`);
}

function requestOf(response) {
  try {
    return JSON.parse(response.request().postData() || '{}');
  } catch {
    return {};
  }
}

async function shot(page, name) {
  const file = path.join(OUTPUT_DIR, `${name}.png`);
  await page.screenshot({ path: file, fullPage: true });
  report.screenshots.push({ name, file, url: page.url() });
}

const browser = await launchChromium({ headless: true });
const context = await browser.newContext({
  viewport: { width: 1440, height: 960 },
  locale: 'zh-CN',
});
const page = await context.newPage();
const navigation = captureReleasedNavigation(page);
page.setDefaultTimeout(30000);
page.on('pageerror', (error) => report.console_errors.push(`pageerror: ${error.message}`));
page.on('console', (message) => {
  if (message.type() === 'error' && !/favicon|ResizeObserver/i.test(message.text())) {
    report.console_errors.push(`console.error: ${message.text()}`.slice(0, 500));
  }
});
page.on('request', (request) => {
  const envelope = request.postDataJSON?.();
  if (!envelope || String(envelope.params?.model || '') !== 'res.users') return;
  report.requests.push({ intent: envelope.intent, params: envelope.params || {} });
});
page.on('response', async (response) => {
  const request = requestOf(response);
  if (request.intent === 'execute_button') {
    const body = await response.json().catch(() => ({}));
    report.button_responses.push({
      status: response.status(),
      ok: body?.ok,
      result: body?.data?.result || body?.result || null,
      entry_target: body?.data?.entry_target || body?.result?.entry_target || null,
    });
  }
  if (response.status() < 400) return;
  const body = await response.json().catch(() => null);
  report.failed_requests.push({
    status: response.status(),
    intent: request.intent || '',
    model: request.params?.model || '',
    code: body?.code || body?.error?.code || '',
    message: body?.message || body?.error?.message || '',
    body,
  });
});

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

  const dataPermissionTarget = await navigation.targetByMenuXmlid(
    'smart_construction_core.menu_sc_product_data_permission_v1',
    '',
    60000,
  );
  const dataPermissionRoute = releasedRoute(dataPermissionTarget);
  check(
    dataPermissionRoute.startsWith('/'),
    'data permission exposes a released route',
    {
      route: dataPermissionRoute,
      entry_target_type: dataPermissionTarget.entry_target_type,
    },
  );
  await page.goto(`${BASE}${dataPermissionRoute}`, { waitUntil: 'networkidle' });
  report.runtime.data_permission_target = {
    label: '数据权限',
    route: page.url(),
    released_target: dataPermissionTarget,
  };
  await page.locator('[data-product-page-mode="list"]').first()
    .waitFor({ state: 'visible', timeout: 45000 });
  const search = page.locator('input[placeholder*="搜索"]:visible').first();
  await search.waitFor({ state: 'visible', timeout: 15000 });
  await search.fill(TARGET_LOGIN);
  await page.getByRole('button', { name: /^搜索$/ }).first().click();
  await page.waitForTimeout(800);

  const target = page.getByRole('button', { name: '验收财务经办', exact: true }).first();
  await target.waitFor({ state: 'visible', timeout: 20000 });
  await target.click();
  await page.waitForFunction(
    () => location.search.includes('record_id=')
      && document.body.innerText.includes('分配或调整企业角色'),
    null,
    { timeout: 45000 },
  );
  const form = page.locator(
    '[data-product-page-mode="form"][data-form-model="res.users"]',
  ).first();
  await form.waitFor({ state: 'visible', timeout: 45000 });
  const selectedUserId = String(
    await form.getAttribute('data-form-record') || '',
  ).trim();
  const formText = String(await form.innerText());
  check(
    formText.includes('允许公司') && formText.includes('企业业务角色'),
    'data permission form exposes company and business-role scope',
    { form_text: formText.slice(0, 1200) },
  );
  await shot(page, '01-finance-data-permission-form');

  const roleAssignmentAction = form.getByRole('button', {
    name: '分配或调整企业角色',
    exact: true,
  }).first();
  await roleAssignmentAction.waitFor({ state: 'visible', timeout: 20000 });
  await roleAssignmentAction.click();
  await page.waitForFunction(
    () => location.pathname.includes(
      '/p/entry.smart_construction_core.menu_user_role_assignment',
    ),
    null,
    { timeout: 45000 },
  );
  await page.getByRole('button', { name: '新建', exact: true }).first()
    .waitFor({ state: 'visible', timeout: 45000 });
  const roleAssignmentSearch = String(
    new URL(page.url()).searchParams.get('domain_raw') || '',
  );
  report.role_assignment_target = {
    route: page.url(),
    selected_user_id: selectedUserId,
    user_filter_retained: Boolean(selectedUserId)
      && roleAssignmentSearch.includes(
        `('user_id', '=', ${selectedUserId})`,
      ),
  };
  check(
    report.role_assignment_target.user_filter_retained,
    'data permission action retains the selected user in the role-assignment target',
    report.role_assignment_target,
  );
  await shot(page, '02-finance-role-assignment-target');
  check(report.console_errors.length === 0, 'data permission journey has no browser errors', {
    errors: report.console_errors,
  });
  check(report.failed_requests.length === 0, 'data permission journey has no failed HTTP responses', {
    failed_requests: report.failed_requests,
  });
  report.pass = true;
} catch (error) {
  report.error = {
    type: error instanceof Error ? error.name : typeof error,
    message: error instanceof Error ? error.message : String(error),
    url: page.url(),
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
    assertions: report.assertions,
    console_errors: report.console_errors,
    failed_requests: report.failed_requests,
  }, null, 2));
  await context.close();
  await browser.close();
  if (!report.pass) process.exitCode = 1;
}
