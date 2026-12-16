import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import { launchChromium } from './playwright_runtime.mjs';
import { captureReleasedNavigation } from './released_navigation_target.mjs';
import { authenticateBrowserProbe } from './frontend_authenticated_intent.mjs';
import { resolveAcceptanceEnvironment } from './lib/frontend_acceptance_environment.mjs';

const acceptance = resolveAcceptanceEnvironment({ tool: 'delivery-hardening', operation: 'read' });
const target = JSON.parse(process.env.FRONTEND_DELIVERY_HARDENING_TARGETS_JSON || '{}').payment_request;
const scene = 'entry.smart_construction_core.menu_sc_user_payment_apply';
const timeout = 45_000;
assert.equal(process.env.PERF09_RELATION_AUDIT, '1');
assert.equal(process.env.GITHUB_ACTIONS, 'true');
assert.equal(acceptance.database, 'sc_frontend_acceptance');
assert.ok(target?.menu_xmlid);

function keyOrder(value) {
  if (Array.isArray(value)) return value.map(keyOrder);
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.keys(value).sort().map(key => [key, keyOrder(value[key])]));
  }
  return value;
}

async function requestIdentity(request, payload) {
  const headers = await request.allHeaders();
  const authority = Object.fromEntries(Object.entries(headers).filter(([name]) =>
    name === 'authorization' || name.startsWith('x-sc-')));
  assert.ok(authority.authorization, 'create request must carry the authenticated fixture identity');
  return JSON.stringify(keyOrder([authority, payload.params]));
}

const browser = await launchChromium({ headless: true });
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'zh-CN' });
  const page = await context.newPage();
  const released = captureReleasedNavigation(page);
  await page.goto(`${acceptance.baseUrl}/login`, { waitUntil: 'domcontentloaded', timeout });
  const finance = acceptance.roleBindings.finance || 'fixture_role_finance';
  await page.locator('#login-username, input[autocomplete="username"]').first().fill(finance);
  await page.locator('#login-password, input[autocomplete="current-password"]').first().fill(acceptance.password);
  const inputs = page.locator('input');
  if (await inputs.count() > 2 && await inputs.nth(2).isEnabled()) {
    await inputs.nth(2).fill(acceptance.database);
  }
  await authenticateBrowserProbe(page, finance, () => page.getByRole('button', { name: /^登录$/ }).click());
  await page.locator('.layout-shell').waitFor({ timeout });
  const published = await released.targetByMenuXmlid(target.menu_xmlid);
  assert.equal(published.scene_key, scene);
  const actionId = published.action_id || target.action_id;
  assert.ok(Number.isInteger(actionId) && actionId > 0);
  const list = page.locator('[data-product-page-mode="list"][data-semantic-component="ActionView"][data-can-create="true"]:visible');
  const formSelector = '[data-product-page-mode="form"][data-form-model="payment.request"]'
    + `[data-form-record="new"][data-form-action-id="${actionId}"]`;
  const amountSelector = `${formSelector} [data-field-name="amount"] input`;
  const form = page.locator(`${formSelector}:visible`);
  const base = new URL(acceptance.baseUrl);
  const listUrl = `${base.pathname.replace(/\/$/, '')}/p/${encodeURIComponent(scene)}`;
  await page.evaluate((url) => {
    history.pushState({}, '', url);
    dispatchEvent(new PopStateEvent('popstate'));
  }, listUrl);
  await list.waitFor({ timeout });

  let capture;
  let mode;
  let matched = 0;
  let fulfilled = 0;
  let wireRequestUrl;
  let requestMismatch = false;
  await page.route('**/api/v1/intent**', async (route) => {
    const request = route.request();
    if (request.method() !== 'POST') {
      await route.continue();
      return;
    }
    const body = request.postDataJSON();
    const params = body?.params || {};
    if (body?.intent !== 'ui.contract.v2' || params.create_initialization !== true
      || (params.scene_key || params.sceneKey) !== scene) {
      await route.continue();
      return;
    }
    matched++;
    wireRequestUrl = request.url();
    if (mode === 'live') {
      await route.continue();
      return;
    }
    const key = await requestIdentity(request, body);
    if (mode === 'replay' && capture.key !== key) {
      requestMismatch = true;
      await route.abort();
      return;
    }
    if (mode === 'capture') {
      const response = await route.fetch();
      assert.equal(response.status(), 200);
      const body = await response.body();
      const envelope = JSON.parse(body);
      const contract = envelope.result || envelope.data || envelope;
      assert.equal(contract.createInitialization?.status, 'complete');
      // Persist no response, token, cookies or field values. Replay holds the
      // exact decoded body in memory in the same authenticated browser.
      capture = { key, body, mime: response.headers()['content-type'] };
    }
    await route.fulfill({
      status: 200, body: capture.body,
      headers: { 'content-type': capture.mime, 'cache-control': 'no-store' },
    });
    fulfilled++;
  });

  async function sample(currentMode) {
    mode = currentMode;
    matched = 0;
    fulfilled = 0;
    requestMismatch = false;
    const button = list.getByRole('button', { name: '新建', exact: true });
    assert.equal(await button.count(), 1);
    assert.equal(await button.isEnabled(), true);
    await page.evaluate(({ formSelector, amountSelector }) => {
      window.__paymentReplay = {};
      const click = (event) => {
        const target = event.target?.closest('button');
        if (!target?.closest('[data-product-page-mode="list"]') || target.textContent.trim() !== '新建') return;
        document.removeEventListener('click', click, true);
        const observation = window.__paymentReplay;
        observation.click = performance.now();
        const originalJson = Response.prototype.json;
        Response.prototype.json = async function (...args) {
          const started = performance.now();
          const value = await originalJson.apply(this, args);
          const contract = value?.result || value?.data || value;
          if (contract?.createInitialization?.status === 'complete') {
            observation.jsonStarted = started;
            observation.jsonCompleted = performance.now();
          }
          return value;
        };
        const inspect = () => {
          const forms = document.querySelectorAll(formSelector);
          const surface = forms[0];
          if (observation.formVisible === undefined && forms.length === 1 && surface.checkVisibility()) {
            observation.formVisible = performance.now();
          }
          const inputs = document.querySelectorAll(amountSelector);
          const input = inputs[0];
          const amountVisible = inputs.length === 1 && input.getClientRects().length && input.checkVisibility();
          if (observation.amountVisible === undefined && amountVisible) {
            observation.amountVisible = performance.now();
          }
          if (amountVisible && !input.disabled && !input.readOnly && !input.closest('[inert]')) {
            observation.ready = performance.now();
            Response.prototype.json = originalJson;
          } else if (performance.now() - observation.click < 45_000) {
            requestAnimationFrame(inspect);
          } else {
            Response.prototype.json = originalJson;
          }
        };
        requestAnimationFrame(inspect);
      };
      document.addEventListener('click', click, true);
    }, { formSelector, amountSelector });
    const driverStarted = performance.now();
    await button.click();
    // Observe the same ordinary container wait used by the formal harness.
    await form.waitFor({ state: 'visible', timeout });
    await page.evaluate(() => { window.__paymentReplay.driverForm = performance.now(); });
    await page.waitForFunction(() => Boolean(window.__paymentReplay?.ready), undefined, { timeout });
    const driverMs = performance.now() - driverStarted;
    await page.evaluate(() => { window.__paymentReplay.driverReady = performance.now(); });
    assert.equal(matched, 1, 'expected exactly one create contract request');
    assert.equal(fulfilled, currentMode === 'live' ? 0 : 1, 'expected one fulfilled response in replay');
    assert.equal(requestMismatch, false);
    assert.equal(await form.count(), 1);
    const timing = await page.evaluate((url) => {
      const {
        click, ready, formVisible, amountVisible, driverForm, driverReady, jsonStarted, jsonCompleted,
      } = window.__paymentReplay;
      const candidates = performance.getEntriesByName(url, 'resource').filter(row =>
        row.initiatorType === 'fetch' && row.startTime >= click && row.responseEnd <= ready);
      const network = candidates.length === 1 ? candidates[0] : null;
      return {
        matching_resources: candidates.length,
        click_to_request_ms: network ? network.startTime - click : null,
        request_to_headers_ms: network?.responseStart ? network.responseStart - network.startTime : null,
        headers_to_body_ms: network?.responseStart ? network.responseEnd - network.responseStart : null,
        request_to_body_ms: network ? network.responseEnd - network.startTime : null,
        body_to_json_consumed_ms: network && jsonCompleted !== undefined
          ? jsonCompleted - network.responseEnd : null,
        awaiting_json_ms: jsonCompleted !== undefined ? jsonCompleted - jsonStarted : null,
        json_consumed_to_editable_ms: jsonCompleted !== undefined ? ready - jsonCompleted : null,
        body_to_editable_ms: network ? ready - network.responseEnd : null,
        click_to_form_visible_ms: formVisible === undefined ? null : formVisible - click,
        click_to_amount_visible_ms: amountVisible === undefined ? null : amountVisible - click,
        click_to_editable_ms: ready - click,
        form_visibility_to_driver_ms: formVisible === undefined ? null : driverForm - formVisible,
        editable_to_driver_ms: driverReady - ready,
        decoded_body_size: network?.decodedBodySize ?? null,
        encoded_body_size: network?.encodedBodySize ?? null,
      };
    }, wireRequestUrl);
    return { ...timing, driver_ms: driverMs };
  }

  async function reset() {
    await form.locator('[data-form-secondary-action="return-list"]:visible').click();
    const confirmation = page.locator('[data-dialog-purpose="intent-confirmation"][data-state="open"]:visible');
    await list.or(confirmation).first().waitFor({ timeout });
    if (await confirmation.isVisible()) {
      await confirmation.getByRole('button', { name: '确认离开页面', exact: true }).click();
    }
    await list.waitFor({ timeout });
  }

  await sample('capture');
  await reset();
  const samples = [];
  for (let index = 0; index < 5; index++) {
    const pair = {};
    for (const currentMode of index % 2 ? ['replay', 'live'] : ['live', 'replay']) {
      pair[currentMode] = await sample(currentMode);
      await reset();
    }
    samples.push(pair);
  }
  fs.writeFileSync('artifacts/frontend-delivery-hardening/payment-create-response-replay.json', JSON.stringify({
    protocol: 'payment-create-critical-path/v1',
    source_sha: process.env.GIT_SHA,
    decoded_body_bytes: capture.body.length,
    response_sha256: createHash('sha256').update(capture.body).digest('hex'),
    samples,
  }, null, 2));
} finally {
  await browser.close();
}
