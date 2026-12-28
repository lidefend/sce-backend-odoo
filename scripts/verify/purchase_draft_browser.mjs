import assert from 'node:assert/strict';
import { launchChromium } from './playwright_runtime.mjs';
import { matrixLoginUrl } from './business_entry_matrix_model.mjs';
import { attachCapture, navigateEntry, releasedNavigationLeaves } from './business_entry_matrix_browser.mjs';

const env = process.env;
assert.equal(env.SC_ACCEPTANCE_RUNTIME_PROFILE, 'disposable');
assert.equal(env.DB_NAME, 'sc_frontend_acceptance');
assert.equal(env.FRONTEND_URL, 'http://127.0.0.1:' + env.FRONTEND_ACCEPTANCE_PORT);
assert.ok(env.SC_ACCEPTANCE_FIXTURE_PASSWORD);
const fixture = JSON.parse(env.FE_PURCHASE_DRAFT);
console.log('[purchase] native', JSON.stringify(fixture.comparison));
const browser = await launchChromium({ headless: true });
let page;

async function login(role) {
  page = await browser.newPage({ viewport: { width: 1600, height: 960 } });
  page.setDefaultTimeout(25000);
  const state = { contracts: [], responseFailures: [] };
  attachCapture(page, state);
  page.on('response', async response => {
    if (!response.url().includes('/api/v1/intent')) return;
    const request = response.request().postDataJSON();
    const params = request?.params || {};
    if (request?.intent === 'api.onchange' || params.op === 'default_get') {
      const body = await response.json().catch(() => null);
      const data = body?.data || body?.result || {};
      const child = params.child_initialization || params.child_onchange;
      if (child?.changed_fields?.includes('product_id')) {
        console.log('[purchase] product request', JSON.stringify({ fields: child.fields,
          values: child.values, parentKeys: Object.keys(params.values), contextKeys: Object.keys(params.context || {}),
          parent: Object.fromEntries(Object.entries(params.values).filter(([k]) => ['partner_id','currency_id','company_id','date_order','date_planned','project_id','id'].includes(k))) }));
      }
      const selected = values => Object.fromEntries(Object.entries(values || {}).filter(([k]) =>
        ['partner_id', 'date_order', 'date_planned', 'product_id', 'product_uom', 'product_qty', 'price_unit', 'display_type'].includes(k)));
      console.log('[purchase] onchange', JSON.stringify({
        phase: params.child_initialization ? 'init' : params.child_onchange ? 'child' : params.op || 'parent',
        status: response.status(), changed: child?.changed_fields || params.changed_fields,
        hasDate: child?.fields?.includes('date_planned'), parent: selected(params.values),
        values: selected(child?.values), patch: selected(data.patch || data.defaults || data.record || data.value || data),
        keys: Object.keys(data), rows: data.patch?.order_line?.map?.(cmd => [cmd[0], selected(cmd[2])]),
      }));
    }
    if (request?.intent !== 'ui.contract.v2' || !request.params?.record_id) return;
    const body = await response.json().catch(() => null);
    console.log('[purchase] contract status', role, response.status(), body?.ok, body?.error?.code);
    if (role === 'reader') {
      state.denial = { status: response.status(), record: params.record_id, scene: params.scene_key,
        trace: body?.trace_id || body?.meta?.trace_id || response.headers()['x-trace-id'],
        error: body?.error?.message, detail: body?.error?.details?.reason,
        route: Object.fromEntries(Object.entries(params).filter(([k]) =>
          ['op', 'menu_id', 'action_id', 'model', 'record_id', 'scene_key', 'view_type'].includes(k))),
      };
      console.log('[purchase] reader route', JSON.stringify(state.denial));
    }
    const seen = new Set();
    JSON.stringify(body, (key, value) => {
      if (value && typeof value === 'object' && (key === 'date_planned' ||
          [value.name, value.fieldName, value.fieldCode].includes('date_planned'))) {
        const info = Object.fromEntries(Object.entries(value).filter(([k, v]) =>
          /optional|required|invisible|readonly|widget|label|type/i.test(k) && typeof v !== 'object'));
        seen.add(JSON.stringify(info));
      }
      return value;
    });
    console.log('[purchase] date_planned contract', [...seen]);
  });
  await page.goto(matrixLoginUrl(env.FRONTEND_URL));
  await page.locator('input').nth(0).fill('fixture_role_po_' + role);
  await page.locator('input').nth(1).fill(env.SC_ACCEPTANCE_FIXTURE_PASSWORD);
  await page.getByRole('button', { name: /^登录$/ }).click();
  for (let i = 0; i < 200 && !state.nav; i++) await page.waitForTimeout(150);
  assert.ok(state.user && Array.isArray(state.nav), 'missing released identity');
  const entries = releasedNavigationLeaves(state.nav).filter(row =>
    row.menu_xmlid === 'smart_construction_core.menu_sc_purchase_order');
  console.log('[purchase] login', role, 'entries', entries.length);
  return { entries, state };
}

const button = name => page.getByRole('button', { name }).first();
const field = key => page.locator('[data-field-name="' + key + '"]:visible').first();
const cells = key => page.locator('[data-validation-target^="order_line"][data-validation-target$="' + key + '"]:visible');
async function choose(root, value) {
  const input = root.locator('input:visible').first();
  await input.click();
  await input.fill(value);
  await page.getByText(value, { exact: true }).last().click();
  await input.press('Tab');
}

async function edit(key, value, index = 0) {
  const cell = cells(key).nth(index);
  const input = cell.locator('input:visible').first();
  if (!await input.isVisible()) await cell.click();
  await input.fill(String(value));
  await input.press('Tab');
}

async function exercise(draft, existing) {
  const index = existing ? 1 : 0;
  const { entries, state } = await login('buyer');
  assert.equal(entries.length, 1);
  await page.locator('[data-navigation-node="canonical"][data-navigation-menu-id="' +
    entries[0].menu_id + '"][data-navigation-action-id="' + entries[0].action_id + '"]')
    .first().waitFor({ state: 'attached', timeout: 30000 });
  await navigateEntry(page, entries[0]);
  const list = page.locator('[data-semantic-component="ListPage"][data-list-status]:visible').first();
  const row = list.getByText(draft.name, { exact: true }).filter({ visible: true }).first();
  await row.waitFor();
  const search = page.getByPlaceholder('搜索关键字', { exact: true }).filter({ visible: true });
  await search.fill(draft.name);
  const filtered = page.waitForResponse(response =>
    response.url().includes('/api/v1/intent') && response.request().postData()?.includes(draft.name));
  await button(/^搜索$/).click();
  assert.ok((await filtered).ok());
  assert.equal(await search.inputValue(), draft.name);
  await row.click();
  await field('partner_id').waitFor();
  const detail = page.url();
  assert.ok(state.contracts.some(item => item.record_id === draft.id));
  console.log('[purchase] navigation and detail', draft.id);
  const buyer = page;
  const reader = await login('reader');
  assert.equal(reader.entries.length, 0);
  const unexpected = page.getByText('数据已发生变化', { exact: true });
  await page.goto(detail);
  await page.locator('[data-field-name="partner_id"]:visible').or(page.getByText(/无权|没有访问权限|禁止访问|未授权|访问被拒绝/)).or(unexpected).first().waitFor();
  assert.equal(await page.getByRole('button', { name: /^编辑$|^保存$/, disabled: false }).count(), 0);
  const readerConflict = await unexpected.isVisible();
  console.log('[purchase] reader', { readerConflict });
  await page.close();
  page = buyer;

  const enable = button(/^编辑$/);
  if (await enable.isVisible()) await enable.click();
  const save = button(/^保存$/);
  const ref = field('partner_ref').locator('input').first();
  await ref.fill('DISCARD-ME');
  await button(/^放弃(修改)?$|^取消$/).click();
  const confirm = button(/确认放弃|确定放弃/);
  if (await confirm.isVisible()) await confirm.click();
  if (await enable.isVisible()) await enable.click();
  assert.notEqual(await ref.inputValue(), 'DISCARD-ME');
  await choose(field('partner_id'), 'FE Vendor B');
  await choose(field('project_id'), 'FE Procurement B');
  await ref.fill('FE-PO-02');
  const planned = field('date_planned').locator('input').first();
  console.log('[purchase] header date', await planned.inputValue(), await planned.getAttribute('type'));
  if (existing) {
    await edit('product_qty', 3);
    await edit('price_unit', 17);
  }
  const add = button(/添加产品|新增明细|新增行|添加一行/);
  await add.click();
  await cells('product_id').nth(index).waitFor();
  await save.click();
  await page.getByText(/必填|不能为空|请选择产品/).first().waitFor();
  await choose(cells('product_id').nth(index), 'FE Material B');
  await edit('product_qty', existing ? 5 : 3, index);
  await edit('price_unit', existing ? 11 : 17, index);
  await add.click();
  await page.locator('.o2m-row-remove:visible').nth(index + 1).click();
  assert.equal(await cells('product_id').count(), index + 1);
  console.log('[purchase] draft controls', await planned.inputValue(), 'line date count', await cells('date_planned').count());
  let failed = false;
  const sent = [];
  await page.route('**/api/v1/intent*', async route => {
    const { intent, params } = route.request().postDataJSON() || {};
    console.log('[purchase] retry intent', intent, params?.op || '');
    sent.push(intent);
    if (!failed && /write|save|update|api.data/.test(intent) && JSON.stringify(params).includes('FE-PO-02')) {
      failed = true;
      return route.abort('failed');
    }
    return route.continue();
  });
  await save.click();
  await page.getByText(/失败|网络|请求异常/).first().waitFor();
  const blocked = await page.getByText('预计到货时间不能为空', { exact: true }).first().isVisible();
  console.log('[purchase] first save', { blocked, sent, failed });
  assert.equal(blocked, false, 'new line must be saveable');
  assert.ok(failed);
  assert.equal(await ref.inputValue(), 'FE-PO-02');
  assert.equal(await cells('product_id').count(), index + 1);
  const retried = page.waitForResponse(res => {
    if (!res.url().includes('/api/v1/intent')) return false;
    const data = res.request().postDataJSON();
    return /write|save|update|api.data/.test(data?.intent) && JSON.stringify(data.params).includes('FE-PO-02');
  });
  await save.click();
  const response = await retried;
  const result = await response.json();
  console.log('[purchase] retry status', response.status(), result.ok, result.error?.code);
  assert.ok(response.ok() && result.ok === true);
  const lineRead = () => page.waitForResponse(res => {
    if (!res.url().includes('/api/v1/intent')) return false;
    const req = res.request().postDataJSON();
    return req.intent === 'api.data' && req.params.model === 'purchase.order.line' && req.params.op === 'read';
  });
  const refreshed = lineRead();
  await page.reload({ waitUntil: 'domcontentloaded' });
  await field('partner_id').waitFor();
  if (await enable.isVisible()) await enable.click();
  assert.equal(await ref.inputValue(), 'FE-PO-02');
  for (const [key, label] of [['partner_id', 'FE Vendor B'], ['project_id', 'FE Procurement B']]) {
    assert.ok((await field(key).evaluate(el => el.innerText + [...el.querySelectorAll('input')].map(x => x.value).join())).includes(label));
  }
  await cells('product_qty').nth(index).waitFor();
  await cells('price_unit').nth(index).waitFor();
  for (const [key, expected] of [['product_qty', [3, 5]], ['price_unit', [17, 11]]]) {
    assert.deepEqual(await cells(key).evaluateAll(nodes => nodes.map(n => Number(n.querySelector('input')?.value || n.innerText))), expected.slice(0, index + 1));
  }
  async function readLine(response) {
    const records = (await response.json()).data.records;
    const idOf = value => Array.isArray(value) ? value[0] : value;
    const wanted = records.filter(r => idOf(r.product_id) === fixture.comparison.product);
    assert.equal(wanted.length, 1);
    const line = wanted[0];
    console.log('[purchase] readback', JSON.stringify({ id: line.id, product: line.product_id,
      unit: line.product_uom, date: line.date_planned, qty: line.product_qty,
      price: line.price_unit, subtotal: line.price_subtotal }));
    assert.ok(Number.isSafeInteger(line.id) && line.id > 0);
    assert.equal(idOf(line.product_uom), fixture.comparison.native_form.unit);
    assert.ok(line.date_planned);
    if (!existing) {
      assert.equal(line.date_planned, fixture.comparison.native_form.date);
      assert.equal(line.price_subtotal, 51);
      assert.equal(records.length, 1);
    }
    return line.id;
  }
  const savedId = await readLine(await refreshed);
  console.log('[purchase] persisted header, supplier, project, qty and price', { blocked });
  await button(/^返回$/).click();
  await row.waitFor();
  await list.getByText('FE Vendor B', { exact: true }).filter({ visible: true }).first().waitFor();
  await search.waitFor();
  console.log('[purchase] returned list search', await search.inputValue());
  assert.equal(await search.inputValue(), draft.name);
  const reopened = lineRead();
  await row.click();
  await field('partner_id').waitFor();
  assert.equal(await readLine(await reopened), savedId);
  console.log('[purchase] buyer PASS', draft.name, savedId);
  await page.close();
  return { readerConflict, denial: reader.state.denial, record: draft.id };
}

try {
  const emptyConflict = await exercise(fixture, false);
  const existingConflict = await exercise(fixture.existing, true);
  for (const { readerConflict, denial, record } of [emptyConflict, existingConflict]) {
    assert.equal(readerConflict, false, 'reader detail returned an unexpected conflict');
    assert.equal(denial?.status, 403);
    assert.equal(Number(denial.record), record);
    assert.equal(denial.scene, 'entry.smart_construction_core.menu_sc_purchase_order');
    assert.ok(denial.trace);
  }
  console.log('[purchase] PASS draft CRUD, retry, reload, return and reader');
} catch (error) {
  if (page && !page.isClosed() && !page.url().includes('/login')) {
    console.log('[purchase] controls', await page.evaluate(() => Array.from(document.querySelectorAll('input, [data-validation-target], [data-field-name]')).filter(n => n.getClientRects().length).map(n => n.dataset.validationTarget || n.dataset.fieldName || n.placeholder).filter(Boolean).slice(0, 80)));
    console.log('[purchase] visible surface', (await page.locator('body').innerText()).slice(-1150));
  }
  throw error;
} finally {
  await browser.close();
}
