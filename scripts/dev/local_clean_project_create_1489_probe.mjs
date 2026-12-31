#!/usr/bin/env node
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import { launchChromium } from '../verify/playwright_runtime.mjs';
import { fillLoginCredentials } from '../verify/frontend_authenticated_intent.mjs';
import { captureNativeForm } from '../verify/business_entry_native_contract.mjs';
import { matrixLoginUrl } from '../verify/business_entry_matrix_model.mjs';
import { captureReleasedNavigation } from '../verify/released_navigation_target.mjs';

const BASE = String(process.env.SC_ACCEPTANCE_FRONTEND_URL || '').replace(/\/+$/, '');
const DATABASE = String(process.env.SC_ACCEPTANCE_DATABASE || '');
const LOGIN = String(process.env.SC_ACCEPTANCE_LOGIN || '');
const PASSWORD = String(process.env.SC_ACCEPTANCE_PASSWORD || '');
const EXPECTED_SHA = String(process.env.SC_ACCEPTANCE_TARGET_SHA || '');
const EXPECTED_BUILD_SHA = String(process.env.SC_ACCEPTANCE_BUILD_SHA256 || '');
const OUTPUT_DIR = path.resolve(String(process.env.SC_ACCEPTANCE_OUTPUT_DIR || ''));
const WRITE_CONFIRM = String(process.env.SC_PROJECT_CREATE_WRITE_CONFIRM || '');
const WRITE_CONFIRM_TOKEN = 'CREATE_PROJECT_VIA_FORMAL_INTAKE';
const INTAKE_MENU = 'smart_construction_core.menu_sc_project_initiation';
const LEDGER_MENU = 'smart_construction_core.menu_sc_project_project';

function check(condition, message, detail = undefined) {
  if (condition) return;
  throw new Error(`${message}${detail === undefined ? '' : ` ${JSON.stringify(detail)}`}`);
}

function envelopeData(body) {
  return body?.data || body?.result?.data || body?.result || body || {};
}

function requestPayload(request) {
  try {
    return JSON.parse(request.postData() || '{}');
  } catch {
    return {};
  }
}

function manyId(value) {
  if (Array.isArray(value)) return Number(value[0] || 0);
  if (value && typeof value === 'object') return Number(value.id || 0);
  return Number(value || 0);
}

function intentTrace(request, response, body = {}) {
  const payload = requestPayload(request);
  return {
    method: request.method(),
    path: new URL(request.url()).pathname,
    intent: String(payload.intent || ''),
    op: String(payload.params?.op || ''),
    model: String(payload.params?.model || ''),
    record_id: Number(payload.params?.id || payload.params?.res_id || 0),
    status: response?.status() || 0,
    trace_id: String(response?.headers()['x-trace-id'] || ''),
    error_code: String(body?.error?.code || ''),
    reason_code: String(body?.error?.reason_code || ''),
  };
}

async function runtimeVersion() {
  const response = await fetch(`${BASE}/api/runtime-version`, { headers: { Accept: 'application/json' } });
  check(response.status === 200, 'runtime-version request failed', { status: response.status });
  return response.json();
}

async function login(page) {
  await page.goto(matrixLoginUrl(BASE), { waitUntil: 'networkidle', timeout: 45000 });
  await fillLoginCredentials(page, LOGIN, PASSWORD);
  await page.getByRole('button', { name: /^登录$/ }).click();
  await page.waitForURL((url) => !url.pathname.endsWith('/login'), { timeout: 45000 });
  await page.locator('.nav-shell[data-navigation-state="ready"]:visible')
    .waitFor({ state: 'visible', timeout: 45000 });
}

async function intent(page, name, params) {
  const result = await page.evaluate(async ({ intentName, paramsValue }) => {
    const entryBase = (
      window.location.pathname.match(/^\/(?:t\/[a-z0-9][a-z0-9-]*|platform-admin)/) || ['']
    )[0];
    const audience = entryBase === '/platform-admin'
      ? 'platform-admin'
      : (entryBase ? 'tenant' : 'unscoped');
    const token = sessionStorage.getItem(`sc_auth_token:${audience}:${entryBase || 'root'}`) || '';
    const response = await fetch(`${entryBase}/api/v1/intent`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: token ? `Bearer ${token}` : '',
        'X-Trace-Id': `local-clean-1489-${Date.now()}`,
      },
      body: JSON.stringify({ intent: intentName, params: paramsValue }),
    });
    return { status: response.status, body: await response.json().catch(() => ({})) };
  }, { intentName: name, paramsValue: params });
  check(result.status === 200, `${name} failed`, {
    status: result.status,
    error: result.body?.error?.code || '',
  });
  return envelopeData(result.body);
}

async function openReleasedMenu(page, target, query) {
  check(target && target.menu_id > 0 && target.action_id > 0, 'released navigation target is incomplete', target);
  const nav = page.locator('.nav-shell[data-navigation-state="ready"]:visible');
  const search = nav.getByRole('searchbox', { name: '搜索菜单', exact: true });
  await search.fill(query);
  const item = nav.locator(
    `[data-navigation-menu-id="${target.menu_id}"][data-navigation-action-id="${target.action_id}"]:visible`,
  );
  await item.waitFor({ state: 'visible', timeout: 45000 });
  await item.click();
}

async function chooseManager(page, form, label) {
  const manager = form.locator('[data-field-name="manager_id"] input:not([readonly]):not([disabled]):visible').first();
  await manager.waitFor({ state: 'visible', timeout: 30000 });
  if ((await manager.inputValue()) === label) return;
  await manager.click();
  await page.getByText(label, { exact: true }).last().click();
}

const report = {
  schema: 'local_clean.project_create_1489.v1',
  status: 'RUNNING',
  generated_at: new Date().toISOString(),
  runtime: {
    base: BASE,
    database: DATABASE,
    login: LOGIN,
    source_revision: EXPECTED_SHA,
    frontend_build_sha256: EXPECTED_BUILD_SHA,
  },
  browser: null,
  released_navigation: {},
  form: {},
  before: {},
  create: {},
  readback: {},
  ledger_reopen: {},
  trace: [],
  failed_intents: [],
  ignored_optional_intents: [],
  console_errors: [],
  screenshots: [],
};

check(BASE && DATABASE === 'sc_clean' && LOGIN && PASSWORD, 'registered local.clean browser identity is incomplete');
check(/^[0-9a-f]{40}$/.test(EXPECTED_SHA), 'expected source SHA is invalid');
check(/^[0-9a-f]{64}$/.test(EXPECTED_BUILD_SHA), 'expected frontend build SHA256 is invalid');
check(OUTPUT_DIR && !fs.existsSync(path.join(OUTPUT_DIR, 'receipt.json')), 'output receipt already exists');
check(WRITE_CONFIRM === WRITE_CONFIRM_TOKEN, 'explicit project create write confirmation is required');
fs.mkdirSync(path.join(OUTPUT_DIR, 'screenshots'), { recursive: true });

let browser;
let page;

try {
  const version = await runtimeVersion();
  report.runtime.served = {
    source_revision: String(version.source_revision || version.git_sha || ''),
    database: String(version.database || ''),
    frontend_build_sha256: String(version.frontend_build_sha256 || ''),
  };
  check(report.runtime.served.source_revision === EXPECTED_SHA, 'served source revision mismatch', report.runtime.served);
  check(report.runtime.served.database === DATABASE, 'served database mismatch', report.runtime.served);
  check(
    report.runtime.served.frontend_build_sha256 === EXPECTED_BUILD_SHA,
    'served frontend build fingerprint mismatch',
    report.runtime.served,
  );

  browser = await launchChromium({ headless: true });
  report.browser = {
    name: 'chromium',
    version: browser.version(),
    viewport: { width: 1440, height: 1000 },
    locale: 'zh-CN',
  };
  const context = await browser.newContext({ viewport: report.browser.viewport, locale: report.browser.locale });
  page = await context.newPage();
  page.setDefaultTimeout(30000);

  const navigation = captureReleasedNavigation(page);
  let formContract = null;
  let startupData = null;
  page.on('pageerror', (error) => report.console_errors.push(`pageerror:${String(error?.message || error)}`.slice(0, 500)));
  page.on('console', (message) => {
    if (message.type() === 'error' && !/favicon|ResizeObserver/i.test(message.text())) {
      report.console_errors.push(`console.error:${message.text()}`.slice(0, 500));
    }
  });
  page.on('response', async (response) => {
    if (!response.url().includes('/api/v1/intent')) return;
    const payload = requestPayload(response.request());
    let body = {};
    try { body = await response.json(); } catch { /* status remains traceable */ }
    if (report.trace.length < 160) report.trace.push(intentTrace(response.request(), response, body));
    if (payload.intent === 'system.init' && response.status() === 200) {
      const data = envelopeData(body);
      if (data.user) startupData = data;
    }
    if (payload.intent === 'ui.contract.v2' && response.status() === 200) {
      const data = envelopeData(body);
      const captured = captureNativeForm(data);
      if (captured) {
        const stateField = captured.statusbar?.field || '';
        formContract = {
          model: String(data.pageInfo?.model || ''),
          effective_render_profile: String(data.statusContract?.globalStatus?.effectiveRenderProfile || ''),
          state_field: stateField,
          initial_state: stateField ? String(captured.mainData?.[stateField] || '') : '',
        };
      }
    }
    if (response.status() >= 400) {
      const row = intentTrace(response.request(), response, body);
      if (row.intent === 'chatter.followers.list' && row.status === 404 && row.error_code === 'INTENT_NOT_FOUND') {
        report.ignored_optional_intents.push(row);
      } else {
        report.failed_intents.push(row);
      }
    }
  });

  await login(page);
  check(startupData?.user, 'authenticated browser startup identity was not observed');
  const startup = startupData || {};
  const actor = startup.user || {};
  report.before.actor = {
    id: Number(actor.id || 0),
    login: String(actor.login || ''),
    company_id: manyId(actor.company_id),
  };
  check(report.before.actor.id > 0 && report.before.actor.company_id > 0, 'authenticated actor identity is incomplete');

  const intakeTarget = await navigation.targetByMenuXmlid(INTAKE_MENU);
  const ledgerTarget = await navigation.targetByMenuXmlid(LEDGER_MENU);
  report.released_navigation = { intake: intakeTarget, project_ledger: ledgerTarget };
  await openReleasedMenu(page, intakeTarget, intakeTarget.label || '新项目立项');

  const form = page.locator('[data-semantic-component="ContractFormPage"]:visible')
    .and(page.locator('[data-state="ok"]'));
  const name = form.locator('[data-field-name="name"] input:not([readonly]):not([disabled]):visible').first();
  const createButton = form.getByRole('button', { name: '创建项目', exact: true });
  await name.waitFor({ state: 'visible', timeout: 45000 });
  await createButton.waitFor({ state: 'visible', timeout: 45000 });
  check(await createButton.isEnabled(), 'project create button is not enabled');
  report.form = {
    contract: formContract,
    create_button_visible: true,
    create_button_enabled: true,
  };

  const projectName = `#1489 主线验收项目 ${Date.now()}`;
  await name.fill(projectName);
  await chooseManager(page, form, String(actor.name || ''));
  await page.screenshot({ path: path.join(OUTPUT_DIR, 'screenshots', '01-intake-ready.png'), fullPage: true });
  report.screenshots.push('screenshots/01-intake-ready.png');

  const before = await intent(page, 'api.data', {
    op: 'list',
    model: 'project.project',
    fields: ['id'],
    domain: [['name', '=', projectName]],
    limit: 1,
  });
  report.before.project_count = Number(before.count || before.records?.length || 0);
  check(report.before.project_count === 0, 'project with the new unique title already exists');

  const createResponsePromise = page.waitForResponse((response) => {
    if (!response.url().includes('/api/v1/intent') || response.request().method() !== 'POST') return false;
    const payload = requestPayload(response.request());
    return payload.intent === 'api.data'
      && payload.params?.op === 'create'
      && payload.params?.model === 'project.project';
  }, { timeout: 45000 });
  await createButton.click();
  const createResponse = await createResponsePromise;
  const createBody = await createResponse.json();
  const createdId = Number(envelopeData(createBody).id || 0);
  report.create = {
    status: createResponse.status(),
    created_id: createdId,
    request: intentTrace(createResponse.request(), createResponse, createBody),
  };
  check(report.create.status === 200, 'first project.project create was not HTTP 200', report.create);
  check(createdId > 0, 'create response did not return a real project id', report.create);
  const createdForm = page.locator(
    `[data-product-page-mode="form"][data-form-model="project.project"][data-form-record="${createdId}"]:visible`,
  );
  await createdForm.waitFor({ state: 'visible', timeout: 45000 });
  const createdName = createdForm.locator('[data-field-name="name"] input:visible').first();
  await createdName.waitFor({ state: 'visible', timeout: 45000 });
  check(await createdName.inputValue() === projectName, 'created detail form shows a different title');
  report.create.landing_url = page.url();
  await page.screenshot({ path: path.join(OUTPUT_DIR, 'screenshots', '02-created.png'), fullPage: true });
  report.screenshots.push('screenshots/02-created.png');

  const records = await intent(page, 'api.data', {
    op: 'list',
    model: 'project.project',
    fields: ['id', 'name', 'company_id', 'manager_id', 'lifecycle_state', 'sc_approval_state', 'stage_id'],
    domain: [['id', '=', createdId]],
    limit: 1,
  });
  const project = records.records?.[0] || null;
  check(project, 'created project authoritative readback is empty', records);
  check(project.name === projectName, 'created project title readback mismatch', project);
  check(manyId(project.company_id) === report.before.actor.company_id, 'created project company readback mismatch', project);
  check(manyId(project.manager_id) === report.before.actor.id, 'created project manager readback mismatch', project);
  report.readback = project;

  await openReleasedMenu(page, ledgerTarget, ledgerTarget.label || '项目台账');
  await page.locator('button[data-semantic-cell-kind="primary"]:visible').first()
    .waitFor({ state: 'visible', timeout: 45000 });
  const search = page.locator('input[placeholder*="搜索关键字"]:visible').first();
  await search.fill(projectName);
  const listResponse = page.waitForResponse((response) => {
    if (!response.url().includes('/api/v1/intent')) return false;
    const payload = requestPayload(response.request());
    return payload.intent === 'api.data' && payload.params?.op === 'list'
      && payload.params?.model === 'project.project';
  }, { timeout: 45000 });
  await page.getByRole('button', { name: /^搜索$/ }).first().click();
  await listResponse;
  await page.waitForFunction(
    (expected) => document.querySelectorAll('tbody tr').length === 1
      && document.body.innerText.includes(expected),
    projectName,
    { timeout: 30000 },
  );
  await page.locator('button[data-semantic-cell-kind="primary"]:visible').first().click();
  const reopenedForm = page.locator(
    `[data-product-page-mode="form"][data-form-model="project.project"][data-form-record="${createdId}"]:visible`,
  );
  await reopenedForm.waitFor({ state: 'visible', timeout: 45000 });
  const reopenedName = reopenedForm.locator('[data-field-name="name"] input:visible').first();
  await reopenedName.waitFor({ state: 'visible', timeout: 45000 });
  const reopenedValue = await reopenedName.inputValue();
  const reopenedManager = await page.locator('[data-field-name="manager_id"] input:visible').first()
    .inputValue().catch(() => '');
  check(reopenedValue === projectName, 'project ledger reopened a different title', { reopenedValue });
  check(reopenedManager === String(actor.name || ''), 'project ledger reopened a different manager', {
    reopenedManager,
    expected: actor.name,
  });
  report.ledger_reopen = {
    url: page.url(),
    name: reopenedValue,
    manager: reopenedManager,
    workflow_state: await page.locator(
      '[data-professional-workflow-component="statusbar"][data-workflow-current]',
    ).first().getAttribute('data-workflow-current').catch(() => ''),
  };
  await page.screenshot({ path: path.join(OUTPUT_DIR, 'screenshots', '03-ledger-reopened.png'), fullPage: true });
  report.screenshots.push('screenshots/03-ledger-reopened.png');

  const successfulCreates = report.trace.filter((row) => row.intent === 'api.data'
    && row.op === 'create' && row.model === 'project.project' && row.status === 200);
  check(successfulCreates.length === 1, 'trace must contain exactly one successful project create', successfulCreates);
  check(report.failed_intents.length === 0, 'browser journey observed failed intents', report.failed_intents);
  check(report.console_errors.length === 0, 'browser journey observed console or page errors', report.console_errors);
  report.status = 'PASS';
} catch (error) {
  report.status = 'FAIL';
  report.failure = {
    message: String(error?.message || error),
    stack: String(error?.stack || '').split('\n').slice(0, 6),
  };
  if (page) {
    const failureShot = path.join(OUTPUT_DIR, 'screenshots', '99-failure.png');
    await page.screenshot({ path: failureShot, fullPage: true }).catch(() => {});
    if (fs.existsSync(failureShot)) report.screenshots.push('screenshots/99-failure.png');
  }
  process.exitCode = 1;
} finally {
  report.finished_at = new Date().toISOString();
  fs.writeFileSync(path.join(OUTPUT_DIR, 'receipt.json'), `${JSON.stringify(report, null, 2)}\n`, 'utf8');
  if (browser) await browser.close().catch(() => {});
  process.stdout.write(
    `[local.clean.project_create_1489] ${report.status} `
    + `source=${report.runtime.served?.source_revision || EXPECTED_SHA} `
    + `build=${report.runtime.served?.frontend_build_sha256 || EXPECTED_BUILD_SHA} `
    + `record=${report.create.created_id || 0} output=${OUTPUT_DIR}\n`,
  );
}
