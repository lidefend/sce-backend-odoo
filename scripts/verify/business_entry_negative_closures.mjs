#!/usr/bin/env node
import { matrixLoginUrl } from './business_entry_matrix_model.mjs';
import { readNativeEntryTargets, readPublishedEntryTargets } from './released_navigation_target.mjs';
// Bounded read-only diagnostic: log in as each declared denied-role candidate on
// the registered acceptance runtime. Record the installed native authority
// separately from the acting user's released entry identities for planning.
// The runtime contract probes still determine actual delivery and access.
import fs from 'node:fs';
import path from 'node:path';
import { launchChromium } from './playwright_runtime.mjs';
import {
  countReleasedNavigationTargets,
  deniedRoleCandidatesFor,
  loadMatrix,
  loadOverlay,
} from './business_entry_matrix_model.mjs';

const BASE = (process.env.SC_ACCEPTANCE_FRONTEND_URL || '').replace(/\/$/, '');
const DB = process.env.SC_ACCEPTANCE_DATABASE || process.env.DB_NAME || 'sc_demo';
const PASSWORD = process.env.ACCEPTANCE_PASSWORD || '';
// The acting principal the matrix evidence is collected as. Its company is the
// company-level half of the reuse identity, so it must be observed here rather
// than assumed by the planner.
const ACTING_LOGIN = (process.env.ACCEPTANCE_LOGIN || '').trim();
const ACCEPTANCE_PROFILE = String(process.env.SC_ACCEPTANCE_PROFILE || '').trim();
const MATRIX_PATH = process.env.SC_ENTRY_MATRIX_CSV || 'docs/product/frontend_business_entry_acceptance_v1.csv';
const OVERLAY_PATH = process.env.SC_ENTRY_MATRIX_OVERLAY || 'scripts/verify/business_entry_matrix_overlay.json';
const OUT = process.env.SC_ENTRY_MATRIX_CLOSURES_OUT
  || path.join('artifacts', 'frontend-business-entry-matrix', 'negative_closures.json');
const OBSERVE_CONCURRENCY = Math.max(
  1,
  Math.min(4, Number(process.env.SC_ENTRY_MATRIX_CONCURRENCY || 4) || 4),
);

if (!BASE) throw new Error('SC_ACCEPTANCE_FRONTEND_URL is required');
if (!PASSWORD) throw new Error('ACCEPTANCE_PASSWORD is required');
if (!ACTING_LOGIN) throw new Error('ACCEPTANCE_LOGIN is required to observe the acting principal');

function servedRevisionOf(payload) {
  const data = payload?.data || payload?.result || payload || {};
  return String(data.git_sha || data.source_revision || '');
}

async function observe(browser, role, served) {
  const context = await browser.newContext({ locale: 'zh-CN' });
  const page = await context.newPage();
  const state = { roleXmlids: [], nav: null, company: null, error: null };
  page.on('response', async (response) => {
    const request = response.request();
    let payload = {};
    try { payload = JSON.parse(request.postData() || '{}'); } catch { return; }
    const intent = String(payload.intent || '');
    if (response.status() >= 400) return;
    try {
      const body = await response.json();
      const data = body.data || (body.result && (body.result.data || body.result)) || {};
      if (intent === 'login') {
        const principal = data.principal;
        if (principal && Array.isArray(principal.role_xmlids)) {
          state.roleXmlids = principal.role_xmlids.map(String);
        }
        const revision = servedRevisionOf(body);
        if (revision && served.value && served.value !== revision) {
          state.error = 'runtime revision changed while observing candidate sessions';
        } else if (revision) {
          served.value = revision;
        }
      } else if (intent === 'system.init' || intent === 'app.init') {
        const user = data.user;
        if (user && Number(user.company_id) > 0) state.company = Number(user.company_id);
        const nav = data.navigation && data.navigation.nav;
        if (Array.isArray(nav)) state.nav = nav;
      }
    } catch { /* identity stays null and the snapshot fails closed downstream */ }
  });
  try {
    // The product shell keeps background requests active, so network-idle is
    // not a valid readiness signal here. DOM readiness plus the declared login
    // controls is the bounded condition this probe actually needs.
    await page.goto(matrixLoginUrl(BASE), { waitUntil: 'domcontentloaded', timeout: 30000 });
    const inputs = page.locator('input');
    await inputs.nth(1).waitFor({ state: 'visible', timeout: 15000 });
    await inputs.nth(0).fill(role);
    await inputs.nth(1).fill(PASSWORD);
    await page.getByRole('button', { name: /^登录$/ }).click();
    await page.waitForFunction(() => !location.pathname.includes('/login'), null, { timeout: 30000 });
    await page.waitForTimeout(3000);
    state.nativeTargets = await readNativeEntryTargets(page, DB);
  } catch (error) {
    state.error = String((error && error.message) || error);
  }
  await context.close().catch(() => {});
  return state;
}

async function observeRoles(browser, roles, served) {
  const observations = {};
  let cursor = 0;
  async function worker() {
    while (cursor < roles.length) {
      const index = cursor;
      cursor += 1;
      const role = roles[index];
      observations[role] = await observe(browser, role, served);
    }
  }
  await Promise.all(
    Array.from({ length: Math.min(OBSERVE_CONCURRENCY, roles.length) }, () => worker()),
  );
  return observations;
}

// Configuration can change between sessions on the same revision. Historical
// snapshots may explain an old receipt, but do not plan current denials.
const overlay = loadOverlay(OVERLAY_PATH);
const matrix = loadMatrix(MATRIX_PATH);
const order = deniedRoleCandidatesFor(overlay, ACCEPTANCE_PROFILE);
if (!order.length) throw new Error(`${OVERLAY_PATH} declares no denied_role_candidates`);

async function runtimeRevision() {
  const response = await fetch(`${BASE}/api/runtime-version`, { headers: { Accept: 'application/json' } });
  if (!response.ok) throw new Error(`runtime-version status=${response.status}`);
  const payload = await response.json();
  return String(payload.source_revision || payload.git_sha || payload.revision || payload.sha || '');
}
const served = { value: await runtimeRevision() };
const expected = process.env.SC_ACCEPTANCE_TARGET_SHA;
if (!served.value || (expected && served.value !== expected)) {
  throw new Error('runtime revision does not match the requested authority observation target');
}
const candidates = {};
const browser = await launchChromium({ headless: true });
let acting;
try {
  const observedByRole = await observeRoles(browser, [...new Set(order)], served);
  for (const role of order) {
    const observed = observedByRole[role];
    candidates[role] = {
      closure_size: observed.roleXmlids.length,
      role_xmlids: observed.roleXmlids,
      nav_targets: observed.nav ? countReleasedNavigationTargets(observed.nav) : 0,
      native_targets: observed.nativeTargets,
      company: observed.company,
      error: observed.error,
    };
  }
  const observedActing = await observe(browser, ACTING_LOGIN, served);
  acting = {
    login: ACTING_LOGIN,
    company_id: observedActing.company,
    role_xmlids: observedActing.roleXmlids,
    published_targets: readPublishedEntryTargets(observedActing.nav, matrix, observedActing.company),
    error: observedActing.error,
  };
} finally {
  await browser.close();
}

if (await runtimeRevision() !== served.value) {
  throw new Error('runtime revision changed during the authority observations');
}
const failed = Object.entries(candidates).filter(([, value]) => value.error);
if (!served.value) failed.push(["runtime", { error: "missing served revision" }]);
if (!acting || acting.error || !Number.isInteger(Number(acting.company_id)) || Number(acting.company_id) <= 0) {
  failed.push([`acting:${ACTING_LOGIN}`, { error: (acting && acting.error) || 'no company readback' }]);
}
if (acting && String(acting.login || '') !== ACTING_LOGIN) {
  failed.push([`acting:${ACTING_LOGIN}`, { error: `snapshot observed acting login ${acting.login}` }]);
}
if (acting && !(Array.isArray(acting.role_xmlids) && acting.role_xmlids.length)) {
  failed.push([`acting:${ACTING_LOGIN}`, { error: 'no authoritative acting-principal role closure readback' }]);
}
const payload = {
  schema: 'business_entry_negative_closures.v1',
  generated_at: new Date().toISOString(),
  base_url: BASE,
  database: DB,
  served_revision: served.value,
  acting,
  candidates,
};
fs.mkdirSync(path.dirname(OUT), { recursive: true });
fs.writeFileSync(OUT, `${JSON.stringify(payload, null, 2)}\n`, 'utf8');
const ineligible = Object.entries(candidates)
  .filter(([, value]) => value.nav_targets === 0)
  .map(([role]) => role);
console.log(`[business-entry-negatives] candidates=${order.length} ineligible=${ineligible.length} closure=${OUT}`);
if (failed.length) {
  console.log(`[business-entry-negatives] FAILED ${failed.map(([role, value]) => `${role}:${value.error}`).join('; ')}`);
  process.exit(2);
}
