import assert from 'node:assert/strict';
import { createServer } from '../../frontend/apps/web/node_modules/vite/dist/node/index.js';
import { launchChromium } from './playwright_runtime.mjs';

const entry = '\0native-import-browser';
const server = await createServer({
  root: new URL('../../frontend/apps/web', import.meta.url).pathname,
  logLevel: 'error',
  server: { host: '127.0.0.1', port: 0, hmr: false },
  plugins: [{
    name: 'native-import-browser',
    configureServer(vite) {
      vite.middlewares.use('/__native_import.html', (_request, response) => {
        response.setHeader('content-type', 'text/html; charset=utf-8');
        response.end('<meta charset="utf-8"><link rel="icon" href="data:,"><div id="app"></div><script type="module" src="/__native_import.js"></script>');
      });
    },
    resolveId(id) { return id === '/__native_import.js' ? entry : undefined; },
    load(id) {
      if (id !== entry) return undefined;
      return `
        import { createApp, computed, h, reactive, ref } from 'vue';
        import { createPinia } from 'pinia';
        import { useSessionStore } from '/src/stores/session.ts';
        import Wizard from '/src/components/business/NativeImportWizard.vue';
        import { useActionViewCollectionActionRuntime } from '/src/app/action_runtime/useActionViewCollectionActionRuntime.ts';
        import '/src/styles/design-system.css';

        const state = reactive({ allowed: true, active: true, reloads: 0 });
        window.importHarness = state;
        const app = createApp({ setup() {
          Object.assign(useSessionStore(), { token: 'synthetic-import', initStatus: 'ready' });
          const wizard = ref(null);
          const busy = ref(false);
          const message = ref('');
          const runtime = useActionViewCollectionActionRuntime({
            capabilities: computed(() => ({ enabled: true, actions: [
              { action: 'import', intent: 'api.data.import', scope: 'collection', available: state.allowed },
            ] })),
            busy, message, importWizardRef: wizard,
            text: (_key, fallback) => fallback,
            resolveTargetModel: () => 'x.document',
            resolveEffectiveRequestContext: () => ({ project_id: 17 }),
            buildIdempotencyKey: () => 'synthetic',
            captureOperation: () => () => state.active,
            reload: async () => { state.reloads += 1; return false; },
          });
          return () => h('div', [
            h('button', { id: 'open-import', disabled: busy.value, onClick: () => runtime.handleCollectionAction('collection:import') }, '打开导入'),
            h('p', { id: 'collection-result' }, message.value),
            h(Wizard, { ref: wizard }),
          ]);
        } });
        app.use(createPinia());
        app.mount('#app');
      `;
    },
  }],
});

function responseFor(params, wrongReceipt) {
  const labels = Object.fromEntries([
    'file_label', 'row_count_label', 'column_label', 'field_label', 'preview_label',
    'ignore_label', 'valid_label', 'mapping_changed_label', 'empty_file_label', 'options_label',
    'templates_label', 'result_label', 'imported_label', 'record_ids_label',
  ].map((key) => [key, key]));
  const phase = params.phase;
  return {
    ok: true,
    data: {
      model: wrongReceipt && phase === 'execute' ? 'x.other' : params.model, phase,
      dry_run: phase !== 'execute', file_digest: phase === 'describe' ? '' : 'synthetic-file-digest',
      file_name: params.file_name, headers: ['Name'], mapping: params.fields ?? ['name'],
      preview: [['Demo']], file_length: 1, native_fields: [{ id: 'name', string: 'Name', type: 'char' }],
      option_fields: [{ name: 'has_headers', label: 'Headers', type: 'boolean' }],
      native_options: { has_headers: true },
      update_export: { enabled: false, import_compatible: true, fields: ['id', 'name'], label: '更新样例', empty_label: '没有记录' },
      wizard: {
        ...labels, schema: 'native_import.v1', authority: 'base_import.import', title: '导入向导',
        choose_file_label: '选择文件', file_accept: '.csv', preview_action_label: '预览文件',
        validate_label: '校验文件', execute_label: '执行导入', cancel_label: '取消导入', done_label: '完成导入',
      },
      valid: phase === 'validate' || phase === 'execute', error_count: 0, messages: [],
      ids: phase === 'execute' ? [71] : [], imported_count: phase === 'execute' ? 1 : 0,
    },
  };
}

await server.listen();
const address = server.httpServer?.address();
assert.ok(address && typeof address !== 'string');
let browser;
try {
  browser = await launchChromium({ headless: true });
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  const requests = [];
  let heldPhase;
  let release;
  let wrongReceipt = false;
  await page.route('**/api/v1/intent*', async (route) => {
    const { intent, params } = route.request().postDataJSON();
    assert.equal(intent, 'api.data.import');
    assert.deepEqual(params.context, { project_id: 17 });
    requests.push(params.phase);
    if (params.phase === heldPhase) {
      await release.promise;
    }
    await route.fulfill({ json: responseFor(params, wrongReceipt) });
  });
  await page.goto(`http://127.0.0.1:${address.port}/__native_import.html`);
  const open = page.locator('#open-import');
  const wizard = page.locator('[data-dialog-purpose="native-import"]:visible');
  const result = page.locator('#collection-result');
  const allowed = (value) => page.evaluate((next) => { window.importHarness.allowed = next; }, value);
  async function prepare() {
    await open.click();
    await wizard.locator('input[type=file]').setInputFiles({
      name: 'document.csv', mimeType: 'text/csv', buffer: Buffer.from('Name\nDemo\n'),
    });
    await wizard.getByRole('button', { name: '预览文件' }).click();
    await wizard.getByRole('button', { name: '校验文件' }).click();
    await wizard.getByRole('button', { name: '执行导入' }).waitFor();
    await page.waitForFunction(() => [...document.querySelectorAll('[data-dialog-purpose=native-import] button')]
      .some((button) => button.textContent.includes('执行导入') && !button.disabled));
  }

  await prepare();
  await allowed(false);
  await wizard.waitFor({ state: 'hidden' });
  assert.deepEqual(requests, ['describe', 'inspect', 'validate']);

  await allowed(true);
  await prepare();
  heldPhase = 'execute';
  release = Promise.withResolvers();
  const executeRequest = page.waitForRequest((request) => request.method() === 'POST'
    && request.url().includes('/api/v1/intent') && request.postDataJSON()?.params?.phase === 'execute');
  await wizard.getByRole('button', { name: '执行导入' }).click();
  await executeRequest;
  await allowed(false);
  assert.equal(await wizard.count(), 1);
  release.resolve();
  await wizard.getByRole('button', { name: '完成导入', exact: true }).last().click();
  await result.getByText(/已导入 1 条记录.*列表刷新失败/).waitFor();
  assert.equal(await page.evaluate(() => window.importHarness.reloads), 1);

  heldPhase = undefined;
  wrongReceipt = true;
  await allowed(true);
  await prepare();
  await wizard.getByRole('button', { name: '执行导入' }).click();
  await wizard.getByText(/导入结果无法核对/).waitFor();
  assert.equal(await wizard.getByRole('button', { name: '执行导入' }).count(), 0);
  await wizard.getByRole('button', { name: '完成导入', exact: true }).last().click();
  await result.getByText(/导入结果无法核对/).waitFor();
  assert.equal(await page.evaluate(() => window.importHarness.reloads), 1);
  assert.equal(requests.filter((phase) => phase === 'execute').length, 2);
  assert.deepEqual(errors, []);
  console.log('[native-import-browser] PASS cases=3');
} finally {
  await browser?.close();
  await server.close();
}
