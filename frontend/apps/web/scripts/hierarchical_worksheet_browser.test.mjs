import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { build } from 'esbuild';
import { compileScript, parse } from 'vue/compiler-sfc';
import { launchChromium } from '../../../../scripts/verify/playwright_runtime.mjs';

const web = path.resolve('frontend/apps/web');
const component = path.join(web, 'src/components/action/HierarchicalWorksheet.vue');
const profiles = JSON.parse(execFileSync('python3', ['-c', `
import ast, json
from pathlib import Path
from xml.etree import ElementTree as ET
root = Path("addons/smart_construction_core")
actions = {
    "data/contract_execution_component_profile_data.xml": {
        "action_construction_contract_income": "views/core/contract_views.xml",
        "action_construction_contract_expense": "views/core/contract_views.xml",
    },
    "data/payment_settlement_component_profile_data.xml": {
        "action_sc_payment_execution_actual_outflow": "views/core/expense_business_fact_taxonomy_views.xml",
        "action_sc_settlement_order_income": "views/menu_business_taxonomy.xml",
        "action_sc_settlement_order_expense": "views/menu_business_taxonomy.xml",
    },
    "views/core/boq_views.xml": {"action_project_boq_line": "views/core/boq_views.xml"},
}
profiles = {}
for source, ids in actions.items():
    document = ET.parse(root / source)
    for action, definition in ids.items():
        selector = f".//record[@id='{action}']"
        context = document.find(f"{selector}/field[@name='context']")
        action_document = ET.parse(root / definition)
        action_record = action_document.find(selector)
        profile = {
            "model": action_record.findtext("field[@name='res_model']"),
            **ast.literal_eval(context.get("eval"))["hierarchical_worksheet"],
        }
        if definition == "views/core/contract_views.xml":
            tree_id = action_record.find("field[@name='view_id']").get("ref")
            number_field = action_document.find(f".//record[@id='{tree_id}']/field[@name='arch']/tree/field[@name='name']")
            assert number_field is not None, f"{action}: the native worksheet omits the contract number"
            profile["number_field"] = "name"
            profile["number_label"] = number_field.get("string")
            profile["sheet_domain"] = ast.literal_eval(action_record.findtext("field[@name='domain']"))
        if profile["model"] == "sc.settlement.order":
            formal = ET.parse(root / "views/support/user_confirmed_formal_list_views.xml")
            effective_action = formal.find(selector)
            tree_id = effective_action.find("field[@name='view_id']").get("ref").split(".")[-1]
            number_field = formal.find(f".//record[@id='{tree_id}']/field[@name='arch']/tree/field[@name='source_contract_no']")
            assert number_field is not None, f"{action}: the native worksheet omits the source contract number"
            profile["number_field"] = number_field.get("name")
            profile["number_label"] = "来源合同编号"
            profile["sheet_domain"] = ast.literal_eval(effective_action.findtext("field[@name='domain']"))
        profiles[action] = profile
print(json.dumps(profiles))
`], { encoding: 'utf8' }));

const output = await build({
  stdin: {
    contents: `
      import { createApp, h } from 'vue';
      import { createPinia } from 'pinia';
      import Worksheet from ${JSON.stringify(component)};
      window.openedRecords = [];
      window.mountWorksheet = (config) => createApp({
        render: () => h(Worksheet, { config, onOpenRecord: (record) => window.openedRecords.push(record.id) }),
      }).use(createPinia()).mount('#app');
    `,
    resolveDir: web,
  },
  bundle: true,
  write: false,
  format: 'iife',
  resolveExtensions: ['.tsx', '.ts', '.jsx', '.js', '.css', '.json', '.mjs'],
  loader: { '.css': 'empty' },
  define: {
    'import.meta.env': '{}',
    'process.env.NODE_ENV': '"production"',
    __VUE_OPTIONS_API__: 'true',
    __VUE_PROD_DEVTOOLS__: 'false',
    __VUE_PROD_HYDRATION_MISMATCH_DETAILS__: 'false',
  },
  alias: {
    vue: path.join(web, 'node_modules/vue/dist/vue.runtime.esm-bundler.js'),
  },
  plugins: [{
    name: 'worksheet-sfc',
    setup(builder) {
      builder.onLoad({ filter: /\.vue$/ }, (args) => {
        const { descriptor } = parse(fs.readFileSync(args.path, 'utf8'), { filename: args.path });
        return {
          contents: compileScript(descriptor, { id: args.path, inlineTemplate: true }).content,
          loader: 'ts',
          resolveDir: path.dirname(args.path),
        };
      });
    },
  }],
  logLevel: 'error',
});
const style = parse(fs.readFileSync(component, 'utf8')).descriptor.styles
  .map((block) => block.content.replace(/:deep\(([^)]+)\)/g, '$1')).join('\n');

async function mountWorksheet(page, profile) {
  await page.route('http://app.local/', (route) => route.fulfill({ contentType: 'text/html', body: '<div id="app"></div>' }));
  await page.goto('http://app.local/');
  await page.addStyleTag({ content: style });
  await page.addScriptTag({ content: output.outputFiles[0].text });
  const column = { field: profile.tree_column, label: '记录', type: 'char', align: 'left', width: 260 };
  const numberColumn = { ...column, field: profile.number_field, label: profile.number_label };
  const rate = profile.column_precisions?.cash_execution_rate;
  const extraColumns = typeof rate === 'number'
    ? [{ field: 'cash_execution_rate', label: '收款比例（%）', type: 'float', precision: rate, width: 108 }]
    : [];
  const columns = [column, ...(profile.number_label ? [numberColumn] : []), ...extraColumns];
  await page.evaluate((config) => { window.mountWorksheet(config); }, {
    hierarchy: { ...profile, navigation_depth: profile.navigation_depth ?? 4 },
    sheet: {
      ...profile, fields: ['id', ...columns.map(({ field }) => field), ...profile.navigation_groups.map((entry) => entry.field)],
      domain: profile.sheet_domain ?? [], domain_tabs: profile.sheet_domain_tabs ?? [],
      page_size: 3, columns,
    },
    detail: { tabs: [{ key: 'record', label: '详情', fields: [column, ...extraColumns] }] },
    labels: { ...profile.labels, scope: '当前范围', search: '搜索', total_prefix: '共', total_suffix: '条' },
  });
}

const browser = await launchChromium();
try {
  for (const [action, profile] of Object.entries(profiles)) {
    const boq = profile.model === 'project.boq.line';
    const page = await browser.newPage({ viewport: boq ? { width: 780, height: 950 } : { width: 1400, height: 950 } });
    page.setDefaultTimeout(10000);
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    const groups = profile.navigation_groups;
    const field = profile.tree_column;
    const group = (id, label) => boq ? label : [id, label];
    const row = (id, project, partner, title) => ({
      id, name: title, [field]: title,
      ...(profile.number_field ? { [profile.number_field]: `HT-2026-${id}` } : {}),
      ...(profile.model === 'sc.settlement.order' ? { source_contract_name: '同名来源合同' } : {}),
      [groups[0].field]: group(project, boq ? `分部 ${project}` : '同名项目'),
      [groups[1].field]: group(partner, '同名单位'),
      [groups[2].field]: 'draft',
      source_row_type: 'item',
    });
    const initial = [row(10, 1, 1, '首条记录'), row(11, 1, 1, '用户所选'), row(12, 2, 3, '另一项目')];
    const extra = [row(13, 1, 1, '后台续载'), row(14, 1, 2, '同名单位另一条')];
    const rateCases = [[null, '--'], [false, '--'], ['', '--'], [0, '0.00'], [8.333, '8.33']];
    const checkRate = action === 'action_construction_contract_income';
    if (checkRate) {
      assert.equal(profile.column_precisions.cash_execution_rate, 2);
      [...initial, ...extra].forEach((record, index) => { record.cash_execution_rate = rateCases[index][0]; });
    }
    const editing = [row(20, 3, 4, '新版本记录')];
    let releaseDrain;
    const drain = new Promise((resolve) => { releaseDrain = resolve; });
    await page.route('**/api/v1/intent', async (route) => {
      const { intent, params } = route.request().postDataJSON();
      assert.equal(intent, 'api.data');
      assert.equal(params.model, profile.model);
      if (profile.number_label) {
        assert.deepEqual(params.domain, profile.sheet_domain, action);
        assert.ok(params.fields.includes(profile.number_field), action);
      }
      const editingDomain = params.domain.some(([name, op]) => name === 'version_id.state' && op === 'in');
      if (params.offset) await drain;
      const records = editingDomain ? editing : params.offset ? extra : initial;
      await route.fulfill({ json: { ok: true, data: { records }, meta: { intent } } });
    });
    await mountWorksheet(page, profile);
    const surface = page.locator('[data-semantic-component="HierarchicalWorksheet"]');
    const grid = surface.locator('.worksheet-table-scroll');
    const detail = surface.locator(`[data-detail-field="${field}"]`);
    await grid.getByText('首条记录', { exact: true }).waitFor();
    assert.equal(await surface.getAttribute('data-load-state'), 'loading', action);
    if (boq) {
      await surface.locator('.worksheet-scope-trigger').click();
      await page.locator('.worksheet-mobile-navigation').getByText('分部 1', { exact: true }).click();
    } else {
      const scope = surface.locator('.worksheet-navigation').getByText('同名项目', { exact: true });
      assert.equal(await scope.count(), 2, action);
      await scope.first().click();
    }
    assert.equal(await grid.getByText('另一项目', { exact: true }).count(), 0, action);
    await grid.getByText('用户所选', { exact: true }).click();
    const settlementSearch = profile.model === 'sc.settlement.order';
    if (settlementSearch) {
      await surface.getByRole('searchbox', { name: '搜索' }).fill('HT-2026-13');
      await surface.getByRole('heading', { name: '没有符合当前条件的记录' }).waitFor();
    }
    releaseDrain();
    await page.waitForFunction(() => document.querySelector('.worksheet')?.dataset.loadState === 'ready');
    await grid.getByText('后台续载', { exact: true }).waitFor();
    assert.equal(await detail.innerText(), settlementSearch ? '后台续载' : '用户所选', action);
    if (settlementSearch) {
      await surface.locator('[data-semantic-action="record.open"]').click();
      assert.deepEqual(await page.evaluate(() => window.openedRecords.splice(0)), [13], action);
      await surface.getByRole('searchbox', { name: '搜索' }).fill('');
    }
    assert.equal(await grid.getByText('另一项目', { exact: true }).count(), 0, action);
    if (boq) {
      await surface.getByRole('tab', { name: '编制中版本' }).click();
      await grid.getByText('新版本记录', { exact: true }).waitFor();
      assert.equal(await detail.innerText(), '新版本记录');
      assert.equal(await grid.getByText('用户所选', { exact: true }).count(), 0);
      assert.equal(await surface.locator('.worksheet-scope-trigger').innerText(), '当前范围：全部清单');
    } else {
      const partners = surface.locator('.worksheet-navigation').getByText('同名单位', { exact: true });
      await partners.nth(1).click();
      await grid.getByText('同名单位另一条', { exact: true }).waitFor();
      assert.equal(await grid.getByText('首条记录', { exact: true }).count(), 0, action);
      assert.equal(await detail.innerText(), '同名单位另一条', action);
    }
    if (profile.number_label) {
      await surface.locator('.navigation-all').click();
      if (checkRate) {
        for (const [index, [value, expected]] of rateCases.entries()) {
          const entry = grid.locator(`[data-record-id="${10 + index}"]`);
          await entry.click();
          assert.equal(await entry.getByText(expected, { exact: true }).count(), 1, 'row ' + JSON.stringify(value));
          assert.equal(await surface.locator('[data-detail-field="cash_execution_rate"]').innerText(), expected, 'detail ' + JSON.stringify(value));
        }
        console.log('[hierarchical_worksheet_browser_test] PASS rate row + detail cases=' + rateCases.length);
      }
      await surface.getByRole('searchbox', { name: '搜索' }).fill('HT-2026-13');
      await grid.getByText('HT-2026-13', { exact: true }).waitFor();
      assert.equal(await grid.getByText('首条记录', { exact: true }).count(), 0, action);
      assert.equal(await detail.innerText(), '后台续载', action);
      await surface.locator('[data-semantic-action="record.open"]').click();
      assert.deepEqual(await page.evaluate(() => window.openedRecords), [13], action);
    }
    assert.deepEqual(errors, [], action);
    console.log(`[hierarchical_worksheet_browser_test] PASS ${action}`);
    await page.close();
  }

  const boq = profiles.action_project_boq_line;
  for (const scenario of ['late-success', 'late-failure-before-first', 'late-failure-after-first', 'new-version-failure']) {
    const page = await browser.newPage({ viewport: { width: 1400, height: 950 } });
    page.setDefaultTimeout(10000);
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    const oldTail = Promise.withResolvers();
    const newFirst = Promise.withResolvers();
    const newTail = Promise.withResolvers();
    const oldRows = [41, 42, 43].map((id) => ({ id, name: `已发布 ${id}`, single_name: '旧目录', source_row_type: 'item' }));
    const nextRows = [20, 21, 22].map((id) => ({ id, name: `编制中 ${id}`, single_name: '新目录', source_row_type: 'item' }));
    const isOldTail = (request) => {
      if (!request.url().endsWith('/api/v1/intent')) return false;
      const { params } = request.postDataJSON();
      return params.offset > 0 && params.domain.some(([name, op]) => name === 'version_id.state' && op === '=');
    };
    const oldTailRequested = scenario === 'new-version-failure' ? null : page.waitForRequest(isOldTail);
    await page.route('**/api/v1/intent', async (route) => {
      const { params } = route.request().postDataJSON();
      const editing = params.domain.some(([name, op]) => name === 'version_id.state' && op === 'in');
      if (editing) {
        await (params.offset ? newTail.promise : newFirst.promise);
      } else if (params.offset) {
        await oldTail.promise;
      }
      if ((editing && scenario === 'new-version-failure') || (!editing && params.offset && scenario.startsWith('late-failure'))) {
        await route.fulfill({ status: 500, json: { ok: false, error: { message: '版本读取失败' } } });
      } else {
        const records = params.offset ? [] : editing ? nextRows : scenario === 'new-version-failure' ? [oldRows[0]] : oldRows;
        await route.fulfill({ json: { ok: true, data: { records } } });
      }
    });
    await mountWorksheet(page, boq);
    const surface = page.locator('.worksheet');
    const oldRow = surface.locator('[data-record-id="41"]');
    const open = surface.getByRole('button', { name: '打开记录' });
    const error = surface.getByRole('alert');
    await oldRow.click();
    if (scenario === 'new-version-failure') {
      await open.click();
      assert.deepEqual(await page.evaluate(() => window.openedRecords), [41]);
    } else {
      await oldTailRequested;
    }
    await surface.getByRole('tab', { name: '编制中版本' }).click();
    if (scenario === 'new-version-failure') {
      newFirst.resolve();
      await error.waitFor();
      assert.equal(await oldRow.count(), 0);
      assert.equal(await surface.locator('.worksheet-navigation').getByText('旧目录').count(), 0);
      assert.equal(await open.count(), 0);
      assert.deepEqual(await page.evaluate(() => window.openedRecords), [41]);
    } else {
      const oldResponse = page.waitForResponse((response) => isOldTail(response.request()));
      if (scenario === 'late-failure-after-first') {
        newFirst.resolve();
        await surface.locator('[data-record-id="21"]').click();
      }
      oldTail.resolve();
      assert.equal(await (await oldResponse).finished(), null);
      await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      assert.equal(await oldRow.count(), 0);
      assert.equal(await error.count(), 0);
      if (scenario !== 'late-failure-after-first') {
        assert.equal(await surface.getAttribute('data-state'), 'loading');
        newFirst.resolve();
        await surface.locator('[data-record-id="21"]').click();
      }
      assert.equal(await surface.getAttribute('data-load-state'), 'loading');
      assert.equal(await surface.locator('[data-detail-field="name"]').innerText(), '编制中 21');
      newTail.resolve();
      await page.locator('.worksheet[data-load-state="ready"]').waitFor();
      await open.click();
      assert.deepEqual(await page.evaluate(() => window.openedRecords), [21]);
    }
    assert.deepEqual(errors, [], scenario);
    console.log(`[hierarchical_worksheet_browser_test] PASS ${scenario}`);
    await page.close();
  }
} finally {
  await browser.close();
}
