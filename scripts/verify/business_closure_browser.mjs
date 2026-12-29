import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { launchChromium } from './playwright_runtime.mjs';
import { matrixLoginUrl } from './business_entry_matrix_model.mjs';
import { attachCapture, navigateEntry, releasedNavigationLeaves } from './business_entry_matrix_browser.mjs';

const env = process.env;
assert.equal(env.SC_ACCEPTANCE_RUNTIME_PROFILE, 'disposable');
assert.equal(env.SC_DISPOSABLE_PURPOSE, 'purchase');
assert.equal(env.COMPOSE_PROJECT_NAME, 'sc-fe-local-purchase');
assert.equal(env.DB_NAME, 'sc_frontend_acceptance');
assert.equal(env.FRONTEND_URL, 'http://127.0.0.1:' + env.FRONTEND_ACCEPTANCE_PORT);
assert.ok(env.SC_ACCEPTANCE_FIXTURE_PASSWORD);
const fixture = JSON.parse(env.FE_BUSINESS);
const browser = await launchChromium({ headless: true });
const seq = randomUUID().slice(0, 7);
const po = 'menu_sc_purchase_order';
const pages = [];
let page;
let stage;
const events = [];
const report = (label, info) => console.log('[FE-STD-02]', label, JSON.stringify(info));
const mark = value => { stage = value; };
const field = name => page.locator('[data-field-name="' + name + '"]:visible').first();
const button = name => page.getByRole('button', { name }).filter({ visible: true }).first();
const input = root => root.locator('input:visible').first();
const cells = key => page.locator('[data-validation-target^="order_line"][data-validation-target$="' + key + '"]:visible');
const form = () => page.locator('[data-semantic-component="ContractFormPage"][data-state="ok"]:visible').first();
const formText = () => form().innerText();
const save = () => page.locator('button[data-action-ref="form.save"]:visible').first();
const labelFor = async root => root.evaluate(el => [el.innerText, ...Array.from(el.querySelectorAll('input:not([type=password])'), e => e.value)].join(' '));
const payload = res => res.request().postDataJSON();
const api = res => res.url().includes('/api/v1/intent') && res.request().method() === 'POST';
const entry = (nav, id) => nav.find(n => n.menu_xmlid === 'smart_construction_core.' + id);
async function login(who, password = env.SC_ACCEPTANCE_FIXTURE_PASSWORD) {
  mark('login');
  page = await browser.newPage({ viewport: { width: 1600, height: 960 }, timezoneId: 'Asia/Shanghai' });
  pages.push(page);
  page.setDefaultTimeout(12000);
  const capture = { contracts: [], responseFailures: [] };
  attachCapture(page, capture);
  page.on('response', async res => {
    if (!api(res)) return;
    const req = payload(res);
    const params = req?.params || {};
    const row = { intent: req?.intent, op: params.op, model: params.model, scene: params.scene_key,
      method: params.method, status: res.status(), fields: params.changed_fields };
    events.push(row);
    const body = await res.json().catch(() => null);
    if (res.status() >= 400 || body?.ok === false) {
      Object.assign(row, { code: body?.error?.code, reason: body?.error?.reason_code,
        trace: body?.trace_id || body?.meta?.trace_id || res.headers()['x-trace-id'] });
      report('response-error', row);
    }
  });
  await page.goto(matrixLoginUrl(env.FRONTEND_URL));
  await page.locator('input').nth(0).fill(who);
  await page.locator('input').nth(1).fill(password);
  await button(/^登录$/).click();
  for (let i = 0; i < 180 && !capture.nav; i++) await page.waitForTimeout(150);
  assert.ok(capture.user && Array.isArray(capture.nav), 'released identity missing');
  const nav = releasedNavigationLeaves(capture.nav);
  report('navigation', { who, menus: nav.map(x => x.menu_xmlid?.split('.').at(-1)) });
  return nav;
}
async function open(nav, id) {
  mark('menu ' + id);
  const target = entry(nav, id);
  assert.ok(target, 'missing published entry ' + id);
  await page.locator('[data-navigation-node="canonical"][data-navigation-menu-id="' + target.menu_id + '"]').first().waitFor({ state: 'attached' });
  await navigateEntry(page, target);
}
async function create(nav, menu) {
  await open(nav, menu);
  mark('new ' + menu);
  await button(/^(新建|新增|创建)$/).click();
  await form().waitFor();
}
async function edit() {
  await form().waitFor();
  if (await button(/^编辑$/).isVisible()) await button(/^编辑$/).click();
}
async function choose(root, label) {
  mark('choose ' + label);
  const control = input(root);
  await control.click();
  await control.fill(label);
  await page.getByText(label, { exact: true }).filter({ visible: true }).last().click();
  await control.press('Tab');
}
async function write(model, op) {
  mark('save ' + model);
  const [res] = await Promise.all([page.waitForResponse(res => {
    if (!api(res)) return false;
    const req = payload(res);
    return req.intent === 'api.data' && req.params?.model === model && req.params?.op === op;
  }), save().click()]);
  const data = await res.json();
  assert.ok(res.ok() && data.ok, 'write rejected ' + model);
  if (op === 'create') await page.waitForURL(url => !url.pathname.endsWith('/new'));
  await form().waitFor();
  report('write', { model, op, id: data.data?.id || data.data?.ids?.[0], path: new URL(page.url()).pathname });
}
async function purchase(who, password) {
  const nav = await login(who, password);
  const start = events.length;
  await create(nav, po);
  await choose(field('partner_id'), 'FE Vendor B');
  await choose(field('project_id'), 'FE Procurement B');
  const reference = 'FE02-' + who + '-' + seq;
  await input(field('partner_ref')).fill(reference);
  const add = button(/添加产品|新增明细|新增行|添加一行/);
  mark('add product');
  await add.click();
  await choose(cells('product_id').first(), 'FE Material B');
  for (const [name, value] of [['product_qty', '3'], ['price_unit', '17']]) {
    mark(name);
    const cell = cells(name).first();
    if (!await input(cell).isVisible()) await cell.click();
    await input(cell).fill(value);
    await input(cell).press('Tab');
  }
  await add.click();
  await page.locator('.o2m-row-remove:visible').nth(1).click();
  assert.equal(await cells('product_id').count(), 1);
  await write('purchase.order', 'create');
  assert.ok(events.slice(start).some(x => x.intent === 'api.onchange'));
  assert.ok(!events.slice(start).some(x => x.intent === 'api.onchange' && x.status >= 400));
  let added;
  async function verify(ref, vendor, project) {
    mark('purchase readback');
    const [res] = await Promise.all([page.waitForResponse(r => api(r) &&
      payload(r).params?.model === 'purchase.order.line' && payload(r).params?.op === 'read'),
    page.reload({ waitUntil: 'domcontentloaded' })]);
    const records = (await res.json()).data.records;
    assert.equal(records.length, 1);
    const line = records[0];
    assert.ok(line.id > 0 && line.date_planned);
    assert.deepEqual([line.product_id[0], line.product_uom[0], line.product_qty, line.price_unit, line.price_subtotal],
      [fixture.product, fixture.unit, 3, 17, 51]);
    if (added) assert.equal(line.id, added);
    added = line.id;
    await edit();
    assert.equal(await input(field('partner_ref')).inputValue(), ref);
    assert.ok((await labelFor(field('partner_id'))).includes(vendor));
    assert.ok((await labelFor(field('project_id'))).includes(project));
    report('purchase', { who, ref, line: added, date: line.date_planned, amount: line.price_subtotal });
  }
  await verify(reference, 'FE Vendor B', 'FE Procurement B');
  await input(field('partner_ref')).fill(reference + '-changed');
  await write('purchase.order', 'write');
  await verify(reference + '-changed', 'FE Vendor B', 'FE Procurement B');
  await choose(field('partner_id'), 'FE Vendor A');
  await choose(field('project_id'), 'FE Procurement A');
  await write('purchase.order', 'write');
  await verify(reference + '-changed', 'FE Vendor A', 'FE Procurement A');
}

const admin = 'fixture_role_po_config';
const roleName = 'FE 岗位 ' + seq;
const userName = 'FE 人员 ' + seq;
const account = 'fe02_' + seq;
const credential = () => 'FE2!' + randomUUID();
async function multi(key, term, text, keyboard = false) {
  mark('select ' + key);
  const root = field(key);
  const control = input(root);
  await control.click();
  await control.fill(term);
  const option = page.locator('li[role="option"]:visible, li.t-select-option:visible').filter({ hasText: text }).first();
  await option.waitFor();
  if (keyboard) {
    await option.hover();
    await control.press('Enter');
  } else await option.click();
  await control.press('Escape');
  await root.getByText(text, { exact: false }).first().waitFor();
}
async function newRole() {
  const nav = await login(admin);
  await create(nav, 'menu_business_role');
  await input(field('name')).fill(roleName);
  const content = await formText();
  assert.match(content, /保存.*授权/);
  await multi('initial_capability_group_ids', '采购中心经办', '采购中心经办', true);
  await write('sc.business.role', 'create');
  await page.reload({waitUntil:'domcontentloaded'});
  await form().waitFor();
  assert.match(await formText(), /采购中心经办/);
}
async function newUser(role) {
  const nav = await login(admin);
  await create(nav, 'menu_sc_runtime_user_management');
  await input(field('name')).fill(userName);
  await input(field('login')).fill(account);
  async function setSecret(value) {
    mark('password masking');
    const control = input(field('password'));
    assert.equal(await control.getAttribute('type'), 'password');
    await control.fill(value);
    assert.equal(await control.getAttribute('type'), 'password');
  }
  const initial = credential();
  const next = credential();
  await setSecret(initial);
  await multi('sc_business_role_selection_ids', role, role);
  await write('res.users', 'create');
  const editor = page;
  assert.ok(entry(await login(account, initial), po));
  await page.close();
  page = editor;
  await page.reload({ waitUntil: 'domcontentloaded' });
  await edit();
  assert.equal((await input(field('password')).inputValue()).length, 0);
  await setSecret(next);
  await write('res.users', 'write');
  const after = await login(account, next);
  assert.ok(entry(after, po));
  return next;
}
async function guidance() {
  await create(await login(admin), 'menu_business_role_change');
  mark('adjustment guidance');
  const text = await formText();
  report('guidance', text.slice(0,450));
  for (const key of ['role_id','operation','assignment_ids','name']) assert.ok(await field(key).isVisible(), key);
  for (const key of ['result_text','completed_at','approval_progress_text','impact_text']) assert.ok(!await field(key).isVisible(), key);
  assert.doesNotMatch(text, /\b(?:draft|preview|executed|cancelled)\b/i);
  await choose(field('role_id'), fixture.purchase);
  await button(/打开企业业务角色/).waitFor();
}
async function taxCheck() {
  await open(await login('fixture_role_std_finance'), 'menu_sc_tax_certificate_registration_user');
  mark('tax source');
  const row = page.getByText(fixture.tax.name, { exact: true }).filter({ visible: true }).first();
  await row.waitFor();
  const local = new Date(fixture.tax.date.replace(' ', 'T') + 'Z');
  const expected = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai', dateStyle: 'short', timeStyle: 'short' }).format(local);
  const list = await page.locator('[data-semantic-component="ListPage"]:visible').first().innerText();
  await row.click();
  await form().waitFor();
  const detail = await formText();
  report('source-time', { expected, list: list.slice(-330), detail: detail.slice(-330) });
  for (const text of [list, detail]) {
    assert.ok(text.includes(fixture.tax.actor));
    assert.ok(text.includes(expected));
  }
}
async function project() {
  await open(await login('fixture_role_std_pm'), 'menu_sc_project_project');
  mark('project ledger');
  await page.getByText('FE02 台账项目', { exact: true }).filter({ visible: true }).first().click();
  await edit();
  mark('project tags');
  const tags = field('tag_ids');
  if (!(await input(tags).isVisible()) && await button(/编辑项目信息|项目信息维护/).isVisible()) {
    await button(/编辑项目信息|项目信息维护/).click();
  }
  const present = (await labelFor(tags));
  const options = ['Alpha','Beta','Gamma'].map(v => 'FE02 ' + v);
  const selected = options.filter(v => present.includes(v));
  if (selected.length) {
    await tags.locator('input').first().focus();
    for (const _ of selected) await page.keyboard.press('Backspace');
  }
  await multi('tag_ids', 'Alpha', options[0]);
  await multi('tag_ids', 'Beta', options[1], true);
  for (const label of options.slice(0,2)) assert.ok((await labelFor(tags)).includes(label));
  await write('project.project', 'write');
  await page.reload({ waitUntil: 'domcontentloaded' });
  await form().waitFor();
  for (const label of options.slice(0,2)) assert.ok((await labelFor(tags)).includes(label));
}
async function view(who, id) {
  await open(await login(who), id);
  mark('view ' + id);
  await page.locator('[data-semantic-component="ListPage"][data-list-status]:visible, [data-semantic-component="ContractFormPage"][data-state="ok"]:visible, [data-semantic-component*="Pivot"]:visible').first().waitFor();
  report('surface', { id, rendered: await page.locator('[data-semantic-component]:visible').evaluateAll(nodes => [...new Set(nodes.map(n=>n.dataset.semanticComponent))].slice(0,35)) });
}
const errors = [];
async function run(id, task) {
  const begin = events.length;
  try {
    await task();
    report('completed', { id });
    return true;
  } catch (error) {
    const body = await page?.locator('body').innerText({ timeout: 1500 }).catch(()=>'') || '';
    const fields = await page?.locator('[data-field-name]:visible').evaluateAll(nodes=>nodes.map(n=>n.dataset.fieldName)).catch(()=>[]);
    const requests = events.slice(begin).slice(-6);
    report('failed', { id, stage, error: error.name, fields, requests,
      ui: body.slice(-500).replace(/[\da-f]{8}-[\da-f-]{27,}/ig, '<id>') });
    errors.push(id);
    return false;
  } finally {
    for (const p of pages.splice(0)) await p.close().catch(()=>{});
  }
}
try {
  for (const role of ['buyer','manager']) await run('purchase-' + role, () => purchase('fixture_role_std_' + role));
  const roleOK = await run('custom-role', newRole);
  let reset;
  await run('system-user', async () => { reset = await newUser(roleOK ? roleName : fixture.purchase); });
  if (roleOK && reset) await run('authorized', () => purchase(account, reset));
  await run('role-change', guidance);
  await run('tax', taxCheck);
  await run('multiple', project);
  for (const [who, menu] of [[admin,'menu_business_role_event'],['fixture_role_std_pm','menu_sc_project_project'],
    ['fixture_role_std_pm','menu_sc_project_quick_create'], ['fixture_role_std_finance','menu_sc_product_tax_report_v1']]) {
    await run(menu, () => view(who,menu));
  }
} finally {
  await browser.close();
}
if (errors.length) {
  report('incomplete', errors);
  process.exitCode = 1;
}

