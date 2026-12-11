import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { build } from 'esbuild';
import { compileScript, parse } from 'vue/compiler-sfc';

const root = process.cwd();
const dialogFile = `${root}/frontend/apps/web/src/components/professional-fields/PaymentSettlementIntroduceDialog.vue`;

const output = await build({
  stdin: {
    contents: `
import { createApp, h, provide, reactive, ref } from 'vue';
import { createPinia } from 'pinia';
import PaymentSettlementIntroduceDialog from ${JSON.stringify(dialogFile)};
import { createRecordFieldActions, recordFieldActions } from './src/app/contract/recordFieldActions';
import IntentConfirmationDialog from './src/components/business/IntentConfirmationDialog.vue';
import ContractReasonDialog from './src/components/business/ContractReasonDialog.vue';


const contract = {
  buttonLabel: '从结算单引入',
  purpose: 'settlement-introduce',
  title: '从结算单引入',
  description: '选择结算明细并确认引入。',
  searchPlaceholder: '搜索结算单',
  searchActionLabel: '搜索',
  searchLoadingLabel: '正在搜索',
  searchEmptyLabel: '没有可引入的结算单',
  resultContractLabel: '合同',
  resultAmountLabel: '结算金额',
  resultLineCountLabel: '明细',
  resultLineCountSuffix: '项',
  switchSourceLabel: '更换结算单',
  selectAllLabel: '全选',
  summarySelectedPrefix: '已选',
  summaryLineCountSuffix: '项',
  summarySettlementAmountLabel: '结算金额',
  summaryApplicableAmountLabel: '可申请金额',
  columnLabels: {
    name: '明细',
    contract: '合同',
    settlementAmount: '结算金额',
    applied: '已申请',
    remaining: '剩余',
    state: '状态',
  },
  stateAppliedLabel: '已完成',
  stateApplicableLabel: '可申请',
  allAppliedLabel: '全部明细已申请',
  historyTitle: '历史付款申请',
  historyCountSuffix: '条',
  historyExpandLabel: '展开',
  historyCollapseLabel: '收起',
  ratioModeLabel: '比例',
  amountModeLabel: '金额',
  ratioPlaceholder: '比例',
  totalPlaceholder: '金额',
  ratioHint: '按比例应用',
  amountHint: '按金额应用',
  applyTotalLabel: '本次引入',
  cancelLabel: '取消',
  confirmLabel: '确认引入',
  recordRequiredMessage: '请先保存付款申请',
  actionModel: 'payment.request',
  actions: {
    search: 'action_search_settlement_sources',
    preview: 'action_preview_settlement_source',
    introduce: 'action_introduce_settlement_lines',
  },
  payloadFields: {
    record: 'payment_request_id',
    source: 'settlement_id',
    sourceLines: 'source_line_ids',
    applyMode: 'apply_mode',
    ratio: 'ratio',
    totalAmount: 'total_amount',
    searchKeyword: 'keyword',
  },
};

const adapter = { currentRecordId: 701 };
const open = ref(false);
const confirmation = ref(null);
const reason = ref(null);
const counters = { refresh: 0, closed: 0 };
const methods = Object.values(contract.actions);
const snapshot = reactive({
  pageInfo: { model: contract.actionModel },
  dataContract: { mainData: { id: adapter.currentRecordId } },
  actionContract: { actionRuleList: methods.map((name, index) => ({
    button: { name, type: 'object' }, actionId: name, backendIdentity: 'object:' + name, label: '业务引入',
    sourceWidgetId: 'field.outflow_line_ids', sourceChannel: 'runtime_business_action',
    intent: 'execute_button', executionScope: 'record',
    required_params: [['query'], ['settlement_id'], ['selection', 'reason']][index],
    ...(index === 2 ? { presentation: { requires_confirmation: true, warning_message: '请核对引入范围',
      reason_input: { title: '引入原因', label: '输入原因', help: '请输入业务原因', submit_label: '提交原因', cancel_label: '取消输入' },
    }, refreshMode: 'partial', refreshPolicy: { on_success: [] } } : {}),
    allowed: true, enabled: true, disabled: false, entitlementEvaluated: true,
  })) },
  statusContract: { buttonStatus: methods.map(name => ({
    btnId: 'btn.' + name, backendIdentity: 'object:' + name, visible: true, disabled: false,
  })) },
});
const app = createApp({
  setup() {
    provide(recordFieldActions, createRecordFieldActions({
      getContext: () => ({ snapshot, recordId: adapter.currentRecordId, meta: {
        action_id: 11, menu_id: 12, scene_key: 'entry.synthetic.settlement',
      } }),
      identity: () => 'record.701',
      confirm: (prompt, token) => confirmation.value.confirm(prompt, token),
      requestReason: (prompt, token) => reason.value.request(prompt, token),
      dismissConfirmation: (token) => confirmation.value.cancel(token),
      dismissReason: (token) => reason.value.dismiss(token),
      refresh: async policy => { counters.refresh += policy?.on_success.length || 0; },
    }));
    window.dialogFixture = { open, snapshot, counters,
      foreignCancel: () => confirmation.value.cancel({}), foreignDismiss: () => reason.value.dismiss({}),
    };
    return () => [
      h(PaymentSettlementIntroduceDialog, { contract, fieldName: 'outflow_line_ids', adapter, open: open.value,
        onClose: () => { counters.closed += 1; open.value = false; },
      }),
      h(IntentConfirmationDialog, { ref: confirmation }),
      h(ContractReasonDialog, { ref: reason }),
    ];
  },
});
app.use(createPinia());
app.mount('#app');
setTimeout(() => {
  open.value = true;
}, 0);
`,
    resolveDir: `${root}/frontend/apps/web`,
    loader: 'js',
  },
  bundle: true,
  write: false,
  platform: 'browser',
  format: 'iife',
  define: {
    __VUE_OPTIONS_API__: 'true',
    __VUE_PROD_DEVTOOLS__: 'false',
    __VUE_PROD_HYDRATION_MISMATCH_DETAILS__: 'false',
    'process.env.NODE_ENV': '"production"',
    'import.meta.env': '{}',
  },
  resolveExtensions: ['.tsx', '.ts', '.jsx', '.js', '.css', '.json', '.mjs'],
  loader: { '.css': 'empty' },
  alias: {
    vue: `${root}/frontend/apps/web/node_modules/vue/dist/vue.runtime.esm-bundler.js`,
    pinia: `${root}/frontend/apps/web/node_modules/pinia/dist/pinia.mjs`,
  },
  plugins: [{
    name: 'actual-vue-sfc',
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

const currency = {
  id: 7,
  name: 'CNY',
  symbol: '¥',
  decimal_places: 2,
  rounding: 0.01,
};

const NON_FINITE_AMOUNT_SENTINEL = '__NON_FINITE_AMOUNT__';

const preview = {
  currency,
  settlement: {
    id: 91,
    name: 'SET/001',
    display_name: 'SET/001',
    contract_name: '测试合同',
    amount_total: 0,
  },
  lines: [{
    id: 1,
    name: '零金额明细',
    contract_name: '测试合同',
    amount: 0,
    applied: 0,
    remaining: 0,
    is_fully_applied: false,
  }],
  related_payment_requests: [
    {
      id: 1,
      name: 'PAY/000',
      state: 'draft',
      state_label: '草稿',
      amount: 999.99,
      applied_to_settlement: 0,
      date_request: '2026-11-22',
    },
    {
      id: 2,
      name: 'PAY/NULL',
      state: 'draft',
      state_label: '草稿',
      amount: 77.7,
      applied_to_settlement: null,
      date_request: '2026-11-22',
    },
    {
      id: 3,
      name: 'PAY/MISSING',
      state: 'draft',
      state_label: '草稿',
      amount: 0,
      date_request: '2026-11-22',
    },
    {
      id: 4,
      name: 'PAY/POS',
      state: 'draft',
      state_label: '草稿',
      amount: 1,
      applied_to_settlement: 1234.5,
      date_request: '2026-11-22',
    },
    {
      id: 5,
      name: 'PAY/NEG',
      state: 'draft',
      state_label: '草稿',
      amount: 1,
      applied_to_settlement: -12.34,
      date_request: '2026-11-22',
    },
    {
      id: 6,
      name: 'PAY/EMPTY',
      state: 'draft',
      state_label: '草稿',
      amount: 55.5,
      applied_to_settlement: '',
      date_request: '2026-11-22',
    },
    {
      id: 7,
      name: 'PAY/NON-FINITE',
      state: 'draft',
      state_label: '草稿',
      amount: 66.6,
      applied_to_settlement: NON_FINITE_AMOUNT_SENTINEL,
      date_request: '2026-11-22',
    },
  ],
  totals: {
    settlement_amount: 0,
    line_amount_total: 0,
    applied_total: 0,
    remaining_total: 0,
  },
};

const { launchChromium } = await import('../../../../scripts/verify/playwright_runtime.mjs');
const browser = await launchChromium();
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = [];
  const requestIntents = [];
  const writes = [];
  let positivePreview = false;
  let denyWrite = true;
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text());
  });
  await page.route('**/api/v1/intent', async (route) => {
    const payload = JSON.parse(route.request().postData() || '{}');
    requestIntents.push(String(payload.intent || ''));
    assert.equal(payload.intent, 'execute_button');
    assert.equal(payload.params.model, 'payment.request');
    assert.equal(payload.params.res_id, 701);
    assert.equal(payload.meta.action_id, 11);
    assert.equal(payload.meta.menu_id, 12);
    assert.equal(payload.meta.scene_key, 'entry.synthetic.settlement');
    const method = payload.params.button.name;
    assert.equal(payload.params.button.backend_identity, 'object:' + method);
    assert.equal(payload.params.button.source_widget_id, 'field.outflow_line_ids');
    let data;
    let runtimePatch;
    if (method === 'action_search_settlement_sources') {
      data = {
        settlements: [{
          id: 91,
          name: 'SET/001',
          display_name: 'SET/001',
          amount_total: 0,
          currency,
          contract_name: '测试合同',
          partner_name: '测试单位',
          line_count: 1,
        }],
      };
    } else if (method === 'action_preview_settlement_source') {
      data = positivePreview ? { ...preview, lines: [{ ...preview.lines[0], amount: 10, remaining: 10 }] } : preview;
    } else if (method === 'action_introduce_settlement_lines') {
      writes.push(payload.params.action_params);
      data = {};
      runtimePatch = { actionFeedback: [{
        schemaVersion: '1.0.0', actionId: method, status: denyWrite ? 'denied' : 'success',
        reasonCode: denyWrite ? 'SETTLEMENT_LOCKED' : '', message: denyWrite ? '结算来源已锁定' : '',
        traceId: 'trace-dialog-amount',
      }] };
    } else {
      throw new Error(`unexpected intent ${payload.intent}`);
    }
    const responseBody = JSON.stringify({
      ok: true,
      data: { result: { raw_action: data }, runtimePatch },
      meta: { trace_id: 'trace-dialog-amount' },
    }).replace(JSON.stringify(NON_FINITE_AMOUNT_SENTINEL), '1e999');
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: responseBody,
    });
  });
  await page.route('http://dialog.test/', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'text/html',
      body: '<!doctype html><html><body><div id="app"></div></body></html>',
    });
  });

  await page.goto('http://dialog.test/');
  await page.addScriptTag({ content: output.outputFiles[0].text });
  await page.waitForTimeout(250);
  if (errors.length) {
    throw new Error(`dialog mount failed: ${JSON.stringify(errors)} html=${(await page.content()).slice(0, 2000)}`);
  }

  const results = page.locator('[data-settle-results]');
  try {
    await results.locator('.settle-option').waitFor({ state: 'visible', timeout: 5000 });
  } catch (error) {
    throw new Error(`settlement search did not render: ${JSON.stringify({
      requestIntents,
      errors,
      text: String(await page.locator('body').innerText()).slice(0, 1000),
    })}`, { cause: error });
  }
  const searchText = String(await results.textContent() || '').replace(/\s+/g, ' ').trim();
  assert.ok(searchText.includes('0.00'), searchText);

  await results.locator('.settle-option').click();
  const previewRoot = page.locator('[data-settle-preview]');
  await previewRoot.waitFor({ state: 'visible' });
  const lineAmount = String(await page.locator('.settle-line .settle-col-amount').first().innerText());
  assert.ok(lineAmount.includes('0.00'), lineAmount);

  const history = page.locator('[data-settle-history]');
  await history.locator('.settle-history-head').click();
  const historyAmounts = await history.locator('.settle-history-amount').allInnerTexts();
  assert.equal(historyAmounts.length, 7);
  assert.ok(historyAmounts[0].includes('0.00'), historyAmounts[0]);
  assert.equal(historyAmounts[1].trim(), '--');
  assert.equal(historyAmounts[2].trim(), '--');
  assert.ok(historyAmounts[3].includes('1,234.50'), historyAmounts[3]);
  assert.ok(historyAmounts[4].trim().startsWith('-'), historyAmounts[4]);
  assert.ok(historyAmounts[4].includes('12.34'), historyAmounts[4]);
  assert.equal(historyAmounts[5].trim(), '--');
  assert.equal(historyAmounts[6].trim(), '--');
  assert.ok(!historyAmounts[0].includes('999.99'), historyAmounts[0]);
  assert.ok(!historyAmounts[5].includes('55.5'), historyAmounts[5]);
  assert.ok(!historyAmounts[6].includes('66.6'), historyAmounts[6]);

  assert.deepEqual(requestIntents, ['execute_button', 'execute_button']);
  assert.deepEqual(errors, []);

  await page.setViewportSize({ width: 390, height: 844 });
  assert.ok(String(await page.locator('.settle-history-amount').first().innerText()).includes('0.00'));
  assert.ok(String(await page.locator('.settle-line .settle-col-amount').first().innerText()).includes('0.00'));

  positivePreview = true;
  await page.evaluate(() => { window.dialogFixture.open.value = false; });
  await results.waitFor({ state: 'hidden' });
  await page.evaluate(() => { window.dialogFixture.open.value = true; });
  await results.locator('.settle-option').click();
  const confirm = page.getByRole('button', { name: '确认引入', exact: true });
  const intentDialog = page.getByRole('dialog', { name: '确认业务引入' });
  const reasonDialog = page.getByRole('dialog', { name: '引入原因' });
  await page.evaluate(() => {
    const status = window.dialogFixture.snapshot.statusContract.buttonStatus.at(-1);
    status.disabled = true;
    status.reasonMessage = '当前状态禁止引入';
  });
  await page.getByText('当前状态禁止引入', { exact: true }).waitFor();
  assert.equal(await confirm.isDisabled(), true);
  assert.equal(writes.length, 0);
  await page.evaluate(() => {
    window.dialogFixture.snapshot.statusContract.buttonStatus.at(-1).disabled = false;
  });

  await confirm.click();
  await intentDialog.getByRole('button', { name: '取消', exact: true }).click();
  await intentDialog.waitFor({ state: 'hidden' });
  assert.equal(writes.length, 0);

  await confirm.click();
  await intentDialog.waitFor();
  await page.evaluate(() => window.dialogFixture.foreignCancel());
  assert.equal(await intentDialog.isVisible(), true, 'a different prompt owner cannot cancel the confirmation');
  await page.evaluate(() => {
    const status = window.dialogFixture.snapshot.statusContract.buttonStatus.at(-1);
    status.disabled = true;
    status.reasonMessage = '确认期间权限已变更';
  });
  await intentDialog.getByRole('button', { name: '确认业务引入', exact: true }).click();
  await intentDialog.waitFor({ state: 'hidden' });
  assert.equal(await reasonDialog.isVisible(), false);
  assert.equal(writes.length, 0);
  await page.evaluate(() => { window.dialogFixture.snapshot.statusContract.buttonStatus.at(-1).disabled = false; });

  const enterReason = async () => {
    await confirm.click();
    await intentDialog.getByRole('button', { name: '确认业务引入', exact: true }).click();
    await reasonDialog.getByRole('textbox').fill('  核对本次来源  ');
    await page.evaluate(() => window.dialogFixture.foreignDismiss());
    assert.equal(await reasonDialog.isVisible(), true, 'a different prompt owner cannot dismiss the reason');
    await reasonDialog.getByRole('button', { name: '提交原因', exact: true }).click();
    await reasonDialog.waitFor({ state: 'hidden' });
  };
  await enterReason();
  await page.getByText('结算来源已锁定', { exact: true }).waitFor();
  assert.equal(writes.length, 1);
  assert.equal(writes[0].reason, '核对本次来源');
  assert.deepEqual(writes[0].selection.source_line_ids, [1]);
  assert.deepEqual(await page.evaluate(() => window.dialogFixture.counters), { refresh: 0, closed: 0 });

  await confirm.click();
  await intentDialog.getByRole('button', { name: '确认业务引入', exact: true }).click();
  await reasonDialog.waitFor();
  await page.evaluate(() => { window.dialogFixture.open.value = false; });
  await reasonDialog.waitFor({ state: 'hidden' });
  assert.equal(writes.length, 1);
  await page.evaluate(() => { window.dialogFixture.open.value = true; });
  await results.locator('.settle-option').click();

  denyWrite = false;
  await enterReason();
  await confirm.waitFor({ state: 'hidden' });
  assert.equal(writes.length, 2);
  assert.deepEqual(await page.evaluate(() => window.dialogFixture.counters), { refresh: 0, closed: 1 });

  await page.evaluate(() => {
    window.dialogFixture.snapshot.actionContract.actionRuleList.at(-1).refreshPolicy = { on_success: ['scene_projection'] };
    window.dialogFixture.open.value = true;
  });
  await results.locator('.settle-option').click();
  await enterReason();
  await confirm.waitFor({ state: 'hidden' });
  assert.equal(writes.length, 3);
  assert.deepEqual(await page.evaluate(() => window.dialogFixture.counters), { refresh: 1, closed: 2 });
  assert.deepEqual(errors, []);

  console.log(JSON.stringify({
    browser: browser.version(),
    historyCases: historyAmounts.length,
    viewports: [1440, 390],
    zeroPreserved: 'PASS',
    missingPreserved: 'PASS',
    emptyStringPreserved: 'PASS',
    nonFinitePreserved: 'PASS',
    positiveAndNegative: 'PASS',
    writeRequests: writes.length,
    declaredPromptsAndFeedback: 'PASS',
    staleAuthorityAndForeignPromptCancellation: 'PASS',
    consoleErrors: 0,
  }));
} finally {
  await browser.close();
}
