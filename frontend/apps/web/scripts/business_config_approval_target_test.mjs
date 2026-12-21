import assert from 'node:assert/strict';
import { test } from 'node:test';
import fs from 'node:fs';
import vm from 'node:vm';
import { createRequire } from 'node:module';
const require = createRequire(new URL('../package.json', import.meta.url));
const ts = require('typescript'), vue = require('vue');
const contextSource = fs.readFileSync(new URL('../src/app/contextEpoch.ts', import.meta.url), 'utf8');
const contextCode = ts.transpileModule(contextSource, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText;
const context = {};
vm.runInNewContext(contextCode, { exports: context, AbortController });
const source = fs.readFileSync(new URL('../src/views/businessConfigSurface/useBusinessConfigApprovalEditor.ts', import.meta.url), 'utf8');
const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText;

function setup(overrides = {}) {
  const calls = [], parent = vue.ref('parent'), targets = vue.ref([{ value: 'child', label: '子单据' }]), error = vue.ref('');
  const messages = [];
  const requestIdentity = () => ({ companyId: 1, actorRoleCode: 'config_admin', targetRoleKey: '', model: parent.value, actionId: 11, viewId: 22 });
  const editorIntentOwner = context.createContextRequestOwner(requestIdentity);
  const diagnostics = {
    overall_status: 'pass',
    approval_required: false,
    mode: 'none',
    counts: { errors: 0, warnings: 0, notices: 0, blocking: 0 },
    issues: [],
    scope_facts: [],
    coverage: [],
    in_flight: { review_count: 0, preserved_count: 0, records: [] },
  };
  const payload = model => ({ model, amount_condition: { supported: false, field: '', label: '', reason_code: 'amount_field_not_declared', message: '该单据不支持金额条件。' }, policy: { target_model: model, target_model_label: '子单据', approval_required: false, mode: 'none', manager_scope_key: '', steps: [] }, scope_options: [{ value: 'executive', label: '管理层' }], diagnostics: { ...diagnostics }, runtime_approval_required: false });
  const api = Object.fromEntries(['loadApprovalPolicyConfig', 'diagnoseApprovalPolicyConfig', 'saveApprovalPolicyConfig', 'saveApprovalPolicySteps'].map(name => [name, async params => { calls.push({ name, params }); return payload(params.model); }]));
  Object.assign(api, overrides);
  const exports = {};
  vm.runInNewContext(code, { exports, require: name => name === 'vue' ? { ...vue, onScopeDispose: () => {} } : (name === '../../app/contextEpoch' ? context : api) });
  const editor = exports.useBusinessConfigApprovalEditor({
    currentModel: vue.computed(() => parent.value), targetOptions: vue.computed(() => targets.value),
    selectedPageLabel: vue.ref('父业务'), error, setMessage(text) { messages.push(text); }, clearMessage() {},
    async loadSurface() {}, async focusActiveEditorPanel() {}, onOpenPanel() {},
    requestIdentity,
    editorIntentOwner,
  });
  return { editor, calls, parent, targets, error, payload, context, editorIntentOwner, messages };
}

test('child target and label come from declared configuration contract', async () => {
  const s = setup(); await s.editor.loadApprovalConfig();
  assert.equal(s.calls[0].params.model, 'child');
  assert.equal(s.editor.approvalTargetModel.value, 'child');
  assert.match(s.editor.approvalPolicyLabel.value, /子单据/);
});
test('undeclared and absent targets do not cause backend reads', async () => {
  const s = setup(); await s.editor.loadApprovalConfig('forged');
  s.targets.value = []; await s.editor.loadApprovalConfig();
  assert.equal(s.calls.length, 0); assert.match(s.error.value, /没有此审批配置对象/);
});
test('dirty target cannot switch and atomic save stays on selected child', async () => {
  const s = setup(); await s.editor.loadApprovalConfig();
  s.editor.enableApprovalWithDefaultStep();
  s.targets.value.push({ value: 'other', label: '其他' });
  await s.editor.loadApprovalConfig('other');
  assert.equal(s.calls.length, 1);
  assert.equal(await s.editor.saveApprovalConfig(), true);
  assert.deepEqual(s.calls.map(c => c.params.model), ['child', 'child', 'child']);
  assert.deepEqual(
    s.calls.filter(c => c.name.startsWith('saveApprovalPolicy')).map(c => c.name),
    ['saveApprovalPolicySteps'],
  );
  assert.equal(s.calls.at(-2).name, 'diagnoseApprovalPolicyConfig');
});
test('removed contract target blocks save', async () => {
  const s = setup(); await s.editor.loadApprovalConfig(); s.editor.enableApprovalWithDefaultStep();
  s.targets.value = [];
  assert.equal(await s.editor.saveApprovalConfig(), false); assert.equal(s.calls.length, 1);
});
test('late read from a previous parent does not open its editor', async () => {
  let release;
  const s = setup({ loadApprovalPolicyConfig: () => new Promise(resolve => { release = resolve; }) });
  const pending = s.editor.loadApprovalConfig(); s.parent.value = 'other'; release(s.payload('child'));
  await pending;
  assert.equal(s.editor.approvalPanelOpen.value, false); assert.equal(s.editor.approvalTargetModel.value, '');
});
test('parent switch during atomic save prevents response application', async () => {
  let release;
  const s = setup({
    saveApprovalPolicySteps: (params) => {
      s.calls.push({ name: 'saveApprovalPolicySteps', params });
      return new Promise(resolve => { release = resolve; });
    },
  });
  await s.editor.loadApprovalConfig(); s.editor.enableApprovalWithDefaultStep();
  const pending = s.editor.saveApprovalConfig();
  for (let index = 0; index < 8 && typeof release !== 'function'; index += 1) await Promise.resolve();
  assert.equal(typeof release, 'function');
  s.parent.value = 'other'; release(s.payload('child'));
  assert.equal(await pending, false);
  assert.equal(s.calls.filter(c => c.name === 'saveApprovalPolicySteps').length, 1);
  assert.equal(s.error.value, '');
});
test('context epoch switch during atomic save prevents response application', async () => {
  let release;
  const s = setup({
    saveApprovalPolicySteps: (params) => {
      s.calls.push({ name: 'saveApprovalPolicySteps', params });
      return new Promise(resolve => { release = resolve; });
    },
  });
  await s.editor.loadApprovalConfig(); s.editor.enableApprovalWithDefaultStep();
  const pending = s.editor.saveApprovalConfig();
  for (let index = 0; index < 8 && typeof release !== 'function'; index += 1) await Promise.resolve();
  assert.equal(typeof release, 'function');
  s.context.beginContextTransition();
  release(s.payload('child'));
  assert.equal(await pending, false);
  assert.equal(s.calls.filter(c => c.name === 'saveApprovalPolicySteps').length, 1);
  assert.equal(s.editor.approvalLoading.value, false);
});
test('a successful approval read cannot seed a save after its context epoch changes', async () => {
  const s = setup();
  await s.editor.loadApprovalConfig();
  s.editor.enableApprovalWithDefaultStep();
  assert.equal(s.editor.approvalEditorReady.value, true);
  s.context.beginContextTransition();
  assert.equal(s.editor.approvalEditorReady.value, false);
  assert.equal(await s.editor.saveApprovalConfig(), false);
  assert.equal(s.calls.filter(c => c.name.startsWith('saveApprovalPolicy')).length, 0);
  assert.match(s.error.value, /重新读取/);
});
test('save intent is bound before confirmation and cannot rebind after a context switch', async () => {
  const s = setup();
  await s.editor.loadApprovalConfig();
  s.editor.enableApprovalWithDefaultStep();
  const intent = s.editor.beginApprovalSaveIntent();
  assert.ok(intent);
  s.context.beginContextTransition();
  assert.equal(await s.editor.saveApprovalConfig(intent), false);
  assert.equal(s.calls.filter(c => c.name.startsWith('saveApprovalPolicy')).length, 0);
});
test('late approval read cannot reclaim the panel after a newer editor intent', async () => {
  let release;
  const s = setup({ loadApprovalPolicyConfig: () => new Promise(resolve => { release = resolve; }) });
  const pending = s.editor.loadApprovalConfig();
  s.editorIntentOwner.begin('editor-open', { viewType: 'list-search' });
  release(s.payload('child'));
  await pending;
  assert.equal(s.editor.approvalPanelOpen.value, false);
  assert.equal(s.editor.approvalTargetModel.value, '');
});
test('stable save intent still executes the normal approval writes', async () => {
  const s = setup();
  await s.editor.loadApprovalConfig();
  s.editor.enableApprovalWithDefaultStep();
  const intent = s.editor.beginApprovalSaveIntent();
  assert.ok(intent);
  assert.equal(await s.editor.saveApprovalConfig(intent), true);
  assert.deepEqual(
    s.calls.filter(c => c.name.startsWith('saveApprovalPolicy')).map(c => c.name),
    ['saveApprovalPolicySteps'],
  );
  const saved = s.calls.find(c => c.name === 'saveApprovalPolicySteps');
  assert.equal(saved.params.approval_required, true);
  assert.equal(saved.params.mode, 'single');
  assert.equal(saved.params.steps.length, 1);
});
for (const viewType of ['list-search', 'analysis']) {
  test(`opening ${viewType} during atomic approval save still completes the original save`, async () => {
    let releaseSave;
    const s = setup({
      saveApprovalPolicySteps: (params) => {
        s.calls.push({ name: 'saveApprovalPolicySteps', params });
        return new Promise((resolve) => {
          releaseSave = () => resolve(s.payload(params.model));
        });
      },
    });
    await s.editor.loadApprovalConfig();
    s.editor.enableApprovalWithDefaultStep();
    const pending = s.editor.saveApprovalConfig();
    for (let index = 0; index < 6 && !releaseSave; index += 1) await Promise.resolve();
    assert.ok(releaseSave);
    s.editorIntentOwner.begin('editor-open', { viewType });
    s.editor.approvalPanelOpen.value = false;
    releaseSave();
    assert.equal(await pending, true);
    assert.deepEqual(
      s.calls.filter(c => c.name.startsWith('saveApprovalPolicy')).map(c => c.name),
      ['saveApprovalPolicySteps'],
    );
    assert.equal(s.editor.approvalPanelOpen.value, false);
    assert.equal(s.messages.length, 0);
  });
}

function approvalPayloadWithStep(model, { approvalRequired = false, mode = 'none', name = '草稿步骤' } = {}) {
  return {
    model,
    amount_condition: {
      supported: false, field: '', label: '', reason_code: 'amount_field_not_declared',
      message: '该单据不支持金额条件。',
    },
    policy: {
      id: 31, target_model: model, target_model_label: '子单据',
      approval_required: approvalRequired, mode,
      manager_scope_key: '', steps: [{
        id: 41, name, approval_scope_key: 'executive', approval_scope_label: '管理层',
        sequence: 10, active: true, amount_min: false, amount_max: false,
        condition_note: '', note: '',
      }],
    },
    scope_options: [{ value: 'executive', label: '管理层' }],
    runtime_approval_required: approvalRequired,
  };
}

test('disabled draft keeps its steps in the same explicit save', async () => {
  const s = setup({
    loadApprovalPolicyConfig: async ({ model }) => approvalPayloadWithStep(model),
  });
  await s.editor.loadApprovalConfig();
  s.editor.approvalSteps.value[0].name = '更新后的草稿步骤';
  assert.equal(await s.editor.saveApprovalConfig(), true);
  const saved = s.calls.find(c => c.name === 'saveApprovalPolicySteps');
  assert.equal(saved.params.approval_required, false);
  assert.equal(saved.params.mode, 'none');
  assert.equal(saved.params.steps.length, 1);
  assert.equal(saved.params.steps[0].name, '更新后的草稿步骤');
});

test('explicit disable sends rule and retained steps in one request', async () => {
  const s = setup({
    loadApprovalPolicyConfig: async ({ model }) => approvalPayloadWithStep(model, {
      approvalRequired: true,
      mode: 'linear',
      name: '启用步骤',
    }),
  });
  await s.editor.loadApprovalConfig();
  s.editor.updateApprovalFormField('approval_required', false);
  assert.equal(await s.editor.saveApprovalConfig(), true);
  const savedCalls = s.calls.filter(c => c.name.startsWith('saveApprovalPolicy'));
  assert.deepEqual(savedCalls.map(c => c.name), ['saveApprovalPolicySteps']);
  assert.equal(savedCalls[0].params.approval_required, false);
  assert.equal(savedCalls[0].params.mode, 'none');
  assert.equal(savedCalls[0].params.steps.length, 1);
  assert.equal(savedCalls[0].params.steps[0].name, '启用步骤');
});

test('blocking server diagnostic prevents the atomic write', async () => {
  const s = setup({
    diagnoseApprovalPolicyConfig: async (params) => {
      s.calls.push({ name: 'diagnoseApprovalPolicyConfig', params });
      return {
        ...s.payload(params.model),
        diagnostics: {
          overall_status: 'blocked',
          approval_required: true,
          mode: 'single',
          counts: { errors: 1, warnings: 0, notices: 0, blocking: 1 },
          issues: [{
            code: 'APPROVAL_SCOPE_NO_EFFECTIVE_REVIEWERS',
            severity: 'error',
            message: '审批岗位「管理层」在当前公司没有有效审批人员。',
            step_id: 0,
            step_index: 1,
            step_name: '审批步骤1',
            scope_key: 'executive',
            blocking: true,
            remediation: { kind: 'open_approval_scope', scope_key: 'executive' },
          }],
          scope_facts: [],
          coverage: [],
          in_flight: { review_count: 0, preserved_count: 0, records: [] },
        },
      };
    },
  });
  await s.editor.loadApprovalConfig();
  s.editor.enableApprovalWithDefaultStep();
  assert.equal(await s.editor.saveApprovalConfig(), false);
  assert.equal(s.calls.filter(c => c.name === 'saveApprovalPolicySteps').length, 0);
  assert.match(s.error.value, /没有有效审批人员/);
  assert.equal(s.editor.approvalDiagnosticIssues.value.length, 1);
  assert.equal(s.editor.approvalDiagnosticIssues.value[0].blocking, true);
  assert.match(s.editor.approvalDiagnosticSummaryText.value, /必须处理后才能启用/);
});

test('unsupported and missing amount capabilities hide inputs without deleting stored values', async () => {
  const s = setup();
  assert.equal(s.editor.approvalAmountSupported.value, false);
  await s.editor.loadApprovalConfig();
  assert.equal(s.editor.approvalAmountSupported.value, false);
  assert.equal(s.editor.approvalAmountMessage.value, '该单据不支持金额条件。');
  s.editor.enableApprovalWithDefaultStep();
  s.editor.approvalSteps.value[0].amount_min = '100';
  assert.equal(await s.editor.saveApprovalConfig(), false);
  assert.equal(s.editor.approvalSteps.value[0].amount_min, '100');
  assert.match(s.editor.approvalValidationMessage.value, /已有金额条件保留/);
  const missing = setup({ loadApprovalPolicyConfig: async ({ model }) => ({ ...s.payload(model), amount_condition: undefined }) });
  await missing.editor.loadApprovalConfig(); missing.editor.enableApprovalWithDefaultStep();
  assert.equal(missing.editor.approvalAmountSupported.value, false);
  assert.equal(missing.editor.canSaveApprovalDraft.value, false);
  assert.equal(await missing.editor.saveApprovalConfig(), false);
});
test('supported amount retains numeric payload and validates nonfinite, negative and inverted bounds', async () => {
  const s = setup();
  await s.editor.loadApprovalConfig();
  s.editor.approvalAudit.value.amount_condition = { supported: true, field: 'amount', label: '金额', reason_code: 'amount_field_declared', message: '按金额判断' };
  assert.equal(s.editor.approvalAmountSupported.value, true);
  s.editor.enableApprovalWithDefaultStep();
  const step = s.editor.approvalSteps.value[0];
  for (const [min, max] of [['NaN', ''], ['-1', ''], ['', 'Infinity'], ['200', '100']]) {
    step.amount_min = min; step.amount_max = max;
    assert.equal(s.editor.canSaveApprovalDraft.value, false);
    assert.match(s.editor.approvalValidationMessage.value, /金额条件/);
  }
  step.amount_min = '100'; step.amount_max = '200';
  assert.equal(await s.editor.saveApprovalConfig(), true);
  const saved = s.calls.find(row => row.name === 'saveApprovalPolicySteps');
  assert.equal(saved.params.steps[0].amount_min, '100');
  assert.equal(saved.params.steps[0].amount_max, '200');
});
test('switch and failed read cannot reuse prior supported amount authority', async () => {
  let release, count = 0;
  const s = setup({ loadApprovalPolicyConfig: ({ model }) => ++count === 1
    ? Promise.resolve({ ...s.payload(model), amount_condition: { supported: true, field: 'amount', label: '金额', reason_code: 'amount_field_declared', message: '按金额判断' } })
    : new Promise((resolve, reject) => { release = reject; }) });
  await s.editor.loadApprovalConfig();
  assert.equal(s.editor.approvalAmountSupported.value, true);
  s.targets.value.push({ value: 'other', label: '其他' });
  const pending = s.editor.loadApprovalConfig('other');
  assert.equal(s.editor.approvalAmountSupported.value, false);
  assert.equal(s.editor.approvalEditorReady.value, false);
  assert.equal(s.editor.canSaveApprovalDraft.value, false);
  release(new Error('读取失败')); await pending;
  assert.equal(s.editor.approvalAmountSupported.value, false);
  assert.equal(s.editor.approvalAudit.value, null);
  assert.equal(s.editor.approvalEditorReady.value, false);
  assert.equal(s.editor.hasApprovalDraftChanges.value, false);
  const retry = s.editor.loadApprovalConfig('other');
  assert.equal(count, 3);
  release(new Error('仍未读取')); await retry;
});
test('mismatched response and parent changes do not lend amount capability', async () => {
  const s = setup(); await s.editor.loadApprovalConfig();
  s.editor.approvalAudit.value.amount_condition.supported = true;
  assert.equal(s.editor.approvalAmountSupported.value, true);
  s.parent.value = 'other';
  assert.equal(s.editor.approvalAmountSupported.value, false);
  const mismatch = setup({ loadApprovalPolicyConfig: async () => s.payload('wrong') });
  await mismatch.editor.loadApprovalConfig();
  assert.equal(mismatch.editor.approvalAmountSupported.value, false);
  assert.match(mismatch.error.value, /对象不匹配/);
});
