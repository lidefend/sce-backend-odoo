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
    "data/contract_execution_component_profile_data.xml": [
        ("action_construction_contract_income", "construction.contract"),
        ("action_construction_contract_expense", "construction.contract"),
    ],
    "data/payment_settlement_component_profile_data.xml": [
        ("action_sc_payment_execution_actual_outflow", "sc.payment.execution"),
        ("action_sc_settlement_order_income", "sc.settlement.order"),
        ("action_sc_settlement_order_expense", "sc.settlement.order"),
    ],
    "views/core/boq_views.xml": [("action_project_boq_line", "project.boq.line")],
}
profiles = {}
for source, ids in actions.items():
    document = ET.parse(root / source)
    for action, model in ids:
        context = document.find(f".//record[@id='{action}']/field[@name='context']")
        profiles[action] = {"model": model, **ast.literal_eval(context.get("eval"))["hierarchical_worksheet"]}
print(json.dumps(profiles))
`], { encoding: 'utf8' }));

const output = await build({
  stdin: {
    contents: `
      import { createApp, h } from 'vue';
      import { createPinia } from 'pinia';
      import Worksheet from ${JSON.stringify(component)};
      window.mountWorksheet = (config) => createApp({
        render: () => h(Worksheet, { config }),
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

const browser = await launchChromium();
try {
  for (const [action, profile] of Object.entries(profiles)) {
    const boq = profile.model === 'project.boq.line';
    const page = await browser.newPage({ viewport: boq ? { width: 780, height: 950 } : { width: 1400, height: 950 } });
    page.setDefaultTimeout(10000);
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    await page.route('http://app.local/', (route) => route.fulfill({ contentType: 'text/html', body: '<div id="app"></div>' }));
    const groups = profile.navigation_groups;
    const field = profile.tree_column;
    const group = (id, label) => boq ? label : [id, label];
    const row = (id, project, partner, title) => ({
      id, name: title, [field]: title,
      [groups[0].field]: group(project, boq ? `分部 ${project}` : '同名项目'),
      [groups[1].field]: group(partner, '同名单位'),
      [groups[2].field]: 'draft',
      source_row_type: 'item',
    });
    const initial = [row(10, 1, 1, '首条记录'), row(11, 1, 1, '用户所选'), row(12, 2, 3, '另一项目')];
    const extra = [row(13, 1, 1, '后台续载'), row(14, 1, 2, '同名单位另一条')];
    const editing = [row(20, 3, 4, '新版本记录')];
    let releaseDrain;
    const drain = new Promise((resolve) => { releaseDrain = resolve; });
    await page.route('**/api/v1/intent', async (route) => {
      const { intent, params } = route.request().postDataJSON();
      assert.equal(intent, 'api.data');
      assert.equal(params.model, profile.model);
      const editingDomain = params.domain.some(([name, op]) => name === 'version_id.state' && op === 'in');
      if (params.offset) await drain;
      const records = editingDomain ? editing : params.offset ? extra : initial;
      await route.fulfill({ json: { ok: true, data: { records }, meta: { intent } } });
    });
    await page.goto('http://app.local/');
    await page.addStyleTag({ content: style });
    await page.addScriptTag({ content: output.outputFiles[0].text });
    const column = { field, label: '记录', type: 'char', align: 'left', width: 260 };
    await page.evaluate((config) => { window.mountWorksheet(config); }, {
      hierarchy: { ...profile, navigation_depth: profile.navigation_depth ?? 4 },
      sheet: {
        ...profile, fields: ['id', field, ...groups.map((entry) => entry.field)],
        domain: profile.sheet_domain ?? [], domain_tabs: profile.sheet_domain_tabs ?? [],
        page_size: 3, columns: [column],
      },
      detail: { tabs: [{ key: 'record', label: '详情', fields: [column] }] },
      labels: { ...profile.labels, scope: '当前范围', search: '搜索', total_prefix: '共', total_suffix: '条' },
    });
    const surface = page.locator('[data-semantic-component="HierarchicalWorksheet"]');
    const grid = surface.locator('.worksheet-table-scroll');
    const detail = surface.locator('[data-detail-field]');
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
    releaseDrain();
    await page.waitForFunction(() => document.querySelector('.worksheet')?.dataset.loadState === 'ready');
    await grid.getByText('后台续载', { exact: true }).waitFor();
    assert.equal(await detail.innerText(), '用户所选', action);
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
    assert.deepEqual(errors, [], action);
    console.log(`[hierarchical_worksheet_browser_test] PASS ${action}`);
    await page.close();
  }
} finally {
  await browser.close();
}
