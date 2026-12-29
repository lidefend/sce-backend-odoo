import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { launchChromium } from './playwright_runtime.mjs';
import { matrixLoginUrl } from './business_entry_matrix_model.mjs';
import { attachCapture, navigateEntry, releasedNavigationLeaves } from './business_entry_matrix_browser.mjs';

const env = process.env;
assert.equal(env.SC_ACCEPTANCE_RUNTIME_PROFILE, 'disposable');
assert.equal(env.COMPOSE_PROJECT_NAME, 'sc-fe-local-purchase');
assert.equal(env.SC_DISPOSABLE_PURPOSE, 'purchase');
assert.equal(env.DB_NAME, 'sc_frontend_acceptance');
assert.equal(env.FRONTEND_URL, 'http://127.0.0.1:' + env.FRONTEND_ACCEPTANCE_PORT);
assert.ok(env.SC_ACCEPTANCE_FIXTURE_PASSWORD);

function fixture(stage) {
  const output = execFileSync('make', ['--no-print-directory', 'acceptance.frontend.fixture'], {
    encoding: 'utf8', env: { ...env, SC_APPROVAL_WORKSPACE_STAGE: stage,
      SC_ACCEPTANCE_PRESERVE_RELEASE_SNAPSHOT: stage === 'prepare' ? env.SC_ACCEPTANCE_PRESERVE_RELEASE_SNAPSHOT : '1' },
  });
  const rows = output.split('\n').filter(line => line.startsWith('APPROVAL_JOINT='));
  assert.equal(rows.length, 1);
  return JSON.parse(rows[0].slice('APPROVAL_JOINT='.length));
}

const { actors, tasks } = fixture('prepare');
const browser = await launchChromium({ headless: true });
const api = req => req.method() === 'POST' && req.url().includes('/api/v1/intent') && req.postDataJSON();
const work = 'menu_sc_my_work';
const approvals = 'menu_sc_my_approval';
const log = (stage, value) => console.log('[approval.joint]', stage, JSON.stringify(value));
let active;
async function login(who) {
  const page = await browser.newPage({ viewport: { width: 1500, height: 940 }, timezoneId: 'Asia/Shanghai' });
  active = page;
  page.setDefaultTimeout(25000);
  const state = { contracts: [], responseFailures: [], counts: 0, writes: [] };
  attachCapture(page, state);
  page.on('request', req => {
    const payload = api(req);
    if (payload.intent === 'my.work.summary' && payload.params?.count_only) state.counts++;
    if (payload.intent === 'execute_button') state.writes.push(payload);
  });
  await page.goto(matrixLoginUrl(env.FRONTEND_URL));
  await page.locator('input').nth(0).fill(actors[who]);
  await page.locator('input').nth(1).fill(env.SC_ACCEPTANCE_FIXTURE_PASSWORD);
  await page.getByRole('button', { name: /^登录$/ }).click();
  for (let i = 0; i < 200 && !state.nav; i++) await page.waitForTimeout(150);
  assert.ok(state.user && state.nav, 'missing released navigation for ' + who);
  const entries = releasedNavigationLeaves(state.nav);
  const entry = key => entries.find(row => row.menu_xmlid === 'smart_construction_core.' + key);
  const open = async key => {
    const target = entry(key);
    assert.ok(target, 'missing ' + key + ' for ' + who);
    await page.locator('[data-navigation-node="canonical"][data-navigation-menu-id="' + target.menu_id + '"]').first().waitFor({ state: 'attached' });
    await navigateEntry(page, target);
  };
  log('login', { who, work: !!entry(work), approvals: !!entry(approvals) });
  return { page, who, state, entry, open };
}

const root = '[data-semantic-component="ApprovalView"]';
const row = step => root + ' .queue [data-review-step="' + step + '"]';
const detail = step => root + ' article[data-review-step="' + step + '"]';
async function select(actor, task, index = 0) {
  const step = task.steps[index];
  if (task.reviewers) assert.ok(task.reviewers[index].includes(actor.who), 'actual review assignment');
  const page = active = actor.page;
  await page.locator(row(step)).click();
  const body = page.locator(detail(step));
  await body.locator('.review-actions').waitFor();
  assert.equal(await body.getAttribute('data-model'), task.model);
  assert.equal(Number(await body.getAttribute('data-record-id')), task.id);
  return body;
}

async function decide(actor, task, decision, opinion = '', index = 0) {
  const page = active = actor.page;
  const id = task.steps[index];
  const body = page.locator(detail(id));
  const writes = actor.state.writes.length;
  const button = body.locator('[data-decision="' + decision + '"]');
  await body.locator('.review-actions').waitFor();
  log('confirm', { id, decision, available: await body.locator('[data-decision]').allTextContents() });
  await button.click();
  const dialog = page.getByRole('dialog').filter({ has: page.locator('.dialog-actions') });
  if (opinion) await dialog.locator('textarea').fill(opinion);
  const [result] = await Promise.all([
    page.waitForResponse(res => {
      const p = api(res.request());
      return p.intent === 'my.work.summary' && p.params?.result_step === id;
    }),
    dialog.getByRole('button', { name: /^确认/ }).click(),
  ]);
  const reply = await result.json();
  const outcome = reply.data?.product_workspace?.outcome;
  assert.equal(outcome?.step_id, id);
  assert.equal(outcome.decision, decision === 'approve' ? '已同意' : '已驳回');
  await page.locator(row(id)).waitFor({ state: 'detached' });
  assert.equal(actor.state.writes.length, writes + 1);
  const last = actor.state.writes.at(-1);
  assert.equal(Number(last.params.res_id), task.id);
  assert.equal(last.params.model, task.model);
  assert.equal(last.meta?.work_item_origin?.id, id);
  assert.equal(last.params.action_params?.reason || '', opinion);
  log('decision', { actor: actor.who, step: id, ...outcome });
  return outcome;
}

async function expired(page, url) {
  await page.goto(url);
  await page.getByText(/该步骤已处理或当前不可办理/).first().waitFor();
  assert.equal(await page.locator(root + ' article').count(), 0);
}

async function history(actor, task, expected) {
  const page = active = actor.page;
  await page.getByRole('button', { name: /^我已审批/ }).click();
  await page.locator(root + ' [aria-pressed="true"]').filter({ hasText: '我已审批' }).waitFor();
  await page.locator(root + ' .queue').waitFor({ state: 'attached' });
  const matches = page.locator(root + ' .queue [data-model="' + task.model + '"][data-record-id="' + task.id + '"]');
  assert.equal(await matches.count(), expected);
  for (let i = 0; i < expected; i++) {
    await matches.nth(i).click();
    await page.getByText('查看当前原单（只读）', { exact: true }).first().waitFor();
    assert.equal(await page.locator(root + ' .review-actions').count(), 0);
  }
}

try {
  const reviewer = tasks.granted.reviewers[0].find(key => tasks.denied.reviewers[0].includes(key));
  assert.ok(reviewer && reviewer !== 'admin');
  const hidden = await login(reviewer);
  const homeItems = '[data-login-home-block="today_actions"] article';
  await hidden.page.locator(homeItems).first().waitFor();
  assert.equal(hidden.entry(approvals), undefined);
  assert.equal(await hidden.page.locator('button[aria-label="我的审批"][title="我的审批"]').count(), 0);
  assert.equal(hidden.state.counts, 0);
  log('disabled', { countRequests: hidden.state.counts });
  await hidden.page.close();
  const choices = fixture('enable');
  log('enabled', choices);
  assert.equal(choices.enabled, true);
  const config = await login(reviewer);
  const page = config.page;
  await page.waitForURL(url => url.pathname === '/s/workspace.home');
  const tasksAtHome = page.locator(homeItems);
  await tasksAtHome.first().waitFor();
  assert.ok(config.entry(approvals), 'enabled workbench scenario missing from reviewer navigation');
  const badge = page.locator('button[aria-label="我的审批"][title="我的审批"] strong').filter({ hasText: /^\d+$/ });
  await badge.waitFor();
  const expectedCount = Number(await badge.innerText());
  const before = config.state.counts;
  assert.ok(before > 0);
  await tasksAtHome.first().getByRole('button', { name: /^打开/ }).click();
  await page.locator(root + ' article .review-actions').waitFor();
  assert.ok(expectedCount > 0);
  assert.equal(await page.locator(root + ' .queue [data-review-step]').count(), expectedCount);
  const firstId = Number(new URL(page.url()).searchParams.get('work_item_id'));
  assert.ok(Object.values(tasks).some(task => task.steps[0] === firstId && task.reviewers[0].includes(reviewer)));
  await config.open(work);
  const card = page.locator('.work-card[data-review-step="' + firstId + '"]');
  await card.waitFor();
  const direct = card.getByRole('button', { name: '我的审批' });
  await (await direct.count() ? direct : card.getByRole('button', { name: '打开详情' })).click();
  await page.locator(detail(firstId) + ' .review-actions').waitFor();
  assert.equal(Number(new URL(page.url()).searchParams.get('work_item_id')), firstId);
  log('home-approval-work', { firstId, before, expectedCount, extraCountRequests: config.state.counts - before });
  const other = firstId === tasks.granted.steps[0] ? tasks.denied : tasks.granted;
  await select(config, other);
  await page.waitForURL(url => Number(url.searchParams.get('work_item_id')) === other.steps[0]);
  log('home-approval-work-approval', { before, expectedCount, extraCountRequests: config.state.counts - before });
  assert.equal(config.state.counts, before);
  await page.reload();
  await page.locator(detail(other.steps[0]) + ' .review-actions').waitFor();
  await select(config, tasks.granted);
  await page.waitForURL(url => Number(url.searchParams.get('work_item_id')) === tasks.granted.steps[0]);
  const firstLink = page.url();
  for (const role of ['admin', 'author']) {
    const outsider = await login(role);
    await expired(outsider.page, firstLink);
  }
  await decide(config, tasks.granted, 'approve');
  await select(config, tasks.denied);
  await decide(config, tasks.denied, 'reject');
  await expired(page, firstLink);
  const revoke = { ...fixture('revoke'), model: tasks.granted.model };
  await page.reload();
  await select(config, revoke);
  await decide(config, revoke, 'reject');

  const finance = await login(reviewer);
  await finance.open(approvals);
  const contract = tasks.contract;
  const mobile = finance.page;
  await mobile.setViewportSize({ width: 390, height: 844 });
  await select(finance, contract);
  await mobile.getByRole('button', { name: 'review.txt' }).click();
  await mobile.locator('iframe.attachment-viewer-frame').waitFor();
  await mobile.getByRole('button', { name: '关闭附件' }).click();
  await mobile.getByRole('button', { name: /返回清单/ }).click();
  await mobile.locator(row(contract.steps[0])).waitFor();
  await select(finance, contract);
  await decide(finance, contract, 'reject', '补充付款依据');
  const old = contract.steps;
  contract.steps = fixture('resubmit').steps;
  assert.equal(contract.steps.length, 2);
  assert.ok(!contract.steps.some(id => old.includes(id)));
  await mobile.reload();
  await select(finance, contract);
  const partial = await decide(finance, contract, 'approve', '已核对');
  assert.equal(partial.flow, '审批中');
  assert.equal(partial.business, '审批中');
  await mobile.setViewportSize({ width: 1500, height: 940 });
  const director = await login(contract.reviewers[1][0]);
  await director.open(approvals);
  const final = await select(director, contract, 1);
  assert.ok((await final.innerText()).includes('已核对'));
  const confirmed = await decide(director, contract, 'approve', '', 1);
  assert.equal(confirmed.flow, '审批通过');
  assert.equal(confirmed.business, '审批通过');
  for (const [task, decision, opinion] of [[tasks.payment1, 'reject', ''], [tasks.payment2, 'reject', '请补充发票'],
    [tasks.payment0, 'approve', '']]) {
    await select(finance, task);
    const payment = await decide(finance, task, decision, opinion);
    if (decision === 'approve') assert.equal(payment.business, '审批通过');
  }
  await history(finance, contract, 2);
  for (const [who, task, hidden, action] of [['site', tasks.general, tasks.subcontract, 'approve'],
    ['sub', tasks.subcontract, tasks.general, 'reject']]) {
    const actor = await login(who);
    await actor.open(approvals);
    await select(actor, task);
    assert.equal(await actor.page.locator(row(hidden.steps[0])).count(), 0);
    const result = await decide(actor, task, action);
    if (action === 'approve') assert.equal(result.business, '审批通过');
    await history(actor, task, 1);
  }
  assert.ok(fixture('readback').verified);
  const site = await login('site');
  await site.open(approvals);
  await site.page.locator(root + ' .queue').waitFor({ state: 'attached' });
  await history(site, tasks.general, 0);
  log('PASS', { decisions: 11, rounds: 2, historyAfterRevocation: 0 });
} catch (err) {
  if (active && !active.isClosed()) log('failed-at', {
    path: new URL(active.url()).pathname, alerts: await active.locator('[role=alert]').allTextContents(),
    visible: (await active.locator('body').innerText()).slice(-720),
  });
  throw err;
} finally {
  await browser.close();
}
