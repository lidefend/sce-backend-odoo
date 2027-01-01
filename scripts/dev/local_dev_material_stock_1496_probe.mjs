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
const target = JSON.parse(process.env.FRONTEND_MATERIAL_STOCK_1496_TARGET || '{}');
const LOGIN = String(target?.user?.login || '');
const MENU_XMLID = 'smart_construction_core.menu_sc_material_outbound';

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

async function selectRelation(page, form, fieldName, expectedText) {
  const wrapper = form.locator(`[data-field-name="${fieldName}"]:visible`).first();
  await wrapper.waitFor({ state: 'visible', timeout: 30000 });
  const input = wrapper.locator('input:not([type="hidden"]):not([disabled]):visible').first();
  await input.waitFor({ state: 'visible', timeout: 30000 });
  const initial = await input.inputValue();
  if (initial.includes(expectedText)) return initial;
  await input.click();
  await input.fill(expectedText);
  const option = page.locator('[role="option"]:visible').filter({ hasText: expectedText }).first();
  await option.waitFor({ state: 'visible', timeout: 30000 });
  await option.click();
  await page.waitForTimeout(350);
  const selected = await input.inputValue();
  check(selected.includes(expectedText), `${fieldName} selection did not settle`, {
    fieldName,
    expectedText,
    selected,
  });
  return selected;
}

const report = {
  schema: 'local_dev.material_stock_1496.v1',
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
  selection: {},
  mutations: [],
  failed_intents: [],
  ignored_optional_intents: [],
  console_errors: [],
  screenshots: [],
};

check(BASE && DATABASE === 'sc_dev_demo' && LOGIN && PASSWORD, 'material stock browser identity is incomplete');
check(/^[0-9a-f]{40}$/.test(EXPECTED_SOURCE), 'expected source SHA is invalid');
check(/^[0-9a-f]{64}$/.test(EXPECTED_BUILD), 'expected frontend build SHA256 is invalid');
check(target?.menu?.id > 0 && target?.action?.id > 0, 'material stock target is incomplete', target);
check(target?.project?.id > 0 && target?.warehouse?.id > 0 && target?.location?.id > 0,
  'material stock project scope is incomplete', target);
check(target?.product?.id > 0 && target?.product?.code, 'material stock product is incomplete', target);
check(target?.location?.storage_state === 'protected'
  && target.location.native_quantity === 60
  && target.location.admitted_quantity === 60,
'material stock protected sample is incomplete', target.location);
check(Array.isArray(target?.eligible_product_ids)
  && target.eligible_product_ids.includes(target.product.id),
'material product is absent from the governed outbound candidate', target.eligible_product_ids);
check(Array.isArray(target?.user?.data_company_ids)
  && target.user.data_company_ids.includes(Number(target.user.company_id)),
'material stock browser user lacks current company data scope', target.user);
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
  check(report.runtime.served.frontend_build_sha256 === EXPECTED_BUILD,
    'served frontend build fingerprint mismatch', report.runtime.served);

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
  check(startupData?.user?.id === target.user.id, 'material stock startup identity mismatch', startupData?.user);

  const released = await navigation.targetByMenuXmlid(MENU_XMLID);
  check(released, 'material outbound entry is absent from released navigation', { menu_xmlid: MENU_XMLID });
  check(
    released.menu_id === target.menu.id && released.action_id === target.action.id,
    'released material outbound identity drifted from governed target',
    { released, target },
  );
  report.navigation = released;

  const nav = page.locator('.nav-shell[data-navigation-state="ready"]:visible');
  const menuSearch = nav.getByRole('searchbox', { name: '搜索菜单', exact: true });
  await menuSearch.fill(released.label || '材料出库');
  const menuItem = nav.locator(
    `[data-navigation-menu-id="${released.menu_id}"][data-navigation-action-id="${released.action_id}"]:visible`,
  );
  await menuItem.waitFor({ state: 'visible', timeout: 45000 });
  await menuItem.click();

  const createButton = page.getByRole('button', { name: /^(新建|新增)$/ }).first();
  await createButton.waitFor({ state: 'visible', timeout: 45000 });
  await createButton.click();

  const form = page.locator(
    '[data-product-page-mode="form"][data-form-model="sc.material.outbound"][data-form-record="new"]:visible',
  );
  await form.waitFor({ state: 'visible', timeout: 45000 });

  const projectValue = await selectRelation(page, form, 'project_id', target.project.name);
  const warehouseValue = await selectRelation(page, form, 'warehouse_id', target.warehouse.name);
  const locationValue = await selectRelation(page, form, 'source_location_id', target.location.name);
  await page.waitForTimeout(800);

  const detailTab = form.locator('[data-section-tab="材料明细"]:visible').first();
  if (await detailTab.count()) await detailTab.click();
  const relation = form.locator('[data-field-name="line_ids"]:visible').first();
  await relation.waitFor({ state: 'visible', timeout: 30000 });
  const addLine = relation.getByRole('button', { name: /^(添加材料明细|添加明细)$/ }).first();
  await addLine.waitFor({ state: 'visible', timeout: 30000 });
  await addLine.click();

  const productCell = relation.locator(
    '[data-validation-target$=":product_id"]:visible',
  ).first();
  await productCell.waitFor({ state: 'visible', timeout: 30000 });
  const catalogCell = relation.locator(
    '[data-validation-target$=":material_catalog_id"]:visible',
  ).first();
  await catalogCell.waitFor({ state: 'visible', timeout: 30000 });

  const productInput = productCell.locator('input:not([type="hidden"]):not([disabled]):visible').first();
  await productInput.waitFor({ state: 'visible', timeout: 30000 });
  await productInput.click();
  await productInput.fill(target.product.code);
  const productOption = page.locator('.t-select-option:visible, [role="option"]:visible')
    .filter({ hasText: target.product.code }).first();
  await productOption.waitFor({ state: 'visible', timeout: 30000 });
  const optionText = (await productOption.innerText()).trim();
  check(optionText.includes(target.product.code), 'material product option identity mismatch', {
    optionText,
    product: target.product,
  });
  await productOption.click();
  await page.waitForTimeout(500);

  const selectedProduct = await productInput.inputValue();
  check(selectedProduct.includes(target.product.code), 'material product did not settle in the line', {
    selectedProduct,
    product: target.product,
  });
  check(await form.locator(
    '[data-field-name="line_ids"] [data-validation-target$=":product_id"]:visible',
  ).count() === 1, 'material outbound did not remain on one unsaved line');
  check(report.mutations.length === 0, 'material stock selection probe issued a data mutation', report.mutations);
  check(report.failed_intents.length === 0, 'material stock browser observed failed intents', report.failed_intents);
  check(report.console_errors.length === 0, 'material stock browser observed page errors', report.console_errors);

  report.form = {
    url: page.url(),
    create_visible: true,
    outbound_type: 'issue',
    line_count: 1,
  };
  report.selection = {
    project: projectValue,
    warehouse: warehouseValue,
    source_location: locationValue,
    product_code: target.product.code,
    selected_product: selectedProduct,
    material_catalog_optional: true,
  };
  await page.screenshot({
    path: path.join(OUTPUT_DIR, 'screenshots', '01-material-product-selected.png'),
    fullPage: true,
  });
  report.screenshots.push('screenshots/01-material-product-selected.png');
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
    `[local.dev.material_stock_1496] ${report.status} `
    + `source=${report.runtime.served?.source_revision || EXPECTED_SOURCE} `
    + `product=${report.selection.product_code || ''} output=${OUTPUT_DIR}\n`,
  );
}
