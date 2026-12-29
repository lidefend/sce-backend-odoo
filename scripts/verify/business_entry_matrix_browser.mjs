#!/usr/bin/env node
import { visibleNativeObjectActions } from './business_entry_native_contract.mjs';
import { matrixLoginUrl } from './business_entry_matrix_model.mjs';
// Declaration-driven product-surface acceptance for the formal business entry
// matrix (docs/product/frontend_business_entry_acceptance_v1.csv).
//
// The authority is the runtime contract, never a duplicated local declaration:
//   * the entry must resolve inside the *released navigation* the acting role
//     actually receives from `system.init` (not merely the raw route),
//   * list lifecycle is read from the declared `data-list-status` surface,
//   * pagination facts come from the declared CollectionPaginationFooter surface,
//   * the record envelope `ui.contract.v2` supplies company, the declared state
//     field and the workflow `availableActions`.
// A CSS selector string or a pixel literal is never treated as proof.
//
// Read-only by default. `query_responsibility` (list query / filter / detail
// read-back) is asserted for every selected entry. A mutating expectation is only
// checked when the overlay declares it, and the lane refuses to run such an entry
// without the explicit write token.
//
// Registered environment: external daily development server
//   config/frontend/acceptance_environments_v1.json profiles.daily
//   ENV=dev, database sc_demo, expected served revision required.
import fs from 'node:fs';
import { surface } from './business_entry_matrix_scope.mjs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { launchChromium } from './playwright_runtime.mjs';
import {
  findReleasedNavigationTargetByMenuXmlid,
  findReleasedNavigationTargetBySceneKey,
} from './released_navigation_target.mjs';
import {
  observationBinding,
  validateObservationBinding,
  candidateStates,
  countReleasedNavigationTargets,
  declaredRowSceneNavigation,
  deniedRoleCandidatesFor,
  declaredEntryGroups,
  ineligibleCandidates,
  loadMatrix,
  loadDeclaredSceneEntries,
  loadOverlay,
  matrixSucceeded,
  negativePlanByCandidate,
  observedContractIdentity,
  releasedEntryMatchesUrl,
  runtimeRoleSceneTarget,
  sceneNavigationMatchesUrl,
  sceneBehaviour,
  selectEntries,
  summarizeNegativeCoverage,
  universalCapabilities,
} from './business_entry_matrix_model.mjs';

const BASE = (process.env.SC_ACCEPTANCE_FRONTEND_URL || process.env.FRONTEND_URL || '').replace(/\/$/, '');
const DB = process.env.SC_ACCEPTANCE_DATABASE || process.env.DB_NAME || 'sc_demo';
const EXPECTED_SHA = process.env.SC_ACCEPTANCE_TARGET_SHA || '';
// The served frontend artifact fingerprint the run is bound to. When the reuse
// lane declares one, the served runtime must publish it: an observation is only
// valid against the bundle it was measured on, and the artifact fingerprint (not
// the deploying commit) is what changes when the rendering surface changed.
const EXPECTED_BUNDLE = (process.env.SC_ACCEPTANCE_FRONTEND_BUILD_SHA || '').trim().toLowerCase();
const BUNDLE_FINGERPRINT = /^[0-9a-f]{64}$/;
const LOGIN = process.env.ACCEPTANCE_LOGIN || '';
const PASSWORD = process.env.ACCEPTANCE_PASSWORD || '';
const ACCEPTANCE_PROFILE = String(process.env.SC_ACCEPTANCE_PROFILE || '').trim();
const CSV_PATH = process.env.SC_ENTRY_MATRIX_CSV || 'docs/product/frontend_business_entry_acceptance_v1.csv';
const OVERLAY_PATH = process.env.SC_ENTRY_MATRIX_OVERLAY || 'scripts/verify/business_entry_matrix_overlay.json';
const EXPOSURE_REGISTRY_PATH = process.env.SC_ENTRY_MATRIX_EXPOSURE_REGISTRY
  || 'config/frontend/role_surface_exposure_declarations_v1.json';
const CLOSURES_PATH = process.env.SC_ENTRY_MATRIX_CLOSURES
  || 'artifacts/frontend-business-entry-matrix/negative_closures.json';
const REUSE_NEGATIVE_CLOSURES = process.env.SC_ENTRY_MATRIX_REUSE_CLOSURES === '1';
const DOMAIN_FILTER = (process.env.SC_ENTRY_MATRIX_DOMAIN || '').trim();
const KEYS_FILTER = (process.env.SC_ENTRY_MATRIX_KEYS || '').split(',').map((s) => s.trim()).filter(Boolean);
const SKIP_PASSED = process.env.SC_ENTRY_MATRIX_INCLUDE_PASSED === '1';
const NEGATIVE_ROLE_CONCURRENCY = Math.max(
  1,
  Math.min(4, Number(process.env.SC_ENTRY_MATRIX_NEGATIVE_CONCURRENCY || 2) || 2),
);
const WRITE_CONFIRM = process.env.SC_ENTRY_WRITE_CONFIRM || '';
const WRITE_CONFIRM_TOKEN = 'DRIVE_DAILY_SC_DEMO_ENTRY_MATRIX';
const VIEWPORT = parseViewport(process.env.SC_ENTRY_MATRIX_VIEWPORT);
const TRACE = process.env.SC_ENTRY_MATRIX_TRACE === '1';
const OUT_DIR = process.env.SC_ACCEPTANCE_OUTPUT_DIR
  || path.join('artifacts', 'frontend-business-entry-matrix', String(Date.now()));
// The observation is persisted per entry, not once at the end. A single expired
// session used to make every later navigation time out and the whole run end
// with zero conclusions, so an interrupted pass proved nothing about the part it
// did reach. Writing each conclusion as it is produced makes an interrupted run
// a usable partial observation that the next pass resumes from.
const isMain = process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href;
const EXECUTION_BINDING = isMain ? observationBinding(surface()) : null;
const SUMMARY_PATH = path.join(OUT_DIR, 'summary.json');
const ENTRIES_PATH = path.join(OUT_DIR, 'entries.jsonl');
// Bounded session recovery. A rejected intent drops the app to /login; the
// probe re-authenticates once and retries that entry instead of letting the rest
// of the selection cascade into empty conclusions. A genuine product assertion
// failure is never retried.
const MAX_ENTRY_ATTEMPTS = Math.max(1, Number(process.env.SC_ENTRY_MATRIX_MAX_ATTEMPTS || 2));
const boundedTimeout = (raw, fallback) => {
  const value = Number(raw);
  return Number.isFinite(value) && value > 0 ? Math.max(1000, Math.min(value, 60000)) : fallback;
};
const SURFACE_TIMEOUT_MS = boundedTimeout(process.env.SC_ENTRY_MATRIX_SURFACE_TIMEOUT_MS, 25000);
const DETAIL_TIMEOUT_MS = boundedTimeout(process.env.SC_ENTRY_MATRIX_DETAIL_TIMEOUT_MS, 10000);

const problems = [];
const observations = [];
const consoleErrors = [];
let browser;

function fail(message) { problems.push(message); }
function sleep(ms) { return new Promise((resolve) => setTimeout(resolve, ms)); }
function trace(message, fields = {}) {
  if (!TRACE) return;
  process.stderr.write(`[business-entry-matrix] ${message} ${JSON.stringify(fields)}\n`);
}
function parseViewport(raw) {
  const text = String(raw || '').trim();
  if (!text) return null;
  const matched = text.match(/^([1-9]\d{2,4})x([1-9]\d{2,4})$/);
  if (!matched) throw new Error('SC_ENTRY_MATRIX_VIEWPORT must use WIDTHxHEIGHT');
  return { width: Number(matched[1]), height: Number(matched[2]) };
}

function loadExposureRegistry() {
  const body = JSON.parse(fs.readFileSync(EXPOSURE_REGISTRY_PATH, 'utf8'));
  const declared = new Map();
  const unauthored = Array.isArray(body.capability_reachable_by_no_role)
    ? body.capability_reachable_by_no_role : [];
  for (const key of unauthored) {
    declared.set(String(key), {
      kind: 'capability_reachable_by_no_role',
      reason: String(body.capability_reachable_by_no_role_reason || ''),
    });
  }
  const pending = body.authority_pending_entries && typeof body.authority_pending_entries === 'object'
    ? body.authority_pending_entries : {};
  for (const [key, reason] of Object.entries(pending)) {
    declared.set(String(key), { kind: 'authority_pending', reason: String(reason || '') });
  }
  return {
    source: EXPOSURE_REGISTRY_PATH,
    policy: String(body.policy || ''),
    declared,
    unauthored_count: unauthored.length,
    pending_count: Object.keys(pending).length,
  };
}

function snapshottedNegativeRoles() {
  if (!REUSE_NEGATIVE_CLOSURES || !fs.existsSync(CLOSURES_PATH)) return null;
  try {
    const body = JSON.parse(fs.readFileSync(CLOSURES_PATH, 'utf8'));
    if (
      body.schema !== 'business_entry_negative_closures.v1'
      || String(body.base_url || '').replace(/\/$/, '') !== BASE
      || String(body.database || '') !== DB
      || String((body.acting || {}).login || '') !== LOGIN
    ) return null;
    const candidates = body.candidates && typeof body.candidates === 'object' ? body.candidates : {};
    return new Set(Object.entries(candidates)
      .filter(([, observed]) => observed && !observed.error && Number(observed.nav_targets || 0) > 0)
      .map(([role]) => String(role)));
  } catch {
    return null;
  }
}

function envelopeData(body) {
  return (body && (body.data || (body.result && (body.result.data || body.result)))) || {};
}

export function attachCapture(page, state) {
  page.on('request', (request) => {
    if (!request.url().includes('/api/v1/intent')) return;
    let payload;
    try { payload = request.postDataJSON(); } catch { return; }
    if (payload?.intent === 'scenario.activation.catalog.get') state.scenarioCatalogRequest = request;
  });
  page.on('pageerror', (error) => consoleErrors.push(`pageerror: ${error.message}`));
  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(`console.error: ${message.text()}`.slice(0, 300));
  });
  page.on('response', async (response) => {
    const request = response.request();
    let payload = {};
    try { payload = JSON.parse(request.postData() || '{}'); } catch { return; }
    const intent = String((payload && payload.intent) || '');
    const params = (payload && payload.params) || {};
    if (response.status() === 401 && intent) {
      // The runtime rejected the acting session. Record the loss so the entry
      // loop can re-authenticate and retry instead of letting the remaining
      // entries navigate into the login screen and time out.
      state.authFailureAt = Date.now();
      state.authFailures = (state.authFailures || 0) + 1;
      return;
    }
    if (response.status() >= 400) {
      let error = {};
      try {
        const body = await response.json();
        const data = envelopeData(body);
        const detail = (data && (data.error || data)) || {};
        error = {
          code: detail.code || detail.reason_code || detail.reasonCode || '',
          message: String(detail.message || detail.reason || '').slice(0, 500),
        };
      } catch { /* a non-JSON failure body is still represented by its status */ }
      state.responseFailures.push({
        url: response.url(),
        status: response.status(),
        intent,
        op: String(params.op || ''),
        action_id: Number(params.action_id || 0),
        menu_id: Number(params.menu_id || 0),
        model: String(params.model || ''),
        error,
      });
      return;
    }
    if (intent === 'login') {
      // The runtime declares the acting principal's full capability closure
      // (`principal.role_xmlids`, external ids of every effective group) in the
      // login envelope. The negative-authority case reads it from here rather
      // than from a hand-kept role map.
      try {
        const body = await response.json();
        const data = envelopeData(body);
        const principal = data && data.principal;
        state.actorLogin = data?.user?.login || null;
        if (principal && Array.isArray(principal.role_xmlids)) {
          state.roleXmlids = principal.role_xmlids.map(String);
        }
      } catch { /* identity stays null and the probe fails closed */ }
      return;
    }
    if (intent === 'system.init' || intent === 'app.init') {
      try {
        const body = await response.json();
        const data = envelopeData(body);
        const user = data && data.user;
        if (user && Number(user.company_id) > 0) {
          state.user = user;
          state.roleSurface = data.role_surface && typeof data.role_surface === 'object'
            ? data.role_surface
            : null;
          const nav = data && data.navigation && data.navigation.nav;
          if (Array.isArray(nav)) state.nav = nav;
        }
      } catch { /* identity stays null and the probe fails closed */ }
      return;
    }
    if (intent !== 'ui.contract.v2') return;
    try {
      const body = await response.json();
      const data = envelopeData(body);
      const params = (payload && payload.params) || {};
      const mainData = (data && data.dataContract && data.dataContract.mainData) || {};
      const globalStatus = (data && data.statusContract && data.statusContract.globalStatus) || {};
      const actionRules = (data && data.actionContract && data.actionContract.actionRuleList) || [];
      const createRule = actionRules.find((rule) => (
        rule.actionKey === 'list.create' || rule.actionId === 'action.list.create'
      )) || null;
      const identity = observedContractIdentity(params, data);
      state.contracts.push({
        url: response.url(),
        ...identity,
        record_id: Number(params.record_id || 0),
        mainData,
        mainDataKeys: Object.keys(mainData),
        globalStatus,
        effectiveRecordCapabilities: (globalStatus && globalStatus.effectiveRecordCapabilities) || null,
        createRule: createRule ? {
          allowed: createRule.allowed === true,
          authorizationAllowed: createRule.authorizationAllowed === true,
          entitlementEvaluated: createRule.entitlementEvaluated === true,
          target: createRule.target && typeof createRule.target === 'object' ? createRule.target : {},
        } : null,
        rowRules: actionRules
          .filter((rule) => String(rule.sourceWidgetId || '') === 'page.row')
          .slice(0, 8)
          .map((rule) => ({
            key: String(rule.actionKey || rule.actionId || ''),
            trigger: String(rule.triggerType || ''),
            scope: String(rule.targetScope || ''),
            target: rule.target && typeof rule.target === 'object' ? rule.target : {},
          })),
        nativeObjectMethods: visibleNativeObjectActions({
          actionRules, buttonStatus: data?.statusContract?.buttonStatus || [],
        }, actionRules.map((rule) => rule.button?.name))
          .filter((action) => action.enabled).map((action) => action.method),
        layoutContract: (data && data.layoutContract) || {},
      });
    } catch { /* unparseable envelope is ignored, not trusted */ }
  });
}

async function servedRevision() {
  const response = await fetch(`${BASE}/api/runtime-version`, { headers: { Accept: 'application/json' } });
  if (!response.ok) throw new Error(`runtime-version status=${response.status}`);
  return await response.json();
}

async function login(page, state) {
  await page.goto(matrixLoginUrl(BASE), { waitUntil: 'domcontentloaded' });
  const inputs = page.locator('input');
  await inputs.nth(0).fill(LOGIN);
  await inputs.nth(1).fill(PASSWORD);
  await page.getByRole('button', { name: /^登录$/ }).click();
  await page.waitForFunction(() => !location.pathname.includes('/login'), null, { timeout: 30000 });
  const deadline = Date.now() + 15000;
  while (Date.now() < deadline && (!state.nav || !state.user)) await sleep(100);
}

// Re-authenticate when the acting session was lost. Recovery is explicit and
// bounded: the caller only retries after this reports success, and a recovery
// that cannot re-observe the released navigation aborts the run instead of
// burning the rest of the selection on the login screen.
async function ensureSession(page, state) {
  let pathname = '';
  try { pathname = new URL(page.url()).pathname; } catch { /* keep empty */ }
  const recentlyRejected = Boolean(state.authFailureAt) && Date.now() - state.authFailureAt < 120000;
  if (!pathname.includes('/login') && !recentlyRejected) return false;
  state.nav = null;
  state.user = null;
  state.authFailureAt = 0;
  await login(page, state);
  trace('session-ready', { login: state.actorLogin, nav: Boolean(state.nav), user: Boolean(state.user) });
  const deadline = Date.now() + 15000;
  while (Date.now() < deadline && (!state.nav || !state.user)) await sleep(300);
  if (!state.nav || !state.user) {
    await page.goto(`${BASE}/`, { waitUntil: 'networkidle' }).catch(() => {});
    const grace = Date.now() + 10000;
    while (Date.now() < grace && (!state.nav || !state.user)) await sleep(300);
  }
  if (!state.nav) {
    throw new Error('session recovery failed: the released navigation was not re-observed after re-login');
  }
  state.sessionRecoveries = (state.sessionRecoveries || 0) + 1;
  return true;
}

// The runtime, not the probe, declares an entry's presentation. It publishes
// that declaration on the surfaces it renders: `data-product-page-mode` on the
// page root and `data-surface-semantic` on the action surface renderer host.
// The probe reads the declaration and binds it to the owning presentation
// adapter below; it never assumes a table and never guesses from the URL.
//
// Each adapter owns the declared readiness attribute, the declared record
// surface, the declared empty-state surface and the record-open gesture for one
// presentation kind. A selector is a locator, never the proof: the proof is the
// declared state attribute plus the declaration-versus-behaviour binding.
const PRESENTATIONS = {
  table: {
    csvTokens: ['tree:table'],
    surfaceSelector: '[data-semantic-component="ListPage"][data-list-status]',
    stateAttribute: 'data-list-status',
    emptySurfaceSelector: '[data-semantic-component="ScEmptyState"][data-state="empty"]',
    recordSelector: [
      'button[data-semantic-cell-kind="primary"]:visible',
      '[data-semantic-component="CollectionMobileRecordRow"]:visible',
    ].join(', '),
    recordOpenSelector: [
      'button[data-semantic-cell-kind="primary"]:visible',
      '[data-semantic-component="CollectionMobileRecordRow"] button[data-semantic-action="open-record"]:visible',
    ].join(', '),
    recordTextSelector: '.collection-mobile-record-row__identity',
    expectsRecords: true,
  },
  kanban: {
    csvTokens: ['kanban:', 'tree:kanban'],
    surfaceSelector: '[data-semantic-component="KanbanPage"][data-collection-state]',
    stateAttribute: 'data-collection-state',
    emptySurfaceSelector: '[data-semantic-component="ScEmptyState"][data-state="empty"]',
    recordSelector: '[data-semantic-component="CollectionKanbanRecordCard"]:visible',
    recordTextSelector: 'h3.collection-kanban-record-card__title',
    expectsRecords: true,
  },
  hierarchical: {
    csvTokens: ['tree:hierarchical_worksheet', 'tree:hierarchy'],
    surfaceSelector: '[data-semantic-component="HierarchicalWorksheet"][data-state]',
    stateAttribute: 'data-state',
    emptySurfaceSelector: '[data-semantic-component="ScEmptyState"][data-state="empty"]',
    recordSelector: '[data-semantic-component="HierarchicalWorksheet"] [data-record-id]:not([data-record-id=""])',
    recordTextSelector: 'td',
    recordOpenGesture: 'select_then_action',
    expectsRecords: true,
  },
  form: {
    csvTokens: ['form:form_structure'],
    surfaceSelector: '[data-semantic-component="ContractFormPage"][data-product-page-mode="form"][data-state]',
    stateAttribute: 'data-state',
    emptySurfaceSelector: null,
    recordSelector: null,
    expectsRecords: false,
  },
  // The enterprise catalog declares readiness on its own panel, independently
  // of the generic admin page's section lifecycle.
  enterprise_business_scope: {
    csvTokens: ['admin:enterprise_business_scope'],
    surfaceSelector: '#enterprise-scenario-activation[data-semantic-component="ScenarioActivationPanel"][data-state]:visible',
    stateAttribute: 'data-state',
    expectsRecords: false,
  },
  admin: {
    csvTokens: ['admin:business_config_surface'],
    surfaceSelector: '[data-product-page-mode="admin"]',
    stateAttribute: 'data-page-sections-ready',
    emptySurfaceSelector: null,
    recordSelector: null,
    expectsRecords: false,
  },
  aggregate: {
    csvTokens: ['pivot:', 'graph:'],
    surfaceSelector: '[data-semantic-component="ActionView"][data-collection-state]',
    stateAttribute: 'data-collection-state',
    emptySurfaceSelector: '[data-semantic-component="ScEmptyState"][data-state="empty"]',
    recordSelector: null,
    readableRowSelector: '[data-semantic-component="ActionView"] table tbody tr',
    expectsRecords: false,
  },
  workspace: {
    csvTokens: ['dashboard:', 'scene:', '场景导航入口'],
    surfaceSelector: '[data-semantic-component="MyWorkView"][data-state], [data-role-home][data-state]',
    stateAttribute: 'data-state',
    emptySurfaceSelector: null,
    recordSelector: null,
    expectsRecords: false,
  },
};

// Runtime-declared surface semantic → presentation adapter. The semantic is the
// one the renderer registry publishes
// (frontend/apps/web/src/app/renderers/actionSurfaceRendererRegistry.ts), so
// this table mirrors a declared system registry instead of a page guess.
const SEMANTIC_PRESENTATIONS = {
  table: 'table',
  card: 'kanban',
  workflow_board: 'kanban',
  hierarchy_browser: 'hierarchical',
  hierarchy_planner: 'hierarchical',
  hierarchical_worksheet: 'hierarchical',
  pivot: 'aggregate',
  graph: 'aggregate',
  calendar: 'aggregate',
  gantt: 'aggregate',
  activity: 'aggregate',
  dashboard: 'aggregate',
};

export function declaredPresentations(renderingPath) {
  return Object.keys(PRESENTATIONS).filter(key =>
    PRESENTATIONS[key].csvTokens.some(token => renderingPath.includes(token)));
}

export async function readScenarioCatalog(page, navTarget, request, companyId) {
  const target = navTarget.entry_target;
  if (target?.type !== 'admin_surface' || target.surface !== 'enterprise_business_scope'
      || !target.route || target.route !== navTarget.route) {
    throw new Error('expected the released enterprise business scope target');
  }
  const panel = page.locator(PRESENTATIONS.enterprise_business_scope.surfaceSelector);
  if (await panel.count() !== 1 || await panel.getAttribute('data-state') !== 'ready') {
    throw new Error('enterprise scenario panel is not ready');
  }
  const response = await request?.response();
  const body = response?.status() === 200 ? await response.json() : null;
  const catalog = body?.data?.data ?? body?.data;
  if (body?.ok !== true || catalog?.catalog_status !== 'ready'
      || !Number.isInteger(companyId) || companyId <= 0 || catalog.company_id !== companyId
      || catalog.target_scope?.company_id !== companyId
      || catalog.target_scope.is_global_product_release !== false
      || !Array.isArray(catalog.business_centers) || !Array.isArray(catalog.business_scenarios)) {
    throw new Error('missing, blocked or out-of-scope scenario catalog');
  }
  // The panel only renders centers referenced by a scenario placement.
  const keys = new Set(catalog.business_scenarios.flatMap(row => row.placements.map(p => p.center_key)));
  const expected = catalog.business_centers.filter(center => keys.has(center.key));
  const rendered = await panel.locator('[data-center-key]').evaluateAll(nodes =>
    nodes.map(node => [node.dataset.centerKey, node.dataset.centerStatus]));
  const statuses = new Map(rendered);
  if (!keys.size || new Set(expected.map(center => center.key)).size !== keys.size
      || keys.size !== expected.length || statuses.size !== keys.size
      || rendered.length !== keys.size || expected.some(center => !center.key || !center.status
        || statuses.get(center.key) !== center.status)) {
    throw new Error('rendered centers disagree with scenario catalog');
  }
  return { company_id: companyId, centers: rendered.length, scenarios: catalog.business_scenarios.length };
}

function presentationSpec(presentation) {
  return PRESENTATIONS[presentation] || PRESENTATIONS.table;
}

function presentationSurface(page, presentation) {
  return page.locator(presentationSpec(presentation).surfaceSelector).last();
}

async function presentationStatus(page, presentation) {
  const spec = presentationSpec(presentation);
  return String((await presentationSurface(page, presentation).getAttribute(spec.stateAttribute)) || '');
}

async function rendererHostDeclaration(page) {
  const host = page.locator('.action-surface-renderer-host[data-surface-semantic]').first();
  if (!(await host.count())) return null;
  try {
    return {
      semantic: String((await host.getAttribute('data-surface-semantic', { timeout: 1000 })) || ''),
      requested: String((await host.getAttribute('data-requested-renderer', { timeout: 1000 })) || ''),
      active: String((await host.getAttribute('data-active-renderer', { timeout: 1000 })) || ''),
      status: String((await host.getAttribute('data-renderer-status', { timeout: 1000 })) || ''),
    };
  } catch {
    return null;
  }
}

async function visibleSurfaceFailure(page) {
  const node = page.locator([
    '[data-semantic-state-surface="page"][data-state="error"]',
    '[data-semantic-state-surface="page"][data-contract-gap]',
    '[data-semantic-component="ProductFormErrorSummary"][data-state="error"]',
  ].join(', ')).first();
  if (!(await node.count())) return null;
  const form = page.locator('[data-semantic-component="ContractFormPage"][data-v2-shadow-error]').first();
  const recovery = node.locator('[data-recovery-action]').first();
  const vueDiagnostics = await node.evaluate((element) => {
    let instance = element.__vueParentComponent || element.__vueParent;
    for (let depth = 0; instance && depth < 12; depth += 1, instance = instance.parent) {
      const props = instance.props || {};
      if (!('message' in props) && !('reasonCode' in props) && !('errorCode' in props)) continue;
      return {
        component: String(instance.type?.name || instance.type?.__name || ''),
        title: String(props.title || ''),
        message: String(props.message || ''),
        error_code: props.errorCode ?? null,
        reason_code: String(props.reasonCode || ''),
        trace_id: String(props.traceId || ''),
        error_category: String(props.errorCategory || ''),
        hint: String(props.hint || ''),
      };
    }
    return null;
  }).catch(() => null);
  return {
    text: String((await node.innerText().catch(() => '')) || '').trim().slice(0, 1000),
    error_kind: await node.getAttribute('data-error-kind'),
    contract_gap: await node.getAttribute('data-contract-gap'),
    contract_gap_kind: await node.getAttribute('data-contract-gap-kind'),
    contract_gap_layer: await node.getAttribute('data-contract-gap-layer'),
    recovery_action: await recovery.getAttribute('data-recovery-action', { timeout: 500 }).catch(() => null),
    v2_shadow_error: await form.getAttribute('data-v2-shadow-error', { timeout: 500 }).catch(() => null),
    vue: vueDiagnostics,
  };
}

function runtimeFailureDiagnostics(state, contractBaseline, responseBaseline) {
  return {
    contracts: state.contracts.slice(contractBaseline).slice(-8).map((row) => ({
      url: row.url,
      op: row.op,
      action_id: row.action_id,
      menu_id: row.menu_id,
      model: row.model,
      view_type: row.view_type,
      render_profile: row.render_profile,
      main_data_keys: row.mainDataKeys,
      global_status: row.globalStatus,
      row_rules: row.rowRules,
      workflow_action_count: row.nativeObjectMethods.length,
    })),
    response_failures: state.responseFailures.slice(responseBaseline).slice(-8),
  };
}

// Page-mode declarations that a runtime page root can publish. This mirrors the
// declarations the product ships (ContractFormPage, BusinessConfigSurfaceView),
// never an entry-specific special case.
const PRODUCT_PAGE_MODES = {
  form: 'form',
  admin: 'admin',
};

// Read the presentation the runtime declares, in the order the product
// publishes it: an explicit page-mode declaration, then the action surface
// renderer host, then whichever declared record surface is attached.
export async function detectPresentation(page) {
  const panel = PRESENTATIONS.enterprise_business_scope.surfaceSelector;
  if (await page.locator(panel).count()) {
    return { presentation: 'enterprise_business_scope', declaredBy: panel, semantic: null };
  }
  for (const [mode, presentation] of Object.entries(PRODUCT_PAGE_MODES)) {
    const node = page.locator(`[data-product-page-mode="${mode}"]`).first();
    if (await node.count()) {
      return { presentation, declaredBy: `[data-product-page-mode="${mode}"]`, semantic: null };
    }
  }
  const host = await rendererHostDeclaration(page);
  if (host && SEMANTIC_PRESENTATIONS[host.semantic]) {
    return {
      presentation: SEMANTIC_PRESENTATIONS[host.semantic],
      declaredBy: `action-surface-renderer-host[data-surface-semantic="${host.semantic}"]`,
      semantic: host.semantic,
      host,
    };
  }
  for (const candidate of ['workspace', 'hierarchical', 'kanban', 'table']) {
    if (await page.locator(PRESENTATIONS[candidate].surfaceSelector).count()) {
      return { presentation: candidate, declaredBy: PRESENTATIONS[candidate].surfaceSelector, semantic: null };
    }
  }
  return { presentation: null, declaredBy: null, semantic: null };
}

export async function navigateEntry(page, navTarget) {
  const route = String(navTarget.route || '').trim();
  if (!route) {
    throw new Error(`released entry ${navTarget.menu_xmlid || navTarget.menu_id} published no route`);
  }
  const target = /^https?:\/\//i.test(route)
    ? new URL(route)
    : new URL(`${BASE}${route.startsWith('/') ? route : `/${route}`}`);
  const base = new URL(BASE);
  if (target.origin !== base.origin) {
    throw new Error(`released entry route ${route} escaped the acceptance origin`);
  }
  const menuId = Number(navTarget.menu_id || 0);
  const actionId = Number(navTarget.action_id || 0);
  if (!menuId) {
    throw new Error(`released entry ${navTarget.menu_xmlid || route} published no menu identity`);
  }
  const leafSelector = actionId
    ? `li[data-navigation-node="canonical"][data-navigation-menu-id="${menuId}"][data-navigation-action-id="${actionId}"]`
    : `li[data-navigation-node="canonical"][data-navigation-menu-id="${menuId}"][data-navigation-action-id=""]`;
  const leaf = page.locator(leafSelector).first();
  if (!(await leaf.count())) {
    throw new Error(`released entry ${navTarget.menu_xmlid || menuId} is absent from the rendered navigation`);
  }

  // A user reaches the entry through the navigation tree. Expanding the exact
  // ancestor submenus and clicking the published leaf is materially different
  // from reloading the route directly: the latter bypasses scene initialization
  // and can produce a blank shell even though the menu journey renders.
  const ancestors = await leaf.evaluate((element) => {
    const keys = [];
    for (let parent = element.parentElement; parent; parent = parent.parentElement) {
      if (parent.matches?.('[data-navigation-node="canonical"][data-navigation-key]')) {
        keys.push(parent.getAttribute('data-navigation-key'));
      }
    }
    return keys.reverse();
  });
  for (let index = 0; index < ancestors.length; index += 1) {
    const child = index + 1 < ancestors.length
      ? page.locator(`[data-navigation-key="${ancestors[index + 1]}"]`).first()
      : leaf;
    if (await child.isVisible()) continue;
    const toggle = page.locator(
      `[data-navigation-key="${ancestors[index]}"] [data-navigation-toggle="submenu"]`,
    ).first();
    await toggle.waitFor({ state: 'visible', timeout: 5000 });
    await toggle.click();
    await child.waitFor({ state: 'visible', timeout: 5000 });
  }
  await leaf.locator('.navigation-node__label').click({ timeout: 5000 });
  const matchesTarget = (url) => releasedEntryMatchesUrl(navTarget, target, url);
  await page.waitForURL(matchesTarget, { timeout: 10000 });
  return matchesTarget;
}

async function awaitEntrySurface(page) {
  const deadline = Date.now() + SURFACE_TIMEOUT_MS;
  while (Date.now() < deadline) {
    const failure = await visibleSurfaceFailure(page);
    if (failure) return { failure, detected: null };
    const detected = await detectPresentation(page);
    if (detected.presentation) return { failure: null, detected };
    await sleep(150);
  }
  return { failure: await visibleSurfaceFailure(page), detected: await detectPresentation(page) };
}

async function awaitPresentation(page, presentation) {
  const spec = presentationSpec(presentation);
  const surface = presentationSurface(page, presentation);
  const deadline = Date.now() + SURFACE_TIMEOUT_MS;
  let status = '';
  while (Date.now() < deadline) {
    if (await visibleSurfaceFailure(page)) return 'error';
    status = String((await surface.getAttribute(spec.stateAttribute, { timeout: 500 }).catch(() => '')) || '');
    if (status && status !== 'loading') break;
    await sleep(150);
  }
  return status;
}

async function readPaging(page, entryKey, presentation) {
  const footer = page.locator('[data-semantic-component="CollectionPaginationFooter"]').last();
  if (!(await footer.count())) {
    observations.push({ entry: entryKey, stage: 'paging', skipped: true, reason: 'no declared pagination footer' });
    return;
  }
  await footer.waitFor({ state: 'attached', timeout: 5000 });
  const mode = String((await footer.getAttribute('data-pagination-mode')) || '');
  const state = String((await footer.getAttribute('data-state')) || '');
  const regionLabel = String((await footer.getAttribute('aria-label')) || '');
  const totalText = String((await footer.locator('.pagination-total').first().textContent().catch(() => '')) || '').trim();
  const rows = await renderedRecordCount(page, presentation);
  const parsedTotal = Number((totalText.match(/\d+/) || [])[0] || NaN);
  observations.push({ entry: entryKey, stage: 'paging', mode, state, region_label: regionLabel, total: totalText, rows_on_page: rows });
  if (!mode) fail(`${entryKey}: pagination footer published no data-pagination-mode`);
  if (state !== 'ready') fail(`${entryKey}: pagination footer state=${state || 'unknown'}, not ready`);
  if (!regionLabel) fail(`${entryKey}: pagination footer published no region label`);
  if (!Number.isFinite(parsedTotal)) fail(`${entryKey}: record-count text ${JSON.stringify(totalText)} carries no count`);
  if (parsedTotal < rows) fail(`${entryKey}: declared total ${parsedTotal} < ${rows} rendered rows`);
  if (parsedTotal > rows && mode !== 'paged') {
    fail(`${entryKey}: multi-page collection (total ${parsedTotal} > ${rows}) not declared mode=paged (mode=${mode || 'unknown'})`);
  }
}

// The rendered record count is read from the declared record surface of the
// active presentation: table rows carry `data-semantic-cell-kind="primary"`,
// kanban records are the declared `CollectionKanbanRecordCard` nodes,
// hierarchical worksheet rows declare `data-record-id`.
async function renderedRecordCount(page, presentation) {
  const spec = presentationSpec(presentation);
  if (!spec.recordSelector) return 0;
  return await page.locator(spec.recordSelector).count();
}

async function firstRecordText(page, presentation) {
  const spec = presentationSpec(presentation);
  if (!spec.recordSelector) return '';
  const node = page.locator(spec.recordSelector).first();
  if (!(await node.count())) return '';
  if (spec.recordTextSelector) {
    const parts = node.locator(spec.recordTextSelector);
    const count = Math.min(await parts.count(), 6);
    for (let index = 0; index < count; index += 1) {
      const text = String((await parts.nth(index).textContent().catch(() => '')) || '').trim();
      if (text) return text;
    }
  }
  for (const attribute of ['title', 'aria-label']) {
    const value = await node.getAttribute(attribute);
    if (value && value.trim()) return value.trim();
  }
  return String((await node.textContent().catch(() => '')) || '').trim();
}

// The declared search surface is the collection header search field: ListPage
// emits `input[placeholder*="搜索关键字"]`, the product list header emits
// `input[type="search"]`. Both are the same declared query control.
function declaredSearchInput(page) {
  return page.locator('input[type="search"]:visible, input[placeholder*="搜索"]:visible').first();
}

async function searchAndVerify(page, entryKey, term, presentation) {
  const search = declaredSearchInput(page);
  if (!(await search.count())) {
    fail(`${entryKey}: entry list did not expose the declared search field`);
    return;
  }
  await search.fill(term);
  await page.getByRole('button', { name: /^搜索$/ }).first().click();
  await sleep(1200);
  const status = await presentationStatus(page, presentation);
  const rows = await renderedRecordCount(page, presentation);
  observations.push({ entry: entryKey, stage: 'search', term, status, rows });
  if (status === 'error') fail(`${entryKey}: search by the rendered row identity surfaced an error state`);
  if (rows < 1) fail(`${entryKey}: search by the rendered row identity returned ${rows} rows`);
  const clear = page.getByRole('button', { name: /^清除$/ }).first();
  if (await clear.count()) {
    await clear.click().catch(() => {});
    await sleep(600);
  } else {
    await search.fill('').catch(() => {});
    await page.getByRole('button', { name: /^搜索$/ }).first().click().catch(() => {});
    await sleep(600);
  }
}

async function waitForRecordContract(state, sinceIndex, timeout = DETAIL_TIMEOUT_MS) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    for (let index = state.contracts.length - 1; index >= sinceIndex; index -= 1) {
      const row = state.contracts[index];
      if (row && Number(row.mainData && row.mainData.id) > 0) return row;
    }
    await sleep(300);
  }
  return null;
}

// A form workspace (create/edit) declares its record through a model contract
// envelope (`op=model`), not through a first-row open. Its mainData carries the
// declared default field values, which is exactly the read-back the form
// entries claim.
async function waitForModelContract(state, sinceIndex, model, timeout = DETAIL_TIMEOUT_MS) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    for (let index = state.contracts.length - 1; index >= sinceIndex; index -= 1) {
      const row = state.contracts[index];
      if (row && row.op === 'model' && (!model || row.model === model)) return row;
    }
    await sleep(300);
  }
  return null;
}

async function openFirstRecord(page, state, presentation) {
  const spec = presentationSpec(presentation);
  if (!spec.recordSelector) return null;
  const node = page.locator(spec.recordOpenSelector || spec.recordSelector).first();
  if (!(await node.count())) return null;
  const since = state.contracts.length;
  const rowId = Number(
    (await node.getAttribute('data-record-key'))
    || (await node.getAttribute('data-record-id'))
    || (await node.getAttribute('data-record'))
    || 0,
  );
  const rowActionId = Number(
    [...state.contracts].reverse().find((row) => Array.isArray(row.rowRules) && row.rowRules.length)?.action_id || 0,
  );
  const declaredScene = declaredRowSceneNavigation(state.contracts, rowActionId, rowId);
  const gesture = spec.recordOpenGesture || 'click';
  if (gesture === 'select_then_action') {
    // The worksheet selects a row on a single click and publishes a declared
    // `record.open` action for the selected row; a double click opens directly.
    await node.click();
    await sleep(500);
    const openAction = page.locator('[data-semantic-action="record.open"]:visible').first();
    if (await openAction.count()) await openAction.click();
    else await node.dblclick();
  } else if (gesture === 'dblclick') {
    await node.dblclick();
  } else {
    await node.click();
  }
  await sleep(500);
  if (declaredScene) {
    const deadline = Date.now() + DETAIL_TIMEOUT_MS;
    while (Date.now() < deadline) {
      if (sceneNavigationMatchesUrl(declaredScene, page.url(), BASE)) {
        const sceneError = page.locator('[data-semantic-component="SceneView"][data-state="error"]:visible').first();
        if (!(await sceneError.count())) return { sceneNavigation: declaredScene };
      }
      await sleep(300);
    }
  }
  const contract = await waitForRecordContract(state, since);
  return contract ? { contract } : null;
}

// The collection surface's create/edit affordance is not a page decision: the
// contract declares `effectiveRecordCapabilities` and the surface must render
// exactly what that declaration allows. This binds the declaration the entry's
// own list contract published to the declaration the rendered surface carries,
// so neither side can drift without failing the entry. It never invents an
// expectation: a capability the contract does not publish is not asserted.
function declaredCollectionCapabilities(state, actionId) {
  const rows = state.contracts.filter((row) => Number(row.action_id) === Number(actionId));
  for (let index = rows.length - 1; index >= 0; index -= 1) {
    const row = rows[index];
    const effective = row.effectiveRecordCapabilities || {};
    const modelRights = (row.globalStatus && row.globalStatus.modelRights) || {};
    if (Object.keys(effective).length || Object.keys(modelRights).length) {
      const directCreate = effective.create === true;
      const createRule = row.createRule || null;
      const target = createRule && createRule.target && typeof createRule.target === 'object'
        ? createRule.target : {};
      const targetType = String(target.type || '').trim();
      const authorized = Boolean(
        createRule
        && createRule.allowed
        && createRule.authorizationAllowed
        && createRule.entitlementEvaluated
      );
      const delegatedAction = authorized
        && targetType === 'action'
        && Number.isInteger(Number(target.action_id)) && Number(target.action_id) > 0
        && Number.isInteger(Number(target.menu_id)) && Number(target.menu_id) > 0;
      const directRecordCreate = authorized && targetType === 'record_create' && directCreate;
      return {
        create: delegatedAction || directRecordCreate,
        direct_create: directCreate,
        delegated_create: delegatedAction,
        create_target_type: targetType,
        create_action_id: delegatedAction ? Number(target.action_id) : null,
        create_menu_id: delegatedAction ? Number(target.menu_id) : null,
        write: modelRights.write === true,
        contract_url: row.url,
      };
    }
  }
  return null;
}

// Bind a record ui.contract.v2 envelope to the entry result. Company and
// declared workflow actions are read from the envelope, never invented.
function applyRecordContract(record, contract, behaviour, sessionCompany, entryKey) {
  const companyId = Number(contract.mainData.company_id || 0) || null;
  record.record_id = Number(contract.mainData.id);
  record.record_company_id = companyId;
  record.workflow_actions = contract.nativeObjectMethods;
  if (sessionCompany && companyId && companyId !== sessionCompany) {
    fail(`${entryKey}: record company ${companyId} != session company ${sessionCompany}`);
  }
  if (behaviour.expect_write === true && !(record.workflow_actions && record.workflow_actions.length)) {
    fail(`${entryKey}: overlay declares a mutating expectation but the record contract offers no action`);
  }
}

// One entry's full read-only journey. Kept as a single unit so that a locator
// timeout or an unexpected DOM shape fails only this entry and the batch keeps
// covering its siblings.
export async function runEntry(page, state, row, behaviour, sessionCompany) {
  const entryKey = row.menu_xmlid;
  const navTarget = findReleasedNavigationTargetByMenuXmlid(state.nav, row.menu_xmlid, row.action_xmlid)
    || (!row.action_xmlid ? findReleasedNavigationTargetBySceneKey(state.nav, row.scene_key) : null)
    || (!row.action_xmlid ? runtimeRoleSceneTarget(state.roleSurface, row) : null);
  if (!navTarget) {
    const declaration = state.exposureDeclared.get(entryKey);
    if (declaration) {
      // The governed registry declares this entry as existing but not delivered
      // to any business role (or awaiting runtime authority resolution). The
      // absence is therefore a registered declaration, not a probe failure; it
      // is recorded with its registry reason and never counted as a pass.
      observations.push({
        entry: entryKey, stage: 'exposure_declaration', status: 'declared',
        kind: declaration.kind, reason: declaration.reason,
        source: state.exposureSource,
      });
      return {
        entry: entryKey, label: row.label, status: 'declared',
        declaration: declaration.kind,
      };
    }
    observations.push({
      entry: entryKey,
      stage: 'entry_navigation',
      status: 'not_reachable_for_acting_role',
      action_xmlid: row.action_xmlid,
      menu_xmlid: row.menu_xmlid,
      reason: 'The acting role did not publish this entry; this is a role coverage gap, not a global release assertion.',
    });
    return {
      entry: entryKey, label: row.label, status: 'unreachable',
      assertions: {
        entry_navigation: 'not_reachable_for_acting_role',
        presentation: 'not_run',
        collection: 'not_run',
        detail: 'not_run',
        write: 'not_run',
        navigation_denial: 'not_run',
        direct_access_denial: 'not_run',
      },
    };
  }
  const assertions = {
    entry_navigation: 'not_run',
    presentation: 'not_run',
    collection: 'not_run',
    detail: 'not_run',
    write: behaviour.expect_write === true ? 'not_run' : 'not_applicable',
    navigation_denial: 'not_run',
    direct_access_denial: 'not_run',
  };
  const contractBaseline = state.contracts.length;
  const responseBaseline = state.responseFailures.length;
  // Never use an earlier page's catalog, even on a same-session retry.
  state.scenarioCatalogRequest = null;
  trace('entry-navigate', { entry: entryKey, route: navTarget.route });
  const matchesTarget = await navigateEntry(page, navTarget);
  trace('entry-navigation-loaded', { entry: entryKey, url: page.url() });
  const settled = await awaitEntrySurface(page);
  if (!matchesTarget(new URL(page.url()))) {
    throw new Error(`${entryKey}: navigation settled on ${new URL(page.url()).pathname} instead of ${navTarget.route}`);
  }
  assertions.entry_navigation = 'passed';
  trace('entry-surface-settled', {
    entry: entryKey,
    presentation: settled.detected?.presentation || null,
    failure: Boolean(settled.failure),
  });
  const sceneError = page.locator('[data-semantic-component="SceneView"][data-state="error"]:visible').first();
  if (settled.failure || await sceneError.count()) {
    const message = settled.failure?.text
      || String((await sceneError.innerText().catch(() => '')) || '').trim().slice(0, 500);
    assertions.presentation = 'error';
    fail(`${entryKey}: the scene surface rendered its declared error state: ${message}`);
    return {
      entry: entryKey, label: row.label, menu_id: navTarget.menu_id, action_id: navTarget.action_id,
      route: navTarget.route, scene_key: navTarget.scene_key,
      entry_target_type: navTarget.entry_target_type, status: 'scene-error', assertions,
      surface_failure: await visibleSurfaceFailure(page),
      runtime_diagnostics: runtimeFailureDiagnostics(state, contractBaseline, responseBaseline),
    };
  }
  const detected = settled.detected || await detectPresentation(page);
  const presentation = detected.presentation;
  if (!presentation) {
    fail(`${entryKey}: the runtime declared no recognised presentation surface (declared by ${detected.declaredBy || 'nothing'})`);
    return {
      entry: entryKey, label: row.label, menu_id: navTarget.menu_id, action_id: navTarget.action_id,
      route: navTarget.route, scene_key: navTarget.scene_key,
      entry_target_type: navTarget.entry_target_type,
      status: 'unknown-presentation', assertions,
      surface_failure: await visibleSurfaceFailure(page),
      runtime_diagnostics: runtimeFailureDiagnostics(state, contractBaseline, responseBaseline),
    };
  }
  assertions.presentation = 'passed';
  if (detected.host) {
    observations.push({
      entry: entryKey, stage: 'renderer', semantic: detected.host.semantic,
      requested: detected.host.requested, active: detected.host.active, status: detected.host.status,
    });
    if (detected.host.status === 'unsupported') {
      fail(`${entryKey}: runtime declared an unsupported action surface renderer (${detected.host.requested || detected.host.semantic})`);
    }
  }
  // Declaration-versus-behaviour: the presentation the runtime activated must be
  // one the entry declares in its rendering_path, and an overlay that names a
  // presentation must agree with what the runtime declared.
  const declaredPath = String(row.rendering_path || '');
  const declared = declaredPresentations(declaredPath);
  if (declared.includes('enterprise_business_scope') !== (presentation === 'enterprise_business_scope')) {
    throw new Error(`${entryKey}: enterprise business scope and record presentations cannot substitute for each other`);
  }
  if (declaredPath && !declared.includes(presentation)) {
    fail(`${entryKey}: runtime activated presentation "${presentation}" (${detected.declaredBy}) not declared in rendering_path: ${declaredPath}`);
  }
  if (behaviour.presentation && behaviour.presentation !== presentation) {
    fail(`${entryKey}: overlay declares presentation "${behaviour.presentation}" but the runtime activated "${presentation}" (${detected.declaredBy})`);
  }
  const spec = presentationSpec(presentation);
  const status = await awaitPresentation(page, presentation);
  trace('entry-presentation-ready', { entry: entryKey, presentation, status });
  const record = {
    entry: entryKey, label: row.label, menu_id: navTarget.menu_id,
    action_id: navTarget.action_id, route: navTarget.route, scene_key: navTarget.scene_key,
    entry_target_type: navTarget.entry_target_type, presentation, list_status: status,
    assertions,
  };
  if (presentation === 'enterprise_business_scope') {
    if (status !== 'ready') throw new Error(`${entryKey}: scenario panel status ${status}`);
    record.catalog = await readScenarioCatalog(page, navTarget, state.scenarioCatalogRequest, sessionCompany);
    assertions.collection = 'passed';
    assertions.detail = 'passed';
    return record;
  }
  if (presentation === 'form') {
    const formError = page.locator(
      '[data-semantic-component="ProductFormErrorSummary"][data-state="error"]:visible',
    ).first();
    if (await formError.count()) {
      const message = String((await formError.innerText().catch(() => '')) || '').trim().slice(0, 500);
      assertions.collection = 'error';
      fail(`${entryKey}: the form surface rendered a blocking error state: ${message}`);
      record.status = 'form-error';
      record.list_status = 'error';
      record.surface_failure = await visibleSurfaceFailure(page);
      record.runtime_diagnostics = runtimeFailureDiagnostics(state, contractBaseline, responseBaseline);
      observations.push({
        entry: entryKey,
        stage: 'form_error',
        message,
      });
      return record;
    }
  }
  if (status === 'error') {
    assertions.collection = 'error';
    record.status = 'surface-error';
    record.surface_failure = await visibleSurfaceFailure(page);
    record.runtime_diagnostics = runtimeFailureDiagnostics(state, contractBaseline, responseBaseline);
    fail(`${entryKey}: ${presentation} surface rendered the declared error state`);
    return record;
  }
  if (status === 'loading') {
    assertions.collection = 'loading';
    record.status = 'surface-loading';
    fail(`${entryKey}: ${presentation} surface never left the declared loading state`);
    return record;
  }
  assertions.collection = status || 'ready';
  await readPaging(page, entryKey, presentation);
  trace('entry-paging-read', { entry: entryKey });
  const rendered = await renderedRecordCount(page, presentation);
  record.records_rendered = rendered;
  if (spec.expectsRecords && status === 'ok' && rendered < 1) {
    fail(`${entryKey}: declared collection state ok but no declared record surface was rendered`);
  }
  if (spec.expectsRecords && status === 'empty' && rendered > 0) {
    fail(`${entryKey}: declared collection state empty but ${rendered} record surface(s) were rendered`);
  }
  if (presentation === 'table' || presentation === 'kanban') {
    const declared = declaredCollectionCapabilities(state, navTarget.action_id);
    const surface = page.locator('[data-semantic-component="ActionView"]').first();
    const observedCreate = await surface.getAttribute('data-can-create');
    const observedEdit = await surface.getAttribute('data-can-edit');
    record.declared_collection_capabilities = declared;
    record.observed_create_capability = observedCreate;
    record.observed_edit_capability = observedEdit;
    observations.push({
      entry: entryKey, stage: 'collection_capability',
      declared_create: declared ? declared.create : null,
      declared_write: declared ? declared.write : null,
      observed_create: observedCreate, observed_edit: observedEdit,
      contract_url: declared ? declared.contract_url : '',
    });
    if (!declared) {
      fail(`${entryKey}: the collection surface published no declared collection capability contract`);
    } else if (observedCreate !== String(declared.create)) {
      fail(`${entryKey}: declared create authority=${declared.create} does not match the rendered surface declaration=${observedCreate}`);
    } else if (observedEdit !== String(declared.write)) {
      fail(`${entryKey}: declared edit authority=${declared.write} does not match the rendered surface declaration=${observedEdit}`);
    }
  }
  if (presentation === 'aggregate') {
    // A report entry declares a pivot/graph surface; the product still promises
    // a readable records surface. Record its declared state and readable rows.
    const readableRows = await page.locator(spec.readableRowSelector || '').count().catch(() => 0);
    record.readable_rows = readableRows;
    observations.push({
      entry: entryKey, stage: 'aggregate_surface', state: status, readable_rows: readableRows,
      active_renderer: detected.host ? detected.host.active : null,
    });
  }
  // When the declared surface publishes `empty` the product is stating there is
  // no record to open. Lock that declaration to the rendered behaviour: the
  // surface must give way to the declared empty-state component. This is a
  // declaration→behaviour binding, not a selector-literal assertion.
  if (status === 'empty') {
    let emptyStateRendered = true;
    if (spec.emptySurfaceSelector) emptyStateRendered = (await page.locator(spec.emptySurfaceSelector).count()) > 0;
    observations.push({
      entry: entryKey, stage: 'empty_state',
      declared: `${spec.stateAttribute}=empty`, empty_state_component: emptyStateRendered,
    });
    if (!emptyStateRendered) {
      fail(`${entryKey}: surface declared empty but no declared empty-state component was rendered`);
    }
  }
  if (spec.searchable !== false && status === 'ok' && rendered > 0) {
    const term = await firstRecordText(page, presentation);
    if (term) await searchAndVerify(page, entryKey, term, presentation);
  }
  if (behaviour.detail) {
    if (presentation === 'workspace') {
      assertions.detail = 'not_applicable_workspace';
      observations.push({
        entry: entryKey,
        stage: 'detail',
        skipped: true,
        reason: 'workspace surface has no record-detail assertion',
      });
    } else if (presentation === 'form') {
      // A form workspace declares its record through the model contract
      // envelope: the surface declares the model, and the contract carries the
      // declared default field values (create) or the declared record (edit).
      const surface = page.locator(PRESENTATIONS.form.surfaceSelector).first();
      const formModel = String((await surface.getAttribute('data-form-model')) || '');
      const formRecord = String((await surface.getAttribute('data-form-record')) || '');
      record.form_model = formModel;
      record.form_record = formRecord;
      if (row.model && formModel && formModel !== row.model) {
        fail(`${entryKey}: form surface declared model ${formModel} != matrix model ${row.model}`);
      }
      const envelope = await waitForModelContract(state, contractBaseline, row.model || formModel);
      if (!envelope) {
        assertions.detail = 'failed';
        fail(`${entryKey}: form surface published no declared model contract envelope (ui.contract.v2 op=model)`);
      } else {
        assertions.detail = 'passed';
        record.contract_view_type = envelope.view_type;
        record.contract_render_profile = envelope.render_profile;
        record.main_data_fields = envelope.mainDataKeys;
        if (formRecord === 'new') {
          if (envelope.render_profile !== 'create') {
            fail(`${entryKey}: create workspace declared render_profile=${envelope.render_profile || 'unknown'}, not create`);
          }
          if (!envelope.mainDataKeys.length) {
            fail(`${entryKey}: create workspace model contract declared no default field values`);
          }
        } else if (Number(envelope.mainData.id || 0) !== Number(formRecord)) {
          fail(`${entryKey}: form contract mainData id ${envelope.mainData.id} != declared form record ${formRecord}`);
        }
      }
    } else if (!spec.expectsRecords) {
      // An aggregated report surface has no declared first row to open; read
      // back whichever record ui.contract.v2 envelope this entry produced
      // instead of fabricating a row.
      const contract = await waitForRecordContract(state, contractBaseline);
      if (!contract) {
        assertions.detail = 'skipped_not_executed';
        observations.push({
          entry: entryKey, stage: 'detail', skipped: true,
          reason: `${presentation} surface published no record ui.contract.v2 envelope`,
        });
      } else {
        assertions.detail = 'passed';
        applyRecordContract(record, contract, behaviour, sessionCompany, entryKey);
      }
    } else if (rendered < 1) {
      // The declared collection published no record surface, so there is no
      // first row to open by design (a legitimate empty state for the acting
      // company's data). Record the skipped read-back instead of fabricating a
      // failure; the readiness/empty declaration above already locked the fact.
      assertions.detail = 'skipped_empty';
      observations.push({
        entry: entryKey, stage: 'detail', skipped: true,
        reason: `declared collection state ${status || 'unknown'} rendered ${rendered} record surface(s)`,
      });
    } else {
      trace('entry-detail-open', { entry: entryKey, presentation });
      const opened = await openFirstRecord(page, state, presentation);
      trace('entry-detail-complete', { entry: entryKey, opened: Boolean(opened) });
      if (!opened) {
        assertions.detail = 'failed';
        record.runtime_diagnostics = runtimeFailureDiagnostics(state, contractBaseline, responseBaseline);
        fail(`${entryKey}: record ui.contract.v2 envelope was not observed after opening the first row`);
      } else if (opened.sceneNavigation) {
        assertions.detail = 'passed';
        record.detail_navigation = opened.sceneNavigation;
      } else {
        assertions.detail = 'passed';
        applyRecordContract(record, opened.contract, behaviour, sessionCompany, entryKey);
      }
    }
  } else {
    assertions.detail = 'not_applicable';
  }
  return record;
}

// One observation document for the whole run. `completeness` is explicit: a
// `partial` document proves only the entries it carries, and the recorder must
// never lift an unobserved entry to a pass or to a failure on the strength of
// the surface verdict alone.
function assertionSummary(entries, observed) {
  const stages = [
    'entry_navigation', 'presentation', 'collection', 'detail', 'write',
    'navigation_denial', 'direct_access_denial',
  ];
  const summary = Object.fromEntries(stages.map((stage) => [stage, {}]));
  for (const entry of entries) {
    for (const stage of stages) {
      const status = String(entry?.assertions?.[stage] || 'not_recorded');
      summary[stage][status] = (summary[stage][status] || 0) + 1;
    }
  }
  summary.navigation_denial_checked = observed.filter((row) => (
    row.stage === 'authority_negative' && row.skipped !== true && Number(row.checked_entries || 0) > 0
  )).length;
  summary.direct_access_denial_checked = observed.filter((row) => (
    row.stage === 'authority_negative_direct_access'
  )).length;
  return summary;
}

export function releasedNavigationLeaves(nav) {
  const rows = [];
  const pending = Array.isArray(nav) ? [...nav] : [];
  while (pending.length) {
    const node = pending.shift();
    if (!node || typeof node !== 'object') continue;
    const meta = node.meta && typeof node.meta === 'object' ? node.meta : {};
    const entryTarget = node.entry_target && typeof node.entry_target === 'object'
      ? node.entry_target
      : meta.entry_target && typeof meta.entry_target === 'object' ? meta.entry_target : {};
    const children = Array.isArray(node.children) ? node.children : [];
    if (!children.length) {
      rows.push({
        menu_xmlid: String(node.menu_xmlid || meta.menu_xmlid || '').trim(),
        action_xmlid: String(node.action_xmlid || meta.action_xmlid || '').trim(),
        menu_id: Number(node.menu_id || meta.menu_id || 0),
        action_id: Number(node.action_id || meta.action_id || 0),
        route: String(node.route || meta.route || entryTarget.route || '').trim(),
        scene_key: String(node.scene_key || meta.scene_key || entryTarget.scene_key || '').trim(),
        entry_target_type: String(entryTarget.type || '').trim(),
      });
    }
    pending.push(...children);
  }
  return rows;
}

function buildOutput({ selected, mutating, servedRevisionId, servedBundle, sessionCompany, state, summary, completeness }) {
  const releasedLeaves = releasedNavigationLeaves(state.nav);
  return {
    schema: 'business_entry_matrix_browser.v1',
    generated_at: new Date().toISOString(),
    target_sha: EXPECTED_SHA,
    served_revision: servedRevisionId,
    frontend_build_sha256: servedBundle,
    reuse_identity_key: BUNDLE_FINGERPRINT.test(EXPECTED_BUNDLE) ? 'frontend_build_sha256' : 'served_revision',
    base_url: BASE,
    database: DB,
    login: LOGIN,
    session_company_id: sessionCompany,
    acting: {
      login: state.actorLogin,
      company_id: sessionCompany,
      role_xmlids: state.roleXmlids,
      role_codes: state.roleSurface?.role_codes || [],
      landing_entry_target: state.roleSurface?.landing_entry_target || null,
      role_home_menu_xmlids: state.roleSurface?.role_home_menu_xmlids || [],
    },
    released_navigation: {
      leaf_count: releasedLeaves.length,
      action_leaf_count: releasedLeaves.filter((entry) => entry.action_id > 0).length,
      scene_leaf_count: releasedLeaves.filter((entry) => entry.action_id === 0 && entry.scene_key).length,
      leaves: releasedLeaves,
    },
    observation_binding: EXECUTION_BINDING,
    completeness,
    viewport: VIEWPORT,
    selection: {
      domain: DOMAIN_FILTER || null,
      keys: KEYS_FILTER,
      entries: selected.map((entry) => entry.row.menu_xmlid),
      mutating: mutating.map((entry) => entry.row.menu_xmlid),
    },
    entries: summary,
    assertion_summary: assertionSummary(summary, observations),
    observations,
    console_errors: consoleErrors,
    problems,
    ok: matrixSucceeded({ completeness, problems, entries: summary }),
  };
}

function persistOutput(output) {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  fs.writeFileSync(SUMMARY_PATH, `${JSON.stringify(output, null, 2)}\n`);
  return output;
}

function appendEntry(record) {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  fs.appendFileSync(ENTRIES_PATH, `${JSON.stringify(record)}\n`);
}

// Resume support: a previous partial document for the same identity already
// holds conclusions for part of this selection. Reusing them stops an
// interrupted pass from being re-walked, while any identity change (served
// bundle, target revision, database, selected keys) starts a clean observation.
function restorePartialObservation({ summary, acting }) {
  if (!fs.existsSync(SUMMARY_PATH)) return 0;
  let previous;
  try { previous = JSON.parse(fs.readFileSync(SUMMARY_PATH, 'utf8')); } catch { return 0; }
  try {
    validateObservationBinding(previous, { execute: KEYS_FILTER, observation_binding: EXECUTION_BINDING }, EXECUTION_BINDING);
    if (JSON.stringify(previous.acting) !== JSON.stringify(acting)) return 0;
  } catch { return 0; }
  const sameIdentity = previous.schema === 'business_entry_matrix_browser.v1'
    && String(previous.target_sha || '') === EXPECTED_SHA
    && String(previous.base_url || '') === BASE
    && String(previous.database || '') === DB
    && String(previous.login || '') === LOGIN
    && JSON.stringify((previous.selection || {}).keys || []) === JSON.stringify(KEYS_FILTER);
  const previousBundle = String(previous.frontend_build_sha256 || '').toLowerCase();
  const bundleMatches = !previousBundle || !EXPECTED_BUNDLE || previousBundle === EXPECTED_BUNDLE;
  // Only conclusions that belong to the *current* selection are resumed. A
  // narrower follow-up pass must not re-import a sibling batch's verdicts or
  // problems, which would let an unaffected entry's failure mark this pass.
  const relevant = (previous.entries || []).filter((record) => record && record.entry
    && (!KEYS_FILTER.length || KEYS_FILTER.includes(String(record.entry))));
  // Nothing was concluded for this selection last time (an early fatal), so
  // there is no entry to reuse and no conclusion worth carrying forward.
  if (!sameIdentity || !bundleMatches || !relevant.length) return 0;
  const relevantKeys = new Set(relevant.map((record) => String(record.entry)));
  const ownsCurrentSelection = (owner) => !KEYS_FILTER.length || relevantKeys.has(owner);
  let restored = 0;
  const seen = new Set(summary.map((record) => record.entry));
  for (const record of relevant) {
    if (seen.has(record.entry)) continue;
    seen.add(record.entry);
    summary.push(record);
    restored += 1;
  }
  for (const problem of previous.problems || []) {
    // An entry-scoped problem is kept only for an entry this pass resumed; an
    // authority-level problem names no entry and is always carried forward.
    const text = String(problem);
    const owner = text.split(':', 1)[0];
    const surfaceLevel = text.startsWith('authority:') || text.startsWith('fatal:');
    if (surfaceLevel || ownsCurrentSelection(owner)) problems.push(problem);
  }
  for (const observation of previous.observations || []) {
    if (!observation || !observation.entry || ownsCurrentSelection(String(observation.entry))) {
      observations.push(observation);
    }
  }
  for (const error of previous.console_errors || []) consoleErrors.push(error);
  return restored;
}

// An interrupted process must still leave the conclusions it reached. The
// signal handlers use the writer main installs once the identity is bound.
let partialWriter = null;
function writePartial(reason) {
  if (!partialWriter) return false;
  try { partialWriter(reason); return true; } catch { return false; }
}
for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, () => {
    const persisted = writePartial(signal);
    process.stdout.write(`[business-entry-matrix] INTERRUPTED ${signal}: ${persisted ? 'persisted the completed entries as a partial observation' : 'no identity bound yet, nothing to persist'}\n`);
    process.exit(130);
  });
}

async function deniedRoleNavigation(deniedRole) {
  const context = await browser.newContext({
    locale: 'zh-CN',
    ...(VIEWPORT ? { viewport: VIEWPORT } : {}),
  });
  const page = await context.newPage();
  const state = { user: null, nav: null, contracts: [], responseFailures: [] };
  attachCapture(page, state);
  try {
    await page.goto(matrixLoginUrl(BASE), { waitUntil: 'domcontentloaded' });
    const inputs = page.locator('input');
    await inputs.nth(0).fill(deniedRole);
    await inputs.nth(1).fill(PASSWORD);
    await page.getByRole('button', { name: /^登录$/ }).click();
    await page.waitForFunction(() => !location.pathname.includes('/login'), null, { timeout: 30000 });
    const deadline = Date.now() + 15000;
    while (Date.now() < deadline && !state.nav) await sleep(300);
    return state;
  } catch (error) {
    return { ...state, error: String(error && error.message) };
  } finally {
    await context.close().catch(() => {});
  }
}

async function deniedRoleNavigations(roles) {
  const observations = {};
  let cursor = 0;
  async function worker() {
    while (cursor < roles.length) {
      const index = cursor;
      cursor += 1;
      const role = roles[index];
      observations[role] = await deniedRoleNavigation(role);
    }
  }
  await Promise.all(
    Array.from({ length: Math.min(NEGATIVE_ROLE_CONCURRENCY, roles.length) }, () => worker()),
  );
  return observations;
}

async function dismissTransientDialogs(page) {
  const dialog = page.locator('[role="dialog"]:visible').first();
  if (!(await dialog.count())) return;
  for (let attempt = 0; attempt < 2; attempt += 1) {
    await page.keyboard.press('Escape').catch(() => {});
    await sleep(150);
    if (!(await dialog.count())) return;
  }
}

async function main() {
  if (!BASE) throw new Error('SC_ACCEPTANCE_FRONTEND_URL is required');
  if (!EXPECTED_SHA) throw new Error('SC_ACCEPTANCE_TARGET_SHA is required');
  if (!LOGIN || !PASSWORD) throw new Error('ACCEPTANCE_LOGIN and ACCEPTANCE_PASSWORD are required');

  const matrix = loadMatrix(CSV_PATH);
  const overlay = loadOverlay(OVERLAY_PATH);
  const exposure = loadExposureRegistry();
  const selected = selectEntries(matrix, overlay, {
    skipPassed: SKIP_PASSED, keys: KEYS_FILTER, domain: DOMAIN_FILTER,
  });
  const sceneRows = loadDeclaredSceneEntries(EXPOSURE_REGISTRY_PATH).filter((row) => {
    if (matrix.some((entry) => entry.menu_xmlid === row.menu_xmlid)) return false;
    if (KEYS_FILTER.length) return KEYS_FILTER.includes(row.menu_xmlid);
    return !DOMAIN_FILTER;
  });
  for (const row of sceneRows) {
    selected.push({
      row,
      behaviour: sceneBehaviour(overlay, row.menu_xmlid),
    });
  }
  if (!selected.length) throw new Error('no entry selected from the matrix (check SC_ENTRY_MATRIX_DOMAIN / KEYS)');
  const mutating = selected.filter((entry) => entry.behaviour.expect_write === true);
  if (mutating.length && WRITE_CONFIRM !== WRITE_CONFIRM_TOKEN) {
    throw new Error(
      `selected entries declare a mutating expectation; set SC_ENTRY_WRITE_CONFIRM=${WRITE_CONFIRM_TOKEN}`,
    );
  }

  const served = await servedRevision();
  const servedRevisionId = String(
    served.source_revision || served.git_sha || served.revision || served.sha || '',
  );
  if (servedRevisionId !== EXPECTED_SHA) {
    throw new Error(`served revision ${servedRevisionId || 'unknown'} != SC_ACCEPTANCE_TARGET_SHA ${EXPECTED_SHA}`);
  }
  if (String(served.database || '') !== DB) {
    throw new Error(`served database ${served.database} != ${DB}`);
  }
  const servedBundle = String(served.frontend_build_sha256 || '').trim().toLowerCase();
  if (EXPECTED_BUNDLE) {
    if (!BUNDLE_FINGERPRINT.test(EXPECTED_BUNDLE)) {
      throw new Error(`SC_ACCEPTANCE_FRONTEND_BUILD_SHA ${EXPECTED_BUNDLE} is not a sha256 fingerprint`);
    }
    if (!BUNDLE_FINGERPRINT.test(servedBundle)) {
      throw new Error('the runtime published no frontend_build_sha256, so the declared served bundle cannot be bound');
    }
    if (servedBundle !== EXPECTED_BUNDLE) {
      throw new Error(`served frontend build ${servedBundle} != bound SC_ACCEPTANCE_FRONTEND_BUILD_SHA ${EXPECTED_BUNDLE}`);
    }
  }

  browser = await launchChromium({ headless: true });
  const context = await browser.newContext({
    locale: 'zh-CN',
    ...(VIEWPORT ? { viewport: VIEWPORT } : {}),
  });
  const page = await context.newPage();
  const state = {
    user: null, nav: null, roleSurface: null, contracts: [], responseFailures: [], roleXmlids: null,
    exposureDeclared: exposure.declared, exposureSource: exposure.source,
  };
  attachCapture(page, state);

  await login(page, state);
  {
    const deadline = Date.now() + 15000;
    while (Date.now() < deadline && (!state.nav || !state.user)) await sleep(300);
  }
  const sessionCompany = state.user ? Number(state.user.company_id) : null;
  if (!state.nav) throw new Error('released navigation was not observed from system.init');

  const summary = [];
  const restoredEntries = restorePartialObservation({ summary, acting: { login: state.actorLogin, company_id: sessionCompany, role_xmlids: state.roleXmlids } });
  if (restoredEntries) {
    process.stdout.write(`[business-entry-matrix] resumed ${restoredEntries} completed entr${restoredEntries === 1 ? 'y' : 'ies'} from ${SUMMARY_PATH}\n`);
  }
  const completedEntries = new Set(summary.map((record) => record.entry));
  const writeObservation = (completeness) => persistOutput(
    buildOutput({ selected, mutating, servedRevisionId, servedBundle, sessionCompany, state, summary, completeness }),
  );
  partialWriter = () => writeObservation('partial');
  for (const { row, behaviour } of selected) {
    const entryKey = row.menu_xmlid;
    if (completedEntries.has(entryKey)) continue;
    const entryStartedAt = Date.now();
    trace('entry-start', { entry: entryKey });
    let record;
    let lastConsoleMark = consoleErrors.length;
    const entryProblemStart = problems.length;
    for (let attempt = 1; ; attempt += 1) {
      const consoleMark = consoleErrors.length;
      const problemMark = problems.length;
      const observationMark = observations.length;
      const authMark = state.authFailureAt;
      try {
        await dismissTransientDialogs(page);
        record = await runEntry(page, state, row, behaviour, sessionCompany);
      } catch (error) {
        // A single entry must not abort the whole declaration matrix: bind the
        // failure to this entry and keep covering its siblings.
        record = {
          entry: entryKey, label: row.label, status: 'exception',
          error: String((error && error.message) || error),
        };
      }
      lastConsoleMark = consoleMark;
      const authLost = Boolean(state.authFailureAt) && state.authFailureAt !== authMark;
      // Only a lost session (a raised exception, or an intent the runtime
      // rejected) is retried. A product assertion failure returns normally and
      // is reported as the outcome it is.
      if (attempt >= MAX_ENTRY_ATTEMPTS || (record.status !== 'exception' && !authLost)) break;
      // A recovery that cannot re-observe the released navigation aborts the
      // pass instead of burning the rest of the selection on the login screen;
      // the entries already concluded stay persisted as a partial observation.
      const recovered = await ensureSession(page, state);
      if (!recovered) break;
      // The abandoned attempt observed the login screen, not the product
      // surface; discard its partial conclusions before retrying.
      problems.length = problemMark;
      observations.length = observationMark;
      consoleErrors.length = consoleMark;
      record = null;
    }
    if (!record) continue;
    const entryProblems = problems.slice(entryProblemStart);
    if (record.status === 'exception') {
      fail(`${entryKey}: unhandled acceptance exception: ${record.error || 'unknown error'}`);
    } else if (entryProblems.length && !record.status) {
      record.status = 'assertion-failed';
    }
    if (entryProblems.length || record.status === 'exception') {
      const artifactStem = entryKey.replace(/[^a-zA-Z0-9_.-]/g, '_');
      fs.mkdirSync(OUT_DIR, { recursive: true });
      record.failure_artifacts = {};
      try {
        const screenshotPath = path.join(OUT_DIR, `${artifactStem}.failure.png`);
        await page.screenshot({ path: screenshotPath, fullPage: true, timeout: 10000 });
        record.failure_artifacts.screenshot = screenshotPath;
        const bodyPath = path.join(OUT_DIR, `${artifactStem}.failure.txt`);
        fs.writeFileSync(bodyPath, await page.locator('body').innerText({ timeout: 5000 }));
        record.failure_artifacts.body = bodyPath;
      } catch (error) {
        record.failure_artifacts.error = String(error.message || error);
      }
    }
    record.final_url = page.url();
    record.console_errors = consoleErrors.slice(lastConsoleMark);
    record.duration_ms = Date.now() - entryStartedAt;
    trace('entry-complete', { entry: entryKey, status: record.status || 'checked', duration_ms: record.duration_ms });
    summary.push(record);
    completedEntries.add(entryKey);
    appendEntry(record);
    writeObservation('partial');
  }

  // Negative authority is declared by the runtime, never by a hand-kept map.
  // The login envelope publishes the acting principal's full capability closure
  // (`principal.role_xmlids`), so a candidate is a valid negative for an entry
  // only when that closure is disjoint from the entry's declared groups AND the
  // runtime actually released it navigation targets: an empty navigation tree
  // makes "the entry is absent" vacuously true, which would fabricate a denial
  // that was never exercised. The derivation lives in
  // business_entry_matrix_model.mjs so planning and execution cannot drift.
  const declaredCandidateRoles = deniedRoleCandidatesFor(overlay, ACCEPTANCE_PROFILE);
  const snapshottedRoles = snapshottedNegativeRoles();
  const candidateRoles = snapshottedRoles
    ? declaredCandidateRoles.filter((role) => snapshottedRoles.has(role))
    : declaredCandidateRoles;
  trace('negative-candidates', {
    declared: declaredCandidateRoles.length,
    selected: candidateRoles.length,
    snapshot: Boolean(snapshottedRoles),
  });
  const closures = {};
  const navByRole = new Map();
  const observedByRole = await deniedRoleNavigations(candidateRoles);
  for (const role of candidateRoles) {
    if (Object.prototype.hasOwnProperty.call(closures, role)) continue;
    const observed = observedByRole[role];
    if (!observed.nav && observed.error) {
      fail(`authority: ${role} login/navigation failed (${observed.error})`);
    }
    if (!Array.isArray(observed.roleXmlids) || !observed.roleXmlids.length) {
      fail(`authority: ${role} login envelope declared no capability closure (principal.role_xmlids)`);
    }
    closures[role] = {
      role_xmlids: Array.isArray(observed.roleXmlids) ? observed.roleXmlids : [],
      nav_targets: countReleasedNavigationTargets(observed.nav),
    };
    navByRole.set(role, observed.nav || []);
  }
  const states = candidateStates(candidateRoles, closures);
  for (const candidate of ineligibleCandidates(candidateRoles, states)) {
    observations.push({
      stage: 'authority_negative_candidate',
      login: candidate.role,
      eligible: false,
      released_navigation_targets: candidate.released_targets,
      capability_closure_size: candidate.capability_closure_size,
      reason: 'runtime released no navigation target to the candidate, so a denial cannot be distinguished from a missing navigation',
    });
  }
  const universalCaps = universalCapabilities(candidateRoles, states);
  const roleUnreachable = selected.filter(({ row }) => (
    summary.find((entry) => entry.entry === row.menu_xmlid)?.assertions?.entry_navigation
      === 'not_reachable_for_acting_role'
  ));
  for (const { row } of roleUnreachable) {
    const record = summary.find((entry) => entry.entry === row.menu_xmlid);
    if (record?.assertions) record.assertions.navigation_denial = 'not_applicable_role_not_reachable';
    observations.push({
      stage: 'authority_negative',
      entry: row.menu_xmlid,
      skipped: true,
      not_applicable: true,
      kind: 'role_not_reachable',
      reason: 'The acting role did not receive this entry, so a denial observation for the same identity is not applicable.',
    });
  }
  const negativeSelected = selected.filter(({ row }) => !roleUnreachable.some((item) => item.row.menu_xmlid === row.menu_xmlid));
  const { byCandidate, undecidable, notApplicable } = negativePlanByCandidate(
    negativeSelected,
    candidateRoles,
    states,
  );
  for (const item of notApplicable) {
    const record = summary.find((entry) => entry.entry === item.entry);
    if (record?.assertions) record.assertions.navigation_denial = 'not_applicable';
    observations.push({
      stage: 'authority_negative',
      entry: item.entry,
      skipped: true,
      not_applicable: true,
      kind: item.kind,
      reason: item.reason,
    });
  }
  for (const item of undecidable) {
    const record = summary.find((entry) => entry.entry === item.entry);
    if (record?.assertions) {
      record.assertions.navigation_denial = 'not_applicable_no_disjoint_candidate';
    }
    observations.push({
      stage: 'authority_negative',
      entry: item.entry,
      skipped: true,
      not_applicable: true,
      kind: 'no_disjoint_candidate',
      declared_groups: item.declared_groups,
      baseline_groups: item.declared_groups.filter((cap) => universalCaps.includes(cap)),
      reason: item.reason,
    });
  }
  let negativeChecked = 0;
  for (const [deniedRole, entries] of byCandidate) {
    const nav = navByRole.get(deniedRole) || [];
    const leaked = entries
      .filter((item) => findReleasedNavigationTargetByMenuXmlid(nav, item.menu, item.action))
      .map((item) => item.action);
    negativeChecked += entries.length;
    observations.push({
      stage: 'authority_negative',
      login: deniedRole,
      capability_closure_size: (closures[deniedRole].role_xmlids || []).length,
      navigation_observed: Boolean(nav),
      checked_entries: entries.length,
      leaked_entries: leaked,
    });
    if (leaked.length) {
      fail(`authority: ${deniedRole} capability closure is disjoint from the declared groups yet received ${leaked.join(', ')}`);
    } else {
      for (const item of entries) {
        const record = summary.find((entry) => entry.entry === item.menu);
        if (record?.assertions) record.assertions.navigation_denial = 'passed';
      }
    }
  }
  const coverage = summarizeNegativeCoverage({
    selected: negativeSelected.length,
    checked: negativeChecked,
    explicitNotApplicable: notApplicable.length,
    noLegalCandidate: undecidable.length,
  });
  observations.push({
    stage: 'authority_negative_summary',
    candidates: candidateRoles,
    ...coverage,
  });
  if (!coverage.representative_verified) {
    fail('authority: no selected entry exercised a denied-role capability closure with released navigation; the negative-authority mechanism is unproven');
  }
  if (coverage.uncovered_entries > 0) {
    fail(`authority: ${coverage.uncovered_entries} selected entries have no accounted denied-role outcome`);
  }

  const output = writeObservation('complete');
  partialWriter = null;
  const ok = output.ok;
  process.stdout.write(`[business-entry-matrix] ok=${ok} completeness=complete entries=${summary.length} problems=${problems.length} console_errors=${consoleErrors.length}\n`);
  for (const problem of problems) process.stdout.write(`  - ${problem}\n`);
  for (const error of consoleErrors.slice(0, 10)) process.stdout.write(`  ! ${error}\n`);
  if (browser) await browser.close().catch(() => {});
  process.exit(ok ? 0 : 1);
}

if (isMain) main().catch(async (error) => {
  fail(`fatal: ${String((error && error.message) || error)}`);
  if (!writePartial('fatal')) {
    try {
      fs.mkdirSync(OUT_DIR, { recursive: true });
      fs.writeFileSync(SUMMARY_PATH, `${JSON.stringify({
        schema: 'business_entry_matrix_browser.v1',
        generated_at: new Date().toISOString(),
        target_sha: EXPECTED_SHA,
        completeness: 'partial',
        problems,
        console_errors: consoleErrors,
        ok: false,
        fatal: true,
      }, null, 2)}\n`);
    } catch { /* best effort */ }
  }
  process.stdout.write(`[business-entry-matrix] FATAL ${problems.join(' | ')}\n`);
  if (browser) await browser.close().catch(() => {});
  process.exit(1);
});
