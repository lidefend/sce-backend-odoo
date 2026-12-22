// P4 user-journey probe: configure the payment approval policy through the
// published approval-policy Menu, Action and native form.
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
const PASSWORD = String(process.env.ACCEPTANCE_PASSWORD || '');
const TARGET_SHA = String(process.env.SC_ACCEPTANCE_TARGET_SHA || '');
const BUILD_SHA256 = String(process.env.SC_ACCEPTANCE_BUILD_SHA256 || '');
const OUTPUT_DIR = path.resolve(
  process.env.SC_ACCEPTANCE_OUTPUT_DIR
    || '.runtime/agent-runs/FE-CONSUMPTION-CLOSEOUT-20261126/local-clean-finance-approval-configuration',
);
let configUrl = '';
const RULE_NAME = '付款及收款申请';
const APPROVAL_MODE = '单级审核';
const DEFAULT_APPROVER = '财务审核人';

function releasedRoute(target) {
  const sceneKey = String(
    target?.entry_target?.scene_key || target?.scene_key || '',
  ).trim();
  if (sceneKey) return `/p/${sceneKey}`;
  return String(target?.entry_target?.route || target?.route || '').trim();
}

if (!PASSWORD) throw new Error('ACCEPTANCE_PASSWORD is required');
fs.mkdirSync(OUTPUT_DIR, { recursive: true });

const report = {
  schema: 'local_clean.finance_approval_configuration.v1',
  pass: false,
  generated_at: new Date().toISOString(),
  runtime: {
    base: BASE,
    login: LOGIN,
    source_revision: TARGET_SHA,
    frontend_build_sha256: BUILD_SHA256,
    configuration_url: configUrl,
  },
  selected: {
    approval_required: true,
    mode: APPROVAL_MODE,
    default_scope: DEFAULT_APPROVER,
  },
  requests: [],
  responses: [],
  screenshots: [],
  assertions: [],
  console_errors: [],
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

async function selectContractOption(page, form, fieldName, label, optionLabel) {
  const field = form.locator(
    `[data-field-name="${fieldName}"]:visible`,
  ).first();
  const control = field.locator('input:visible').first();
  await control.waitFor({ state: 'visible', timeout: 20000 });
  if (String(await control.inputValue()).trim() === optionLabel) return;
  await control.click();
  const popupId = String(
    await control.getAttribute('aria-controls')
      || await control.getAttribute('aria-owns')
      || '',
  ).trim();
  const popup = popupId
    ? page.locator(`[id="${popupId}"]`).last()
    : page.locator('.t-popup:visible').filter({ has: page.locator('.t-select-option') }).last();
  await popup.waitFor({ state: 'visible', timeout: 10000 });
  const option = popup.locator('.t-select-option').filter({ hasText: optionLabel }).last();
  await option.waitFor({ state: 'visible', timeout: 10000 });
  check(
    String(await option.innerText()).replace(/\s+/g, ' ').trim() === optionLabel,
    `${label} option label matches`,
    { expected: optionLabel, actual: await option.innerText() },
  );
  await option.scrollIntoViewIfNeeded();
  await option.click();
  await page.waitForTimeout(250);
  check(
    String(await control.inputValue()).trim() === optionLabel,
    `${label} control displays the selected option`,
    { expected: optionLabel, actual: await control.inputValue() },
  );
}

const browser = await launchChromium({ headless: true });
const context = await browser.newContext({
  viewport: { width: 1440, height: 1000 },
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
  if (
    envelope?.intent !== 'api.data'
    || envelope?.params?.model !== 'sc.approval.policy'
  ) return;
  report.requests.push({
    intent: envelope.intent,
    params: envelope.params || {},
  });
});
page.on('response', async (response) => {
  const request = requestOf(response);
  if (
    request.intent !== 'api.data'
    || request.params?.model !== 'sc.approval.policy'
  ) return;
  const body = await response.json().catch(() => ({}));
  report.responses.push({
    intent: request.intent,
    op: request.params?.op || '',
    status: response.status(),
    ok: body?.ok,
    error: body?.error || null,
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

  const approvalTarget = await navigation.targetByMenuXmlid(
    'smart_construction_core.menu_sc_approval_policy',
    '',
    60000,
  );
  const approvalRoute = releasedRoute(approvalTarget);
  check(
    approvalRoute.startsWith('/'),
    'approval policy exposes a released route',
    {
      route: approvalRoute,
      entry_target_type: approvalTarget.entry_target_type,
    },
  );
  configUrl = `${BASE}${approvalRoute}`;
  report.runtime.configuration_target = approvalTarget;
  report.runtime.configuration_url = configUrl;
  await page.goto(configUrl, { waitUntil: 'networkidle' });
  const list = page.locator('[data-product-page-mode="list"]').first();
  await list.waitFor({ state: 'visible', timeout: 45000 });
  const search = page.locator('input[placeholder*="搜索"]:visible').first();
  await search.waitFor({ state: 'visible', timeout: 15000 });
  await search.fill(RULE_NAME);
  await page.getByRole('button', { name: /^搜索$/ }).first().click();
  await page.waitForTimeout(600);
  await shot(page, '01-approval-policy-list');

  const rule = page.getByRole('button', { name: RULE_NAME, exact: true }).first();
  await rule.waitFor({ state: 'visible', timeout: 20000 });
  await rule.click();
  await page.waitForFunction(
    () => location.search.includes('record_id='),
    null,
    { timeout: 45000 },
  );
  let form = page.locator(
    '[data-product-page-mode="form"][data-form-model="sc.approval.policy"]',
  ).first();
  await form.waitFor({ state: 'visible', timeout: 45000 });
  await shot(page, '02-approval-policy-form');

  let configurationChanged = false;
  const enabled = form.locator(
    '[data-field-name="approval_required"] input[type="checkbox"]:visible',
  ).first();
  await enabled.waitFor({ state: 'visible', timeout: 15000 });
  if (!await enabled.isChecked()) {
    await form.locator(
      '[data-field-name="approval_required"] label.t-checkbox:visible',
    ).first().click();
    configurationChanged = true;
    await page.waitForTimeout(300);
  }
  const modeBefore = String(
    await form.locator('[data-field-name="mode"] input:visible').first().inputValue(),
  ).trim();
  if (modeBefore !== APPROVAL_MODE) {
    await selectContractOption(
      page,
      form,
      'mode',
      '审批方式',
      APPROVAL_MODE,
    );
    configurationChanged = true;
  }
  const scopeBefore = String(
    await form.locator('[data-field-name="manager_scope_key"] input:visible').first().inputValue(),
  ).trim();
  if (scopeBefore !== DEFAULT_APPROVER) {
    await selectContractOption(
      page,
      form,
      'manager_scope_key',
      '默认审批岗位',
      DEFAULT_APPROVER,
    );
    configurationChanged = true;
  }
  const active = form.locator(
    '[data-field-name="active"] input[type="checkbox"]:visible',
  ).first();
  await active.waitFor({ state: 'visible', timeout: 15000 });
  if (!await active.isChecked()) {
    await form.locator(
      '[data-field-name="active"] label.t-checkbox:visible',
    ).first().click();
    configurationChanged = true;
  }

  const stepApprovers = await form.locator(
    '[data-field-name="step_ids"] input[aria-label="审批岗位"]:visible',
  ).evaluateAll(nodes => nodes
    .map(node => String(node.value || '').trim())
    .filter(Boolean));
  check(
    stepApprovers.includes(DEFAULT_APPROVER),
    'the configured approval step uses the default approver',
    { step_approvers: stepApprovers },
  );
  await shot(page, '03-approval-policy-configured');

  if (configurationChanged) {
    const save = form.getByRole('button', { name: '保存', exact: true }).first();
    await save.waitFor({ state: 'visible', timeout: 15000 });
    check(await save.isEnabled(), 'approval policy save is enabled after a change');
    const saveResponsePromise = page.waitForResponse((response) => {
      const request = requestOf(response);
      return request.intent === 'api.data'
        && request.params?.op === 'write'
        && request.params?.model === 'sc.approval.policy';
    }, { timeout: 45000 });
    await save.click();
    const dialog = page.getByRole('dialog').last();
    if (await dialog.waitFor({ state: 'visible', timeout: 1500 }).then(() => true).catch(() => false)) {
      const confirm = dialog.getByRole('button', { name: /^确认/ }).last();
      await confirm.waitFor({ state: 'visible', timeout: 10000 });
      await confirm.click();
    }
    const saveResponse = await saveResponsePromise;
    const saveBody = await saveResponse.json().catch(() => ({}));
    check(
      saveResponse.status() === 200 && saveBody?.ok === true,
      'approval policy saves through the native form',
      {
        status: saveResponse.status(),
        body: saveBody,
      },
    );
    await page.waitForTimeout(500);
  }
  report.configuration_changed = configurationChanged;

  await page.reload({ waitUntil: 'networkidle' });
  form = page.locator(
    '[data-product-page-mode="form"][data-form-model="sc.approval.policy"]',
  ).first();
  await form.waitFor({ state: 'visible', timeout: 45000 });
  const readbackEnabled = form.locator(
    '[data-field-name="approval_required"] input[type="checkbox"]:visible',
  ).first();
  const readbackMode = form.locator(
    '[data-field-name="mode"] input:visible',
  ).first();
  const readbackScope = form.locator(
    '[data-field-name="manager_scope_key"] input:visible',
  ).first();
  const readbackActive = form.locator(
    '[data-field-name="active"] input[type="checkbox"]:visible',
  ).first();
  const readbackApprovers = await form.locator(
    '[data-field-name="step_ids"] input[aria-label="审批岗位"]:visible',
  ).evaluateAll(nodes => nodes
    .map(node => String(node.value || '').trim())
    .filter(Boolean));
  report.readback = {
    approval_required: await readbackEnabled.isChecked(),
    mode: String(await readbackMode.inputValue()).trim(),
    default_scope: String(await readbackScope.inputValue()).trim(),
    active: await readbackActive.isChecked(),
    step_approvers: readbackApprovers,
  };
  check(report.readback.approval_required === true, 'approval is enabled after readback', report.readback);
  check(report.readback.mode === APPROVAL_MODE, 'approval mode persists after readback', report.readback);
  check(
    report.readback.default_scope === DEFAULT_APPROVER,
    'default approval scope persists after readback',
    report.readback,
  );
  check(report.readback.active === true, 'approval policy remains active after readback', report.readback);
  check(
    readbackApprovers.includes(DEFAULT_APPROVER),
    'the persisted approval step has an effective approver',
    { step_approvers: readbackApprovers },
  );
  await shot(page, '04-approval-policy-readback');
  if (configurationChanged) {
    const writes = report.responses.filter(
      row => row.op === 'write' && row.status === 200 && row.ok === true,
    );
    check(writes.length === 1, 'approval configuration persisted through the native write contract', {
      writes,
    });
  }
  check(report.console_errors.length === 0, 'approval configuration page has no browser errors', {
    errors: report.console_errors,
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
    responses: report.responses,
    assertions: report.assertions,
    console_errors: report.console_errors,
  }, null, 2));
  await context.close();
  await browser.close();
  if (!report.pass) process.exitCode = 1;
}
