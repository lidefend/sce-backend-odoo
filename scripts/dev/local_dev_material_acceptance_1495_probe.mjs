#!/usr/bin/env node
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import { launchChromium } from '../verify/playwright_runtime.mjs';
import { fillLoginCredentials } from '../verify/frontend_authenticated_intent.mjs';
import { matrixLoginUrl } from '../verify/business_entry_matrix_model.mjs';
import { captureReleasedNavigation } from '../verify/released_navigation_target.mjs';

const BASE = String(process.env.SC_ACCEPTANCE_FRONTEND_URL || '').replace(/\/+$/, '');
const DATABASE = String(process.env.SC_ACCEPTANCE_DATABASE || '');
const PASSWORD = String(process.env.SC_ACCEPTANCE_PASSWORD || '');
const EXPECTED_SOURCE = String(process.env.SC_ACCEPTANCE_TARGET_SHA || '');
const EXPECTED_BUILD = String(process.env.SC_ACCEPTANCE_BUILD_SHA256 || '');
const OUTPUT_DIR = path.resolve(String(process.env.SC_ACCEPTANCE_OUTPUT_DIR || ''));
const target = JSON.parse(process.env.FRONTEND_MATERIAL_ACCEPTANCE_1495_TARGET || '{}');
const LOGIN = String(target?.user?.login || '');
const MENU_XMLID = 'smart_construction_core.menu_sc_material_acceptance';
const MODEL = 'sc.material.acceptance';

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

function isMutation(payload) {
  if (payload?.intent !== 'api.data') return false;
  return ['create', 'write', 'unlink', 'web_save'].includes(String(payload?.params?.op || ''));
}

function numberValue(raw) {
  const text = String(raw ?? '').replace(/,/g, '').trim();
  const value = Number(text);
  return Number.isFinite(value) ? value : Number.NaN;
}

async function readNumericField(form, fieldName) {
  const wrapper = form.locator(
    `[data-field-name="line_ids"] [data-validation-target$=":${fieldName}"]:visible`,
  ).first();
  await wrapper.waitFor({ state: 'visible', timeout: 30000 });
  const input = wrapper.locator('input:visible').first();
  if (await input.count()) {
    return numberValue(await input.inputValue());
  }
  return numberValue(
    (await wrapper.getAttribute('data-value'))
      || (await wrapper.innerText()).replace(/[^0-9.,-]+/g, ' ').trim(),
  );
}

async function readFieldEvidence(form, fieldName) {
  const wrapper = form.locator(
    `[data-field-name="line_ids"] [data-validation-target$=":${fieldName}"]:visible`,
  ).first();
  await wrapper.waitFor({ state: 'visible', timeout: 30000 });
  return wrapper.evaluate((node) => ({
    text: String(node.textContent || '').replace(/\s+/g, ' ').trim(),
    controls: Array.from(node.querySelectorAll('input, textarea, select')).map((control) => ({
      value: String(control.value || ''),
      title: String(control.getAttribute('title') || ''),
      aria_label: String(control.getAttribute('aria-label') || ''),
    })),
  }));
}

async function waitForLineValues(form, expected) {
  const deadline = Date.now() + 30000;
  let observed = {};
  while (Date.now() < deadline) {
    const plannedCount = await form.locator(
      '[data-field-name="line_ids"] [data-validation-target$=":planned_qty"]:visible',
    ).count();
    if (plannedCount === 1) {
      observed = {
        planned_qty: await readNumericField(form, 'planned_qty'),
        received_qty: await readNumericField(form, 'received_qty'),
        accepted_qty: await readNumericField(form, 'accepted_qty'),
        rejected_qty: await readNumericField(form, 'rejected_qty'),
      };
      if (
        observed.planned_qty === expected.planned_qty
        && observed.received_qty === 0
        && observed.accepted_qty === 0
        && observed.rejected_qty === 0
      ) {
        return observed;
      }
    }
    await form.page().waitForTimeout(250);
  }
  throw new Error(`purchase-order acceptance defaults did not settle: ${JSON.stringify(observed)}`);
}

async function selectPurchaseOrder(page, form, orderName) {
  const input = form.locator(
    '[data-field-name="purchase_order_id"] input:not([readonly]):not([disabled]):visible',
  ).first();
  await input.waitFor({ state: 'visible', timeout: 30000 });
  await input.fill(orderName);
  const option = page.locator('[role="option"]:visible').filter({ hasText: orderName }).first();
  if (await option.count()) {
    await option.click();
  } else {
    await page.getByText(orderName, { exact: true }).last().click();
  }
  await page.waitForTimeout(500);
  return 'onchange';
}

const report = {
  schema: 'local_dev.material_acceptance_1495.v1',
  status: 'RUNNING',
  generated_at: new Date().toISOString(),
  runtime: {
    base: BASE,
    database: DATABASE,
    login: LOGIN,
    expected_source_revision: EXPECTED_SOURCE,
    expected_frontend_build_sha256: EXPECTED_BUILD,
  },
  target,
  browser: null,
  navigation: null,
  form: {},
  defaults: {},
  mutations: [],
  failed_intents: [],
  ignored_optional_intents: [],
  console_errors: [],
  screenshots: [],
};

check(BASE && DATABASE === 'sc_dev_demo' && LOGIN && PASSWORD, 'material acceptance browser identity is incomplete');
check(/^[0-9a-f]{40}$/.test(EXPECTED_SOURCE), 'expected source SHA is invalid');
check(/^[0-9a-f]{64}$/.test(EXPECTED_BUILD), 'expected frontend build SHA256 is invalid');
check(target?.menu?.id > 0 && target?.action?.id > 0, 'material acceptance target is incomplete', target);
check(target?.order?.name && target?.order_line?.product_code, 'material sample target is incomplete', target);
check(
  Array.isArray(target?.user?.data_company_ids)
    && target.user.data_company_ids.includes(Number(target.user.company_id)),
  'ordinary material clerk lacks current company data scope',
  target.user,
);
check(OUTPUT_DIR && !fs.existsSync(path.join(OUTPUT_DIR, 'receipt.json')), 'output receipt already exists');
fs.mkdirSync(path.join(OUTPUT_DIR, 'screenshots'), { recursive: true });

let browser;
let page;

try {
  const versionResponse = await fetch(`${BASE}/api/runtime-version`, {
    headers: { Accept: 'application/json' },
  });
  check(versionResponse.status === 200, 'runtime-version request failed', { status: versionResponse.status });
  const version = await versionResponse.json();
  report.runtime.served = {
    source_revision: String(version.source_revision || version.git_sha || ''),
    database: String(version.database || ''),
    frontend_build_sha256: String(version.frontend_build_sha256 || ''),
  };
  check(report.runtime.served.source_revision === EXPECTED_SOURCE, 'served source revision mismatch', report.runtime.served);
  check(report.runtime.served.database === DATABASE, 'served database mismatch', report.runtime.served);
  check(
    report.runtime.served.frontend_build_sha256 === EXPECTED_BUILD,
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
  const context = await browser.newContext({
    viewport: report.browser.viewport,
    locale: report.browser.locale,
  });
  page = await context.newPage();
  page.setDefaultTimeout(30000);

  const navigation = captureReleasedNavigation(page);
  let startupData = null;
  page.on('pageerror', (error) => {
    report.console_errors.push(`pageerror:${String(error?.message || error)}`.slice(0, 500));
  });
  page.on('console', (message) => {
    if (message.type() === 'error' && !/favicon|ResizeObserver/i.test(message.text())) {
      report.console_errors.push(`console.error:${message.text()}`.slice(0, 500));
    }
  });
  page.on('request', (request) => {
    if (!request.url().includes('/api/v1/intent') || request.method() !== 'POST') return;
    const payload = requestPayload(request);
    if (isMutation(payload)) {
      report.mutations.push({
        intent: String(payload.intent || ''),
        op: String(payload.params?.op || ''),
        model: String(payload.params?.model || ''),
      });
    }
  });
  page.on('response', async (response) => {
    if (!response.url().includes('/api/v1/intent')) return;
    const payload = requestPayload(response.request());
    let body = {};
    try { body = await response.json(); } catch { /* status remains evidence */ }
    if (payload.intent === 'system.init' && response.status() === 200) {
      const data = envelopeData(body);
      if (data.user) startupData = data;
    }
    if (response.status() >= 400) {
      const failure = {
        status: response.status(),
        intent: String(payload.intent || ''),
        op: String(payload.params?.op || ''),
        model: String(payload.params?.model || ''),
        code: String(body?.error?.code || ''),
        reason: String(body?.error?.reason_code || ''),
      };
      if (failure.intent === 'chatter.followers.list' && failure.status === 404 && failure.code === 'INTENT_NOT_FOUND') {
        report.ignored_optional_intents.push(failure);
      } else {
        report.failed_intents.push(failure);
      }
    }
  });

  await page.goto(matrixLoginUrl(BASE), { waitUntil: 'networkidle', timeout: 45000 });
  await fillLoginCredentials(page, LOGIN, PASSWORD);
  await page.getByRole('button', { name: /^登录$/ }).click();
  await page.waitForURL((url) => !url.pathname.endsWith('/login'), { timeout: 45000 });
  await page.locator('[data-semantic-component="ProductAppShell"]:visible').first()
    .waitFor({ state: 'visible', timeout: 45000 });
  check(startupData?.user?.id === target.user.id, 'material clerk startup identity mismatch', startupData?.user);

  const released = await navigation.targetByMenuXmlid(MENU_XMLID);
  check(released, 'material acceptance entry is absent from released navigation', {
    menu_xmlid: MENU_XMLID,
  });
  check(
    released.menu_id === target.menu.id && released.action_id === target.action.id,
    'released material acceptance identity drifted from governed target',
    { released, target },
  );
  report.navigation = released;

  const nav = page.locator('.nav-shell[data-navigation-state="ready"]:visible');
  const menuSearch = nav.getByRole('searchbox', { name: '搜索菜单', exact: true });
  await menuSearch.fill(released.label || '材料进场验收');
  const menuItem = nav.locator(
    `[data-navigation-menu-id="${released.menu_id}"][data-navigation-action-id="${released.action_id}"]:visible`,
  );
  await menuItem.waitFor({ state: 'visible', timeout: 45000 });
  await menuItem.click();

  const createButton = page.getByRole('button', { name: /^(新建|新增)$/ }).first();
  await createButton.waitFor({ state: 'visible', timeout: 45000 });
  await createButton.click();

  const form = page.locator(
    '[data-product-page-mode="form"][data-form-model="sc.material.acceptance"][data-form-record="new"]:visible',
  );
  await form.waitFor({ state: 'visible', timeout: 45000 });
  report.form.load_action_via = await selectPurchaseOrder(page, form, target.order.name);

  const defaults = await waitForLineValues(form, { planned_qty: target.order_line.product_qty });
  check(await form.locator(
    '[data-field-name="line_ids"] [data-validation-target$=":planned_qty"]:visible',
  ).count() === 1,
    'purchase order did not load exactly one acceptance line');
  const productEvidence = await readFieldEvidence(form, 'product_id');
  const lineText = await form.locator('[data-field-name="line_ids"]').innerText();
  check(
    JSON.stringify(productEvidence).includes(target.order_line.product_code)
      || lineText.includes(target.order_line.product_code),
    'loaded acceptance line does not identify the preserved purchase material',
    {
      product_code: target.order_line.product_code,
      product_evidence: productEvidence,
      line_text: lineText.slice(0, 800),
    },
  );
  check(defaults.planned_qty === target.order_line.product_qty,
    'planned quantity does not preserve the purchase-order quantity', defaults);
  check(defaults.received_qty === 0 && defaults.accepted_qty === 0 && defaults.rejected_qty === 0,
    'second acceptance prefilled actual quantities from the original order', defaults);
  check(report.mutations.length === 0, 'material acceptance read probe issued a data mutation', report.mutations);
  check(report.failed_intents.length === 0, 'material acceptance browser observed failed intents', report.failed_intents);
  check(report.console_errors.length === 0, 'material acceptance browser observed page errors', report.console_errors);

  report.form = {
    url: page.url(),
    create_visible: true,
    purchase_order: target.order.name,
    product_code: target.order_line.product_code,
    line_count: 1,
  };
  report.defaults = defaults;
  await page.screenshot({
    path: path.join(OUTPUT_DIR, 'screenshots', '01-purchase-order-defaults.png'),
    fullPage: true,
  });
  report.screenshots.push('screenshots/01-purchase-order-defaults.png');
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
    `[local.dev.material_acceptance_1495] ${report.status} `
    + `source=${report.runtime.served?.source_revision || EXPECTED_SOURCE} `
    + `defaults=${JSON.stringify(report.defaults)} output=${OUTPUT_DIR}\n`,
  );
}
