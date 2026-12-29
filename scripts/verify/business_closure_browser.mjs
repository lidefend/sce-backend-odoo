import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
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
const captures = new WeakMap();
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
const labelFor = async root => root.evaluate(el => [el.innerText, ...Array.from(el.querySelectorAll('input:not([type=password])'), e => e.checkVisibility() ? e.value : '')].join(' '));
const payload = res => res.request().postDataJSON();
const api = res => res.url().includes('/api/v1/intent') && res.request().method() === 'POST';
const entry = (nav, id) => nav.find(n => n.menu_xmlid === 'smart_construction_core.' + id);
function verifyDelivery(fields, list = false) {
  const delivery = captures.get(page).contracts.at(-1);
  const layout = delivery?.layoutContract;
  const widgets = [];
  function collect(node) {
    if (!node || typeof node !== 'object') return;
    if (node.fieldCode && node.fieldDescriptor) widgets.push(node);
    for (const child of Object.values(node)) collect(child);
  }
  collect(layout?.containerTree);
  const facts = {};
  for (const key of Object.keys(fields)) {
    const column = layout?.listProfile?.columnOccurrences?.find(c => c.fieldCode === key);
    const widget = widgets.find(w => w.fieldCode === key);
    const descriptor = widget?.fieldDescriptor;
    const relation = descriptor?.relationEntry;
    facts[key] = list ? (column && {title:column.label, optional:column.optional}) : descriptor && {
      kind:descriptor.fieldType, relation:descriptor.relation, readonly:descriptor.readonly,
      display:relation?.display_field || relation?.displayField,
      columns:relation?.search_dialog?.columns?.map(c=>c.name),
      selection:descriptor.subview?.fields?.group_xmlid?.selection?.filter(([code]) => code.endsWith('group_sc_cap_contract_read')),
    };
  }
  report('delivery',{stage, list, model:delivery?.model, view:delivery?.viewType, fields:facts, trace:events.findLast(e=>e.intent==='ui.contract.v2')?.trace});
  for (const [key,type] of Object.entries(fields)) {
    assert.ok(facts[key], 'V2 缺少原生字段 ' + key);
    if (!list) assert.equal(facts[key].kind,type,'V2 字段类型 ' + key);
  }
  return facts;
}
async function login(who, password = env.SC_ACCEPTANCE_FIXTURE_PASSWORD) {
  mark('login');
  page = await browser.newPage({ viewport: { width: 1600, height: 960 }, timezoneId: 'Asia/Shanghai' });
  pages.push(page);
  page.setDefaultTimeout(35000);
  page.on('requestfailed', request => {
    if (request.method() !== 'POST' || !request.url().includes('/api/v1/intent')) return;
    const requestData = request.postDataJSON();
    report('transport', {intent: requestData?.intent, op:requestData?.params?.op,
      model:requestData?.params?.model, reason:request.failure()?.errorText});
  });
  page.on('pageerror', err => report('uncaught', {name:err.name, stack:err.stack?.split('\n').slice(1,4)}));
  page.on('request', request => {
    if (request.method() !== 'POST' || !request.url().includes('/api/v1/intent')) return;
    const req = request.postDataJSON();
    if (req?.intent === 'api.data' && ['create','write'].includes(req.params?.op)) {
      report('sending', {model:req.params.model, op:req.params.op, fields:Object.keys(req.params.vals || {})});
    }
  });
  const capture = { contracts: [], responseFailures: [] };
  captures.set(page,capture);
  attachCapture(page, capture);
  page.on('response', async res => {
    if (!api(res)) return;
    const req = payload(res);
    const params = req?.params || {};
    const row = { intent: req?.intent, op: params.op, model: params.model, scene: params.scene_key,
      method: params.method, status: res.status(), fields: params.changed_fields };
    if (req.intent === 'api.data' && params.op === 'list' && ['sc.tax.certificate.registration','project.project'].includes(params.model)) {
      report('list-source',{model:params.model, fields:params.fields,trace:res.headers()['x-trace-id'],status:res.status()});
    }
    if (req.intent === 'ui.contract.v2') {
      row.trace = res.headers()['x-trace-id'];
      report('contract', {scene:row.scene, trace:row.trace, status:row.status});
    }
    events.push(row);
    const body = await res.json().catch(() => null);
    if (params.model === 'purchase.order' && ['default_get','create'].includes(params.op)) {
      report('receipt-type', {op:params.op, requested:params.fields?.includes('picking_type_id'),
        received:body?.data?.record?.picking_type_id, sent:params.vals?.picking_type_id});
    }
    if (req.intent === 'ui.contract.v2' && params.scene_key?.includes('menu_sc_purchase_order')) {
      const data = body?.data || {};
      const picking = data.dataContract?.mainData?.picking_type_id;
      if (picking) row.pickingType = Array.isArray(picking) ? picking[0] : picking;
    }
    if (req.intent === 'api.data' && params.op === 'list' &&
        ['sc.tax.certificate.registration','project.project','construction.contract','sc.business.role'].includes(params.model)) {
      const records = body?.data?.records || [];
      report('candidate-result', {model:params.model,count:records.length,trace:res.headers()['x-trace-id'],
        sourceMatches:params.model === 'sc.tax.certificate.registration'
          ? records.some(record => record.name === fixture.tax.name && record.source_created_by === fixture.tax.actor
            && record.source_created_at === fixture.tax.date) : undefined,
        targetProject:params.model === 'project.project'
          ? records.some(record => record.display_name?.includes('FE Procurement B')) : undefined});
    }
    if (req.intent === 'api.data' && params.model === 'construction.contract' && params.op === 'list') {
      report('contract-lookup',{domain:params.domain,term:params.search_term,trace:res.headers()['x-trace-id']});
    }
    if (req.intent === 'api.data' && ['project.project','project.tags'].includes(params.model) && params.op === 'read') {
      report('tag-read',{model:params.model,fields:params.fields?.includes('tag_ids'),trace:res.headers()['x-trace-id'],
        records:body?.data?.records?.map(r=>({fieldCount:Object.keys(r).length,tags:r.tag_ids,name:params.model==='project.tags'?r.name:undefined}))});
    }
    if (req.intent === 'api.onchange' && params.model === 'sc.settlement.order') {
      const patch = body?.data?.patch || {};
      report('settlement-onchange', {changed:params.changed_fields, trace:res.headers()['x-trace-id'],
        domain:body?.data?.modifiers_patch?.contract_id?.domain,status:res.status(), contract:params.values?.contract_id,contractPatch:patch.contract_id,partnerSelected:Boolean(params.values?.partner_id),
        partnerPatch:!Object.hasOwn(patch,'partner_id') ? 'unchanged' : patch.partner_id ? 'selected' : 'cleared'});
    }
    if (req.intent === 'api.data' && params.model === 'sc.settlement.order' && params.op === 'create') {
      report('submitted-contract',{contract:params.vals?.contract_id,
        lines:params.vals?.line_ids?.map(cmd=>cmd[2]?.contract_id),status:res.status(),trace:res.headers()['x-trace-id']});
    }
    if (params.child_onchange?.field === 'order_line' &&
        params.child_onchange.changed_fields?.includes('product_id') && body?.data?.patch?.date_planned) {
      row.expectedArrival = body.data.patch.date_planned;
    }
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
  await form().waitFor({ timeout: 60000 });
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
  const panel = await control.getAttribute('aria-controls');
  const options = panel ? page.locator('[id=' + JSON.stringify(panel) + ']') : page;
  await options.getByText(label, { exact: true }).filter({visible:true}).click();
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
  report('native-type', {who,expected:fixture.picking[who]});
  await create(nav, po);
  if (fixture.picking[who]) {
    assert.equal(events.slice(start).findLast(e=>e.pickingType)?.pickingType,fixture.picking[who]);
  }
  verifyDelivery({partner_id:'many2one',project_id:'many2one',order_line:'one2many'});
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
  if (who === 'fixture_role_std_buyer') {
    mark('failed creation retains draft');
    let rejected = false;
    const failCreate = async route => {
      const { intent, params } = route.request().postDataJSON() || {};
      if (intent === 'api.data' && params?.op === 'create' && params.model === 'purchase.order') {
        rejected = true;
        return route.abort('failed');
      }
      return route.continue();
    };
    await page.route('**/api/v1/intent*', failCreate);
    try {
      await save().click();
      await page.getByText(/失败|网络|请求异常/).first().waitFor();
      assert.ok(rejected);
      assert.equal(await input(field('partner_ref')).inputValue(), reference);
      assert.equal(await cells('product_id').count(), 1);
      for (const [key, expected] of [['product_qty',3],['price_unit',17]]) {
        const value = await cells(key).first().evaluate(el => el.querySelector('input')?.value || el.innerText);
        assert.equal(Number(value),expected);
      }
    } finally {
      await page.unroute('**/api/v1/intent*', failCreate);
    }
  }
  await write('purchase.order', 'create');
  assert.ok(events.slice(start).some(x => x.intent === 'api.onchange'));
  assert.ok(!events.slice(start).some(x => x.intent === 'api.onchange' && x.status >= 400));
  let added;
  let arrival;
  let orderName;
  async function verify(ref, vendor, project, visit = () => page.reload({waitUntil:'domcontentloaded'})) {
    mark('purchase readback');
    const [res] = await Promise.all([page.waitForResponse(r => api(r) &&
      payload(r).params?.model === 'purchase.order.line' && payload(r).params?.op === 'read'),
    visit()]);
    const records = (await res.json()).data.records;
    assert.equal(records.length, 1);
    const line = records[0];
    assert.ok(line.id > 0 && line.date_planned);
    assert.deepEqual([line.product_id[0], line.product_uom[0], line.product_qty, line.price_unit, line.price_subtotal],
      [fixture.product, fixture.unit, 3, 17, 51]);
    if (added) {
      assert.equal(line.id, added);
      assert.equal(line.date_planned, arrival);
    }
    arrival = line.date_planned;
    await form().waitFor();
    const order = captures.get(page).contracts.findLast(item => item.record_id && item.mainData?.partner_ref === ref);
    assert.ok(order && order.mainData.id === order.record_id);
    const name = order.mainData.name;
    const productChange = events.slice(start).find(event => event.expectedArrival);
    assert.ok(productChange, 'missing native product onchange date');
    assert.equal(arrival,productChange.expectedArrival);
    assert.ok(name);
    if (orderName) assert.equal(name,orderName);
    orderName = name;
    added = line.id;
    await edit();
    assert.equal(await input(field('partner_ref')).inputValue(), ref);
    assert.ok((await labelFor(field('partner_id'))).includes(vendor));
    assert.ok((await labelFor(field('project_id'))).includes(project));
    await cells('product_id').first().waitFor();
    assert.equal(await cells('product_id').count(), 1);
    assert.ok((await labelFor(cells('product_id').first())).includes('FE Material B'));
    for (const [key, expected] of [['product_qty', 3], ['price_unit', 17]]) {
      const visible = await cells(key).first().evaluate(node =>
        node.querySelector('input')?.checkVisibility() ? node.querySelector('input').value : node.innerText);
      assert.equal(Number(visible.trim()), expected, key);
    }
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
  mark('return to purchase list');
  await button(/^返回$/).click();
  const list = page.locator('[data-semantic-component="ListPage"][data-list-status]:visible').first();
  await list.waitFor();
  const row = list.getByText(orderName, {exact:true}).filter({visible:true}).first();
  await row.waitFor();
  await verify(reference + '-changed', 'FE Vendor A', 'FE Procurement A', () => row.click());
  await button(/^返回$/).click();
  await row.waitFor();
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
  const option = page.getByText(text, { exact: false }).filter({ visible: true }).last();
  await option.waitFor();
  if (keyboard) {
    await control.press('ArrowDown');
    await control.press('Enter');
  } else await option.click();
  await control.press('Escape');
  await root.getByText(text, { exact: false }).first().waitFor();
  if (keyboard) assert.equal(await control.inputValue(), '', 'keyword must be consumed');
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
  if (role === roleName) {
    mark('register new fixture identity before first login');
    const output = execFileSync('make',['--no-print-directory','acceptance.frontend.fixture'], {
      env:{...env, SC_DISPOSABLE_PURCHASE:'1',SC_FE_STD_02:'enroll',
        SC_ACCEPTANCE_PRESERVE_RELEASE_SNAPSHOT:'1',SC_ACCEPTANCE_FE_ACCOUNT:account},
      encoding:'utf8',stdio:['ignore','pipe','inherit'],
    });
    assert.ok(output.split(/\r?\n/).includes('FE_IDENTITY_READY=' + account));
    report('identity-ready',{account,space:'test'});
  }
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
  const nav = await login(admin);
  if (entry(nav,'menu_business_role_change')) {
    await create(nav, 'menu_business_role_change');
  } else {
    report('missing-entry', 'menu_business_role_change');
    await open(nav, 'menu_business_role');
    await page.getByText(fixture.purchase, {exact:true}).filter({visible:true}).first().click();
    await form().waitFor();
    await execute(/^查看授权进度$/);
    await button(/^(新建|新增|创建)$/).click();
    await form().waitFor();
  }
  mark('adjustment guidance');
  const delivery = verifyDelivery({role_id:'many2one',operation:'selection',assignment_ids:'many2many'});
  assert.equal(delivery.role_id.relation,'sc.business.role');
  const text = await formText();
  report('guidance', text.slice(0,450));
  for (const key of ['role_id','operation','assignment_ids','name']) assert.ok(await field(key).isVisible(), key);
  for (const key of ['result_text','completed_at','approval_progress_text','impact_text']) assert.ok(!await field(key).isVisible(), key);
  assert.doesNotMatch(text, /\b(?:draft|preview|executed|cancelled)\b/i);
  if (!(await labelFor(field('role_id'))).includes(fixture.purchase)) await choose(field('role_id'), fixture.purchase);
  mark('role selection and related action');
  assert.ok((await labelFor(field('role_id'))).includes(fixture.purchase));
  if (!await button(/^打开企业业务角色$/).isVisible() && await button(/^更多操作$/).isVisible()) {
    await button(/^更多操作$/).click();
  }
  await page.getByText('打开企业业务角色',{exact:true}).filter({visible:true}).first().waitFor();
}
async function taxCheck() {
  await open(await login('fixture_role_std_finance'), 'menu_sc_tax_certificate_registration_user');
  mark('tax source');
  await button(/^清除查询条件$|^清除$/).click();
  const row = page.getByText(fixture.tax.name, { exact: true }).filter({ visible: true }).first();
  await row.waitFor();
  verifyDelivery({source_created_by:true,source_created_at:true},true);
  const local = new Date(fixture.tax.date.replace(' ', 'T') + 'Z');
  const expected = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai', dateStyle: 'short', timeStyle: 'short' }).format(local);
  const surface = page.locator('[data-semantic-component="ListPage"]:visible').first();
  const picker = page.getByRole('button',{name:/^列设置/}).filter({visible:true}).first();
  const panel = page.locator('.list-surface-column-panel:visible');
  const decision = async () => JSON.parse(await surface.getAttribute('data-column-decision-trace'));
  const setPreference = async control => {
    const [response] = await Promise.all([page.waitForResponse(r => api(r)
      && payload(r).intent === 'user.view.preference.set'), control.click()]);
    assert.ok(response.ok() && (await response.json()).ok);
  };
  if (Object.keys((await decision()).explicitVisibility).length) {
    mark('restore original column defaults');
    await picker.click();
    await setPreference(panel.getByRole('button',{name:'恢复默认'}));
    if (await panel.isVisible()) await panel.getByRole('button',{name:'关闭列设置'}).click();
  }
  mark('source pair visible by default');
  const defaults = await decision();
  report('column-decision', { columns:defaults.columnOptions.map(c=>[c.name,c.optional,c.nativeFixed]),
    critical:defaults.criticalColumns, actual:defaults.desktop.visibleColumns });
  const assertSource = async () => {
    const text = await surface.innerText();
    assert.ok(text.includes(fixture.tax.actor) && text.includes(expected), '列表未同时呈现来源姓名和时间');
  };
  await assertSource();
  await picker.click();
  await panel.waitFor();
  const collapsed = panel.getByRole('button',{name:/^显示已收起的/}).first();
  if (await collapsed.isVisible()) {
    mark('restore optional column');
    const label = (await collapsed.getAttribute('aria-label')).replace(/^显示已收起的/, '');
    await setPreference(collapsed);
    if (await panel.isVisible()) await panel.getByRole('button',{name:'关闭列设置'}).click();
    assert.ok((await surface.innerText()).includes(label));
    await assertSource();
    mark('reload column choice');
    await page.reload({waitUntil:'domcontentloaded'});
    await surface.waitFor();
    if (!await row.isVisible()) await button(/^清除查询条件$|^清除$/).click();
    await row.waitFor();
    assert.ok((await surface.innerText()).includes(label));
    await assertSource();
    report('restored-column',{label});
  } else {
    if (await panel.isVisible()) await panel.getByRole('button',{name:'关闭列设置'}).click();
  }
  mark('open matching source');
  const list = await surface.innerText();
  await row.click();
  await form().waitFor();
  const source = verifyDelivery({source_created_by:'char',source_created_at:'datetime'});
  assert.ok(source.source_created_by.readonly && source.source_created_at.readonly);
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
  const present = await labelFor(tags);
  const options = ['Alpha','Beta','Gamma'].map(v => 'FE02 ' + v);
  const selected = options.filter(v => present.includes(v));
  if (selected.length) {
    await tags.locator('input').first().focus();
    for (const _ of selected) await page.keyboard.press('Backspace');
  }
  await multi('tag_ids', 'Alpha', options[0]);
  const second = selected.includes(options[1]) ? options[2] : options[1];
  await multi('tag_ids', second.slice(5), second, true);
  for (const label of [options[0],second]) assert.ok((await labelFor(tags)).includes(label));
  mark('multi-select failure and retry');
  const expected = [options[0],second].sort();
  const visibleLabels = async () => {
    const text = await labelFor(field('tag_ids'));
    return options.filter(label => text.includes(label)).sort();
  };
  const writes = [];
  const interruptFirst = route => {
    const req = route.request();
    const body = req.method() === 'POST' && req.postDataJSON();
    const params = body?.params;
    if (body?.intent === 'api.data' && params?.model === 'project.project' && params.op === 'write') {
      writes.push(params.vals?.tag_ids);
      if (writes.length === 1) return route.abort('failed');
    }
    return route.continue();
  };
  await page.route('**/api/v1/intent*',interruptFirst);
  try {
    await save().click();
    await page.getByText(/失败|网络|请求异常/).filter({visible:true}).first().waitFor();
    assert.equal(writes.length,1);
    assert.ok(Array.isArray(writes[0]) && writes[0].length);
    assert.deepEqual(await visibleLabels(),expected);
    await write('project.project','write');
    assert.equal(writes.length,2);
    assert.deepEqual(writes[1],writes[0]);
  } finally {
    await page.unroute('**/api/v1/intent*',interruptFirst);
  }
  await page.reload({waitUntil:'domcontentloaded'});
  await form().waitFor();
  assert.deepEqual(await visibleLabels(),expected);
  report('project-retry',{attempts:writes.length,expected});
  await open(await login('fixture_role_std_finance'), 'menu_sc_project_project');
  const tagRequests = [];
  page.on('request', req => {
    if (req.method() === 'POST' && req.url().includes('/api/v1/intent')) {
      const body = req.postDataJSON();
      if (body?.params?.model === 'project.tags') tagRequests.push(body.intent);
    }
  });
  await page.getByText('FE02 台账项目', {exact:true}).filter({visible:true}).first().click();
  await form().waitFor();
  mark('read-only project tags');
  verifyDelivery({tag_ids:'many2many'});
  const delivery = captures.get(page).contracts.at(-1);
  report('tag-projection',{access:fixture.tagAccess,tags:delivery?.mainData?.tag_ids,displayed:await visibleLabels(),
    capabilities:delivery?.effectiveRecordCapabilities,record:delivery?.record_id});
  assert.equal(fixture.tagAccess.write,false);
  assert.equal(await input(field('tag_ids')).count(),0);
  assert.equal(await button(/^(编辑|编辑项目信息|项目信息维护)$/).count(),0);
  assert.ok(fixture.tagAccess.field && fixture.tagAccess.relation,'read-only sample needs native tag visibility');
  for (const label of expected) await field('tag_ids').getByText(label,{exact:true}).first().waitFor({timeout:10000});
  assert.deepEqual(await visibleLabels(),expected);
  assert.deepEqual(tagRequests, [], '只读标签不应再发起关系查询');
  report('project-readonly',{tagRequests,labels:expected,editor:false});
}
async function view(who, id) {
  await open(await login(who), id);
  mark('view ' + id);
  await page.locator('[data-semantic-component="ListPage"][data-list-status]:visible, [data-semantic-component="ContractFormPage"][data-state="ok"]:visible, [data-semantic-component*="Pivot"]:visible').first().waitFor();
  report('surface', { id, rendered: await page.locator('[data-semantic-component]:visible').evaluateAll(nodes => [...new Set(nodes.map(n=>n.dataset.semanticComponent))].slice(0,35)) });
}
async function decide(item, approve) {
  const before = await login(item.login);
  assert.ok(!entry(before, po));
  const nav = await login('fixture_role_std_finance');
  const work = entry(nav,'menu_sc_my_work');
  report('review-entry',{route:work?.route,scene:work?.scene_key});
  await open(nav, 'menu_sc_my_work');
  await page.locator('[data-semantic-component="MyWorkView"][data-my-work-renderer="product-workspace"]').waitFor({timeout:12000});
  mark('review ' + item.name);
  assert.ok(entry(nav, 'menu_sc_my_approval'));
  assert.ok(Number.isSafeInteger(item.step) && item.step > 0);
  const card = page.locator(`.work-card[data-review-step="${item.step}"][data-record-id="${item.id}"]`);
  await card.waitFor();
  assert.ok((await card.textContent()).includes(item.name));
  const direct = card.getByRole('button', { name: '我的审批' });
  await (await direct.count() ? direct : card.getByRole('button', { name: '打开详情' })).click();
  const root = '[data-semantic-component="ApprovalView"]';
  const target = `article[data-review-step="${item.step}"][data-model="sc.business.role.change"][data-record-id="${item.id}"]`;
  const body = page.locator(root + ' ' + target);
  await body.locator('.review-actions').waitFor();
  assert.ok((await body.innerText()).includes(item.name));
  const detail = page.url();
  assert.equal(Number(new URL(detail).searchParams.get('work_item_id')), item.step);
  const reviewer = page;
  for (const loginName of [admin, 'fixture_role_po_reader']) {
    const other = await login(loginName);
    if (entry(other, 'menu_sc_my_approval')) {
      await page.goto(detail);
      await page.getByText(/该步骤已处理或当前不可办理/).first().waitFor();
      assert.equal(await page.locator(root + ' article').count(), 0);
    }
    assert.equal(await page.locator('[data-decision]').count(), 0);
  }
  page = reviewer;
  const decision = approve ? 'approve' : 'reject';
  await body.locator(`[data-decision="${decision}"]`).click();
  const dialog = page.getByRole('dialog').filter({has: page.locator('.dialog-actions')});
  const [write, readback] = await Promise.all([
    page.waitForResponse(res => api(res) && payload(res).intent === 'execute_button'),
    page.waitForResponse(res => api(res) && payload(res).intent === 'my.work.summary'
      && payload(res).params?.result_step === item.step),
    dialog.getByRole('button', {name: /^确认/}).click(),
  ]);
  assert.equal(payload(write).meta?.work_item_origin?.id, item.step);
  assert.equal(payload(write).params.model, 'sc.business.role.change');
  assert.equal(Number(payload(write).params.res_id), item.id);
  const outcome = (await readback.json()).data?.product_workspace?.outcome;
  assert.equal(outcome?.step_id, item.step);
  assert.equal(outcome.decision, approve ? '已同意' : '已驳回');
  await page.goto(detail);
  await page.getByText(/该步骤已处理或当前不可办理/).first().waitFor();
  assert.equal(await page.locator(root + ' article').count(), 0);
  const after = await login(item.login);
  assert.equal(Boolean(entry(after,po)),approve);
  if (approve) await purchase(item.login);
}
async function execute(label) {
  mark('action ' + String(label));
  if (!await button(label).isVisible() && await button(/^更多操作$/).isVisible()) {
    await button(/^更多操作$/).click();
  }
  const result = page.waitForResponse(res=>api(res) && payload(res).intent === 'execute_button').catch(()=>null);
  await page.getByText(label).filter({visible:true}).first().click();
  const confirm = page.getByRole('dialog').getByRole('button',{name:/^确认|^确定/}).last();
  await Promise.race([result, confirm.waitFor({ timeout: 3500 }).catch(()=>null)]);
  if (await confirm.isVisible()) await confirm.click();
  const response = await result;
  assert.ok(response && response.ok() && (await response.json()).ok,'action failed');
}


async function adjustRole(cancel) {
  await open(await login(admin), 'menu_business_role');
  mark('default role');
  const row = page.getByText(fixture.purchase, {exact:true}).filter({visible:true}).first();
  await row.waitFor();
  await row.click();
  await form().waitFor();
  const before = await labelFor(field('current_capabilities_text'));
  report('current-role', {before, record:captures.get(page).contracts.at(-1)?.mainData?.current_capabilities_text});
  if (!before.includes('采购')) errors.push('purchase-capability-summary');
  if (await button(/^编辑业务权限$/).isVisible()) await execute(/^编辑业务权限$/);
  else await button(/^保存业务权限$/).waitFor();
  await edit();
  mark('retain existing role');
  const table = field('draft_capability_group_line_ids');
  await table.waitFor();
  await page.waitForFunction(() => {
    const root = document.querySelector('[data-field-name="draft_capability_group_line_ids"]');
    return root && [root.innerText,...Array.from(root.querySelectorAll('input'), n=>n.value)].some(t=>t.includes('采购'));
  });
  assert.match(await labelFor(table),/采购/);
  await table.getByRole('button',{name:/新增|添加/}).first().click();
  const added = table.getByRole('row').filter({hasText:'取消新增'});
  await added.waitFor();
  mark('select extra duty');
  const declared = verifyDelivery({draft_capability_group_line_ids:'one2many'});
  const choices = declared.draft_capability_group_line_ids.selection;
  assert.equal(choices?.length, 1, 'V2 合同查看选项缺失或重复');
  const label = choices[0][1];
  assert.match(label,/合同/);
  const picker = added.locator('input[id$="-group_xmlid"]:visible, input[id*="-group_xmlid-"]:visible');
  await picker.click();
  const duty = page.getByText(label,{exact:true}).filter({visible:true});
  await duty.click();
  await picker.press('Tab');
  assert.ok((await labelFor(added)).includes(label), '新增行应显示选中的合同查看职责');
  if (cancel) {
    await execute(/^取消调整$/);
    await page.reload({waitUntil:'domcontentloaded'});
    await form().waitFor();
    assert.equal(await labelFor(field('current_capabilities_text')),before);
    return;
  }
  if (await save().isVisible()) await write('sc.business.role','write');
  await execute(/^保存业务权限$/);
  await field('publication_scope').waitFor();
  await edit();
  const publication = verifyDelivery({publication_scope:'selection',assignment_ids:'many2many'});
  assert.equal(publication.assignment_ids.relation,'sc.user.role.assignment');
  const selected = '仅指定人员及以后新增人员';
  if (!(await labelFor(field('publication_scope'))).includes(selected)) {
    await input(field('publication_scope')).click();
    await page.getByText(selected,{exact:true}).filter({visible:true}).click();
    await write('sc.business.role.change','write');
    await edit();
  }
  mark('search by actual staff name');
  const staff = field('assignment_ids');
  const search = input(staff);
  await search.fill('同岗经办');
  const person = page.getByText('FE 同岗经办',{exact:true}).filter({visible:true});
  await person.click();
  await search.press('Escape');
  await staff.getByText('FE 同岗经办',{exact:true}).waitFor();
  await write('sc.business.role.change','write');
  await field('assignment_ids').getByText('FE 同岗经办',{exact:true}).waitFor();
  await execute(/^预览用户权限变化$/);
  mark('check rights before confirmation');
  await field('impact_text').waitFor();
  const impact = await labelFor(field('impact_text'));
  assert.match(impact,/角色职责新增[：:][^\n]*合同/);
  assert.match(impact,/FE 同岗经办/);
  assert.match(impact,/角色职责移除[：:]无/);
  assert.doesNotMatch(impact,/移除[^\n]*采购/);
  const preview = captures.get(page).contracts.at(-1)?.mainData;
  assert.equal(preview?.affected_count,1,'仅更新选中人员');
  assert.ok(preview.retained_count >= 1,'未选择的原采购经办应保持原授权');
  report('scope-counts',{affected:preview.affected_count,retained:preview.retained_count});
  report('preview', impact.slice(0,360));
  await execute(/^确认变更$/);
  assert.ok(entry(await login('fixture_role_std_peer'), po));
  assert.ok(entry(await login('fixture_role_po_buyer'), po));
}


async function settlement(direction, priced) {
  const nav = await login(priced ? 'fixture_role_std_priced' : 'fixture_role_std_limited');
  const id = direction === 'in' ? 'menu_sc_p1_income_settlement' : 'menu_sc_p1_expense_settlement';
  await create(nav,id);
  await choose(field('project_id'), 'FE Procurement B');
  const contract = fixture.contracts[direction];
  const opposite = fixture.contracts[direction === 'in' ? 'out' : 'in'];
  assert.equal(contract.term, opposite.term);
  assert.equal(new Set([...contract.numbers, ...opposite.numbers]).size, 4);
  const checkCandidates = async (options, source) => {
    for (const number of contract.numbers) await options.filter({hasText:number}).waitFor();
    const labels = await options.allInnerTexts();
    report('contract-candidates',{direction,priced,source,labels,excluded:opposite.numbers});
    assert.equal(labels.length,2,source);
    for (const number of opposite.numbers) assert.ok(!labels.some(label => label.includes(number)),source);
    for (const number of contract.numbers) assert.equal(labels.filter(label => label.includes(number)).length,1);
  };
  const delivery = verifyDelivery({contract_id:'many2one',project_id:'many2one',partner_id:'many2one'});
  assert.equal(delivery.contract_id.relation,'construction.contract');
  assert.equal(delivery.contract_id.display,'display_name', '结算合同缺少原生显示名称');
  const control = input(field('contract_id'));
  mark('contract dropdown ' + direction);
  await control.click();
  await control.fill(contract.term);
  await checkCandidates(page.getByRole('option').filter({visible:true,hasText:contract.term}), 'dropdown');
  await control.fill(contract.number);
  await page.getByText(contract.term,{exact:false}).filter({visible:true,hasText:contract.number}).first().waitFor();
  await page.getByText(/搜索更多/).filter({visible:true}).first().click();
  const dialog = page.getByRole('dialog').filter({ visible: true }).last();
  await dialog.waitFor();
  mark('contract name search ' + direction);
  const query = dialog.getByRole('searchbox').first();
  const search = dialog.getByRole('button',{name:'搜索',exact:true});
  const matches = dialog.getByRole('option').filter({hasText:contract.term}).filter({visible:true});
  await matches.first().waitFor();
  const sent = [];
  const observe = req => {
    if (req.method() !== 'POST' || !req.url().includes('/api/v1/intent')) return;
    const body = req.postDataJSON();
    if (body.intent === 'api.data' && body.params?.model === 'construction.contract' && body.params.op === 'list') {
      sent.push(body.params.search_term);
    }
  };
  page.on('request',observe);
  try {
    const missing = 'FE02-no-match-' + seq;
    await query.fill(missing);
    await query.dispatchEvent('keydown',{key:'Enter',code:'Enter',bubbles:true,isComposing:true});
    await dialog.getByText(/按回车或点击/).waitFor();
    assert.deepEqual(sent,[]);
    await query.press('Enter');
    await dialog.getByText(/未找到|没有匹配|暂无数据/).first().waitFor();
    await query.fill(contract.term);
    await query.press('Enter');
    await checkCandidates(matches, 'enter');
    const byKey = await matches.allInnerTexts();
    await query.fill(missing);
    await search.click();
    await dialog.getByText(/未找到|没有匹配|暂无数据/).first().waitFor();
    await query.fill(contract.term);
    const [amountResponse] = await Promise.all([
      page.waitForResponse(response => {
        if (!api(response)) return false;
        const { intent, params } = payload(response);
        return intent === 'api.data' && params?.op === 'list' &&
          params.model === 'construction.contract' && params.search_term === contract.term;
      }),
      search.click(),
    ]);
    await checkCandidates(matches, 'click');
    assert.equal(amountResponse.status(), 200);
    const candidateRows = (await amountResponse.json()).data.records;
    const selectedAmount = candidateRows.find(row => row.id === contract.id);
    assert.ok(selectedAmount, '高级搜索缺少非零金额合同样本');
    assert.ok(contract.amount > 0, '合同金额样本必须非零');
    const amountHeaders = dialog.getByRole('columnheader', {name: /合同金额|不含税金额/});
    const selectedLabel = await matches.filter({hasText:contract.number}).innerText();
    const amountToken = new RegExp('(?:^|[^0-9])' + String(contract.amount).replace('.', '\\.') + '(?:[.,]00)?(?:[^0-9]|$)');
    if (priced) {
      assert.equal(selectedAmount.amount_untaxed, contract.amount);
      assert.ok(await amountHeaders.count(), '高级搜索未显示授权金额列');
      assert.match(selectedLabel.replace(/,/g, ''), amountToken);
    } else {
      assert.equal(Object.hasOwn(selectedAmount, 'amount_untaxed'), false, '接口返回未授权合同金额');
      assert.equal(await amountHeaders.count(), 0, '高级搜索出现未授权金额列');
      assert.doesNotMatch(selectedLabel.replace(/,/g, ''), amountToken);
    }
    report('contract-amount', {direction, priced, trace:amountResponse.headers()['x-trace-id'],
      column:await amountHeaders.count(), amount:selectedAmount.amount_untaxed});
    assert.deepEqual(await matches.allInnerTexts(),byKey);
    assert.deepEqual(sent,[missing,contract.term,missing,contract.term]);
    report('advanced-search',{direction,priced,byKey,requests:sent.length});
  } finally {
    page.off('request',observe);
  }
  const withNumber = matches.filter({hasText:contract.number});
  const choice = withNumber;
  assert.equal(await choice.count(), 1, '同名合同缺少可区分的业务编号');
  report('contract-choice',{direction,label:await choice.innerText(),businessNumberVisible:await withNumber.count() === 1});
  await choice.getByText(contract.term,{exact:false}).first().click();
  if (await dialog.isVisible() && await dialog.getByRole('button',{name:/确定|确认|^选择$/}).first().isVisible()) {
    await dialog.getByRole('button',{name:/确定|确认|^选择$/}).first().click();
  }
  await dialog.waitFor({state:'hidden'});
  assert.ok((await labelFor(field('contract_id'))).includes(contract.term));
  assert.ok((await labelFor(field('contract_id'))).includes(contract.number));
  const name = 'FE02-' + direction + '-' + seq;
  mark('contract fills the counterparty');
  await page.waitForFunction(() => Array.from(document.querySelectorAll('[data-field-name="partner_id"]')).some(root =>
    [root.innerText,...Array.from(root.querySelectorAll('input'), n=>n.value)].some(t=>t.includes('FE Vendor B'))));
  mark('counterparty after selection');
  await input(field('title')).fill(name);
  assert.ok((await labelFor(field('partner_id'))).includes('FE Vendor B'), '选择合同后往来单位未保留');
  const cell = key => page.locator('[data-validation-target^="line_ids"][data-validation-target$="' + key + '"]:visible').first();
  await button(/新增行|添加一行|新增明细|添加结算行/).click();
  for (const [key,value] of [['name',name],['qty','2'],['price_unit','13']]) {
    mark('settlement ' + key);
    if (!priced && key === 'price_unit') {
      assert.equal(await input(cell(key)).count(), 0);
      return;
    }
    if (!await input(cell(key)).isVisible()) await cell(key).click();
    await input(cell(key)).fill(value);
    await input(cell(key)).press('Tab');
  }
  mark('counterparty after line onchange');
  assert.ok((await labelFor(field('partner_id'))).includes('FE Vendor B'), '编辑结算明细后往来单位未保留');
  assert.ok((await labelFor(field('contract_id'))).includes(contract.number), '添加明细后原合同丢失');
  await write('sc.settlement.order','create');
  const [read] = await Promise.all([page.waitForResponse(r => api(r) &&
    payload(r).params?.model === 'sc.settlement.order.line' && payload(r).params?.op === 'read'),
  page.reload({waitUntil:'domcontentloaded'})]);
  const rows = (await read.json()).data.records;
  assert.equal(rows.length,1);
  assert.deepEqual([rows[0].name,rows[0].qty,rows[0].price_unit,rows[0].amount],[name,2,13,26]);
  assert.equal(rows[0].contract_id[0],contract.id);
  await form().waitFor();
  assert.ok((await labelFor(field('contract_id'))).includes(contract.term), '保存后看不到合同名称');
  assert.ok((await labelFor(field('contract_id'))).includes(contract.number));
  await execute(/^提交(结算单|审批)?$/);
  await page.reload({waitUntil:'domcontentloaded'});
  await form().waitFor();
  const delivered = captures.get(page).contracts.at(-1);
  const badge = form().locator('[data-professional-workflow-component="statusbar"] [data-status]:visible').first();
  assert.ok((await labelFor(field('contract_id'))).includes(contract.number));
  report('settlement-reopened',{direction,number:contract.number,state:delivered?.mainData?.state,displayed:await badge.allInnerTexts()});
  assert.equal(delivered?.mainData?.state,'approve');
  assert.equal(await badge.getAttribute('data-status'),'approve');
  const statusLabel = (await badge.innerText()).trim();
  assert.match(statusLabel,/[一-鿿]/);
  assert.doesNotMatch(statusLabel,/草稿|驳回|提交|作废/);
  assert.ok(!await button(/审批通过|审批驳回/).isVisible());
}

async function ledgerJourney(kind, level) {
  const nav = await login('fixture_role_std_member_' + level);
  const sample = fixture.ledger[kind];
  let confirmedRead;
  page.on('response',async res => {
    if (!api(res)) return;
    const {intent, params} = payload(res);
    if (intent !== 'api.data' || !['list','read','read_group'].includes(params.op)) return;
    if (!['construction.contract.' + kind,'sc.contract.change','sc.settlement.order'].includes(params.model)) return;
    const body = await res.json().catch(()=>null);
    const rows = body?.data?.records || [];
    const record = rows.find(r=>JSON.stringify(r).includes(sample.title)) || {};
    const facts = Object.fromEntries(Object.entries(record).filter(([k]) => /amount|state|_rate$/.test(k)));
    if (params.op === 'read' && params.model === 'construction.contract.' + kind && record.id) {
      confirmedRead = record;
    }
    report('ledger-read',{kind,level,op:params.op,model:params.model,trace:res.headers()['x-trace-id'],facts});
  });
  const inspect = async (menu, title) => {
    await open(nav, menu);
    const collection = page.locator(
      '[data-semantic-component="ListPage"][data-collection-presentation="table"]:visible, '
      + '[data-semantic-component="HierarchicalWorksheet"][data-state="ready"]:visible',
    ).first();
    const link = collection.getByText(title, { exact: true }).filter({ visible: true }).first();
    await link.waitFor({timeout:12000});
    const presentation = await collection.getAttribute('data-semantic-component');
    report('ledger-list', {kind,level,menu,presentation,cols:await collection.getAttribute('data-visible-columns'),
      text:await link.evaluate(el=>el.closest('tr')?.innerText || el.innerText)});
    await link.click();
    if (presentation === 'HierarchicalWorksheet') {
      await collection.locator('[data-semantic-action="record.open"]').click();
    }
    await form().waitFor();
  };
  const contract = async (phase) => {
    await inspect('menu_sc_p1_' + kind + '_contract', sample.title);
    const expand = page.getByText(/履约信息|履约情况/).filter({visible:true}).first();
    if (await expand.isVisible() && !await field('settlement_amount').isVisible()) await expand.click();
    const values = {};
    for (const name of ['amount_final','invoice_amount','uninvoiced_amount','settlement_amount',
      ...(kind === 'income' ? ['received_amount','unreceived_amount'] : ['paid_amount','unpaid_amount'])]) {
      if (await field(name).isVisible()) values[name] = await labelFor(field(name));
    }
    report('ledger-detail', {kind, level, phase, values});
    return values;
  };
  const before = await contract('before');
  if (level !== 'both') {
    assert.equal('amount_final' in before, level === 'operating');
    assert.equal((kind === 'income' ? 'received_amount' : 'paid_amount') in before, level === 'funding');
    assert.equal(confirmedRead?.invoice_amount, 300);
    if (kind === 'expense') {
      const paidAliases = ['historical_confirmed_paid_amount', 'historical_amount_pending_confirmation',
        'new_system_flow_paid_amount', 'cumulative_paid_amount'];
      if (level === 'funding') {
        assert.equal(confirmedRead.new_system_flow_paid_amount, 100);
        assert.equal(confirmedRead.cumulative_paid_amount, 100);
      } else {
        for (const key of paidAliases) assert.equal(Object.hasOwn(confirmedRead, key), false, key);
      }
    }
    return;
  }
  const verifyState = async expected => {
    await page.reload({ waitUntil: 'domcontentloaded' });
    await form().waitFor();
    const state = captures.get(page).contracts.at(-1)?.mainData?.state;
    assert.equal(state, expected);
  };
  await inspect('menu_sc_p1_' + kind + '_settlement', sample.title);
  await execute(/^提交(结算单|审批)?$/);
  await verifyState('approve');
  await inspect('menu_sc_p1_contract_change', sample.title);
  await execute(/^提交(变更|审批|生效)?$/);
  await verifyState('effective');
  const after = await contract('after');
  for (const [key, expected] of Object.entries({amount_final:1200,invoice_amount:300,uninvoiced_amount:900,
    settlement_amount:230, [kind === 'income' ? 'received_amount':'paid_amount']:100,
    [kind === 'income' ? 'unreceived_amount':'unpaid_amount']:1100})) {
    assert.ok(after[key]?.replace(/,/g,'').includes(String(expected)), key);
  }
}

async function taxReport(view) {
  await open(await login('fixture_role_std_finance'),'menu_sc_product_tax_report_v1');
  mark('tax drilldown ' + view);
  const analysis = page.locator('[data-analysis-view="' + view + '"][data-analysis-state="ready"]');
  await page.locator('[data-analysis-view="pivot"]').waitFor();
  if (view === 'graph') await button(/图表|图形/).click();
  await analysis.waitFor();
  const profile = captures.get(page).contracts.at(-1)?.layoutContract?.[view + 'Profile'];
  assert.ok(profile?.measures?.length, 'V2 缺少分析指标');
  report('analysis-profile',{view,measures:profile.measures.map(m=>m.name)});
  if (view === 'graph') {
    const measure = analysis.locator('.analysis-measure select').first();
    await measure.selectOption({label:'本期申报应纳额'});
  }
  if (view === 'pivot') {
    await analysis.locator('tbody td button').filter({hasText:'51'}).first().click();
  } else {
    const canvas = analysis.locator('[data-chart-canvas] canvas').first();
    await canvas.waitFor();
    await page.waitForFunction(() => document.querySelector('[data-chart-canvas] canvas')?.width > 0);
    const box = await canvas.boundingBox();
    await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  }
  const panel = page.locator('[data-analysis-drilldown]');
  assert.ok(fixture.filingLabel && fixture.filingLabel !== String(fixture.filing));
  const target = panel.getByRole('button', {name:fixture.filingLabel,exact:true});
  await target.waitFor();
  assert.doesNotMatch(await panel.innerText(), /记录\s*#\d+/);
  await target.click();
  await form().waitFor();
  const record = captures.get(page).contracts.at(-1);
  assert.equal(record.record_id,fixture.filing);
  assert.equal(record.mainData.declared_payable_amount,51);
  assert.ok((await labelFor(form())).includes(fixture.filingLabel), '报表明细名称与打开的单据不一致');
  assert.ok(!await button(/^编辑$/).isVisible());
  await button(/^返回$/).click();
  await analysis.waitFor();
  report('drilldown',{view,label:fixture.filingLabel});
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
    const summary = await page?.locator('[data-semantic-component="ProductFormErrorSummary"]:visible').allInnerTexts().catch(()=>[]);
    const requests = events.slice(begin).slice(-6);
    const reason = error.message?.split('\n')[0].slice(0,145);
    report('failed', { id, stage, error: error.name, reason: ['system-user','authorized'].includes(id) ? undefined : reason, summary, fields, requests,
      ui: body.slice(-500).replace(/[\da-f]{8}-[\da-f-]{27,}/ig, '<id>') });
    errors.push(id);
    return false;
  } finally {
    for (const p of pages.splice(0)) await p.close().catch(()=>{});
  }
}
try {
  if (env.FE_LEDGER_ONLY === '1') {
    for (const kind of ['income','expense']) {
      for (const level of ['both','operating','funding','none']) {
        await run(kind + '-' + level, () => ledgerJourney(kind,level));
      }
    }
  } else if (env.FE_DECISIONS) {
    const decisions = JSON.parse(env.FE_DECISIONS);
    assert.equal(decisions.length, 2);
    await run('approval', () => decide(decisions[0], true));
    await run('rejection', () => decide(decisions[1], false));
  } else if (env.FE_JOINT_ONLY === '1') {
    report('scope', env.FE_CONTROLS_ONLY === '1' ? 'FE-STD-02-controls' : 'FE-STD-02-joint');
    await run('multiple',project);
    if (env.FE_CONTROLS_ONLY !== '1') {
      await run('role-change',guidance);
      const roleOK = await run('custom-role',newRole);
      if (roleOK) await run('authorized',async () => {
        const reset = await newUser(roleName);
        await purchase(account,reset);
      });
    }
    for (const direction of ['in','out']) {
      for (const priced of [false,true]) {
        await run('search-' + direction + '-' + priced, () => settlement(direction,priced));
      }
    }
  } else if (env.FE_DISPLAY_ONLY === '1') {
    report('scope', 'display-and-purchase');
    await run('tax', taxCheck);
    for (const view of ['pivot','graph']) await run('tax-' + view, () => taxReport(view));
    for (const role of ['buyer','manager']) await run('purchase-' + role, () => purchase('fixture_role_std_' + role));
  } else {
    for (const role of ['buyer','manager']) await run('purchase-' + role, () => purchase('fixture_role_std_' + role));
    const roleOK = await run('custom-role', newRole);
    let reset;
    await run('system-user', async () => { reset = await newUser(roleOK ? roleName : fixture.purchase); });
    if (roleOK && reset) await run('authorized', () => purchase(account, reset));
    await run('role-change', guidance);
    await run('tax', taxCheck);
    await run('multiple', project);
    for (const [who, menu] of [[admin,'menu_business_role_event'],['fixture_role_std_pm','menu_sc_project_project'],
      ['fixture_role_std_pm','menu_sc_project_quick_create']]) {
      await run(menu, () => view(who,menu));
    }
    for (const view of ['pivot','graph']) await run('tax-' + view, () => taxReport(view));
    await run('role-cancel', () => adjustRole(true));
    await run('role-publish', () => adjustRole(false));
    for (const direction of ['in','out']) {
      for (const priced of [false,true]) {
        await run('settlement-' + direction + '-' + priced, () => settlement(direction,priced));
      }
    }
  }
} finally {
  await browser.close();
}
if (errors.length) {
  report('incomplete', errors);
  process.exitCode = 1;
}
