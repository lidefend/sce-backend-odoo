#!/usr/bin/env node
'use strict';

import fs from 'node:fs';
import path from 'node:path';
import { launchChromium } from '../verify/playwright_runtime.mjs';
import {
  authenticateBrowserProbe,
  fillLoginCredentials,
  successfulIntentData,
} from '../verify/frontend_authenticated_intent.mjs';
import { matrixLoginUrl } from '../verify/business_entry_matrix_model.mjs';
import { captureReleasedNavigation } from '../verify/released_navigation_target.mjs';

const BASE = String(process.env.SC_ACCEPTANCE_FRONTEND_URL || '').replace(/\/+$/, '');
const DATABASE = String(process.env.SC_ACCEPTANCE_DATABASE || '');
const LOGIN = String(process.env.SC_ACCEPTANCE_LOGIN || '');
const PASSWORD = String(process.env.SC_ACCEPTANCE_PASSWORD || '');
const EXPECTED_SOURCE = String(process.env.SC_ACCEPTANCE_TARGET_SHA || '');
const EXPECTED_BUILD = String(process.env.SC_ACCEPTANCE_BUILD_SHA256 || '');
const OUTPUT_DIR = path.resolve(String(process.env.SC_ACCEPTANCE_OUTPUT_DIR || ''));
const target = JSON.parse(process.env.PROJECT_PROGRESS_1498_TARGET || '{}');

const PROJECT_MENU_XMLID = 'smart_construction_core.menu_sc_project_project';
const PROGRESS_MENU_XMLID = 'smart_construction_core.menu_sc_construction_progress';
const TARGET_WBS_NAME = 'P4-1498-RUNTIME-WP-20270101';
const TARGET_WBS_CODE = 'P4-1498-RT-WP-20270101';
const PROGRESS_NOTE = 'P4-1500-1504-RUNTIME-PROGRESS-20270101';

function check(condition, message, detail = undefined) {
  if (condition) return;
  throw new Error(`${message}${detail === undefined ? '' : ` ${JSON.stringify(detail)}`}`);
}

function requestPayload(request) {
  try {
    return JSON.parse(request.postData() || '{}');
  } catch {
    return {};
  }
}

function mutation(payload) {
  const intent = String(payload?.intent || '');
  const op = String(payload?.params?.op || '');
  if (intent === 'api.data' && ['create', 'write', 'unlink', 'web_save'].includes(op)) {
    return { intent, op, model: String(payload.params?.model || '') };
  }
  if (intent === 'execute_button') {
    return {
      intent,
      op,
      model: String(payload.params?.model || ''),
      method: String(payload.params?.method || ''),
    };
  }
  return null;
}

function visibleOptions(page) {
  return page.locator('.t-select-option:visible, [role="option"]:visible');
}

async function openReleasedMenu(page, released) {
  const nav = page.locator('.nav-shell[data-navigation-state="ready"]:visible');
  const search = nav.getByRole('searchbox', { name: '搜索菜单', exact: true });
  await search.fill(released.label);
  const item = nav.locator(
    `[data-navigation-menu-id="${released.menu_id}"][data-navigation-action-id="${released.action_id}"]:visible`,
  );
  await item.waitFor({ state: 'visible', timeout: 45000 });
  await item.click();
}

async function fillField(form, fieldName, value) {
  const wrapper = form.locator(`[data-field-name="${fieldName}"]:visible`).first();
  await wrapper.waitFor({ state: 'visible', timeout: 30000 });
  const input = wrapper.locator(
    'input:not([type="hidden"]):not([disabled]):visible, textarea:not([disabled]):visible',
  ).first();
  await input.waitFor({ state: 'visible', timeout: 30000 });
  await input.fill(String(value));
  return input;
}

async function visibleFieldValue(form, fieldName) {
  const wrapper = form.locator(`[data-field-name="${fieldName}"]:visible`).first();
  await wrapper.waitFor({ state: 'visible', timeout: 30000 });
  const input = wrapper.locator(
    'input:not([type="hidden"]):not([disabled]):visible, textarea:not([disabled]):visible',
  ).first();
  if (await input.count()) return input.inputValue();
  return String(await wrapper.innerText()).trim();
}

async function selectTopLevelRelation(page, form, fieldName, expectedText) {
  const wrapper = form.locator(`[data-field-name="${fieldName}"]:visible`).first();
  await wrapper.waitFor({ state: 'visible', timeout: 30000 });
  const input = wrapper.locator('input:not([type="hidden"]):not([disabled]):visible').first();
  await input.waitFor({ state: 'visible', timeout: 30000 });
  await input.click();
  await input.fill(expectedText);
  const option = visibleOptions(page).filter({ hasText: expectedText }).first();
  await option.waitFor({ state: 'visible', timeout: 30000 });
  await option.click();
  await page.waitForTimeout(350);
  const selected = await input.inputValue();
  check(selected.includes(expectedText), `${fieldName} selection did not settle`, {
    expectedText,
    selected,
  });
  return selected;
}

async function listRecords(replayIntent, model, domain, fields, order = 'id') {
  const { status, body } = await replayIntent('api.data', {
    op: 'list',
    model,
    fields,
    domain,
    order,
    limit: 20,
  });
  const payload = successfulIntentData(status, body, `${model}.list`);
  return payload?.records || payload?.data?.records || payload?.result?.records || [];
}

async function waitForRecord(
  replayIntent,
  model,
  domain,
  fields,
  timeout = 30000,
  accept = () => true,
) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    const rows = await listRecords(replayIntent, model, domain, fields);
    if (rows.length === 1 && accept(rows[0])) return rows[0];
    await new Promise(resolve => setTimeout(resolve, 300));
  }
  throw new Error(`${model} record did not settle: ${JSON.stringify(domain)}`);
}

async function expectIntentRejected(replayIntent, intent, params, label) {
  try {
    await replayIntent(intent, params);
  } catch (error) {
    if (!error?.safeDetails) throw error;
    return {
      message: String(error.message || '').slice(0, 300),
      ...error.safeDetails,
    };
  }
  throw new Error(`${label}: intent was unexpectedly accepted`);
}

function projectFormSelector(project) {
  return `[data-product-page-mode="form"][data-form-model="project.project"][data-form-record="${project.id}"]:visible`;
}

function progressFormSelector(recordId) {
  return `[data-product-page-mode="form"][data-form-model="project.progress.entry"][data-form-record="${recordId}"]:visible`;
}

async function waitForProgressFormReady(form) {
  await form.locator('[data-field-name="project_id"]:visible').first()
    .waitFor({ state: 'visible', timeout: 45000 });
  return form;
}

async function openFormAtUrl(page, url, formSelector) {
  await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 45000 });
  const form = page.locator(formSelector).first();
  await form.waitFor({ state: 'visible', timeout: 45000 });
  return form;
}

async function openProjectForm(page, released, project) {
  await openReleasedMenu(page, released);
  const projectRow = page.locator('table tbody tr:visible')
    .filter({ hasText: project.name }).first();
  await projectRow.waitFor({ state: 'visible', timeout: 45000 });
  await projectRow.getByText(project.name, { exact: true }).first().click();
  const form = page.locator(projectFormSelector(project)).first();
  await form.waitFor({ state: 'visible', timeout: 45000 });
  return form;
}

async function openProgressForm(page, released, { recordId = 0 } = {}) {
  await openReleasedMenu(page, released);
  if (!recordId) {
    const create = page.getByRole('button', { name: /^(新建|新增)$/ }).first();
    await create.waitFor({ state: 'visible', timeout: 45000 });
    await create.click();
  } else {
    const progressRow = page.locator('table tbody tr:visible')
      .filter({ hasText: PROGRESS_NOTE }).first();
    await progressRow.waitFor({ state: 'visible', timeout: 45000 });
    await progressRow.getByText(PROGRESS_NOTE, { exact: true }).first().click();
  }
  const form = page.locator(progressFormSelector(recordId || 'new')).first();
  await form.waitFor({ state: 'visible', timeout: 45000 });
  return await waitForProgressFormReady(form);
}

async function saveForm(form) {
  const save = form.locator('button:visible').filter({ hasText: /^保存$/ }).first();
  await save.waitFor({ state: 'visible', timeout: 30000 });
  await save.click();
}

const report = {
  schema: 'local_clean.project_progress_1498.v1',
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
  navigation: {},
  project_work_package: {},
  progress_entry: {},
  negative_checks: {},
  mutations: [],
  failed_intents: [],
  ignored_optional_intents: [],
  console_errors: [],
  screenshots: [],
};

check(BASE && DATABASE === 'sc_clean' && LOGIN && PASSWORD, 'project progress browser identity is incomplete');
check(/^[0-9a-f]{40}$/.test(EXPECTED_SOURCE), 'expected source SHA is invalid');
check(/^[0-9a-f]{64}$/.test(EXPECTED_BUILD), 'expected frontend build SHA256 is invalid');
check(target?.user?.id > 0 && target?.project?.id > 0, 'project progress target is incomplete', target);
check(target?.project_entry?.menu?.id > 0 && target?.progress_entry?.action?.id > 0,
  'project/progress entry identity is incomplete', target);
check(target?.foreign_work?.id > 0 && target?.foreign_work?.name,
  'foreign project work-package counterexample is missing', target);
check(Array.isArray(target?.user?.data_company_ids)
  && target.user.data_company_ids.includes(Number(target.user.company_id)),
'project manager lacks current company data scope', target.user);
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
  check(report.runtime.served.source_revision === EXPECTED_SOURCE,
    'served source revision mismatch', report.runtime.served);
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
  let body = {};
  try { body = await (await fetch(`${BASE}/api/v1/intent`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: '{"intent":"noop","params":{}}',
  })).json(); } catch { /* runtime checks below remain authoritative */ }
  void body;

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
    const observed = mutation(requestPayload(request));
    if (observed) report.mutations.push(observed);
  });
  page.on('response', async (response) => {
    if (!response.url().includes('/api/v1/intent')) return;
    const payload = requestPayload(response.request());
    let responseBody = {};
    try { responseBody = await response.json(); } catch { /* status remains evidence */ }
    if (response.status() >= 400) {
      const failure = {
        status: response.status(),
        intent: String(payload.intent || ''),
        op: String(payload.params?.op || ''),
        model: String(payload.params?.model || ''),
        code: String(responseBody?.error?.code || ''),
        reason: String(responseBody?.error?.reason_code || ''),
      };
      if (failure.intent === 'chatter.followers.list' && failure.status === 404
          && failure.code === 'INTENT_NOT_FOUND') {
        report.ignored_optional_intents.push(failure);
      } else {
        report.failed_intents.push(failure);
      }
    }
  });

  await page.goto(matrixLoginUrl(BASE), { waitUntil: 'networkidle', timeout: 45000 });
  const authenticatedReplayIntent = await authenticateBrowserProbe(page, LOGIN, async () => {
    await fillLoginCredentials(page, LOGIN, PASSWORD);
    await page.getByRole('button', { name: /^登录$/ }).click();
  });
  const replayIntent = Object.assign(
    (intent, params) => authenticatedReplayIntent(context, intent, params),
    { startupData: authenticatedReplayIntent.startupData },
  );
  await page.waitForURL((url) => !url.pathname.endsWith('/login'), { timeout: 45000 });
  await page.locator('[data-semantic-component="ProductAppShell"]:visible').first()
    .waitFor({ state: 'visible', timeout: 45000 });
  check(Number(replayIntent.startupData?.user?.id) === Number(target.user.id),
    'project manager startup identity mismatch', replayIntent.startupData?.user);

  const projectReleased = await navigation.targetByMenuXmlid(PROJECT_MENU_XMLID);
  const progressReleased = await navigation.targetByMenuXmlid(PROGRESS_MENU_XMLID);
  check(projectReleased && projectReleased.menu_id === target.project_entry.menu.id
    && projectReleased.action_id === target.project_entry.action.id,
  'project entry identity drifted', projectReleased);
  check(progressReleased && progressReleased.menu_id === target.progress_entry.menu.id
    && progressReleased.action_id === target.progress_entry.action.id,
  'progress entry identity drifted', progressReleased);
  report.navigation = { project: projectReleased, progress: progressReleased };

  let projectForm = await openProjectForm(page, projectReleased, target.project);
  const projectFormUrl = page.url();
  report.navigation.project_form_url = projectFormUrl;
  let workRelation = projectForm.locator('[data-field-name="work_ids"]:visible').first();
  await workRelation.waitFor({ state: 'visible', timeout: 30000 });

  let workId = Number(target?.target_work?.id || 0);
  if (!workId) {
    await workRelation.scrollIntoViewIfNeeded();
    const addWork = workRelation.locator('button:visible').filter({ hasText: /添加|新增/ }).first();
    await addWork.waitFor({ state: 'visible', timeout: 30000 });
    await addWork.click();
    const nameCell = workRelation.locator(
      '[data-validation-target$=":name"]:visible',
    ).last();
    await nameCell.waitFor({ state: 'visible', timeout: 30000 });
    const nameInput = nameCell.locator('input:not([disabled]):visible').first();
    await nameInput.fill(TARGET_WBS_NAME);
    const codeCell = workRelation.locator(
      '[data-validation-target$=":code"]:visible',
    ).last();
    await codeCell.locator('input:not([disabled]):visible').first().fill(TARGET_WBS_CODE);
    await saveForm(projectForm);
    const work = await waitForRecord(
      replayIntent,
      'construction.work.breakdown',
      [
        ['project_id', '=', target.project.id],
        ['name', '=', TARGET_WBS_NAME],
      ],
      ['id', 'name', 'code', 'project_id', 'level_type', 'create_uid'],
    );
    workId = Number(work.id);
  } else {
    const rows = await listRecords(
      replayIntent,
      'construction.work.breakdown',
      [['id', '=', workId]],
      ['id', 'name', 'code', 'project_id', 'level_type', 'create_uid'],
    );
    check(rows.length === 1, 'existing clean work package is unreadable', { workId, rows });
  }

  const workRecord = await waitForRecord(
    replayIntent,
    'construction.work.breakdown',
    [['id', '=', workId]],
    ['id', 'name', 'code', 'project_id', 'level_type', 'create_uid'],
  );
  check(workRecord.name === TARGET_WBS_NAME && workRecord.code === TARGET_WBS_CODE,
    'work-package identity mismatch', workRecord);
  check(Number(workRecord.project_id?.[0] || workRecord.project_id) === target.project.id
    && Number(workRecord.create_uid?.[0] || workRecord.create_uid) === target.user.id,
  'work-package project or creator mismatch', workRecord);
  const workLevel = Array.isArray(workRecord.level_type)
    ? workRecord.level_type[0] : workRecord.level_type;
  check(String(workLevel) === 'work_package',
    'work-package node role drifted', workRecord.level_type);

  projectForm = await openFormAtUrl(
    page,
    projectFormUrl,
    projectFormSelector(target.project),
  );
  workRelation = projectForm.locator('[data-field-name="work_ids"]:visible').first();
  await workRelation.waitFor({ state: 'visible', timeout: 30000 });
  await workRelation.scrollIntoViewIfNeeded();
  const reopenedWorkValues = await workRelation.locator('input:visible')
    .evaluateAll(inputs => inputs.map(input => input.value));
  check(reopenedWorkValues.includes(TARGET_WBS_NAME),
    'reopened project detail does not show the saved work package', reopenedWorkValues);
  report.project_work_package = {
    id: workId,
    name: workRecord.name,
    code: workRecord.code,
    project_id: target.project.id,
    create_uid: target.user.id,
  };
  await page.screenshot({
    path: path.join(OUTPUT_DIR, 'screenshots', '01-project-work-package.png'),
    fullPage: true,
  });
  report.screenshots.push('screenshots/01-project-work-package.png');

  let progressId = Number(target?.target_progress?.id || 0);
  const progressExisted = progressId > 0;
  let progressFormUrl = '';
  if (!progressId) {
    const progressForm = await openProgressForm(page, progressReleased);
    await selectTopLevelRelation(page, progressForm, 'project_id', target.project.name);
    await page.waitForTimeout(500);

    const wbsWrapper = progressForm.locator('[data-field-name="wbs_id"]:visible').first();
    const wbsInput = wbsWrapper.locator(
      'input:not([type="hidden"]):not([disabled]):visible',
    ).first();
    await wbsInput.click();
    await wbsInput.fill(target.foreign_work.name);
    await page.waitForTimeout(700);
    const foreignOptions = await visibleOptions(page).allInnerTexts();
    check(!foreignOptions.some(text => text.includes(target.foreign_work.name)),
      'same-company foreign-project work package leaked into progress candidates', foreignOptions);
    report.negative_checks.foreign_work_excluded = {
      name: target.foreign_work.name,
      visible_options: foreignOptions,
    };
    await wbsInput.fill(TARGET_WBS_NAME);
    const targetOption = visibleOptions(page).filter({ hasText: TARGET_WBS_NAME }).first();
    await targetOption.waitFor({ state: 'visible', timeout: 30000 });
    await targetOption.click();
    await page.waitForTimeout(350);
    check((await wbsInput.inputValue()).includes(TARGET_WBS_NAME),
      'project work package did not settle in progress form');

    await fillField(progressForm, 'qty_done', '2');
    await fillField(progressForm, 'progress_rate', '35');
    await fillField(progressForm, 'note', PROGRESS_NOTE);
    await saveForm(progressForm);
    const progress = await waitForRecord(
      replayIntent,
      'project.progress.entry',
      [['project_id', '=', target.project.id], ['note', '=', PROGRESS_NOTE]],
      ['id', 'project_id', 'wbs_id', 'qty_done', 'qty_cum', 'progress_rate', 'state', 'note', 'create_uid'],
    );
    progressId = Number(progress.id);
    await page.waitForFunction(
      id => new URL(window.location.href).searchParams.get('record_id') === String(id),
      progressId,
      { timeout: 45000 },
    );
    progressFormUrl = page.url();
  } else {
    await openProgressForm(page, progressReleased, { recordId: progressId });
    progressFormUrl = page.url();
  }
  report.navigation.progress_form_url = progressFormUrl;

  let progress = await waitForRecord(
    replayIntent,
    'project.progress.entry',
    [['id', '=', progressId]],
    ['id', 'project_id', 'wbs_id', 'qty_done', 'qty_cum', 'progress_rate', 'state', 'note', 'create_uid'],
  );
  if (progressExisted) {
    check(['draft', 'submitted'].includes(progress.state),
      'existing progress entered an unexpected state', progress);
  } else {
    check(progress.state === 'draft', 'new progress did not preserve native draft state', progress);
  }
  check(Number(progress.project_id?.[0] || progress.project_id) === target.project.id
    && Number(progress.wbs_id?.[0] || progress.wbs_id) === workId
    && Number(progress.qty_done) === 2 && Number(progress.progress_rate) === 35
    && Number(progress.create_uid?.[0] || progress.create_uid) === target.user.id,
  'saved progress values or associations drifted', progress);

  if (progress.state === 'draft') {
    const submittedForm = await waitForProgressFormReady(
      await openFormAtUrl(
        page,
        progressFormUrl,
        progressFormSelector(progressId),
      ),
    );
    const submit = submittedForm.locator(
      'button[data-action-method="action_submit_progress"]:visible',
    ).first();
    if (await submit.count()) {
      await submit.click();
    } else {
      await submittedForm.getByRole('button', { name: /^提交$/ }).first().click();
    }
    progress = await waitForRecord(
      replayIntent,
      'project.progress.entry',
      [['id', '=', progressId]],
      ['id', 'project_id', 'wbs_id', 'qty_done', 'qty_cum', 'progress_rate', 'state', 'note', 'create_uid'],
      30000,
      row => row.state === 'submitted',
    );
  }
  check(progress.state === 'submitted', 'submitted progress state mismatch', progress);

  const reopened = await waitForProgressFormReady(
    await openFormAtUrl(
      page,
      progressFormUrl,
      progressFormSelector(progressId),
    ),
  );
  const reopenedText = await reopened.innerText();
  check(reopenedText.includes('已提交'), 'reopened progress does not show submitted state', {
    progress,
    text: reopenedText.slice(0, 600),
  });
  const projectValue = await visibleFieldValue(reopened, 'project_id');
  const wbsValue = await visibleFieldValue(reopened, 'wbs_id');
  const qtyValue = await visibleFieldValue(reopened, 'qty_done');
  const rateValue = await visibleFieldValue(reopened, 'progress_rate');
  check(projectValue.includes(target.project.name) && wbsValue.includes(TARGET_WBS_NAME)
    && Number(String(qtyValue).replace(/,/g, '')) === 2
    && Number(String(rateValue).replace(/,/g, '')) === 35,
  'reopened submitted progress controls do not preserve original values', {
    projectValue, wbsValue, qtyValue, rateValue,
  });

  const expectedSummaryCount = Number(target.project.progress_entry_source_count || 0)
    + (progressExisted ? 0 : 1);
  const expectedSummaryRate = Math.max(
    Number(target.project.progress_rate_latest_source || 0),
    35,
  );
  const projectSummary = await waitForRecord(
    replayIntent,
    'project.project',
    [['id', '=', target.project.id]],
    ['id', 'progress_entry_count', 'progress_rate_latest'],
  );
  check(Number(projectSummary.progress_entry_count) === expectedSummaryCount
    && Number(projectSummary.progress_rate_latest) === expectedSummaryRate,
  'project progress summary does not match native progress records', {
    projectSummary,
    expectedSummaryCount,
    expectedSummaryRate,
  });
  report.project_progress_summary = {
    project_id: target.project.id,
    progress_entry_count: Number(projectSummary.progress_entry_count),
    progress_rate_latest: Number(projectSummary.progress_rate_latest),
    source_progress_entry_count: expectedSummaryCount,
    source_progress_rate_latest: expectedSummaryRate,
  };

  const foreignNote = 'P4-1498-CROSS-PROJECT-REJECTED';
  const crossProjectFailure = await expectIntentRejected(
    replayIntent,
    'api.data',
    {
      op: 'create',
      model: 'project.progress.entry',
      vals: {
        project_id: target.project.id,
        wbs_id: target.foreign_work.id,
        qty_done: 1,
        progress_rate: 10,
        note: foreignNote,
      },
    },
    'cross-project progress create',
  );
  const crossProjectRows = await listRecords(
    replayIntent,
    'project.progress.entry',
    [['note', '=', foreignNote]],
    ['id', 'project_id', 'wbs_id', 'state'],
  );
  check(crossProjectRows.length === 0,
    'cross-project progress unexpectedly persisted', crossProjectRows);
  report.negative_checks.server_cross_project_rejected = crossProjectFailure;

  const directStateFailure = await expectIntentRejected(
    replayIntent,
    'api.data',
    {
      op: 'write',
      model: 'project.progress.entry',
      ids: [progressId],
      vals: { state: 'draft' },
    },
    'direct progress state write',
  );
  const stateReadback = await waitForRecord(
    replayIntent,
    'project.progress.entry',
    [['id', '=', progressId]],
    ['id', 'state'],
  );
  check(stateReadback.state === 'submitted',
    'direct state-write rejection changed the submitted record', stateReadback);
  report.negative_checks.server_direct_state_rejected = directStateFailure;

  const forbiddenMethods = report.mutations.filter(item => item.op === 'unlink');
  check(forbiddenMethods.length === 0, 'project progress journey issued an unlink', forbiddenMethods);
  check(report.failed_intents.length === 0, 'project progress browser observed failed intents', report.failed_intents);
  check(report.console_errors.length === 0, 'project progress browser observed page errors', report.console_errors);

  report.progress_entry = {
    id: progressId,
    state: progress.state,
    project_id: target.project.id,
    wbs_id: workId,
    qty_done: Number(progress.qty_done),
    progress_rate: Number(progress.progress_rate),
  };
  report.negative_checks.readonly_role_create_write_unlink_denied = target.reader_denied;
  await page.screenshot({
    path: path.join(OUTPUT_DIR, 'screenshots', '02-progress-submitted.png'),
    fullPage: true,
  });
  report.screenshots.push('screenshots/02-progress-submitted.png');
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
    `[local.clean.project_progress_1498] ${report.status} `
    + `source=${report.runtime.served?.source_revision || EXPECTED_SOURCE} `
    + `progress=${report.progress_entry.id || ''} output=${OUTPUT_DIR}\n`,
  );
}
