#!/usr/bin/env node

import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import crypto from 'node:crypto';
import { createRequire } from 'node:module';
import { launchChromium } from './playwright_runtime.mjs';
import { applyReleasedNavigationTarget, captureReleasedNavigation, findReleasedNavigationTargetByMenuXmlid } from './released_navigation_target.mjs';
import { authenticateBrowserProbe, successfulIntentData } from './frontend_authenticated_intent.mjs';
import { measureRuntimeSample, measureShortVisibilityWait } from './frontend_runtime_performance_sample.mjs';
import { performanceHarnessSha256 } from './frontend_performance_harness.mjs';
import { evaluateRelativePerformanceBudget } from './frontend_performance_budget.mjs';
import {
  evaluatePerformanceAttempt,
  PERFORMANCE_RESULT,
} from './frontend_performance_decision.mjs';
import { resolveAcceptanceEnvironment } from './lib/frontend_acceptance_environment.mjs';
import { acquireAcceptanceLease } from './lib/frontend_acceptance_lease.mjs';
import {
  captureEvidenceScreenshot,
  installEvidenceSensitivityTracker,
  stopEvidenceTrace,
} from './frontend_evidence_capture_guard.mjs';

const require = createRequire(import.meta.url);
const axeModule = require(require.resolve('@axe-core/playwright', { paths: [path.resolve('frontend/apps/web/node_modules')] }));
const AxeBuilder = axeModule.default || axeModule;
const NATIVE_PAYMENT_CREATE = process.env.SC_ACCEPTANCE_NATIVE_PAYMENT_CREATE === '1';
const PAYMENT_REQUEST_DIAGNOSTIC = process.env.DELIVERY_HARDENING_PAYMENT_REQUEST_DIAGNOSTIC === '1';
const EXECUTE_PAYMENT_APPROVAL = PAYMENT_REQUEST_DIAGNOSTIC && process.env.PAYMENT_REQUEST_DIAGNOSTIC === '1'
  && process.env.GITHUB_ACTIONS === 'true' && process.env.GITHUB_EVENT_NAME === 'workflow_dispatch'
  && String(process.env.GITHUB_REF || '').startsWith('refs/heads/release/');
if (NATIVE_PAYMENT_CREATE && (process.env.GITHUB_ACTIONS !== 'true'
  || process.env.GITHUB_EVENT_NAME !== 'workflow_dispatch' || process.env.GITHUB_REF === 'refs/heads/main')) {
  throw new Error('native payment write journey requires an isolated candidate workflow dispatch');
}
const writeTool = NATIVE_PAYMENT_CREATE ? 'native-payment-create' : EXECUTE_PAYMENT_APPROVAL ? 'payment-request-approval' : '';
const acceptance = resolveAcceptanceEnvironment(writeTool ? {
  tool: writeTool, operation: 'isolated-write',
  env: { ...process.env, SC_ACCEPTANCE_PROFILE: 'test' },
} : { tool: 'delivery-hardening', operation: 'read' });
const BASE_URL = acceptance.baseUrl;

function entryBasePath() {
  const pathname = new URL(BASE_URL).pathname.replace(/\/+$/, '');
  if (/^\/platform-admin(?=\/|$)/.test(pathname)) return '/platform-admin';
  const tenant = pathname.match(/^\/t\/([a-z0-9][a-z0-9-]{0,62})(?=\/|$)/);
  return tenant ? `/t/${tenant[1]}` : '';
}

function entryScopedPath(pathname) {
  const base = entryBasePath();
  if (!base) return pathname;
  if (pathname === base || pathname.startsWith(`${base}/`)) return pathname;
  return `${base}${pathname}`;
}

function entryRelativePath(pathname) {
  const base = entryBasePath();
  if (!base) return pathname;
  if (pathname === base) return '/';
  if (pathname.startsWith(`${base}/`)) return pathname.slice(base.length) || '/';
  return pathname;
}

const DB_NAME = acceptance.database;
const PASSWORD = acceptance.password || process.env.SC_ACCEPTANCE_FIXTURE_PASSWORD || '';
const FINANCE_LOGIN = acceptance.roleBindings.finance || 'fixture_role_finance';
const PROJECT_MEMBER_LOGIN = acceptance.roleBindings.project_member || 'fixture_role_project_a_member';
const PROJECT_MANAGER_LOGIN = acceptance.roleBindings.project_manager || 'fixture_role_pm';
const CONTRACT_OPERATOR_LOGIN = acceptance.roleBindings.contract_operator || 'fixture_role_contract_operator';
const OUT = process.env.ARTIFACTS_DIR || 'artifacts/frontend-delivery-hardening';
const TARGETS = JSON.parse(process.env.FRONTEND_DELIVERY_HARDENING_TARGETS_JSON || '{}');
const SCREENSHOTS = path.join(OUT, 'screenshots');
const TRACES = path.join(OUT, 'traces');
const PERF_ONLY = process.env.DELIVERY_HARDENING_PERF_ONLY === '1';
const PAYMENT_PHASE_DIAGNOSTIC = process.env.DELIVERY_HARDENING_PAYMENT_PHASE_DIAGNOSTIC === '1';
if (PAYMENT_PHASE_DIAGNOSTIC && (PERF_ONLY || NATIVE_PAYMENT_CREATE)) {
  throw new Error('payment phase diagnostics require unseeded, non-qualification samples');
}
const SKIP_PERF = process.env.DELIVERY_HARDENING_SKIP_PERF === '1';
const PERF_BASELINE_CAPTURE = process.env.DELIVERY_HARDENING_BASELINE_CAPTURE === '1';
const PERF_BUDGET_PATH = process.env.DELIVERY_HARDENING_BUDGET_JSON
  || 'config/frontend/release_performance_budgets_v1.json';
const performanceBudgets = JSON.parse(fs.readFileSync(PERF_BUDGET_PATH, 'utf8'));
const MY_WORK_FINAL_PATH = '/s/my_work.workspace';
const PERF_BASELINE_PATH = process.env.DELIVERY_HARDENING_BASELINE_JSON
  || performanceBudgets.relative_baseline_path
  || 'docs/frontend_productization/frontend_delivery_performance_baseline_v1.json';
const PERF_RUNS = Number(process.env.DELIVERY_HARDENING_PERF_RUNS || 5);
const PERF_ATTEMPT = Number(process.env.DELIVERY_HARDENING_PERF_ATTEMPT || 1);
const PERF_MAX_ATTEMPTS = Number(performanceBudgets.maximum_attempts || 2);
const MEASUREMENT_SESSION_ID = String(
  process.env.DELIVERY_HARDENING_MEASUREMENT_SESSION_ID
  || process.env.SC_ACCEPTANCE_RUN_ID
  || (process.env.GITHUB_RUN_ID
    ? `${process.env.GITHUB_RUN_ID}:${process.env.GITHUB_RUN_ATTEMPT || '1'}`
    : `local:${process.pid}:${Date.now()}`),
);
const FORM_SURFACE_SELECTOR = '[data-workspace-primary-content]';
const READY_ACTION_LIST_SELECTOR = [
  '[data-product-page-mode="list"][data-semantic-component="ActionView"][data-collection-state="ok"]:visible',
  '[data-product-page-mode="list"][data-semantic-component="ActionView"][data-collection-state="empty"]:visible',
].join(', ');
const runtimeByPage = new WeakMap();
fs.rmSync(SCREENSHOTS, { recursive: true, force: true });
fs.rmSync(TRACES, { recursive: true, force: true });
fs.mkdirSync(SCREENSHOTS, { recursive: true });
fs.mkdirSync(TRACES, { recursive: true });

function check(value, message) { if (!value) throw new Error(message); }
const capturedScreenshotHashes = new Map();

async function waitForSurfaceReady(page, surface) {
  const selectors = {
    home: '[data-role-home]',
    'my-work': '.product-work',
    'project-list': '[data-product-page-mode="list"]',
    'contract-list': '[data-product-page-mode="list"]',
    'settlement-list': '[data-product-page-mode="list"]',
    'payment-list': '[data-product-page-mode="list"]',
    'project-detail': '[data-product-page-mode="form"]',
    'contract-detail': '[data-product-page-mode="form"]',
    'settlement-detail': '[data-product-page-mode="form"]',
    'payment-detail': '[data-product-page-mode="form"]',
    'execution-detail': '[data-product-page-mode="form"]',
    'not-found': 'main [role="alert"], main .sc-alert',
  };
  const selector = selectors[surface.name];
  if (selector) await page.locator(selector).first().waitFor({ state: 'visible', timeout: 45000 });
  await page.waitForFunction(() => {
    const app = document.querySelector('#app');
    const text = String(app?.textContent || '').replace(/\s+/g, ' ').trim();
    const rect = app?.getBoundingClientRect();
    return Boolean(app && rect && rect.width > 0 && rect.height > 0 && app.querySelectorAll('*').length >= 5 && text.length >= 4);
  }, undefined, { timeout: 45000 });
  await page.waitForFunction(() => {
    const pending = [...document.querySelectorAll('[aria-busy="true"]')].some((element) => {
      const rect = element.getBoundingClientRect();
      const style = getComputedStyle(element);
      return rect.width > 1 && rect.height > 1 && style.visibility !== 'hidden' && style.display !== 'none';
    });
    return !pending;
  }, undefined, { timeout: 45000 });
}

async function renderedSurfaceMetrics(page, buffer) {
  const dom = await page.evaluate(() => {
    const visible = [...document.querySelectorAll('#app *')].filter((element) => {
      const rect = element.getBoundingClientRect();
      const style = getComputedStyle(element);
      return rect.width > 1 && rect.height > 1 && style.visibility !== 'hidden' && style.display !== 'none';
    });
    const colors = new Set();
    for (const element of visible) {
      const style = getComputedStyle(element);
      colors.add(`${style.color}|${style.backgroundColor}|${style.borderColor}`);
    }
    return {
      visible_element_count: visible.length,
      visible_text_length: String(document.querySelector('#app')?.textContent || '').replace(/\s+/g, ' ').trim().length,
      semantic_color_count: colors.size,
      interactive_count: visible.filter((element) => element.matches('a,button,input,select,textarea,[role="button"],[role="link"]')).length,
    };
  });
  return { ...dom, sha256: crypto.createHash('sha256').update(buffer).digest('hex') };
}

async function assertMeaningfulScreenshot(page, buffer, label) {
  const metrics = await renderedSurfaceMetrics(page, buffer);
  check(metrics.visible_element_count >= 5, `${label}: blank rendered surface visible_elements=${metrics.visible_element_count}`);
  check(metrics.visible_text_length >= 4, `${label}: blank rendered surface text_length=${metrics.visible_text_length}`);
  check(metrics.semantic_color_count >= 2, `${label}: near-blank rendered surface semantic_colors=${metrics.semantic_color_count}`);
  const previous = capturedScreenshotHashes.get(metrics.sha256);
  check(!previous, `${label}: screenshot is identical to ${previous}`);
  capturedScreenshotHashes.set(metrics.sha256, label);
  return metrics;
}
function pageRoute(target, query = {}) {
  const sceneKey = String(target.scene_key || '').trim();
  check(sceneKey, `page route requires scene_key for ${target.model || 'target'}`);
  const params = new URLSearchParams();
  Object.entries(query).forEach(([key, value]) => {
    if (value !== undefined && value !== null && String(value).trim()) {
      params.set(key, String(value));
    }
  });
  const serialized = params.toString();
  return `/p/${encodeURIComponent(sceneKey)}${serialized ? `?${serialized}` : ''}`;
}
function recordRoute(target) {
  return pageRoute(target, { record_id: target.record_id });
}
function readyRecordSelector(target) {
  // A visible content card can precede loadRecord completion. Warm and measure
  // the exact completed record, otherwise leaving early cancels the initial
  // load and the next visit correctly reloads instead of testing retention.
  return `[data-product-page-mode="form"][data-state="ok"]`
    + `[data-form-model="${target.model}"][data-form-record="${target.record_id}"]`
    + `[data-form-action-id="${target.action_id}"]`
    + ` ${FORM_SURFACE_SELECTOR}`;
}

function listRoute(target) {
  return pageRoute(target);
}
function waitForRecordContractResponse(page, target) {
  return page.waitForResponse((response) => {
    if (!response.url().includes('/api/v1/intent')) return false;
    try {
      const body = JSON.parse(response.request().postData() || '{}');
      const params = body.params || {};
      return body.intent === 'ui.contract.v2'
        && params.source_type === 'scene_contract'
        && String(params.scene_key || '').trim() === String(target.scene_key || '').trim()
        && Number(params.record_id || params.recordId || params.res_id || 0) === Number(target.record_id);
    } catch {
      return false;
    }
  }, { timeout: 45000 });
}
const authenticatedIntents = new WeakMap();
async function intentRequestFromPage(page, intent, params) {
  const request = authenticatedIntents.get(page);
  check(Boolean(request), 'authenticated browser startup request missing');
  return request(page.context(), intent, params);
}
async function declaredErrorSurface(page, status) {
  const declaration = authenticatedIntents.get(page)?.startupData?.page_contracts?.error_states;
  check(declaration?.schema_version === '1.0.0' && Array.isArray(declaration.states), 'CONTRACT_GAP: page_contracts.error_states');
  const matches = declaration.states.filter(row => row.statuses?.includes(status));
  check(matches.length === 1, `CONTRACT_GAP: error state for HTTP ${status}`);
  const expected = matches[0];
  check(expected.kind && expected.title && expected.message && expected.action?.label, 'CONTRACT_GAP: error presentation');
  const surface = page.locator('main [data-semantic-state-surface="page"][role="alert"]')
    .filter({ has: page.getByRole('heading', { name: expected.title, exact: true }) });
  await surface.waitFor({ state: 'visible', timeout: 45000 });
  check(await surface.getAttribute('data-error-kind') === expected.kind, 'error kind differs from declaration');
  check(await surface.getByText(expected.message, { exact: true }).isVisible(), 'error message differs from declaration');
  const action = surface.getByRole('button', { name: expected.action.label, exact: true });
  check(await action.isVisible() && await action.getAttribute('data-recovery-action') === expected.action.kind, 'error recovery differs from declaration');
  return { surface, action, expected };
}

// Every matrix surface must be reached through the released navigation entry the
// role actually renders. Binding a target to a legacy menu produces a
// NAVIGATION_AUTHORITY_DENIED redirect, so assert the declared entry is the
// released one and fail closed instead of silently exercising a denied route.
const RELEASED_SURFACE_TARGETS = {
  'project-list': 'project',
  'project-detail': 'project',
  'contract-list': 'contract',
  'contract-detail': 'contract',
  'settlement-list': 'settlement',
  'settlement-detail': 'settlement',
  'payment-list': 'payment_request',
  'payment-detail': 'payment_request',
  'execution-detail': 'payment_execution',
};
async function releasedNavigationTargetFor(page, menuXmlid) {
  const response = await intentRequestFromPage(page, 'system.init', {});
  const envelope = response?.body || {};
  const data = envelope?.result || envelope?.data || envelope || {};
  check(Array.isArray(data?.navigation?.nav), 'system.init: navigation contract missing');
  const nav = data.navigation.nav;
  return findReleasedNavigationTargetByMenuXmlid(nav, menuXmlid);
}
async function assertReleasedTargetForRole(page, label, target, role) {
  const released = await releasedNavigationTargetFor(page, target.menu_xmlid);
  check(
    released !== null,
    `${label}: ${target.menu_xmlid} is not present in the ${role} released navigation`,
  );
  check(
    released.action_id === Number(target.action_id) && released.menu_id === Number(target.menu_id),
    `${label}: declared ${target.action_id}/${target.menu_id} is not the ${role} released`
    + ` navigation entry ${released.action_id}/${released.menu_id} for ${target.menu_xmlid}`,
  );
  check(
    released.scene_key === target.scene_key,
    `${label}: declared Scene ${target.scene_key} is not the ${role} released`
    + ` navigation Scene ${released.scene_key} for ${target.menu_xmlid}`,
  );
}
async function assertReleasedSurfaceTarget(page, surfaceName, role) {
  const targetKey = RELEASED_SURFACE_TARGETS[surfaceName];
  if (!targetKey) return;
  await assertReleasedTargetForRole(page, surfaceName, TARGETS[targetKey], role);
}
async function normalizedSubmitEvidence(response, evidenceLabel) {
  const envelope = await response.json();
  const data = envelope?.data || envelope?.result?.data || envelope?.result || {};
  const rules = Array.isArray(data?.actionContract?.actionRuleList) ? data.actionContract.actionRuleList : [];
  const statuses = Array.isArray(data?.statusContract?.buttonStatus) ? data.statusContract.buttonStatus : [];
  const resolution = data?.actionContract?.primaryResolution || {};
  const winnerIdentity = String(resolution?.winner || '');
  const submitCandidates = rules.filter((row) => row?.button?.name === 'action_submit');
  const submitRules = submitCandidates.filter((row) => (
    winnerIdentity
      ? row?.backendIdentity === winnerIdentity
      : row?.presentation?.tier === 'primary'
  ));
  const submitIdentities = new Set(submitRules.map((row) => String(row?.backendIdentity || '')).filter(Boolean));
  const submitStatuses = statuses.filter((row) => submitIdentities.has(String(row?.backendIdentity || '')));
  const evidence = {
    rules: submitRules.map((row) => ({
      actionKey: row.actionKey || '', backendIdentity: row.backendIdentity || '', label: row.label || '',
      allowed: row.allowed, enabled: row.enabled, disabled: row.disabled,
      visibleProfiles: row.visibleProfiles || [], presentation: row.presentation || {},
      permissionConstraints: row.permissionConstraints || {},
      sourceTrace: Array.isArray(row.sourceTrace) ? row.sourceTrace.map((trace) => ({
        sourceChannel: trace?.sourceChannel || trace?.source || '',
        sourceActionKey: trace?.sourceActionKey || trace?.actionKey || '',
        allowed: trace?.allowed,
        enabled: trace?.enabled,
        disabled: trace?.disabled,
        reasonCode: trace?.reasonCode || trace?.reason_code || '',
        entitlementEvaluated: trace?.entitlementEvaluated ?? trace?.entitlement_evaluated,
        businessAvailable: trace?.businessAvailable ?? trace?.business_available,
        authorizationAllowed: trace?.authorizationAllowed ?? trace?.authorization_allowed,
        permissionConstraints: trace?.permissionConstraints || trace?.permission_constraints || {},
        constraints: trace?.constraints || {},
      })) : [],
    })),
    statuses: submitStatuses.map((row) => ({
      visible: row.visible, disabled: row.disabled, reasonCode: row.reasonCode || '',
    })),
  };
  console.log(`[frontend_delivery_hardening] NORMALIZED_ACTION_DIAGNOSTIC ${evidenceLabel} ${JSON.stringify(evidence)}`);
  check(submitRules.length === 1, `${evidenceLabel}: normalized action_submit count must be 1; evidence=${JSON.stringify(evidence)}`);
  check(submitRules[0].allowed === true, `${evidenceLabel}: normalized action_submit allowed=${submitRules[0].allowed}`);
  check(submitRules[0].enabled === true, `${evidenceLabel}: normalized action_submit enabled=${submitRules[0].enabled}`);
  check(Array.isArray(submitRules[0].visibleProfiles) && submitRules[0].visibleProfiles.includes('readonly'), `${evidenceLabel}: normalized action_submit missing readonly profile`);
  check(submitStatuses.length === 1, `${evidenceLabel}: normalized action_submit status count must be 1`);
  check(submitStatuses[0].visible === true && submitStatuses[0].disabled === false, `${evidenceLabel}: normalized action_submit status unavailable; evidence=${JSON.stringify(evidence)}`);
  return evidence;
}
async function continueDeferredRecordForm(page) {
  // Released Contract V2 record pages intentionally defer write actions behind an
  // explicit "继续办理" takeover (product flow since #98). Follow the shipped
  // user flow before asserting canonical actions on the model form route.
  const takeover = page.locator('.template-page-header-actions button[data-form-mode-action="edit"]').first();
  if (await takeover.count() && await takeover.isVisible().catch(() => false)) {
    await takeover.click();
    await page.locator(FORM_SURFACE_SELECTOR).waitFor({ timeout: 45000 });
    await waitBusiness(page);
  }
}
async function canonicalSubmitAction(page, evidenceLabel, normalizedEvidence = null) {
  check(Boolean(normalizedEvidence), `${evidenceLabel}: normalized action declaration missing`);
  const declaration = await normalizedEvidence;
  const expectedAction = declaration.rules[0];
  check(typeof expectedAction.label === 'string' && expectedAction.label.trim(), `${evidenceLabel}: declared action label missing`);
  await continueDeferredRecordForm(page);
  // Product Page Header v1 owns canonical actions. Keep the legacy body action
  // bar selector only for surfaces that have not opted into header ownership.
  const selector = [
    '[data-product-page-header] button[data-action-method="action_submit"]',
    '[data-canonical-action-bar] button[data-action-method="action_submit"]',
  ].join(', ');
  let submit = page.locator(selector);
  if (!(await submit.count()) || !(await submit.first().isVisible())) {
    const more = page.locator('.form-header-more-actions > summary').filter({ hasText: /^更多操作$/ }).first();
    if (await more.count()) {
      await more.focus();
      await more.press('Enter');
    }
    submit = page.locator(selector);
  }
  const actions = await page.locator('[data-product-page-header] button, [data-canonical-action-bar] button').evaluateAll((buttons) => buttons.map((button) => ({
    text: String(button.textContent || '').replace(/\s+/g, ' ').trim(),
    actionKey: button.getAttribute('data-action-key') || '',
    backendIdentity: button.getAttribute('data-backend-identity') || '',
    method: button.getAttribute('data-action-method') || '',
    allowed: button.getAttribute('data-action-allowed') || '',
    enabled: button.getAttribute('data-action-enabled') || '',
    visibleProfiles: button.getAttribute('data-visible-profiles') || '',
    disabled: button instanceof HTMLButtonElement ? button.disabled : false,
    visible: Boolean(button.getClientRects().length),
  })));
  console.log(`[frontend_delivery_hardening] ACTION_DIAGNOSTIC ${evidenceLabel} ${JSON.stringify(actions)}`);
  check(await submit.count() === 1, `${evidenceLabel}: canonical action_submit count must be 1; actions=${JSON.stringify(actions)}`);
  const button = submit.first();
  check(await button.isVisible(), `${evidenceLabel}: canonical action_submit is not visible; actions=${JSON.stringify(actions)}`);
  // Contract availability is already checked; wait for transient form busy state
  // using the same bounded actionability check as a user click, without submitting.
  await button.click({ trial: true, timeout: 45000 });
  const metadata = await button.evaluate((node) => ({
    text: String(node.textContent || '').replace(/\s+/g, ' ').trim(),
    backendIdentity: node.getAttribute('data-backend-identity'),
    allowed: node.getAttribute('data-action-allowed'),
    enabled: node.getAttribute('data-action-enabled'),
    visibleProfiles: String(node.getAttribute('data-visible-profiles') || '').split(',').filter(Boolean),
    disabled: node instanceof HTMLButtonElement ? node.disabled : true,
  }));
  check(metadata.backendIdentity === expectedAction.backendIdentity, `${evidenceLabel}: action identity differs from declaration`);
  check(metadata.text === expectedAction.label, `${evidenceLabel}: action label differs from declaration`);
  // Authorization/profile evidence stays fail-closed at the contract layer
  // (normalizedSubmitEvidence). The authoritative action bar exposes runtime
  // enablement attributes only; keep strict DOM assertions for every attribute
  // the rendered surface actually carries.
  if (metadata.allowed !== null) check(metadata.allowed === 'true', `${evidenceLabel}: canonical action_submit allowed=${metadata.allowed}`);
  check(metadata.enabled === 'true', `${evidenceLabel}: canonical action_submit enabled=${metadata.enabled}`);
  if (metadata.visibleProfiles.length) check(metadata.visibleProfiles.includes('readonly'), `${evidenceLabel}: canonical action_submit missing readonly profile`);
  check(metadata.disabled === false, `${evidenceLabel}: canonical action_submit rendered disabled`);
  return button;
}
function median(values) { const rows = [...values].sort((a, b) => a - b); return rows[Math.floor(rows.length / 2)] || 0; }
function percentile95(values) {
  const rows = [...values].sort((a, b) => a - b);
  return rows[Math.max(0, Math.ceil(rows.length * 0.95) - 1)] || 0;
}
function stats(values) {
  return {
    samples_ms: values,
    sample_count: values.length,
    median_ms: median(values),
    p95_ms: percentile95(values),
    max_ms: Math.max(...values, 0),
    slowest_ms: Math.max(...values, 0),
  };
}
function operationPhases(sample) {
  const requests = Array.isArray(sample?.requests) ? sample.requests : [];
  const starts = requests.map((row) => row.started_ms).filter(Number.isFinite);
  const ends = requests.map((row) => row.response_end_ms).filter(Number.isFinite);
  const firstRequest = starts.length ? Math.min(...starts) : null;
  const lastResponse = ends.length ? Math.max(...ends) : null;
  return {
    operation_start_to_first_request_ms: firstRequest,
    first_request_to_last_response_ms: firstRequest === null || lastResponse === null
      ? null : Math.max(0, lastResponse - firstRequest),
    last_response_to_ready_ms: lastResponse === null
      ? null : Math.max(0, Number(sample.total_ms) - lastResponse),
  };
}
async function time(run) { const start = performance.now(); await run(); return Math.round(performance.now() - start); }
function isExpectedMissingRecordResponse(row, expected) {
  return row.status === 404 && row.intent === 'ui.contract.v2'
    && row.source_type === 'scene_contract' && row.scene_key === expected.sceneKey
    && row.res_id === expected.recordId && row.reason_code === 'RECORD_NOT_FOUND';
}
function capture(page) {
  const state = {
    console: [], pageerror: [], unhandled: [], http: [], expectedHttp: [], expectedConsole: [],
    network: [], expectForbidden: false, expectedConsoleAllowance: 0, pendingExpectedForbiddenResponses: 0,
    requestCounts: {}, relationCandidateCounts: {}, pendingHttpDetails: [],
    contractDiagnostics: [], pendingContractDiagnostics: [], contractBodies: [],
  };
  runtimeByPage.set(page, state);
  page.on('request', (request) => {
    if (request.url().includes('/api/v1/intent')) {
      let payload = {};
      try { payload = JSON.parse(request.postData() || '{}'); } catch {}
      state.network.push({
        event: 'request',
        intent: payload.intent || '',
        op: payload.params?.op || '',
        model: payload.params?.model || '',
      });
      const requestKey = `${payload.intent || ''}:${payload.params?.op || ''}:${payload.params?.model || ''}`;
      state.requestCounts[requestKey] = Number(state.requestCounts[requestKey] || 0) + 1;
      const fields = Array.isArray(payload.params?.fields) ? payload.params.fields : [];
      const isRelationCandidateEnumeration = payload.intent === 'api.data'
        && payload.params?.op === 'list'
        && Number(payload.params?.limit || 0) >= 80
        && fields.length > 0
        && fields.every((field) => ['id', 'name', 'display_name'].includes(String(field)));
      if (isRelationCandidateEnumeration) {
        const candidateKey = String(payload.params?.model || '');
        state.relationCandidateCounts[candidateKey] = Number(state.relationCandidateCounts[candidateKey] || 0) + 1;
      }
      state.network = state.network.slice(-30);
    }
    if (!state.expectForbidden || !request.url().includes('/api/v1/intent')) return;
    try {
      const body = JSON.parse(request.postData() || '{}');
      // The denied surface may encode the target model in either the v1 or v2
      // contract shape.  The request is authoritative here: this flag is only
      // enabled while opening the deliberately forbidden responsive surface.
      if (body.intent === 'ui.contract.v2') state.pendingExpectedForbiddenResponses += 1;
    } catch {}
  });
  page.on('console', (message) => {
    if (message.type() !== 'error' || /favicon|ResizeObserver/i.test(message.text())) return;
    if (/Failed to load resource/i.test(message.text()) && state.expectedConsoleAllowance > 0) {
      state.expectedConsoleAllowance -= 1;
      state.expectedConsole.push(message.text());
      return;
    }
    state.console.push(message.text());
  });
  page.on('pageerror', (error) => state.pageerror.push(error.message));
  page.on('response', (response) => {
    if (response.url().includes('/api/v1/intent')) {
      let payload = {};
      try { payload = JSON.parse(response.request().postData() || '{}'); } catch {}
      state.network.push({
        event: 'response',
        status: response.status(),
        intent: payload.intent || '',
        op: payload.params?.op || '',
        model: payload.params?.model || '',
      });
      state.network = state.network.slice(-30);
      if (payload.intent === 'ui.contract.v2') {
        state.pendingContractDiagnostics.push(response.json().then((body) => {
          const envelope = body?.result && typeof body.result === 'object'
            ? body.result
            : body?.data && typeof body.data === 'object'
              ? body.data
              : body || {};
          const error = body?.error || envelope?.error || {};
          const meta = body?.meta || envelope?.meta || {};
          const params = payload.params || {};
          state.contractDiagnostics.push({
            http_status: response.status(),
            intent: payload.intent,
            op: String(params.op || ''),
            model: String(params.model || envelope?.model || ''),
            view_type: String(params.view_type || envelope?.view_type || ''),
            record_id: Number(params.record_id || params.recordId || params.res_id || 0) || 0,
            action_id: Number(params.action_id || 0) || 0,
            menu_id: Number(params.menu_id || 0) || 0,
            envelope_ok: typeof body?.ok === 'boolean' ? body.ok : null,
            contract_version: String(envelope?.contract_version || envelope?.meta?.contract_version || ''),
            trace_id: String(meta.trace_id || envelope?.meta?.trace_id || ''),
            error_code: String(error.code || error.reason_code || '').slice(0, 96),
            error_message: String(error.message || '').slice(0, 500),
          });
          state.contractDiagnostics = state.contractDiagnostics.slice(-20);
          const serialized = JSON.stringify(body);
          state.contractBodies.push({
            request: {
              intent: payload.intent,
              op: String(params.op || ''),
              model: String(params.model || ''),
              view_type: String(params.view_type || ''),
              record_id: Number(params.record_id || params.recordId || params.res_id || 0) || 0,
              action_id: Number(params.action_id || 0) || 0,
              menu_id: Number(params.menu_id || 0) || 0,
            },
            http_status: response.status(),
            sha256: crypto.createHash('sha256').update(serialized).digest('hex'),
            body,
          });
          state.contractBodies = state.contractBodies.slice(-5);
        }).catch(() => {}));
      }
    }
    if (response.status() < 400 || !response.url().includes('/api/v1/')) return;
    let requestPayload = {};
    try { requestPayload = JSON.parse(response.request().postData() || '{}'); } catch {}
    const row = {
      status: response.status(),
      url: response.url(),
      intent: requestPayload.intent || '',
      op: requestPayload.params?.op || '',
      model: requestPayload.params?.model || '',
      res_id: Number(requestPayload.params?.record_id || requestPayload.params?.res_id || 0) || 0,
      action_id: Number(requestPayload.params?.action_id || 0) || 0,
      source_type: requestPayload.params?.source_type || '',
      scene_key: requestPayload.params?.scene_key || '',
    };
    // Keep only bounded machine diagnostics, never business payloads or messages.
    state.pendingHttpDetails.push(response.json().then((body) => {
      const reason = body?.error?.reason_code;
      if (typeof reason === 'string' && /^[A-Z0-9_]{1,96}$/.test(reason)) row.reason_code = reason;
    }).catch(() => {}));
    const intent = row.intent;
    if (
      response.status() === 403
      && intent === 'ui.contract.v2'
      && (state.pendingExpectedForbiddenResponses > 0 || state.expectForbidden)
    ) {
      if (state.pendingExpectedForbiddenResponses > 0) state.pendingExpectedForbiddenResponses -= 1;
      state.expectedHttp.push(row);
      const consoleIndex = state.console.findIndex((line) => /Failed to load resource/i.test(line));
      if (consoleIndex >= 0) state.expectedConsole.push(...state.console.splice(consoleIndex, 1));
      else state.expectedConsoleAllowance += 1;
      return;
    }
    state.http.push(row);
  });
  return state;
}
function assertRuntimeClean(state, label, allowed = []) {
  check(!state.console.length, `${label}: console=${state.console.join(' | ')} http=${JSON.stringify(state.http)}`);
  check(!state.pageerror.length, `${label}: pageerror=${state.pageerror.join(' | ')}`);
  const bad = state.http.filter((row) => !allowed.includes(row.status));
  check(!bad.length, `${label}: http=${JSON.stringify(bad)}`);
}
function resetRuntime(state) {
  state.console.length = 0; state.pageerror.length = 0; state.unhandled.length = 0; state.http.length = 0;
}
async function relationCandidateCountAfterQuiet(page, state, model, quietMs = 300, timeoutMs = 3000) {
  let count = Number(state.relationCandidateCounts[model] || 0);
  let stableSince = Date.now();
  const deadline = stableSince + timeoutMs;
  while (Date.now() < deadline) {
    await page.waitForTimeout(50);
    const current = Number(state.relationCandidateCounts[model] || 0);
    if (current !== count) {
      count = current;
      stableSince = Date.now();
    }
    if (Date.now() - stableSince >= quietMs) return count;
  }
  throw new Error(`relation candidate requests did not become quiet model=${model} timeout_ms=${timeoutMs}`);
}
async function gotoLogin(page) {
  try {
    await page.goto(`${BASE_URL}/login`, { waitUntil: 'domcontentloaded', timeout: 45000 });
  } catch (error) {
    if (!new URL(page.url()).pathname.includes('/login')) throw error;
  }
  await page.waitForURL((url) => url.pathname.includes('/login'), { timeout: 45000 });
  await page.locator('#login-username, input[autocomplete="username"]').first().waitFor({ state: 'visible', timeout: 45000 });
}
async function login(page, user, keyboard = false, preserveCurrentLoginRoute = false) {
  authenticatedIntents.delete(page);
  if (!preserveCurrentLoginRoute) await gotoLogin(page);
  const username = page.locator('#login-username, input[autocomplete="username"]').first();
  const password = page.locator('#login-password, input[autocomplete="current-password"]').first();
  await username.fill(user);
  await password.fill(PASSWORD);
  const inputs = page.locator('input');
  if (await inputs.count() > 2 && await inputs.nth(2).isEnabled()) await inputs.nth(2).fill(DB_NAME);
  authenticatedIntents.set(page, await authenticateBrowserProbe(page, user, () => keyboard
    ? password.press('Enter') : page.getByRole('button', { name: /^登录$/ }).click()));
  await page.waitForURL((url) => !url.pathname.includes('/login'), { timeout: 45000 });
  await page.locator('.layout-shell').waitFor({ timeout: 45000 });
}
async function logout(page) {
  authenticatedIntents.delete(page);
  const logoutButton = page.getByRole('button', { name: '退出登录' });
  if (!(await logoutButton.isVisible().catch(() => false))) {
    const menuButton = page.getByRole('button', { name: '菜单', exact: true });
    if (await menuButton.isVisible().catch(() => false)) await menuButton.click();
  }
  await logoutButton.click();
  await page.waitForURL((url) => url.pathname.includes('/login'), { timeout: 30000 });
}
async function waitBusiness(page) {
  await page.locator('.financial-workspace, .product-work, .sc-product-main-surface, .sc-state-panel').first().waitFor({ timeout: 45000 });
}
async function open(page, route) {
  await page.goto(`${BASE_URL}${route}`, { waitUntil: 'domcontentloaded', timeout: 45000 });
  await waitBusiness(page);
}
async function selectCompany(page, label) {
  const expectedCompanyId = Number(label === 'FE Company A' ? TARGETS.companies?.a : label === 'FE Company B' ? TARGETS.companies?.b : 0);
  check(expectedCompanyId > 0, `missing governed company identity for ${label}`);
  const contextIndicator = page.locator('[data-semantic-component="WorkspaceContextIndicator"]:visible');
  await contextIndicator.waitFor({ state: 'visible', timeout: 30000 });
  check(await contextIndicator.count() === 1, 'workspace context indicator identity is not unique');
  const companyTrigger = contextIndicator.getByRole('button', { name: /^切换公司：/ });
  await companyTrigger.waitFor({ state: 'visible', timeout: 30000 });
  check(await companyTrigger.count() === 1, 'company switch trigger identity is not unique');
  await companyTrigger.click();
  const companyPanel = page.locator('.workspace-scope-panel').filter({
    has: page.getByRole('heading', { name: '公司空间', exact: true }),
  });
  await companyPanel.waitFor({ state: 'visible', timeout: 30000 });
  const companyOption = companyPanel.locator('.workspace-scope-options > button').filter({ hasText: label }).first();
  await companyOption.waitFor({ state: 'visible', timeout: 30000 });
  if (await companyOption.getAttribute('aria-current') === 'true') {
    await companyOption.click();
    return false;
  }
  const initialized = page.waitForResponse((response) => {
    if (!response.url().includes('/api/v1/intent')) return false;
    try {
      const body = JSON.parse(response.request().postData() || '{}');
      const requestCompanyId = Number(body.context?.company_id || body.params?.context?.company_id || body.params?.company_id || 0);
      return body.intent === 'system.init' && requestCompanyId === expectedCompanyId;
    } catch { return false; }
  }, { timeout: 45000 });
  await companyOption.click();
  const initializedResponse = await initialized;
  check(initializedResponse.ok(), `company switch system.init failed: HTTP ${initializedResponse.status()}`);
  try {
    await companyPanel.waitFor({ state: 'hidden', timeout: 45000 });
  } catch (error) {
    const requestBody = await Promise.resolve().then(
      () => initializedResponse.request().postDataJSON(),
    ).catch(() => ({}));
    const responseBody = await initializedResponse.json().catch(() => ({}));
    const responseError = responseBody?.error || responseBody?.data?.error || responseBody?.result?.error || null;
    const statePanels = await page.locator('.sc-state-panel:visible').allInnerTexts()
      .then((rows) => rows.map((row) => row.trim().slice(0, 600)))
      .catch(() => []);
    const companyTriggerLabels = await page.locator(
      '[data-semantic-component="WorkspaceContextIndicator"] button',
    ).evaluateAll((nodes) => nodes.map(
      (node) => node.getAttribute('aria-label') || node.textContent?.trim() || '',
    )).catch(() => []);
    const diagnostic = {
      url: page.url(),
      statePanels,
      companyTriggerLabels,
    };
    throw new Error(`${error instanceof Error ? error.message : String(error)} diagnostic=${JSON.stringify({
      target_company: label,
      request: {
        intent: requestBody?.intent || '',
        company_id: Number(
          requestBody?.context?.company_id
          || requestBody?.params?.context?.company_id
          || requestBody?.params?.company_id
          || 0,
        ),
        operation_strategy: String(
          requestBody?.context?.operation_strategy
          || requestBody?.params?.context?.operation_strategy
          || requestBody?.params?.operation_strategy
          || '',
        ),
        keys: Object.keys(requestBody || {}).sort(),
      },
      response: {
        status: initializedResponse.status(),
        keys: Object.keys(responseBody || {}).sort(),
        success: responseBody?.success ?? null,
        code: responseError?.code || responseError?.reason_code || '',
        message: responseError?.message || responseError?.reason || '',
      },
      ...diagnostic,
    })}`);
  }
  await contextIndicator.getByRole('button', { name: `切换公司：${label}`, exact: true }).waitFor({ state: 'visible', timeout: 45000 });
  return true;
}
async function navigateSpa(page, route, readySelector = '.sc-product-main-surface, .financial-workspace, .product-work, .sc-state-panel') {
  await page.evaluate((target) => {
    window.history.pushState({}, '', target);
    window.dispatchEvent(new PopStateEvent('popstate'));
  }, route);
  const target = new URL(route, BASE_URL);
  await page.waitForURL((url) => (
    url.pathname === target.pathname
    && [...target.searchParams.entries()].every(([key, value]) => url.searchParams.get(key) === value)
  ), { timeout: 45000 });
  // The route's stable UI is authoritative: some surfaces issue api.data while
  // others use a product intent or satisfy metadata from the initialized store.
  // Waiting for one guessed intent turns a valid navigation into a false timeout.
  await page.waitForTimeout(50);
  try {
    await page.locator(readySelector).first().waitFor({ state: 'visible', timeout: 45000 });
  } catch (error) {
    const runtime = runtimeByPage.get(page);
    await Promise.allSettled(runtime?.pendingContractDiagnostics || []);
    if (runtime?.contractBodies?.length) {
      fs.writeFileSync(path.join(OUT, 'failure-contract.json'), `${JSON.stringify({
        schema_version: 'frontend-failed-contract/v1',
        git_sha: process.env.GIT_SHA || '',
        source: 'synthetic_acceptance_fixture',
        contracts: runtime.contractBodies,
      }, null, 2)}\n`);
    }
    const diagnostic = await page.evaluate(() => ({
      url: window.location.href,
      title: document.title,
      bodyText: document.body.innerText.slice(0, 1200),
      statePanels: Array.from(document.querySelectorAll('.sc-state-panel')).map((node) => node.textContent?.trim().slice(0, 400) || ''),
      workspaces: Array.from(document.querySelectorAll('[data-workspace-kind]')).map((node) => node.getAttribute('data-workspace-kind')),
      productPages: Array.from(document.querySelectorAll('[data-product-page-mode]')).map((node) => ({
        mode: node.getAttribute('data-product-page-mode'),
        state: node.getAttribute('data-collection-state') || node.getAttribute('data-state'),
        form_model: node.getAttribute('data-form-model'),
        form_record: node.getAttribute('data-form-record'),
        action_id: node.getAttribute('data-form-action-id'),
        menu_id: node.getAttribute('data-form-menu-id'),
      })),
    })).catch(() => ({ url: page.url() }));
    throw new Error(`${error instanceof Error ? error.message : String(error)} diagnostic=${JSON.stringify({
      ...diagnostic,
      console: runtime?.console || [],
      pageerror: runtime?.pageerror || [],
      http: runtime?.http || [],
      network: runtime?.network || [],
      contractDiagnostics: runtime?.contractDiagnostics || [],
    })}`);
  }
  await page.waitForTimeout(50);
}
async function returnPaymentCreateToList(page, target, label) {
  // Reset the sample through the form's real exit action. Raw history mutation
  // changes the URL before the router's unsaved guard has accepted navigation.
  const form = page.locator(
    '[data-product-page-mode="form"][data-form-model="payment.request"][data-form-record="new"]'
    + `[data-form-action-id="${target.action_id}"]:visible`,
  );
  check(await form.count() === 1, `${label}: payment create form identity is not unique`);
  const back = form.locator('[data-form-secondary-action="return-list"]:visible');
  check(await back.count() === 1, `${label}: form return action identity is not unique`);
  await back.click();
  const list = page.locator(READY_ACTION_LIST_SELECTOR).first();
  const confirmation = page.locator('[data-dialog-purpose="intent-confirmation"][data-state="open"]:visible');
  await list.or(confirmation).first().waitFor({ state: 'visible', timeout: 45000 });
  let discarded = false;
  if (await confirmation.isVisible()) {
    check(await confirmation.count() === 1, `${label}: leave confirmation identity is not unique`);
    check((await confirmation.innerText()).includes('当前修改尚未保存'), `${label}: unexpected confirmation while leaving create`);
    await confirmation.getByRole('button', { name: '确认离开页面', exact: true }).click();
    await confirmation.waitFor({ state: 'hidden', timeout: 15000 });
    discarded = true;
  }
  const expected = new URL(listRoute(target), BASE_URL);
  try {
    await page.waitForURL((url) => url.pathname === expected.pathname
      && [...expected.searchParams.entries()].every(([key, value]) => url.searchParams.get(key) === value),
    { timeout: 45000 });
  } catch (error) {
    const state = await page.evaluate(() => ({
      href: window.location.href,
      history: window.history.state,
      listStates: Array.from(document.querySelectorAll('[data-product-page-mode="list"]')).map((node) => ({
        state: node.getAttribute('data-collection-state'),
        actionId: node.getAttribute('data-form-action-id'),
        menuId: node.getAttribute('data-form-menu-id'),
      })),
    }));
    throw new Error(`${label}: list return identity mismatch expected=${expected.href} actual=${JSON.stringify(state)}`, {
      cause: error,
    });
  }
  await list.waitFor({ state: 'visible', timeout: 45000 });
  await form.waitFor({ state: 'hidden', timeout: 15000 });
  return { status: 'PASS', discarded_unsaved_form: discarded };
}
async function measureProjectIntake(browser, role, samples) {
  const scenarios = { project_intake_cold: [], project_intake_warm: [] };
  const intents = new Set(['ui.contract.v2', 'api.data', 'api.onchange']);
  for (let i = 0; i < samples; i += 1) {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'zh-CN' });
    try {
      const page = await context.newPage();
      const runtime = capture(page);
      const navigation = captureReleasedNavigation(page);
      await login(page, role);
      const target = await navigation.targetByMenuXmlid('smart_construction_core.menu_sc_project_initiation');
      const nav = page.locator('.nav-shell[data-navigation-state="ready"]:visible');
      const menu = nav.locator(`[data-navigation-menu-id="${target.menu_id}"][data-navigation-action-id="${target.action_id}"]:visible`);
      const form = page.locator('[data-semantic-component="ContractFormPage"]:visible');
      const readyForm = form.and(page.locator('[data-state="ok"]'));
      const name = readyForm.locator('[data-field-name="name"] input:not([readonly]):not([disabled]):visible').first();
      const submit = readyForm.getByRole('button', { name: '创建项目', exact: true });
      const landing = page.url();
      const documentStartedAt = await page.evaluate(() => performance.timeOrigin);
      for (const [scenario, cacheState] of [
        ['project_intake_cold', 'fresh_browser_context'],
        ['project_intake_warm', 'same_document_reopen'],
      ]) {
        await nav.getByRole('searchbox', { name: '搜索菜单', exact: true }).fill('新项目立项');
        await menu.waitFor({ state: 'visible', timeout: 45000 });
        const clickMark = `${scenario}-menu-click`;
        const frameReadyMark = `${scenario}-frame-ready`;
        await menu.evaluate((element, { clickMark, frameReadyMark }) => {
          const visible = (node) => {
            const bounds = node.getBoundingClientRect();
            return bounds.width > 0 && bounds.height > 0 && getComputedStyle(node).visibility === 'visible';
          };
          element.addEventListener('click', () => {
            performance.mark(clickMark);
            const deadline = performance.now() + 45000;
            const recordReadyFrame = (frameTime) => {
              const forms = document.querySelectorAll('[data-semantic-component="ContractFormPage"][data-state="ok"]');
              for (const form of forms) {
                if (!visible(form)) continue;
                const editableName = Array.from(form.querySelectorAll(
                  '[data-field-name="name"] input:not([readonly]):not([disabled])',
                )).some(visible);
                const create = Array.from(form.querySelectorAll('button')).some((button) =>
                  (button.getAttribute('aria-label') || button.textContent).trim() === '创建项目' && visible(button));
                if (editableName && create) {
                  performance.mark(frameReadyMark);
                  return;
                }
              }
              if (frameTime < deadline) requestAnimationFrame(recordReadyFrame);
            };
            requestAnimationFrame(recordReadyFrame);
          }, { capture: true, once: true });
        }, { clickMark, frameReadyMark });
        let readyTiming;
        const sample = await measureRuntimeSample(page, async () => {
          await menu.click();
          const confirmed = await measureShortVisibilityWait([name, submit], performance.now(), 45000);
          check(confirmed.status === 'visible', `project intake controls unavailable: ${confirmed.status}`);
          readyTiming = await page.evaluate((mark) => {
            const click = performance.getEntriesByName(mark, 'mark').at(-1);
            if (click) return {
              click: click.startTime,
              epoch: performance.timeOrigin + click.startTime,
              duration: Math.round(performance.now() - click.startTime),
            };
          }, clickMark);
          check(readyTiming, 'project intake menu click mark missing');
        }, { index: i + 1, role: 'project_manager', cache_state: cacheState }, intents);
        sample.click_to_ready_ms = readyTiming.duration;
        sample.click_to_frame_ready_ms = await page.evaluate(({ mark, start }) => {
          const frame = performance.getEntriesByName(mark, 'mark').at(-1);
          return frame ? Math.round(frame.startTime - start) : null;
        }, { mark: frameReadyMark, start: readyTiming.click });
        for (const request of sample.requests) {
          if (request.browser_started_epoch_ms === null || request.browser_started_epoch_ms === undefined) continue;
          const requestStart = Math.round(request.browser_started_epoch_ms - readyTiming.epoch);
          if (requestStart < 0 || requestStart > sample.click_to_ready_ms) continue;
          request.after_click_start_ms = requestStart;
          if (request.request_duration_ms !== null) {
            const requestEnd = Math.round(requestStart + request.request_duration_ms);
            if (requestEnd <= sample.click_to_ready_ms) request.after_click_end_ms = requestEnd;
          }
        }
        const pagePath = entryRelativePath(new URL(page.url()).pathname);
        check(pagePath === `/p/${encodeURIComponent(target.scene_key)}`, `project intake reached unexpected Scene: ${pagePath}`);
        sample.assets = await page.evaluate((start) => performance.getEntriesByType('resource')
          .filter(entry => entry.startTime >= start && /\/assets\/[^/]+\.(?:js|css)$/.test(new URL(entry.name).pathname))
          .map(entry => ({
            name: new URL(entry.name).pathname.split('/').pop(),
            started_ms: Math.round(entry.startTime - start),
            response_end_ms: Math.round(entry.responseEnd - start),
            transferred_bytes: entry.transferSize,
            encoded_bytes: entry.encodedBodySize,
            decoded_bytes: entry.decodedBodySize,
          })), readyTiming.click);
        scenarios[scenario].push(sample);
        if (scenario === 'project_intake_cold') {
          const contractReads = sample.requests.filter(row => row.intent === 'ui.contract.v2');
          check(contractReads.length === 1 && contractReads[0].status === 200,
            'cold project intake must use one successful Scene contract read');
          await page.goBack({ waitUntil: 'commit', timeout: 45000 });
          await page.waitForURL(landing);
          await form.waitFor({ state: 'hidden', timeout: 45000 });
          check(await page.evaluate(() => performance.timeOrigin) === documentStartedAt, 'project intake reopened in a new document');
        }
      }
      assertRuntimeClean(runtime, 'project intake first load');
    } finally {
      await context.close();
    }
  }
  return scenarios;
}

async function openMyWorkFromRoleHome(page) {
  const roleHome = page.locator('[data-role-home]');
  await roleHome.waitFor({ state: 'visible', timeout: 45000 });
  const allItems = roleHome.getByRole('button', { name: '查看全部', exact: true });
  await allItems.waitFor({ state: 'visible', timeout: 45000 });
  await allItems.click();
  await page.waitForURL((url) => url.pathname === MY_WORK_FINAL_PATH, { timeout: 45000 });
  check(new URL(page.url()).pathname === MY_WORK_FINAL_PATH, `My Work left its final route: ${page.url()}`);
  await page.locator('.product-work').waitFor({ state: 'visible', timeout: 45000 });
}
async function returnToMyWorkInRetainedDocument(page) {
  if (new URL(page.url()).pathname !== MY_WORK_FINAL_PATH) {
    await page.goBack({ waitUntil: 'domcontentloaded', timeout: 45000 });
  }
  await page.waitForURL((url) => url.pathname === MY_WORK_FINAL_PATH, { timeout: 45000 });
  check(new URL(page.url()).pathname === MY_WORK_FINAL_PATH, `retained document returned to the wrong My Work route: ${page.url()}`);
  await page.locator('.product-work').waitFor({ state: 'visible', timeout: 45000 });
}
async function assertNoOverflow(page, label) {
  const size = await page.evaluate(() => ({ scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth }));
  check(size.scroll <= size.client + 1, `${label}: overflow ${size.scroll}/${size.client}`);
}
async function axe(page, label) {
  const result = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
  const blocking = result.violations.filter((item) => ['critical', 'serious'].includes(item.impact));
  return { label, violations: result.violations.map((item) => ({
    id: item.id,
    impact: item.impact,
    node_count: item.nodes.length,
    help: item.help,
    nodes: item.nodes.map((node) => ({ target: node.target, html: node.html, failure_summary: node.failureSummary })),
  })), blocking: blocking.length };
}
function fulfillError(route, status, code, message) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify({ error: { message, reason_code: code, retryable: true } }) });
}
async function interceptNextBusiness(page, handler, expectedTarget) {
  let used = false;
  const callback = async (route) => {
    let payload = {};
    try { payload = JSON.parse(route.request().postData() || '{}'); } catch {}
    const intent = payload.intent || '';
    const params = payload.params || {};
    const ids = Array.isArray(params.ids) ? params.ids.map(Number) : [];
    const isTargetRead = intent === 'api.data' && params.op === 'read'
      && params.model === expectedTarget.model && ids.includes(Number(expectedTarget.record_id));
    const isTargetActionContract = intent === 'ui.contract.v2' && params.op === 'action_open'
      && Number(params.action_id || 0) === Number(expectedTarget.action_id)
      && Number(params.record_id || 0) === Number(expectedTarget.record_id);
    const isTargetModelContract = intent === 'ui.contract.v2' && params.op === 'model'
      && params.model === expectedTarget.model
      && Number(params.record_id || 0) === Number(expectedTarget.record_id);
    const isTargetSceneContract = intent === 'ui.contract.v2'
      && params.source_type === 'scene_contract'
      && String(params.scene_key || '').trim() === String(expectedTarget.scene_key || '').trim()
      && Number(params.record_id || 0) === Number(expectedTarget.record_id);
    const isTargetContract = isTargetActionContract || isTargetModelContract || isTargetSceneContract;
    if (isTargetRead || isTargetContract) {
      if (!used) console.log(`[delivery-hardening] injecting ${intent}:${params.op}:${params.model || ''}:${params.record_id || ids.join(',')}`);
      used = true;
      await handler(route, intent);
      return;
    }
    await route.continue();
  };
  await page.route('**/api/v1/intent**', callback);
  return async () => page.unroute('**/api/v1/intent**', callback);
}

async function verifyPaymentRouteRecovery(page, runtime, errorRecovery) {
  // J09: network, conflict and expired-session recovery use the real current request.
  let remove = await interceptNextBusiness(page, (route) => route.abort('failed'), TARGETS.payment_request);
  const payment = TARGETS.payment_request;
  const reopen = () => page.goto(`${BASE_URL}${recordRoute(payment)}`, { waitUntil: 'domcontentloaded', timeout: 45000 });
  const readyPayment = () => page.locator(readyRecordSelector(payment)).waitFor({ timeout: 45000 });
  await reopen();
  const network = await declaredErrorSurface(page, 0);
  check(!(await network.surface.getByText('Failed to fetch', { exact: true }).count()), 'J09 exposed raw network error');
  await remove();
  await network.action.click();
  await readyPayment();
  errorRecovery.network_retry = 'PASS';

  remove = await interceptNextBusiness(page, (route) => fulfillError(route, 409, 'CONFLICT', 'stale write conflict'), TARGETS.payment_request);
  await page.reload({ waitUntil: 'domcontentloaded' });
  const conflict = await declaredErrorSurface(page, 409);
  await remove();
  await conflict.action.click();
  await readyPayment();
  errorRecovery.conflict_refresh = 'PASS';

  const expiredReturnUrl = page.url();
  const expiredReturnPath = `${entryRelativePath(new URL(expiredReturnUrl).pathname)}${new URL(expiredReturnUrl).search}${new URL(expiredReturnUrl).hash}`;
  const publicLoginResponse = page.waitForResponse(response => response.url().includes('/api/v1/auth/page-contracts') && response.status() === 200, { timeout: 45000 });
  remove = await interceptNextBusiness(page, (route) => fulfillError(route, 401, 'SESSION_EXPIRED', 'expired'), TARGETS.payment_request);
  await page.reload({ waitUntil: 'domcontentloaded' });
  await page.waitForURL(/\/login\?reason=session_expired/, { timeout: 30000 });
  check(
    !page.url().includes('redirect=') && new URL(page.url()).pathname === entryScopedPath('/login'),
    `expired session retained sensitive route or left entry namespace actual=${page.url()} expected=${entryScopedPath('/login')}`,
  );
  const publicLoginDeclaration = await (await publicLoginResponse).json();
  const expiredNotice = publicLoginDeclaration?.data?.pages?.login?.texts?.session_expired_notice;
  check(typeof expiredNotice === 'string' && expiredNotice.trim(), 'CONTRACT_GAP: public login session_expired_notice');
  await page.locator('[data-session-expired-notice]').waitFor({ state: 'visible', timeout: 30000 });
  check(
    await page.locator('[data-session-expired-notice]').textContent() === expiredNotice,
    'expired session explanation must be visible exactly once',
  );
  const retainedReturnPath = await page.evaluate(() => window.sessionStorage.getItem('sc.session_expired.return_path.v1'));
  check(retainedReturnPath === expiredReturnPath, `expired session return path mismatch actual=${retainedReturnPath} expected=${expiredReturnPath}`);
  await remove();
  await login(page, FINANCE_LOGIN, false, true);
  check(page.url() === expiredReturnUrl, `expired session did not restore the authorized page actual=${page.url()} expected=${expiredReturnUrl}`);
  check(
    await page.evaluate(() => window.sessionStorage.getItem('sc.session_expired.return_path.v1')) === null,
    'expired session return path was not cleared after successful login',
  );
  await readyPayment();
  errorRecovery.session_expired = 'PASS';
  await page.waitForTimeout(300);
  check(!runtime.pageerror.length, `J09 pageerror=${runtime.pageerror.join(' | ')}`);
  check(runtime.console.every((line) => /Failed to load resource/i.test(line)), `J09 unexpected console=${runtime.console.join(' | ')}`);
  check(runtime.http.every((row) => [401, 409].includes(row.status)), `J09 unexpected HTTP=${JSON.stringify(runtime.http)}`);
  errorRecovery.expected_injected_browser_errors = { console: runtime.console.length, http: runtime.http.length };
}

async function verifyAssignedPaymentDetail(page) {
  const target = TARGETS.payment_approval;
  check(target?.review_id > 0 && target.reviewer_login, 'missing assigned payment-review fixture');
  await login(page, target.reviewer_login);
  const myWork = await releasedNavigationTargetFor(page, 'smart_construction_core.menu_sc_my_work');
  check(myWork?.scene_key === 'my_work.workspace' && myWork.route, 'assigned reviewer has no published My Work scene');
  const myWorkUrl = new URL(myWork.route, BASE_URL);
  check(myWorkUrl.origin === new URL(BASE_URL).origin && myWorkUrl.pathname === MY_WORK_FINAL_PATH,
    'assigned reviewer My Work route differs from the published workspace');
  await page.goto(myWorkUrl.href, { waitUntil: 'domcontentloaded', timeout: 45000 });
  await page.locator('.product-work').waitFor({ state: 'visible', timeout: 45000 });
  await page.locator('.count-card[data-section-key="todo"]').click();
  const card = page.locator('.work-section[data-section-key="todo"] .work-card'
    + `[data-work-item-key="${target.model}:${target.record_id}"]`);
  await card.waitFor({ state: 'visible', timeout: 45000 });
  check(await card.count() === 1, 'assigned payment appears more than once in My Work');

  const [response] = await Promise.all([
    waitForRecordContractResponse(page, target),
    card.getByRole('button', { name: '打开详情', exact: true }).click(),
  ]);
  check(response.ok(), `assigned payment form returned HTTP ${response.status()}`);
  const request = JSON.parse(response.request().postData() || '{}');
  const origin = request.params?.work_item_origin;
  check(origin?.source === 'tier.review' && origin?.id === target.review_id,
    'assigned detail dropped the independent approval origin');
  await page.locator(readyRecordSelector(target)).waitFor({ state: 'visible', timeout: 45000 });
  const url = new URL(page.url());
  check(url.pathname === new URL(recordRoute(target), BASE_URL).pathname
    && url.searchParams.get('record_id') === String(target.record_id), 'assigned approval opened the wrong payment');
  const approve = page.getByRole('button', { name: /^(审批|审批通过)$/ });
  await approve.waitFor({ state: 'visible', timeout: 15000 });
  check(await approve.count() === 1, 'assigned payment must expose one allowed approval action');
  if (!EXECUTE_PAYMENT_APPROVAL) return;

  const decisionResponse = page.waitForResponse((result) => {
    if (!result.url().includes('/api/v1/intent')) return false;
    try {
      const body = result.request().postDataJSON();
      return body?.intent === 'execute_button' && body.params?.model === target.model
        && Number(body.params?.res_id) === target.record_id && body.params?.button?.name === 'action_approval_decision';
    } catch {
      return false;
    }
  }, { timeout: 45000 });
  await approve.click();
  const dialog = page.getByRole('dialog');
  if (await dialog.count()) {
    await dialog.getByRole('button', { name: /^(确认审批|确认审批通过|确认)$/ }).click();
  }
  const decision = await decisionResponse;
  const actionOrigin = decision.request().postDataJSON().meta?.work_item_origin;
  check(actionOrigin?.source === origin.source && actionOrigin.id === origin.id,
    'approval action did not use the same origin as the payment detail');
  successfulIntentData(decision.status(), await decision.json(), 'assigned payment approval');
  const read = await intentRequestFromPage(page, 'api.data', {
    op: 'list', model: 'tier.review', fields: ['id', 'status', 'done_by'],
    domain: [['id', '=', target.review_id], ['model', '=', target.model], ['res_id', '=', target.record_id]], limit: 1,
  });
  const review = successfulIntentData(read.status, read.body, 'read back the payment approval').records?.[0];
  check(target.reviewer_id > 0 && review?.id === target.review_id && review.status === 'approved'
    && review.done_by?.[0] === target.reviewer_id, 'the assigned reviewer was not recorded as the approver');
}

async function verifyNarrowWorkKeyboard(page, journeyIdentity) {
  // J10: narrow-screen keyboard path and native dialog focus containment/restore.
  await page.setViewportSize({ width: 390, height: 844 });
  await login(page, FINANCE_LOGIN, true);
  await page.getByRole('button', { name: '我的工作', exact: true }).focus();
  await page.keyboard.press('Enter');
  await page.locator('.product-work').waitFor({ timeout: 45000 });
  await page.locator('.count-card[data-section-key="todo"]').press('Enter');
  const journeyTarget = TARGETS.journey_request;
  const card = page.locator('.work-section[data-section-key="todo"] .work-card'
    + `[data-work-item-key="${journeyTarget.model}:${journeyTarget.record_id}"]`
    + `[data-record-id="${journeyTarget.record_id}"]`);
  await card.waitFor({ state: 'visible', timeout: 45000 });
  check(await card.count() === 1, 'J10 My Work record card identity is not unique');
  const cardButton = card.getByRole('button', { name: '打开详情', exact: true });
  await cardButton.focus();
  check(await cardButton.evaluate((node) => node === document.activeElement), 'J10 detail button did not receive focus');
  const expectedJourneyUrl = new URL(recordRoute(journeyTarget), BASE_URL);
  const [submitContractResponse] = await Promise.all([
    waitForRecordContractResponse(page, journeyTarget),
    page.waitForURL((url) => url.pathname === expectedJourneyUrl.pathname
      && url.searchParams.get('record_id') === String(journeyTarget.record_id), { timeout: 45000 }),
    page.keyboard.press('Enter'),
  ]);
  await page.locator(readyRecordSelector(journeyTarget)).waitFor({ state: 'visible', timeout: 45000 });
  const detailIdentity = page.locator(`.layout-shell[data-page-identity-title="${journeyIdentity}"]`).first();
  await detailIdentity.waitFor({ timeout: 45000 });
  check((await page.title()).startsWith(`${journeyIdentity} - `), 'detail document title did not use the concise stable record identity');
  const submitEvidence = normalizedSubmitEvidence(submitContractResponse, 'J10');
  const submit = await canonicalSubmitAction(page, 'J10', submitEvidence);
  await submit.focus(); await submit.press('Enter');
  const dialog = page.getByRole('dialog');
  await dialog.waitFor({ timeout: 15000 });
  check(await dialog.getByRole('button', { name: '取消', exact: true }).evaluate((node) => node === document.activeElement), 'dialog safe initial focus missing');
  await page.keyboard.press('Tab'); await page.keyboard.press('Tab');
  check(await dialog.evaluate((node) => node.contains(document.activeElement)), 'dialog focus escaped');
  await page.keyboard.press('Escape');
  check(await submit.evaluate((node) => node === document.activeElement), 'dialog focus did not return');
  await assertNoOverflow(page, 'J10');
}

async function main() {
  for (const key of ['project', 'contract', 'settlement', 'payment_request', 'payment_execution', 'journey_request', 'work_settlement']) check(TARGETS[key]?.record_id > 0, `missing ${key}`);
  check(PERF_RUNS >= 5, `performance sample count must be >=5, got ${PERF_RUNS}`);
  const acceptanceLease = await acquireAcceptanceLease({ environment: acceptance,
    mode: NATIVE_PAYMENT_CREATE ? 'exclusive-write' : 'shared-read',
    owner: { tool: 'delivery-hardening', profile: acceptance.profile, source_sha: process.env.GIT_SHA || '' } });
  const journeyName = String(TARGETS.journey_request.display_name || '').trim();
  check(journeyName.length > 0, 'missing journey_request display_name');
  const journeyIdentity = String(TARGETS.journey_request.record_identity || '').trim();
  check(journeyIdentity.length > 0, 'missing journey_request record_identity');
  const browser = await launchChromium({ headless: true });
  const browserVersion = browser.version();
  const generatedAt = new Date().toISOString();
  const environment = {
    browser: browserVersion,
    viewport: { width: 1440, height: 900 },
    platform: `${os.platform()}-${os.arch()}`,
    cpu_count: os.cpus().length,
    memory_mb: Math.round(os.totalmem() / 1024 / 1024),
    database: DB_NAME,
    base_url: BASE_URL,
  };
  const report = {
    schema_version: 'frontend-delivery-hardening/v2',
    git_sha: process.env.GIT_SHA || '',
    generated_at: generatedAt,
    environment,
    database: DB_NAME,
    base_url: BASE_URL,
    pass: false,
    journeys: {},
    runtime: {},
    action_diagnostics: {},
  };
  const errorRecovery = {
    schema_version: 'frontend-error-recovery/v2',
    git_sha: process.env.GIT_SHA || '',
    generated_at: generatedAt,
    environment,
  };
  const accessibility = {
    schema_version: 'frontend-accessibility/v2',
    git_sha: process.env.GIT_SHA || '',
    generated_at: generatedAt,
    environment,
    engine: '@axe-core/playwright@4.10.2',
    ruleset: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'],
    scans: [],
    violations: 0,
    critical: 0,
    serious: 0,
    blocking: 0,
    result: 'NOT_RUN',
  };
  const responsive = {
    schema_version: 'frontend-responsive/v2',
    git_sha: process.env.GIT_SHA || '',
    generated_at: generatedAt,
    environment,
    viewports: [],
    pages: [],
    horizontal_overflow: 0,
  };
  const performanceReport = {
    schema_version: 'frontend-performance/v2',
    git_sha: process.env.GIT_SHA || '',
    generated_at: generatedAt,
    environment,
    warmup_runs_per_scenario: 1,
    warmup_runs: {},
    runs_per_scenario: PERF_RUNS,
    measurement: {
      attempt: PERF_ATTEMPT,
      maximum_attempts: PERF_MAX_ATTEMPTS,
      session_id: MEASUREMENT_SESSION_ID,
      protocol: 'frontend-performance-protocol/v1',
      readiness_protocol: 'playwright-bounded-visibility-payment-editable-v2',
      harness_sha256: performanceHarnessSha256(),
    },
    operation_phases: {
      login_to_interactive: [],
      company_switch: [],
    },
    scenarios: {},
    runtime_samples: { login_to_interactive: [], company_switch: [] },
    budgets: performanceBudgets.scenarios || {},
    budget_source: PERF_BUDGET_PATH,
    relative_regression_percent: null,
    result: 'NOT_RUN',
  };
  let context;
  try {
    if (SKIP_PERF) {
      const performancePath = path.join(OUT, 'performance.json');
      check(fs.existsSync(performancePath), 'isolated performance evidence is missing');
      const isolatedPerformance = JSON.parse(fs.readFileSync(performancePath, 'utf8'));
      check(isolatedPerformance.schema_version === 'frontend-performance/v2', 'isolated performance evidence schema mismatch');
      check(isolatedPerformance.git_sha === (process.env.GIT_SHA || ''), 'isolated performance evidence SHA mismatch');
      const releasePolicy = JSON.parse(fs.readFileSync('config/ci/frontend_release_gate_v1.json', 'utf8'));
      check(isolatedPerformance.result === 'PASS' || (
        isolatedPerformance.result === 'FAIL'
        && isolatedPerformance.decision?.qualification_basis === 'same_environment_control'
        && releasePolicy.performance_observation_reasons.includes(isolatedPerformance.decision?.reason)
      ), 'isolated performance evidence is incomplete');
      Object.assign(performanceReport, isolatedPerformance);
    }

    context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'zh-CN' });
    await installEvidenceSensitivityTracker(context);
    await context.tracing.start({ screenshots: true, snapshots: true, sources: false });
    let page = await context.newPage();
    let runtime = capture(page);
    const releasedNavigation = captureReleasedNavigation(page);
    await login(page, FINANCE_LOGIN);
    applyReleasedNavigationTarget(
      TARGETS,
      ['payment_request', 'journey_request'],
      await releasedNavigation.targetByMenuXmlid(TARGETS.payment_request.menu_xmlid),
    );
    if (PAYMENT_PHASE_DIAGNOSTIC) {
      const target = TARGETS.payment_request;
      await navigateSpa(page, listRoute(target), READY_ACTION_LIST_SELECTOR);
      const warmup = await openPaymentCreateFromList(page, target, 'phase_warmup', { boundedAmountWait: true });
      check(warmup.status === 'created', 'payment timing fixture must allow creation');
      const samples = [];
      for (let index = 0; index < PERF_RUNS; index += 1) {
        await returnPaymentCreateToList(page, target, `phase_reset_${index + 1}`);
        samples.push(await measurePaymentCreatePhases(page, target, `phase_${index + 1}`));
      }
      fs.writeFileSync(path.join(OUT, 'payment-create-phases.json'), `${JSON.stringify({
        git_sha: process.env.GIT_SHA || '', samples,
      }, null, 2)}\n`);
      console.log('[verify.frontend.payment_request.diagnostic] payment create timings captured');
      return;
    }
    if (NATIVE_PAYMENT_CREATE) {
      if (process.env.SC_ACCEPTANCE_NATIVE_PAYMENT_PILOT_OFF === '1') {
        await verifyPaymentCreatePilotOff(page, TARGETS.payment_request);
      } else {
        await verifyNativePaymentCreate(page, TARGETS.payment_request, TARGETS.native_payment_create);
      }
      return;
    }
    if (PAYMENT_REQUEST_DIAGNOSTIC) {
      await openMyWorkFromRoleHome(page);
      await navigateSpa(
        page,
        recordRoute(TARGETS.payment_request),
        readyRecordSelector(TARGETS.payment_request),
      );
      const keyboardPage = await context.newPage();
      try {
        await verifyNarrowWorkKeyboard(keyboardPage, journeyIdentity);
        console.log('[verify.frontend.payment_request.diagnostic] J10 PASS');
      } finally {
        await keyboardPage.close();
      }
      const approvalContext = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'zh-CN' });
      try {
        await verifyAssignedPaymentDetail(await approvalContext.newPage());
      } finally {
        await approvalContext.close();
      }
      fs.writeFileSync(
        path.join(OUT, 'payment-request-diagnostic.json'),
        `${JSON.stringify({
          schema_version: 'frontend-payment-request-diagnostic/v1',
          git_sha: process.env.GIT_SHA || '',
          result: 'PASS',
          journeys: {
            J10: 'PASS',
            payment_approval_detail: 'PASS',
            payment_approval_action: EXECUTE_PAYMENT_APPROVAL ? 'PASS' : 'NOT_RUN',
          },
          route: recordRoute(TARGETS.payment_request),
          action_id: TARGETS.payment_request.action_id,
          menu_id: TARGETS.payment_request.menu_id,
          record_id: TARGETS.payment_request.record_id,
        }, null, 2)}\n`,
      );
      console.log('[verify.frontend.payment_request.diagnostic] PASS');
      return;
    }

    if (process.env.DELIVERY_HARDENING_A11Y_PROBE === '1') {
      await open(page, listRoute(TARGETS.payment_request));
      const paymentCreate = await openPaymentCreateFromList(page, TARGETS.payment_request, 'a11y_payment_create');
      if (paymentCreate.status === 'created') {
        accessibility.scans.push(await axe(page, 'payment-form'));
      } else {
        accessibility.scans.push(await axe(page, 'payment-list-create-disabled'));
      }
      const removeProbe = await interceptNextBusiness(page, (route) => route.abort('failed'), TARGETS.payment_request);
      await page.goto(`${BASE_URL}${recordRoute(TARGETS.payment_request)}`, { waitUntil: 'domcontentloaded' });
      await declaredErrorSurface(page, 0);
      accessibility.scans.push(await axe(page, 'network-error'));
      await removeProbe();
      accessibility.blocking = accessibility.scans.reduce((sum, row) => sum + row.blocking, 0);
      accessibility.violations = accessibility.scans.reduce((sum, row) => sum + row.violations.length, 0);
      accessibility.critical = accessibility.scans.reduce((sum, row) => sum + row.violations.filter((item) => item.impact === 'critical').length, 0);
      accessibility.serious = accessibility.scans.reduce((sum, row) => sum + row.violations.filter((item) => item.impact === 'serious').length, 0);
      accessibility.result = accessibility.blocking === 0 ? 'PASS' : 'FAIL';
      fs.writeFileSync(path.join(OUT, 'accessibility-probe.json'), `${JSON.stringify(accessibility, null, 2)}\n`);
      console.log(`[verify.frontend.delivery_hardening.a11y_probe] findings=${accessibility.blocking}`);
      return;
    }

    if (!PERF_ONLY) {
    await verifyPaymentRouteRecovery(page, runtime, errorRecovery);
    report.journeys.J09 = 'PASS';
    await page.close();
    page = await context.newPage();
    runtime = capture(page);

    await verifyNarrowWorkKeyboard(page, journeyIdentity);
    report.journeys.J10 = 'PASS';

    // J11: force system.init response reordering; epoch must retain only final company B.
    await page.setViewportSize({ width: 1440, height: 900 });
    let initSequence = 0;
    const reorder = async (route) => {
      let intent = ''; try { intent = JSON.parse(route.request().postData() || '{}').intent || ''; } catch {}
      if (intent === 'system.init') {
        initSequence += 1;
        await new Promise((resolve) => setTimeout(resolve, initSequence === 1 ? 900 : initSequence === 2 ? 500 : 80));
      }
      await route.continue();
    };
    await page.route('**/api/v1/intent**', reorder);
    await selectCompany(page, 'FE Company B');
    check(new URL(page.url()).pathname === MY_WORK_FINAL_PATH, 'J11 must leave the company A payment form before reloading company B');
    await selectCompany(page, 'FE Company A');
    await selectCompany(page, 'FE Company B');
    await page.waitForTimeout(1800);
    const finalMyWorkResponse = page.waitForResponse((response) => {
      if (!response.url().includes('/api/v1/intent')) return false;
      try { return JSON.parse(response.request().postData() || '{}').intent === 'my.work.summary'; } catch { return false; }
    }, { timeout: 45000 });
    await page.goto(`${BASE_URL}/my-work`, { waitUntil: 'domcontentloaded' });
    const myWorkResponse = await finalMyWorkResponse;
    const myWorkRequest = JSON.parse(myWorkResponse.request().postData() || '{}');
    const myWorkEnvelope = await myWorkResponse.json();
    const myWorkData = myWorkEnvelope?.data?.data || myWorkEnvelope?.data || myWorkEnvelope?.result?.data || myWorkEnvelope?.result || {};
    const myWorkWorkspace = myWorkData?.product_workspace || {};
    const myWorkLabels = (Array.isArray(myWorkWorkspace.sections) ? myWorkWorkspace.sections : [])
      .flatMap((section) => Array.isArray(section?.items) ? section.items : [])
      .map((item) => String(item?.record?.label || ''))
      .filter(Boolean);
    report.action_diagnostics.final_company_my_work = {
      request_company_id: Number(myWorkRequest.context?.company_id || myWorkRequest.params?.context?.company_id || myWorkRequest.params?.company_id || 0),
      response_company_ids: Array.isArray(myWorkWorkspace.query_scope?.company_ids) ? myWorkWorkspace.query_scope.company_ids.map(Number) : [],
      item_labels: myWorkLabels,
    };
    console.log(`[frontend_delivery_hardening] FINAL_COMPANY_MY_WORK J11 ${JSON.stringify(report.action_diagnostics.final_company_my_work)}`);
    check(report.action_diagnostics.final_company_my_work.request_company_id === Number(TARGETS.companies.b), 'final My Work request did not use company B context');
    check(report.action_diagnostics.final_company_my_work.response_company_ids.includes(Number(TARGETS.companies.b)), 'final My Work response did not use company B scope');
    await page.locator('.product-work').waitFor({ timeout: 45000 });
    await page.locator('[data-semantic-component="WorkspaceContextIndicator"]:visible')
      .getByRole('button', { name: '切换公司：FE Company B', exact: true })
      .waitFor({ state: 'visible', timeout: 45000 });
    await page.locator('.count-card[data-section-key="initiated"]').click();
    const initiatedSection = page.locator('.work-section[data-section-key="initiated"]');
    await initiatedSection.waitFor({ timeout: 15000 });
    await initiatedSection.locator('.work-card').filter({ hasText: 'FE-C-PR-001' }).waitFor({ timeout: 45000 });
    check(await initiatedSection.locator('.work-card').filter({ hasText: journeyName }).count() === 0, 'stale company response polluted final B context');
    await page.unroute('**/api/v1/intent**', reorder);
    await logout(page); await login(page, PROJECT_MEMBER_LOGIN);
    await page.goto(`${BASE_URL}/my-work`); await page.locator('.product-work').waitFor({ timeout: 45000 });
    const memberText = await page.locator('body').innerText();
    check(!/FE-C-PR-001|FE-JOURNEY-PAYMENT|FE-DELIVERY-HARDENING|80\.00|100\.00/.test(memberText), 'finance data survived role switch');
    report.journeys.J11 = 'PASS';
    assertRuntimeClean(runtime, 'J10-J11');

    // Representative responsive and accessibility matrix. Existing role permissions are preserved.
    const surfaces = [
      { name: 'login', route: '/login', role: '' }, { name: 'home', route: '/', role: FINANCE_LOGIN }, { name: 'my-work', route: '/my-work', role: FINANCE_LOGIN },
      { name: 'project-list', route: listRoute(TARGETS.project), role: PROJECT_MANAGER_LOGIN }, { name: 'project-detail', route: recordRoute(TARGETS.project), role: PROJECT_MANAGER_LOGIN },
      { name: 'contract-list', route: listRoute(TARGETS.contract), role: CONTRACT_OPERATOR_LOGIN }, { name: 'contract-detail', route: recordRoute(TARGETS.contract), role: CONTRACT_OPERATOR_LOGIN },
      { name: 'settlement-list', route: listRoute(TARGETS.settlement), role: PROJECT_MANAGER_LOGIN }, { name: 'settlement-detail', route: recordRoute(TARGETS.settlement), role: PROJECT_MANAGER_LOGIN },
      { name: 'payment-list', route: listRoute(TARGETS.payment_request), role: FINANCE_LOGIN }, { name: 'payment-detail', route: recordRoute(TARGETS.payment_request), role: FINANCE_LOGIN },
      { name: 'payment-form', route: listRoute(TARGETS.payment_request), role: FINANCE_LOGIN, mode: 'form' },
      { name: 'execution-detail', route: recordRoute(TARGETS.payment_execution), role: FINANCE_LOGIN },
      { name: 'approval-dialog', route: recordRoute(TARGETS.journey_request), role: FINANCE_LOGIN, mode: 'dialog' },
      { name: 'denied', route: recordRoute(TARGETS.payment_request), role: PROJECT_MEMBER_LOGIN },
      { name: 'not-found', route: recordRoute({ ...TARGETS.payment_request, record_id: 999999 }), role: FINANCE_LOGIN },
      { name: 'network-error', route: recordRoute(TARGETS.payment_request), role: FINANCE_LOGIN, mode: 'network' },
    ];
    const noEagerCandidateSurfaces = new Set([
      'contract-detail', 'settlement-detail', 'payment-detail', 'payment-form', 'execution-detail',
    ]);
    for (const viewport of [{ width: 1440, height: 900 }, { width: 1280, height: 800 }, { width: 768, height: 1024 }, { width: 390, height: 844 }]) {
      responsive.viewports.push(viewport);
      await page.setViewportSize(viewport);
      await logout(page).catch(() => {});
      let currentRole = '';
      for (const surface of surfaces) {
        let removeFault = null;
        let faultSnapshot = null;
        const constructionContractCandidateCount = noEagerCandidateSurfaces.has(surface.name)
          ? await relationCandidateCountAfterQuiet(page, runtime, 'construction.contract')
          : Number(runtime.relationCandidateCounts['construction.contract'] || 0);
        if (!surface.role) {
          await gotoLogin(page);
          currentRole = '';
        } else {
          if (currentRole !== surface.role || page.url().includes('/login')) {
            if (currentRole) await logout(page).catch(() => {});
            await login(page, surface.role);
            currentRole = surface.role;
          }
          if (surface.name === 'denied') {
            faultSnapshot = { console: runtime.console.length, http: runtime.http.length, pageerror: runtime.pageerror.length };
            runtime.expectForbidden = true;
          }
          if (surface.name === 'not-found') {
            faultSnapshot = { console: runtime.console.length, http: runtime.http.length, pageerror: runtime.pageerror.length };
          }
          if (surface.mode === 'network') {
            faultSnapshot = { console: runtime.console.length, http: runtime.http.length, pageerror: runtime.pageerror.length };
            removeFault = await interceptNextBusiness(page, (route) => route.abort('failed'), TARGETS.payment_request);
          }
          await assertReleasedSurfaceTarget(page, surface.name, surface.role);
          const dialogContract = surface.mode === 'dialog'
            ? waitForRecordContractResponse(page, TARGETS.journey_request).then(response => normalizedSubmitEvidence(response, surface.name)) : null;
          const deniedContract = surface.name === 'denied'
            ? waitForRecordContractResponse(page, TARGETS.payment_request) : null;
          await page.goto(`${BASE_URL}${surface.route}`, { waitUntil: 'domcontentloaded', timeout: 45000 });
          if (surface.mode === 'form') {
            const createResult = await openPaymentCreateFromList(page, TARGETS.payment_request, `responsive_payment_create_${viewport.width}`);
            if (createResult.status === 'skipped_create_disabled') {
              responsive.pages.push({ name: surface.name, role: surface.role || 'anonymous', viewport, pass: true, createSkipped: true });
              continue;
            }
          } else if (surface.mode === 'dialog') {
            await page.locator(FORM_SURFACE_SELECTOR).waitFor({ timeout: 45000 });
            const submitAction = await canonicalSubmitAction(page, `${surface.name}-${viewport.width}`, dialogContract);
            await submitAction.click();
            await page.getByRole('dialog').waitFor({ timeout: 15000 });
          } else if (surface.mode === 'network') {
            await declaredErrorSurface(page, 0);
          } else if (surface.name === 'denied') {
            const response = await deniedContract;
            const body = await response.json().catch(() => ({}));
            const reason = String(body?.error?.reason_code || '');
            check(response.status() === 403,
              `denied payment Scene returned HTTP ${response.status()} reason=${/^[A-Z0-9_]{1,96}$/.test(reason) ? reason : 'unavailable'}`);
            await declaredErrorSurface(page, 403);
          } else {
            await waitForSurfaceReady(page, surface);
          }
        }
        await assertNoOverflow(page, `${surface.name}-${viewport.width}`);
        const shot = path.join(SCREENSHOTS, `${surface.name}-${viewport.width}x${viewport.height}.png`);
        const screenshot = await captureEvidenceScreenshot(page, { path: shot, fullPage: false });
        const visual = await assertMeaningfulScreenshot(page, screenshot, `${surface.name}-${viewport.width}x${viewport.height}`);
        responsive.pages.push({ name: surface.name, role: surface.role || 'anonymous', viewport, pass: true, screenshot: shot, visual });
        if (viewport.width === 1440) {
          const scan = await axe(page, surface.name);
          accessibility.scans.push(scan); accessibility.blocking += scan.blocking;
        }
        if (noEagerCandidateSurfaces.has(surface.name)) {
          await page.waitForTimeout(250);
          check(
            Number(runtime.relationCandidateCounts['construction.contract'] || 0) === constructionContractCandidateCount,
            `${surface.name}: surface eagerly enumerated construction.contract relation candidates`,
          );
        }
        if (surface.mode === 'dialog') await page.keyboard.press('Escape');
        if (surface.name === 'not-found' && faultSnapshot) {
          await page.waitForTimeout(250);
          await Promise.all(runtime.pendingHttpDetails.splice(0));
          const expectedConsole = runtime.console.slice(faultSnapshot.console);
          const expectedHttp = runtime.http.slice(faultSnapshot.http);
          check(expectedConsole.every((line) => /Failed to load resource/i.test(line)), `not-found surface unexpected console=${expectedConsole.join(' | ')}`);
          check(expectedHttp.length === 1 && isExpectedMissingRecordResponse(expectedHttp[0], { recordId: 999999, sceneKey: TARGETS.payment_request.scene_key }), `not-found surface unexpected HTTP=${JSON.stringify(expectedHttp)}`);
          await declaredErrorSurface(page, expectedHttp[0].status);
          check(runtime.pageerror.length === faultSnapshot.pageerror, 'not-found surface caused pageerror');
          runtime.expectedConsole.push(...expectedConsole);
          runtime.expectedHttp.push(...expectedHttp);
          runtime.console.length = faultSnapshot.console;
          runtime.http.length = faultSnapshot.http;
        }
        if (surface.name === 'denied' && faultSnapshot) {
          await page.waitForTimeout(250);
          runtime.expectForbidden = false;
          const expectedConsole = runtime.console.slice(faultSnapshot.console);
          const expectedHttp = runtime.http.slice(faultSnapshot.http);
          check(expectedConsole.every((line) => /Failed to load resource/i.test(line)), `denied surface unexpected console=${expectedConsole.join(' | ')}`);
          check(expectedHttp.every((row) => row.status === 403), `denied surface unexpected HTTP=${JSON.stringify(expectedHttp)}`);
          check(runtime.pageerror.length === faultSnapshot.pageerror, 'denied surface caused pageerror');
          runtime.console.length = faultSnapshot.console;
          runtime.http.length = faultSnapshot.http;
        }
        if (surface.name === 'not-found' || surface.name === 'denied') {
          const recovery = await declaredErrorSurface(page, surface.name === 'not-found' ? 404 : 403);
          check(recovery.expected.action.kind === 'route', 'scenario requires a declared safe route');
          await recovery.action.click();
          const expectedPath = entryScopedPath(recovery.expected.action.path);
          await page.waitForURL(url => url.pathname === expectedPath, { timeout: 45000 });
          check(await page.locator('[data-contract-gap]').count() === 0, 'safe return exposed a contract gap');
        }
        if (removeFault) {
          await removeFault();
          await (await declaredErrorSurface(page, 0)).action.click();
          await page.locator(FORM_SURFACE_SELECTOR).waitFor({ timeout: 45000 });
          const injectedConsole = runtime.console.slice(faultSnapshot.console);
          check(injectedConsole.every((line) => /Failed to load resource/i.test(line)), `responsive network unexpected console=${injectedConsole.join(' | ')}`);
          check(runtime.pageerror.length === faultSnapshot.pageerror, 'responsive network caused pageerror');
          runtime.console.length = faultSnapshot.console;
          runtime.http.length = faultSnapshot.http;
        }
      }
    }
    check(accessibility.blocking === 0, `accessibility blocking findings=${accessibility.blocking}`);
    }

    if (!SKIP_PERF) {
      // Performance is a release signal, so measure it in a fresh renderer
      // before the full release journey can contribute memory, listener, axe,
      // or responsive-layout pressure. The Make release entrypoint runs this
      // PERF_ONLY phase first, then consumes its SHA-bound evidence here.
      await page.close();
      page = await context.newPage();
      runtime = capture(page);

      // Five-run fixed-runtime measurements: login and true SPA navigation, without fixture mutation.
      const performanceRequests = [];
      page.on('request', (request) => {
        if (!request.url().includes('/api/v1/intent')) return;
        try {
          const payload = JSON.parse(request.postData() || '{}');
          performanceRequests.push(`${payload.intent || ''}:${payload.params?.op || ''}:${payload.params?.model || ''}`);
        } catch {}
      });
      await page.setViewportSize({ width: 1440, height: 900 });
      await logout(page).catch(() => {});
      await login(page, FINANCE_LOGIN);
      await logout(page);
      await login(page, FINANCE_LOGIN);
      const loginSamples = [];
      for (let i = 0; i < PERF_RUNS; i += 1) {
        await logout(page);
        const sample = await measureRuntimeSample(page, () => login(page, FINANCE_LOGIN),
          { index: i + 1, role: 'finance', cache_state: 'after_declared_warmup' });
        loginSamples.push(sample.total_ms);
        performanceReport.runtime_samples.login_to_interactive.push(sample);
        performanceReport.operation_phases.login_to_interactive.push(operationPhases(sample));
      }
      performanceReport.scenarios.login_to_interactive = stats(loginSamples);
      // The released expense settlement entry is published to the project manager
      // role; finance carries no released settlement action. Measure the settlement
      // detail in that owning role and fail closed when the route is not the
      // released navigation entry for it.
      let performanceRole = FINANCE_LOGIN;
      for (const [name, route, readySelector, role] of [
        ['my_work', '/my-work', '.product-work', FINANCE_LOGIN],
        ['payment_detail', recordRoute(TARGETS.payment_request), readyRecordSelector(TARGETS.payment_request), FINANCE_LOGIN],
        ['settlement_detail', recordRoute(TARGETS.settlement), readyRecordSelector(TARGETS.settlement), PROJECT_MANAGER_LOGIN],
        ['execution_detail', recordRoute(TARGETS.payment_execution), readyRecordSelector(TARGETS.payment_execution), FINANCE_LOGIN],
      ]) {
        if (role !== performanceRole) {
          await logout(page).catch(() => {});
          await login(page, role);
          performanceRole = role;
        }
        if (name === 'settlement_detail') {
          await assertReleasedTargetForRole(page, name, TARGETS.settlement, role);
        }
        const samples = [];
        const requestSamples = [];
        await page.goto(`${BASE_URL}/`, { waitUntil: 'domcontentloaded', timeout: 45000 });
        await page.waitForTimeout(2000);
        if (name === 'my_work') {
          await openMyWorkFromRoleHome(page);
        } else {
          await openMyWorkFromRoleHome(page);
          await navigateSpa(page, route, readySelector);
        }
        for (let i = 0; i < PERF_RUNS; i += 1) {
          if (name === 'my_work') {
            await page.goto(`${BASE_URL}/`, { waitUntil: 'domcontentloaded', timeout: 45000 });
            await page.waitForTimeout(2000);
            const requestOffset = performanceRequests.length;
            samples.push(await time(() => openMyWorkFromRoleHome(page)));
            requestSamples.push(performanceRequests.slice(requestOffset));
          } else {
            // The retained-detail assertion below is meaningful only while the
            // warmed SPA document is still alive. A full page reload would
            // correctly discard the in-memory contract cache and make the two
            // checks contradict each other.
            await returnToMyWorkInRetainedDocument(page);
            const requestOffset = performanceRequests.length;
            const cpuSession = i === 0 && process.env.DELIVERY_HARDENING_CPU_PROFILE === name
              ? await context.newCDPSession(page) : null;
            if (cpuSession) {
              await cpuSession.send('Profiler.enable');
              await cpuSession.send('Profiler.start');
            }
            try {
              samples.push(await time(() => navigateSpa(page, route, readySelector)));
            } finally {
              if (cpuSession) {
                const { profile } = await cpuSession.send('Profiler.stop');
                fs.writeFileSync(path.join(OUT, `${name}.cpuprofile`), JSON.stringify(profile));
                await cpuSession.detach();
              }
            }
            requestSamples.push(performanceRequests.slice(requestOffset));
          }
        }
        if (name.endsWith('_detail')) {
          const repeatedContractLoads = requestSamples.flat().filter((row) => row.startsWith('ui.contract.v2:'));
          check(
            repeatedContractLoads.length === 0,
            `${name}: warmed retained detail page reloaded its primary contract ${repeatedContractLoads.length} time(s)`,
          );
        }
        performanceReport.scenarios[name] = { ...stats(samples), request_samples: requestSamples };
      }
      const formSamples = [];
      const formInteractionSamples = [];
      const formOpenRequests = [];
      const formOpenRequestRows = new WeakMap();
      let captureFormOpenRequests = false;
      const onFormOpenRequest = (request) => {
        if (!captureFormOpenRequests || !request.url().includes('/api/v1/intent')) return;
        let payload = {};
        try {
          payload = JSON.parse(request.postData() || '{}');
        } catch {}
        const row = {
          intent: payload.intent || '',
          op: payload.params?.op || '',
          model: payload.params?.model || '',
          render_profile: payload.params?.render_profile || payload.params?.renderProfile || '',
          create_initialization: payload.params?.create_initialization === true,
          conditional: Boolean(request.headers()['if-none-match']),
          started_at: Date.now(),
        };
        formOpenRequestRows.set(request, row);
        formOpenRequests.push(row);
      };
      const onFormOpenResponse = (response) => {
        const row = formOpenRequestRows.get(response.request());
        if (!row || !captureFormOpenRequests) return;
        row.status = response.status();
        row.cache_control = response.headers()['cache-control'] || '';
        row.duration_ms = Date.now() - row.started_at;
      };
      page.on('request', onFormOpenRequest);
      page.on('response', onFormOpenResponse);
      captureFormOpenRequests = true;
      await navigateSpa(page, listRoute(TARGETS.payment_request), READY_ACTION_LIST_SELECTOR);
      const formWarmupOffset = formOpenRequests.length;
      const formWarmup = await openPaymentCreateFromList(page, TARGETS.payment_request, 'form_open_warmup', { boundedAmountWait: true });
      performanceReport.form_open_requests = {
        warmup: formOpenRequests.slice(formWarmupOffset),
        samples: [],
      };
      if (formWarmup.status === 'skipped_create_disabled') {
        performanceReport.skipped_scenarios = performanceReport.skipped_scenarios || {};
        performanceReport.skipped_scenarios.form_open = 'effective create capability is false';
      } else {
        performanceReport.form_open_resets = [];
        for (let i = 0; i < PERF_RUNS; i += 1) {
          performanceReport.form_open_resets.push(await returnPaymentCreateToList(
            page, TARGETS.payment_request, `form_open_reset_${i + 1}`,
          ));
          const requestOffset = formOpenRequests.length;
          const sample = await measurePaymentCreateInteraction(page, TARGETS.payment_request, `form_open_${i + 1}`);
          formSamples.push(sample.click_to_editable_ms);
          formInteractionSamples.push(sample);
          performanceReport.form_open_requests.samples.push(formOpenRequests.slice(requestOffset));
        }
        performanceReport.scenarios.form_open = stats(formSamples);
        performanceReport.form_open_interaction_samples = formInteractionSamples;
        performanceReport.form_open_automation_diagnostic = stats(formInteractionSamples.map(sample => sample.automation_total_ms));
      }
      if (formWarmup.status !== 'skipped_create_disabled') {
        performanceReport.form_open_resets.push(await returnPaymentCreateToList(
          page, TARGETS.payment_request, 'form_open_final_reset',
        ));
      }
      captureFormOpenRequests = false;
      page.off('request', onFormOpenRequest);
      page.off('response', onFormOpenResponse);
      const switchSamples = [];
      const companySwitchWarmupRuns = Number(performanceBudgets.company_switch_warmup_runs);
      check(
        Number.isInteger(companySwitchWarmupRuns) && companySwitchWarmupRuns >= PERF_RUNS,
        'governed company-switch warm-up count must be an integer no smaller than the measured sample count',
      );
      // system.init assembles the governed navigation and role projection. Give
      // both company scopes a governed bounded warm-up before measuring the
      // steady-state switch; samples still perform real alternating company
      // transitions and retain the unchanged absolute/relative budgets.
      let selectedCompanyLabel = '';
      for (let i = 0; i < companySwitchWarmupRuns; i += 1) {
        selectedCompanyLabel = i % 2 ? 'FE Company A' : 'FE Company B';
        await selectCompany(page, selectedCompanyLabel);
      }
      performanceReport.warmup_runs.company_switch = companySwitchWarmupRuns;
      for (let i = 0; i < PERF_RUNS; i += 1) {
        selectedCompanyLabel = selectedCompanyLabel === 'FE Company A' ? 'FE Company B' : 'FE Company A';
        const sample = await measureRuntimeSample(page, () => selectCompany(page, selectedCompanyLabel),
          { index: i + 1, role: 'finance', target_company: selectedCompanyLabel === 'FE Company A' ? 'a' : 'b',
            cache_state: 'after_declared_warmup' });
        switchSamples.push(sample.total_ms);
        performanceReport.runtime_samples.company_switch.push(sample);
        performanceReport.operation_phases.company_switch.push(operationPhases(sample));
      }
      performanceReport.scenarios.company_switch = stats(switchSamples);
      performanceReport.company_switch_directions = Object.fromEntries(['a', 'b'].map((direction) => [
        direction,
        stats(performanceReport.runtime_samples.company_switch
          .filter((sample) => sample?.sample?.target_company === direction)
          .map((sample) => sample.total_ms)),
      ]));
      const projectIntake = await measureProjectIntake(browser, PROJECT_MANAGER_LOGIN, PERF_RUNS);
      for (const [scenario, samples] of Object.entries(projectIntake)) {
        performanceReport.scenarios[scenario] = stats(samples.map(sample => sample.click_to_ready_ms));
        performanceReport.runtime_samples[scenario] = samples;
        performanceReport.operation_phases[scenario] = samples.map(sample => operationPhases({
          total_ms: sample.click_to_ready_ms,
          requests: sample.requests.map(request => ({
            started_ms: request.after_click_start_ms,
            response_end_ms: request.after_click_end_ms,
          })),
        }));
      }

      if (PERF_BASELINE_CAPTURE) {
        performanceReport.baseline_scope = 'login_navigation_company_switch_and_project_intake';
        performanceReport.result = 'CAPTURED';
        fs.writeFileSync(path.join(OUT, 'performance-baseline.json'), `${JSON.stringify(performanceReport, null, 2)}\n`);
        console.log('[verify.frontend.delivery_hardening.performance_baseline] CAPTURED');
        return;
      }
      const decision = evaluatePerformanceAttempt(performanceReport, {
        policy: performanceBudgets,
        attemptNumber: PERF_ATTEMPT,
        maximumAttempts: PERF_MAX_ATTEMPTS,
      });
      performanceReport.decision = decision;
      performanceReport.absolute_scenario_pass = Object.fromEntries(
        Object.entries(decision.scenario_decisions)
          .map(([name, row]) => [name, row.status === PERFORMANCE_RESULT.PASS]),
      );
      performanceReport.absolute_budget_pass = decision.status === PERFORMANCE_RESULT.PASS;
      performanceReport.result = decision.status;
      // Historical experiments remain diagnostic. Relative improvement cannot
      // excuse an absolute user-experience budget violation.
      performanceReport.relative_baseline_authority = 'historical_experiment_diagnostic_only';
      if (PERF_BASELINE_PATH) {
        const baseline = JSON.parse(fs.readFileSync(PERF_BASELINE_PATH, 'utf8'));
        const relative = evaluateRelativePerformanceBudget({
          scenarios: performanceReport.scenarios,
          budgets: Object.fromEntries(Object.entries(performanceReport.budgets)
            // Historical form_open used the full automation window.
            .filter(([name]) => name !== 'form_open' && !(performanceBudgets.absolute_only_scenarios || []).includes(name))),
          baseline,
          maximumRegressionPercent: performanceBudgets.maximum_relative_regression_percent,
        });
        performanceReport.metric_regression_percent = relative.metric_regression_percent;
        performanceReport.relative_regression_percent = relative.relative_regression_percent;
        performanceReport.relative_baseline_path = PERF_BASELINE_PATH;
        performanceReport.relative_budget_pass = relative.relative_budget_pass;
      } else {
        performanceReport.relative_budget_pass = false;
      }
      if (PERF_ONLY) {
        fs.writeFileSync(path.join(OUT, 'performance.json'), `${JSON.stringify(performanceReport, null, 2)}\n`);
        fs.writeFileSync(path.join(OUT, 'performance-probe.json'), `${JSON.stringify(performanceReport, null, 2)}\n`);
        if (decision.status !== PERFORMANCE_RESULT.PASS) {
          process.exitCode = decision.status === PERFORMANCE_RESULT.INCONCLUSIVE ? 75 : 1;
          console.log(
            `[verify.frontend.delivery_hardening.performance_probe] ${decision.status}`
            + ` reason=${decision.reason} retry_eligible=${decision.retry_eligible}`,
          );
          return;
        }
        console.log('[verify.frontend.delivery_hardening.performance_probe] PASS');
        return;
      }
      check(
        decision.status === PERFORMANCE_RESULT.PASS,
        `performance decision ${decision.status}: ${decision.reason}`,
      );
    }

    assertRuntimeClean(runtime, 'final delivery hardening runtime');
    accessibility.violations = accessibility.scans.reduce((sum, row) => sum + row.violations.length, 0);
    accessibility.critical = accessibility.scans.reduce((sum, row) => sum + row.violations.filter((item) => item.impact === 'critical').length, 0);
    accessibility.serious = accessibility.scans.reduce((sum, row) => sum + row.violations.filter((item) => item.impact === 'serious').length, 0);
    accessibility.result = accessibility.blocking === 0 ? 'PASS' : 'FAIL';
    errorRecovery.expected_denied_browser_errors = {
      console: runtime.expectedConsole.length,
      http: runtime.expectedHttp.length,
    };
    report.pass = true;
    report.evidence = responsive.pages.map((row) => ({ role: row.role, viewport: row.viewport, journey: 'responsive', surface: row.name, pass: row.pass, screenshot: row.screenshot }));
    report.runtime = {
      console: runtime.console,
      pageerror: runtime.pageerror,
      unhandled: runtime.unhandled,
      http: runtime.http,
    };
    await stopEvidenceTrace(context, context.pages(), path.join(TRACES, 'j09-j11-responsive-performance.zip'));
    fs.writeFileSync(path.join(OUT, 'report.json'), `${JSON.stringify(report, null, 2)}\n`);
    fs.writeFileSync(path.join(OUT, 'performance.json'), `${JSON.stringify(performanceReport, null, 2)}\n`);
    fs.writeFileSync(path.join(OUT, 'accessibility.json'), `${JSON.stringify(accessibility, null, 2)}\n`);
    fs.writeFileSync(path.join(OUT, 'responsive.json'), `${JSON.stringify(responsive, null, 2)}\n`);
    fs.writeFileSync(path.join(OUT, 'error-recovery.json'), `${JSON.stringify(errorRecovery, null, 2)}\n`);
    console.log(`[verify.frontend.delivery_hardening.browser] PASS J09-J11 responsive=${responsive.pages.length} accessibility_blocking=0`);
  } catch (error) {
    if (context) {
      const pages = context.pages();
      if (pages[0]) await captureEvidenceScreenshot(pages[0], { path: path.join(SCREENSHOTS, 'failure.png'), fullPage: true }).catch(() => {});
    }
    accessibility.violations = accessibility.scans.reduce((sum, row) => sum + row.violations.length, 0);
    accessibility.critical = accessibility.scans.reduce((sum, row) => sum + row.violations.filter((item) => item.impact === 'critical').length, 0);
    accessibility.serious = accessibility.scans.reduce((sum, row) => sum + row.violations.filter((item) => item.impact === 'serious').length, 0);
    accessibility.result = accessibility.scans.length > 0 && accessibility.blocking === 0 ? 'PASS' : 'NOT_RUN';
    // The release entrypoint measures performance in an isolated renderer and
    // then consumes that SHA-bound PASS evidence in the full browser matrix.
    // A later functional failure must not relabel valid performance evidence.
    if (!['PASS', 'FAIL', 'INCONCLUSIVE', 'CAPTURED'].includes(performanceReport.result)) {
      performanceReport.result = 'FAIL';
    }
    fs.writeFileSync(path.join(OUT, 'report.json'), `${JSON.stringify(report, null, 2)}\n`);
    fs.writeFileSync(path.join(OUT, 'performance.json'), `${JSON.stringify(performanceReport, null, 2)}\n`);
    fs.writeFileSync(path.join(OUT, 'accessibility.json'), `${JSON.stringify(accessibility, null, 2)}\n`);
    fs.writeFileSync(path.join(OUT, 'responsive.json'), `${JSON.stringify(responsive, null, 2)}\n`);
    fs.writeFileSync(path.join(OUT, 'error-recovery.json'), `${JSON.stringify(errorRecovery, null, 2)}\n`);
    fs.writeFileSync(path.join(OUT, 'failure.json'), `${JSON.stringify({ report, accessibility, error: error.stack || error.message }, null, 2)}\n`);
    if (context) await stopEvidenceTrace(context, context.pages(), path.join(TRACES, 'failure.zip')).catch(() => {});
    throw error;
  } finally {
    await context?.close(); await browser.close();
    await acceptanceLease.release();
  }
}

function paymentCreateControlDiagnostic(surface) {
  const visible = (node) => {
    const style = window.getComputedStyle(node);
    const rect = node.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0 && style.display !== 'none' && style.visibility !== 'hidden';
  };
  return {
    formState: surface.getAttribute('data-state'),
    headerStates: [...surface.querySelectorAll('[data-semantic-component="ContractFormProductHeader"]')]
      .map((header) => header.getAttribute('data-state')),
    amountFields: [...surface.querySelectorAll('[data-field-name="amount"]')].map((field) => ({
      tag: field.tagName,
      visible: visible(field),
      controls: [...field.querySelectorAll('[data-control-state], [data-semantic-component]')].map((node) => ({
        component: node.getAttribute('data-semantic-component'),
        state: node.getAttribute('data-control-state'),
        visible: visible(node),
      })),
      inputs: [...field.querySelectorAll('input')].map((node) => ({
        type: node.getAttribute('type'),
        disabled: node.disabled,
        readonly: node.readOnly,
        visible: visible(node),
      })),
    })),
  };
}

async function verifyPaymentCreatePilotOff(page, target) {
  await selectCompany(page, 'FE Company A');
  await navigateSpa(page, listRoute(target), READY_ACTION_LIST_SELECTOR);
  const requests = [];
  const captureRequest = (request) => {
    if (!request.url().includes('/api/v1/intent')) return;
    const body = request.postDataJSON();
    if (body?.intent) requests.push(body);
  };
  page.on('request', captureRequest);
  try {
    const [defaults, opened] = await Promise.all([
      page.waitForResponse((response) => {
        if (!response.url().includes('/api/v1/intent')) return false;
        const body = response.request().postDataJSON();
        return body?.intent === 'api.data' && body.params?.op === 'default_get'
          && body.params?.model === 'payment.request';
      }, { timeout: 45000 }),
      openPaymentCreateFromList(page, target, 'native_payment_create_pilot_off'),
    ]);
    check(opened.status === 'created', 'standard payment create action did not open');
    successfulIntentData(defaults.status(), await defaults.json(), 'standard payment default_get');
    const initializationRequests = requests.filter((body) => body.intent === 'ui.contract.v2'
      && body.params?.create_initialization === true);
    check(initializationRequests.length === 0, 'disabled pilot still requested native initialization');
    const amount = page.locator(
      '[data-form-model="payment.request"][data-form-record="new"]:visible [data-field-name="amount"] input:visible',
    );
    check(await amount.isEditable(), 'standard payment amount is not editable');
    fs.writeFileSync(path.join(OUT, 'native-payment-create-pilot-off.json'), `${JSON.stringify({
      schema: 'native-payment-create-pilot-off/v1', git_sha: process.env.GIT_SHA, result: 'PASS',
      checks: ['standard_create_entry', 'default_get', 'editable_amount', 'no_create_initialization'],
    }, null, 2)}\n`);
  } finally {
    page.off('request', captureRequest);
  }
}

async function verifyNativePaymentCreate(page, target, fixture) {
  check(process.env.GITHUB_ACTIONS === 'true' && DB_NAME === 'sc_frontend_acceptance',
    'native payment journey is confined to the isolated acceptance workflow');
  check(fixture?.contract_id > 0 && fixture.project_id > 0 && fixture.company_id === TARGETS.companies.a,
    'native payment fixture identity missing');
  const payload = (request) => {
    if (!request.url().includes('/api/v1/intent')) return {};
    try { return JSON.parse(request.postData() || '{}'); } catch { return {}; }
  };
  const relationId = (value) => Array.isArray(value) ? value[0] : value;
  const form = page.locator('[data-product-page-mode="form"][data-form-model="payment.request"][data-form-record="new"]:visible');
  const details = form.locator('[data-relation-model="payment.request.line"]');
  const amountHost = form.locator('[data-field-name="amount"]:visible');
  const amount = amountHost.locator('input:visible');
  const readAmount = async () => {
    const text = await amountHost.evaluate((node) => node.querySelector('input')?.value || node.textContent || '');
    return Number(String(text).replaceAll(',', '').match(/-?\d+(?:\.\d+)?/)?.[0]);
  };
  const expectAmount = async (expected) => {
    for (let attempt = 0; attempt < 80; attempt += 1) {
      if (await readAmount() === expected) return;
      await page.waitForTimeout(50);
    }
    check(await readAmount() === expected, `native payment amount must be ${expected}`);
  };
  const openInitialized = async (navigate) => {
    const requests = [];
    const track = (request) => requests.push(payload(request));
    page.on('request', track);
    try {
      const [contract] = await Promise.all([
        page.waitForResponse((candidate) => {
          const row = payload(candidate.request());
          return row.intent === 'ui.contract.v2' && row.params?.create_initialization === true;
        }, { timeout: 45000 }),
        navigate(),
      ]);
      check(contract.status() === 200 && (contract.headers()['cache-control'] || '').includes('no-store'),
        'native initialization needs an uncached HTTP 200');
      const data = successfulIntentData(contract.status(), await contract.json(), 'native payment contract');
      const initial = data.createInitialization;
      const rows = initial?.values?.outflow_line_ids;
      fs.writeFileSync(path.join(OUT, 'native-payment-create.json'), `${JSON.stringify({
        schema: 'native-payment-create/v1', git_sha: process.env.GIT_SHA, result: 'CONTRACT_CAPTURED',
        initialization: initial?.status,
        commands: Array.isArray(rows) ? rows.map((item) => ({
          operation: item[0], identity_type: typeof item[1], fields: Object.keys(item[2] || {}),
        })) : null,
      }, null, 2)}\n`);
      check(initial?.status === 'complete' && initial.values.type === 'pay' && initial.values.state === 'draft'
        && Number(relationId(initial.values.project_id)) === fixture.project_id, 'native initial payment facts differ');
      check(rows?.length === 2 && rows[0][0] === 0 && rows[1][0] === 0
        && rows[0][2].source_document_no === 'NR08-A' && rows[1][2].source_document_no === 'NR08-B'
        && rows.every((row) => Number(relationId(row[2].contract_id)) === fixture.contract_id)
        && rows[0][2].current_pay_amount === 20 && rows[1][2].current_pay_amount === 30,
      'native initial row order, relation or value differs');
      await form.waitFor({ state: 'visible', timeout: 45000 });
      const defect = form.getByRole('alert').filter({ hasText: '业务契约声明缺失' });
      check(!(await defect.isVisible()), 'native initialization contract error: ' + (await defect.allTextContents()).join(' '));
      if (!(await details.isVisible())) {
        await form.getByText('付款申请明细', { exact: true }).filter({ visible: true }).click();
      }
      await details.and(page.locator('[data-row-count="2"]')).waitFor({ state: 'visible', timeout: 45000 });
      await expectAmount(50);
      const initializationRequests = requests.filter((row) => row.intent === 'api.onchange'
        || row.intent === 'api.data' && row.params?.op === 'default_get'
        || row.intent === 'ui.contract.v2' && row.params?.render_profile === 'create');
      check(initializationRequests.length === 1 && initializationRequests[0].params?.create_initialization === true,
        'initial payment form sent a duplicate request');
      return initial.values;
    } finally {
      page.off('request', track);
    }
  };

  await selectCompany(page, 'FE Company A');
  await navigateSpa(page, listRoute(target), READY_ACTION_LIST_SELECTOR);
  await openInitialized(() => openPaymentCreateFromList(page, target, 'native_payment_create', { waitForAmountInput: false }));
  await returnPaymentCreateToList(page, target, 'native_payment_create_reopen');
  const linkedRoute = pageRoute(target, { render_profile: 'create', default_contract_id: fixture.contract_id });
  const linked = await openInitialized(() => navigateSpa(page, linkedRoute, '[data-form-record="new"][data-state="ok"]'));
  check(Number(relationId(linked.contract_id)) === fixture.contract_id, 'linked contract URL lost the default');
  const inputs = details.locator('input[id$="-current_pay_amount-desktop"]:visible');
  check(await inputs.count() === 2, 'two editable native payment lines expected');
  await inputs.nth(0).fill('35');
  await inputs.nth(0).blur();
  await expectAmount(65);

  const remove = details.locator('.o2m-row-remove:visible');
  check(await remove.count() === 2, 'payment line removal controls missing');
  await remove.nth(0).click();
  await expectAmount(30);
  check(await remove.count() === 1, 'first payment line was not removed');
  await remove.nth(0).click();
  await details.and(page.locator('[data-row-count="0"]')).waitFor({ state: 'attached', timeout: 45000 });
  const switched = page.getByRole('dialog').filter({ hasText: '已切回直接填写' });
  if (await switched.isVisible()) await switched.getByRole('button', { name: /关闭|确定/ }).click();
  await expectAmount(30);
  await amount.fill('31');
  await amount.blur();
  await expectAmount(31);
  const save = form.locator(
    'button[data-action-ref="form.save"]:visible, button[data-form-draft-save="save-draft"]:visible',
  );
  const [response] = await Promise.all([
    page.waitForResponse((candidate) => {
      const row = payload(candidate.request());
      return row.intent === 'api.data' && row.params?.op === 'create' && row.params?.model === 'payment.request';
    }, { timeout: 45000 }),
    save.click({ timeout: 45000 }),
  ]);
  const submitted = payload(response.request()).params?.vals;
  const saved = successfulIntentData(response.status(), await response.json(), 'save native payment');
  check(submitted?.amount === 31, 'payment create request omitted the edited amount');
  const recordId = Number(saved.id || saved.record?.id);
  check(recordId > 0, 'payment save receipt missing record identity');
  const read = await intentRequestFromPage(page, 'api.data', {
    op: 'read', model: 'payment.request', ids: [recordId],
    fields: ['id', 'type', 'state', 'amount', 'project_id', 'contract_id', 'outflow_line_ids'],
  });
  const readData = successfulIntentData(read.status, read.body, 'read back native payment');
  const record = readData.records?.find((row) => Number(row.id) === recordId);
  check(record?.state === 'draft' && record.type === 'pay' && Number(record.amount) === 31
    && Number(relationId(record.project_id)) === fixture.project_id
    && Number(relationId(record.contract_id)) === fixture.contract_id
    && Array.isArray(record.outflow_line_ids) && record.outflow_line_ids.length === 0,
  `saved native payment readback differs: ${JSON.stringify({
    found: Boolean(record), state: record?.state, type: record?.type, amount: record?.amount,
    project_matches: Number(relationId(record?.project_id)) === fixture.project_id,
    contract_matches: Number(relationId(record?.contract_id)) === fixture.contract_id,
    line_count: Array.isArray(record?.outflow_line_ids) ? record.outflow_line_ids.length : null,
  })}`);
  await navigateSpa(page, listRoute(target), READY_ACTION_LIST_SELECTOR);
  await openInitialized(() => openPaymentCreateFromList(page, target, 'native_payment_company_a', { waitForAmountInput: false }));
  await inputs.nth(0).fill('35');
  await inputs.nth(0).blur();
  await expectAmount(65);
  check(await selectCompany(page, 'FE Company B'), 'company B was already active');
  await page.waitForFunction((selector) => ![...document.querySelectorAll(selector)]
    .some((input) => input.getClientRects().length && Number(input.value) === 35),
  '[data-form-model="payment.request"][data-form-record="new"] input[id$="-current_pay_amount-desktop"]',
  { timeout: 45000 });

  check(await selectCompany(page, 'FE Company A'), 'company A was already active');
  await navigateSpa(page, listRoute(target), READY_ACTION_LIST_SELECTOR);
  await openInitialized(() => openPaymentCreateFromList(page, target, 'native_payment_company_a_return', { waitForAmountInput: false }));
  check(Number(await inputs.nth(0).inputValue()) === 20, 'reopened payment reused the previous draft');

  fs.writeFileSync(path.join(OUT, 'native-payment-create.json'), `${JSON.stringify({
    schema: 'native-payment-create/v1', git_sha: process.env.GIT_SHA, result: 'PASS',
    checks: ['list_create', 'linked_create', 'single_initialization', 'native_rows',
      'row_edit', 'remove_last_row', 'direct_amount', 'save', 'record_readback', 'company_roundtrip_fresh_draft'],
    amount: record.amount, state: record.state, line_count: record.outflow_line_ids.length,
  }, null, 2)}\n`);
}

const createTimingPrefix = 'sce:create:';

function paymentCreateSelector(target) {
  return '[data-product-page-mode="form"][data-form-model="payment.request"][data-form-record="new"]'
    + `[data-form-action-id="${target.action_id}"]`;
}

async function measurePaymentCreateInteraction(page, target, label) {
  const selector = paymentCreateSelector(target);
  try {
    const automationTotal = await time(() => openPaymentCreateFromList(page, target, label, {
      boundedAmountWait: true, traceSelector: selector,
    }));
    const measurement = await page.waitForFunction(prefix => {
      const click = performance.getEntriesByName(prefix + 'clicked', 'mark');
      const editable = performance.getEntriesByName(prefix + 'amount_editable', 'mark');
      if (click.length !== 1 || editable.length !== 1) return null;
      return { clicked: click[0].startTime, editable: editable[0].startTime };
    }, createTimingPrefix, { timeout: 45000 });
    const { clicked, editable } = await measurement.jsonValue();
    await measurement.dispose();
    check(Number.isFinite(clicked) && Number.isFinite(editable) && editable >= clicked,
      `${label}: invalid browser click-to-editable measurement`);
    const input = page.locator(`${selector}:visible`).locator('[data-field-name="amount"] input');
    check(await input.count() === 1 && await input.isVisible() && await input.isEditable(),
      `${label}: payment amount is not uniquely visible and editable`);
    return {
      clicked_ms: clicked,
      editable_ms: editable,
      click_to_editable_ms: Math.round(editable - clicked),
      automation_total_ms: automationTotal,
    };
  } finally {
    await clearPaymentCreateTiming(page);
  }
}

async function clearPaymentCreateTiming(page) {
  await page.evaluate(prefix => {
    for (const entry of performance.getEntriesByType('mark')) {
      if (entry.name.startsWith(prefix)) performance.clearMarks(entry.name);
    }
  }, createTimingPrefix);
}

async function measurePaymentCreatePhases(page, target, label) {
  const selector = paymentCreateSelector(target);
  let request;
  const capture = (candidate) => {
    if (!candidate.url().includes('/api/v1/intent')) return;
    const payload = candidate.postDataJSON();
    if (payload?.intent === 'ui.contract.v2' && payload.params?.create_initialization === true) request = candidate;
  };
  page.on('request', capture);
  try {
    const measured = await measureRuntimeSample(page, () => openPaymentCreateFromList(page, target, label, {
      boundedAmountWait: true, traceSelector: selector, tracePhases: true,
    }), label, new Set(['ui.contract.v2']));
    check(request, 'payment phase sample did not issue a native initialization request');
    const response = await request.response();
    check(response?.status() === 200 && !(await response.finished()), 'payment phase response did not complete');
    await page.waitForFunction(prefix => performance.getEntriesByName(prefix + 'amount_editable', 'mark').length,
      createTimingPrefix, { timeout: 45000 });
    const browser = await page.evaluate(prefix => {
      const mark = (name) => performance.getEntriesByName(prefix + name, 'mark').at(-1)?.startTime;
      const marks = Object.fromEntries(['armed', 'identity_confirmed', 'clicked', 'body_parsed', 'contract_decoded',
        'store_built', 'draft_initialized', 'valid_frame', 'amount_editable', 'driver_confirmed']
        .map(name => [name, mark(name)]));
      const optional = Object.fromEntries(['renderer_loading', 'renderer_loaded', 'form_setup', 'form_mounted',
        'record_initializing', 'draft_values_applied']
        .map(name => [name, mark(name)]).filter(([, value]) => Number.isFinite(value)));
      performance.clearMarks(prefix + 'armed');
      return { marks, optional, clock_origin: performance.timeOrigin };
    }, createTimingPrefix);
    const timing = request.timing();
    check(timing.responseEnd >= 0 && Object.values(browser.marks).every(Number.isFinite),
      'payment timing sample is missing a required phase');
    const networkStart = timing.startTime - browser.clock_origin;
    return {
      total_ms: measured.total_ms,
      ...browser.marks,
      ...browser.optional,
      requests: measured.requests,
      request_started: networkStart,
      response_body_complete: networkStart + timing.responseEnd,
    };
  } finally {
    page.off('request', capture);
    await clearPaymentCreateTiming(page);
  }
}

async function openPaymentCreateFromList(page, target, label, {
  boundedAmountWait = false, waitForAmountInput = true, traceSelector, tracePhases = false,
} = {}) {
  if (tracePhases) await page.evaluate(prefix => performance.mark(prefix + 'armed'), createTimingPrefix);
  const listSurface = page.locator('[data-product-page-mode="list"] [data-list-status]:visible');
  await listSurface.waitFor({ state: 'visible', timeout: 45000 });
  check(await listSurface.count() === 1, `${label}: active payment list identity is not unique`);
  const actionViewSurface = page.locator(
    '[data-product-page-mode="list"][data-semantic-component="ActionView"][data-collection-state]:visible',
  );
  await actionViewSurface.waitFor({ state: 'visible', timeout: 45000 });
  check(await actionViewSurface.count() === 1, `${label}: active payment action view identity is not unique`);
  await page.waitForFunction(
    (selector) => {
      const node = document.querySelector(selector);
      const state = node && node.getAttribute('data-collection-state');
      return Boolean(node && state && state !== 'idle' && state !== 'loading');
    },
    '[data-product-page-mode="list"][data-semantic-component="ActionView"]',
    { timeout: 45000 },
  );
  const canCreate = await actionViewSurface.getAttribute('data-can-create');
  check(
    canCreate === 'true' || canCreate === 'false',
    `${label}: payment create capability is unknown: ${String(canCreate)}`,
  );
  const create = actionViewSurface.getByRole('button', { name: '新建', exact: true });
  if (canCreate === 'false') {
    check(
      await create.count() === 0,
      `${label}: create button must not render when the effective create capability is false`,
    );
    return { status: 'skipped_create_disabled', canCreate: false };
  }
  await create.waitFor({ state: 'visible', timeout: 45000 });
  check(await create.count() === 1, `${label}: create payment action identity is not unique`);
  check(await create.isEnabled(), `${label}: create payment action is disabled`);
  if (traceSelector) {
    await create.evaluate((button, { prefix, selector }) => {
      performance.mark(prefix + 'identity_confirmed');
      button.addEventListener('click', () => {
        performance.mark(prefix + 'clicked');
        const deadline = performance.now() + 45000;
        function observe(frame) {
          const surface = document.querySelector(selector);
          if (surface?.getClientRects().length && surface.getAttribute('data-state') === 'ok') {
            if (!performance.getEntriesByName(prefix + 'valid_frame', 'mark').length) {
              performance.mark(prefix + 'valid_frame');
            }
            const inputs = surface.querySelectorAll('[data-field-name="amount"] input');
            const amount = inputs.length === 1 ? inputs[0] : null;
            if (amount?.getClientRects().length && !amount.readOnly && !amount.matches(':disabled')
                && !amount.closest('[inert]') && getComputedStyle(amount).visibility === 'visible') {
              performance.mark(prefix + 'amount_editable');
              return;
            }
          }
          if (frame < deadline) requestAnimationFrame(observe);
        }
        requestAnimationFrame(observe);
      }, { capture: true, once: true });
    }, { prefix: createTimingPrefix, selector: traceSelector });
  }
  await create.click();
  const paymentCreateSurface = page.locator(`${paymentCreateSelector(target)}:visible`);
  if (boundedAmountWait) {
    const confirmed = await measureShortVisibilityWait([paymentCreateSurface], performance.now(), 45000);
    check(confirmed.status === 'visible', `${label}: payment create form unavailable: ${confirmed.status}`);
  } else {
    await paymentCreateSurface.waitFor({ state: 'visible', timeout: 45000 });
  }
  check(await paymentCreateSurface.count() === 1, `${label}: payment create form identity is not unique`);
  if (!waitForAmountInput) return { status: 'created', canCreate: true };
  try {
    const amount = paymentCreateSurface.locator('[data-field-name="amount"] input');
    if (boundedAmountWait) {
      const confirmed = await measureShortVisibilityWait([amount], performance.now(), 45000);
      check(confirmed.status === 'visible', `payment create amount field unavailable: ${confirmed.status}`);
    } else {
      await amount.waitFor({ state: 'visible', timeout: 45000 });
    }
    if (tracePhases) await page.evaluate(prefix => performance.mark(prefix + 'driver_confirmed'), createTimingPrefix);
  } catch (error) {
    const controlDiagnostic = await paymentCreateSurface.evaluate(paymentCreateControlDiagnostic);
    fs.writeFileSync(path.join(OUT, 'payment-create-failure.json'), `${JSON.stringify({
      source_sha: process.env.GIT_SHA || '',
      at: new Date().toISOString(),
      label,
      action_id: target.action_id,
      menu_id: target.menu_id,
      route: new URL(page.url()).pathname,
      routeMode: new URL(page.url()).searchParams.get('mode'),
      controlDiagnostic,
    }, null, 2)}\n`);
    const diagnostic = await paymentCreateSurface.evaluate((surface) => ({
      shadowError: surface.getAttribute('data-v2-shadow-error') || '',
      shadowActions: surface.getAttribute('data-v2-shadow-actions') || '',
      shadowButtonStatuses: surface.getAttribute('data-v2-shadow-button-statuses') || '',
      driverErrors: [...surface.querySelectorAll('[data-contract-form-driver-error]')]
        .map((node) => String(node.textContent || '').trim()).filter(Boolean),
      statusPanels: [...surface.querySelectorAll('.sc-state-panel[role="alert"]')]
        .map((node) => String(node.textContent || '').trim()).filter(Boolean),
      fieldNames: [...new Set([...surface.querySelectorAll('[data-field-name]')]
        .map((node) => String(node.getAttribute('data-field-name') || '').trim()).filter(Boolean))],
      canonicalActions: [...surface.querySelectorAll('[data-canonical-action-id]')]
        .map((node) => ({
          actionId: String(node.getAttribute('data-canonical-action-id') || '').trim(),
          backendIdentity: String(node.getAttribute('data-canonical-backend-identity') || '').trim(),
          disabled: node.hasAttribute('disabled'),
        })),
    }));
    throw new Error(
      `${label}: payment create amount field unavailable diagnostic=${JSON.stringify(diagnostic)}`
      + ` controls=${JSON.stringify(controlDiagnostic)}`
      + ` cause=${error instanceof Error ? error.message : String(error)}`,
    );
  }
  return { status: 'created', canCreate: true };
}

main().catch((error) => { console.error(`[verify.frontend.delivery_hardening.browser] FAIL ${error.stack || error.message}`); process.exitCode = 1; });
