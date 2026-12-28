import assert from 'node:assert/strict';
import { build } from 'esbuild';
import test from 'node:test';

const state = { loads: [], calls: [], snapshot: undefined, feedback: [], beforeSnapshot: undefined, beforeExecute: undefined };
globalThis.__nativeActionTest = state;
const output = await build({
  stdin: {
    contents: `export { prepareModelAction } from './src/api/executeModelAction';
      export { patchBoqLineQuantity } from './src/api/boqLinePatch';
      export { prepareProductMyWorkAction } from './src/api/myWork';
      export { createRecordFieldActions } from './src/app/contract/recordFieldActions';
      export { beginContextTransition } from './src/app/contextEpoch';`,
    resolveDir: 'frontend/apps/web',
  },
  bundle: true, write: false, platform: 'node', format: 'esm', define: { 'import.meta.env': '{}' },
  plugins: [{ name: 'native-action-boundaries', setup(builder) {
    builder.onResolve({ filter: /app\/contracts\/v2\/client$/ }, () => ({ path: 'contract', namespace: 'fixture' }));
    builder.onResolve({ filter: /\/executeButton$/ }, () => ({ path: 'execute', namespace: 'fixture' }));
    builder.onLoad({ filter: /.*/, namespace: 'fixture' }, ({ path }) => ({ contents: path === 'contract' ? `
      export async function loadModelContractV2(model, options) {
        const s = globalThis.__nativeActionTest; s.loads.push({ model, options });
        await s.beforeSnapshot?.();
        return { snapshot: structuredClone(s.snapshot) };
      }` : `export async function executeButton(request) {
        const s = globalThis.__nativeActionTest; s.calls.push(request);
        await s.beforeExecute?.();
        return { result: { raw_action: { value: 42, quantity_after: 12 } }, actionFeedback: s.feedback };
      }`, loader: 'js' }));
  }}],
});
const { prepareModelAction, patchBoqLineQuantity, prepareProductMyWorkAction, createRecordFieldActions, beginContextTransition } = await import(
  'data:text/javascript;base64,' + Buffer.from(output.outputFiles[0].text).toString('base64')
);
const rule = {
  button: { name: 'action_apply', type: 'object' }, intent: 'execute_button', executionScope: 'record',
  allowed: true, enabled: true, disabled: false, entitlementEvaluated: true, required_params: ['selection'],
  actionId: 'action.apply', backendIdentity: 'object:action_apply', sourceWidgetId: 'field.lines',
  sourceChannel: 'runtime_business_action',
};
const input = {
  model: 'x.document', recordId: 7, method: 'action_apply',
  meta: { action_id: 9, menu_id: 10, scene_key: 'entry.synthetic.document' },
};
const status = {
  btnId: 'btn.action.apply', backendIdentity: rule.backendIdentity, visible: true, disabled: false,
};
function fixture({ reference = input, rules = [rule], statuses = [status] } = {}) {
  state.snapshot = {
    pageInfo: { model: reference.model, viewType: 'form' }, dataContract: { mainData: { id: reference.recordId } },
    actionContract: { actionRuleList: rules }, statusContract: { buttonStatus: statuses },
    sceneEnvelope: { identity: { key: reference.meta.scene_key },
      nativeTarget: { actionId: reference.meta.action_id, menuId: reference.meta.menu_id } },
  };
  state.feedback = [];
  state.loads.length = 0;
  state.calls.length = 0;
  state.beforeSnapshot = undefined;
  state.beforeExecute = undefined;
}

test('contextual native record execution', async (t) => {
  await t.test('one admission read preserves identity and cannot dispatch twice', async () => {
    fixture();
    const prepared = await prepareModelAction(input);
    assert.deepEqual(await prepared.execute({ selection: [3] }), { value: { value: 42, quantity_after: 12 } });
    assert.equal(await prepared.execute({ selection: [3] }), undefined);
    assert.equal(state.calls.length, 1);
    assert.equal(state.calls[0].button.action_id, rule.actionId);
    assert.equal(state.calls[0].button.backend_identity, rule.backendIdentity);
    assert.equal(state.calls[0].button.execution_scope, 'record');
    assert.deepEqual(state.calls[0].action_params, { selection: [3] });
    assert.deepEqual(state.calls[0].meta, input.meta);
    assert.equal(state.loads.length, 1);
    assert.equal(state.loads[0].options.sceneKey, input.meta.scene_key);
  });

  for (const [name, options, expected] of [
    ['missing rule', { rules: [] }, /AUTHORITY_AMBIGUOUS/],
    ['ambiguous rule', { rules: [rule, rule] }, /AUTHORITY_AMBIGUOUS/],
    ['non-execution intent', { rules: [{ ...rule, intent: 'open' }] }, /AUTHORITY_AMBIGUOUS/],
    ['duplicate object action across intents', { rules: [rule, { ...rule, intent: 'execute' }] }, /AUTHORITY_AMBIGUOUS/],
    ['disabled native object', { rules: [{ ...rule, intent: 'execute', enabled: false }] }, /ACTION_NOT_ALLOWED/],
    ['missing identity', { rules: [{ ...rule, backendIdentity: '' }] }, /AUTHORITY_MISSING/],
    ['unresolved entitlement', { rules: [{ ...rule, entitlementEvaluated: false }] }, /ACTION_NOT_ALLOWED/],
    ['missing status', { statuses: [] }, /ACTION_NOT_ALLOWED/],
    ['ambiguous status', { statuses: [status, { ...status, btnId: 'btn.other' }] }, /ACTION_NOT_ALLOWED/],
    ['business denial', { statuses: [{ ...status, disabled: true, reasonMessage: '记录不可办理' }] }, /记录不可办理/],
  ]) {
    await t.test(name, async () => {
      fixture(options);
      await assert.rejects(prepareModelAction(input), expected);
      assert.equal(state.calls.length, 0);
    });
  }

  await t.test('wrong Scene and wrong record stop before dispatch', async () => {
    fixture();
    state.snapshot.sceneEnvelope.identity.key = 'entry.synthetic.other';
    await assert.rejects(prepareModelAction(input), /场景入口/);
    fixture();
    state.snapshot.dataContract.mainData.id = 8;
    await assert.rejects(prepareModelAction(input), /对应记录/);
    assert.equal(state.calls.length, 0);
  });

  await t.test('missing parameter and lost page ownership send no write', async () => {
    fixture();
    let current = true;
    const prepared = await prepareModelAction(input, () => current);
    await assert.rejects(prepared.execute({}), /必填参数/);
    current = false;
    assert.equal(await prepared.execute({ selection: [3] }), undefined);
    assert.equal(state.calls.length, 0);
    current = true;
    state.beforeSnapshot = async () => { current = false; };
    assert.equal(await prepareModelAction(input, () => current), undefined);
  });

  await t.test('matching business feedback keeps its reason and other action feedback cannot settle', async () => {
    fixture();
    state.feedback = [{ actionId: rule.actionId, status: 'denied', reasonCode: 'BASELINE_MISMATCH', message: '工程量已变化' }];
    const denied = await prepareModelAction(input);
    await assert.rejects(denied.execute({ selection: [3] }), { reasonCode: 'BASELINE_MISMATCH', message: '工程量已变化' });
    state.feedback = [{ actionId: 'action.other', status: 'success' }];
    const mismatched = await prepareModelAction(input);
    await assert.rejects(mismatched.execute({ selection: [3] }), /对应的执行结果/);
  });

  await t.test('BOQ confirmation and reason retain the supplied patch and its retry key', async () => {
    const reference = { ...input, model: 'project.boq.line' };
    fixture({ reference, rules: [{
      ...rule, sourceWidgetId: 'field.quantity', button: { name: 'action_patch_quantity', type: 'object' },
      required_params: ['patch', 'reason'], presentation: {
        requires_confirmation: true, warning_message: '核对工程量', reason_input: {
          title: '原因', label: '填写原因', help: '填写变更原因', submit_label: '继续', cancel_label: '取消',
        },
      }, refreshPolicy: { on_success: [] },
    }] });
    const patch = {
      lineId: 7, expectedQuantity: 10, newQuantity: 12, idempotencyKey: 'patch.same-key',
      meta: reference.meta, ownsOperation: () => true,
      confirm: async () => false, requestReason: async () => ' 变更原因 ',
    };
    assert.equal(await patchBoqLineQuantity(patch), undefined);
    assert.equal(state.calls.length, 0);
    const result = await patchBoqLineQuantity({ ...patch, confirm: async prompt => prompt.message === '核对工程量' });
    assert.equal(result.result.quantity_after, 12);
    assert.deepEqual(result.refreshPolicy.on_success, []);
    assert.deepEqual(state.calls[0].action_params, { reason: '变更原因', patch: {
      expected_quantity: 10, new_quantity: 12, idempotency_key: 'patch.same-key',
    } });
  });

  await t.test('non-assigned work items recover only a unique published entry', async () => {
    fixture({ rules: [{ ...rule, required_params: [] }] });
    const action = { intent: 'execute_button', params: {
      model: input.model, res_id: input.recordId, button: { name: input.method, type: 'object' },
      meta: { action_id: 9, menu_id: 10 },
    } };
    const item = { target: { model: input.model, record_id: input.recordId } };
    const entry = { ...input.meta, model: input.model, allowed_operation: 'read' };
    const routeAuthority = { primary_actions: [entry], contextual_actions: [], role_home_actions: [],
      admin_actions: [], menu_containers: [] };
    await assert.rejects(prepareProductMyWorkAction(item, action, () => true, {
      ...routeAuthority, contextual_actions: [{ ...entry, scene_key: 'entry.synthetic.other' }],
    }), /场景入口/);
    assert.equal(state.loads.length, 0);
    const prepared = await prepareProductMyWorkAction(item, action, () => true, routeAuthority);
    await prepared.execute('');
    assert.equal(state.loads.length, 1);
    assert.deepEqual(state.calls[0].meta, input.meta);
  });

  await t.test('work item selects its published action among rules sharing the method', async () => {
    const selected = { ...rule, required_params: [],
      sourceTrace: [{ sourceActionKey: 'payment_approve' }] };
    const other = { ...rule, actionId: 'action.other', backendIdentity: 'native:other' };
    fixture({ rules: [other, selected], statuses: [status, {
      ...status, btnId: 'btn.action.other', backendIdentity: other.backendIdentity,
    }] });
    const item = { target: { model: input.model, record_id: input.recordId } };
    const meta = { work_item_origin: { source: 'tier.review', id: 12 } };
    const action = { intent: 'execute_button', params: {
      model: input.model, res_id: input.recordId,
      button: { name: input.method, type: 'object', source_action_key: 'payment_approve' }, meta,
    } };
    const prepared = await prepareProductMyWorkAction(item, action, () => true);
    await prepared.execute('');
    assert.equal(state.calls[0].button.backend_identity, selected.backendIdentity);
    assert.deepEqual(state.calls[0].meta, meta);
  });

  await t.test('assigned work item uses its origin, reads once and exposes published confirmation', async () => {
    fixture({ rules: [{
      ...rule, intent: 'execute', required_params: ['reason'],
      actionSafety: { classification: 'danger', requiresConfirm: true, confirmMessage: '核对审批意见' },
      refreshPolicy: { on_success: ['scene_projection'] },
    }] });
    const item = { target: { model: input.model, record_id: input.recordId } };
    const meta = { work_item_origin: { source: 'tier.review', id: 12 } };
    const action = { intent: 'execute_button', params: {
      model: input.model, res_id: input.recordId, button: { name: input.method, type: 'object' }, meta,
    } };
    const prepared = await prepareProductMyWorkAction(item, action, () => true);
    assert.equal(prepared.confirmationMessage, '核对审批意见');
    assert.equal(prepared.requiresReason, true);
    assert.deepEqual(prepared.refreshPolicy.on_success, ['scene_projection']);
    assert.equal(state.loads[0].options.actionId, undefined);
    assert.equal(state.loads[0].options.sceneKey, undefined);
    await prepared.execute('已核对');
    assert.equal(state.loads.length, 1);
    assert.deepEqual(state.calls[0].meta, meta);
    assert.deepEqual(state.calls[0].action_params, { reason: '已核对' });
  });
});

function deferred() {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}

function fieldHarness(options = {}, overrides = {}) {
  fixture({ rules: [{
    ...rule, required_params: ['selection', 'reason'], presentation: {
      requires_confirmation: true, warning_message: '核对范围', reason_input: {
        title: '原因', label: '原因', help: '填写原委', submit_label: '继续', cancel_label: '取消',
      },
    },
    refreshPolicy: { on_success: ['scene_projection'] },
    ...overrides,
  }] });
  const page = { identity: 'record-7', scope: {
    snapshot: state.snapshot, recordId: 7, meta: { ...input.meta }, context: { project_id: 17 },
  } };
  const promptOwner = {};
  const refreshed = [];
  const actions = createRecordFieldActions({
    identity: () => page.identity,
    getContext: () => page.scope,
    confirm: async () => true,
    requestReason: async () => '已核对',
    refresh: async (policy, owns) => {
      assert.equal(owns(), true);
      refreshed.push(policy.on_success);
    },
    ...options,
  });
  const run = (params = { selection: [3] }, invocation = {}) => actions.run({ ...input, field: 'lines' },
    params, { owns: () => true, promptOwner, refreshAfterSuccess: true, ...invocation });
  return { page, actions, promptOwner, refreshed, run };
}

test('field action confirmation, scope and refresh', async (t) => {
  await t.test('scope changes in the same snapshot retire confirmation and reason', async () => {
    const confirmation = deferred();
    let reasons = 0;
    const form = fieldHarness({ confirm: () => confirmation.promise, requestReason: async () => { reasons++; return '理由'; } });
    const pending = form.run();
    form.page.scope.context.project_id = 18;
    confirmation.resolve(true);
    assert.equal(await pending, undefined);
    assert.equal(reasons, 0);
    assert.equal(state.calls.length, 0);

    const reason = deferred();
    const waiting = deferred();
    const another = fieldHarness({ requestReason: () => { waiting.resolve(); return reason.promise; } });
    const pendingReason = another.run();
    await waiting.promise;
    another.page.scope.meta.scene_key = 'entry.other';
    reason.resolve('理由');
    assert.equal(await pendingReason, undefined);
    assert.equal(state.calls.length, 0);
  });

  await t.test('in-place revocation uses the current business reason', async () => {
    const confirmation = deferred();
    const form = fieldHarness({ confirm: () => confirmation.promise });
    const pending = form.run();
    state.snapshot.statusContract.buttonStatus = [{ ...status, disabled: true, reasonMessage: '授权已变更' }];
    confirmation.resolve(true);
    await assert.rejects(pending, /授权已变更/);
    assert.equal(state.calls.length, 0);
  });

  await t.test('the payload agreed before confirmation stays fixed', async () => {
    const confirmation = deferred();
    const form = fieldHarness({ confirm: () => confirmation.promise });
    const params = { selection: { row_ids: [7] }, reason: '已填写' };
    const pending = form.run(params);
    params.selection.row_ids.push(8);
    confirmation.resolve(true);
    await pending;
    assert.deepEqual(state.calls[0].action_params, { selection: { row_ids: [7] }, reason: '已填写' });
    assert.deepEqual(form.refreshed, [['scene_projection']]);
    assert.equal(state.loads.length, 0, 'consume the current declaration without another contract request');
  });

  await t.test('a stale response or rejection cannot report a result or refresh', async () => {
    for (const fail of [false, true]) {
      const form = fieldHarness();
      const response = deferred();
      const sent = deferred();
      state.beforeExecute = () => { sent.resolve(); return response.promise; };
      const pending = form.run();
      await sent.promise;
      if (fail) form.page.scope.context.project_id = 18;
      else beginContextTransition();
      if (fail) response.reject(new Error('Previous scope rejected'));
      else response.resolve();
      assert.equal(await pending, undefined);
      assert.equal(state.calls.length, 1);
      assert.deepEqual(form.refreshed, []);
    }
  });

  await t.test('issued execution and response keep the admitted action identity', async () => {
    const response = deferred();
    const sent = deferred();
    const form = fieldHarness();
    state.beforeExecute = () => { sent.resolve(); return response.promise; };
    const pending = form.run();
    await sent.promise;
    state.snapshot.actionContract.actionRuleList[0].actionId = 'action.replaced';
    state.feedback = [{ actionId: 'action.apply', status: 'success' }];
    response.resolve();
    assert.deepEqual(await pending, { value: { value: 42, quantity_after: 12 }, refreshFailed: false });
    assert.equal(state.calls[0].button.action_id, 'action.apply');
    assert.deepEqual(form.refreshed, [['scene_projection']]);
  });

  await t.test('a current receipt survives its scene reload and reports an owned refresh failure', async () => {
    const form = fieldHarness({
      refresh: async (policy, owns) => {
        const previous = form.page.scope;
        form.page.scope = null;
        assert.equal(owns(), true);
        assert.deepEqual(policy.on_success, ['scene_projection']);
        form.page.scope = { ...previous, snapshot: structuredClone(previous.snapshot) };
        throw new Error('Refresh transport failed');
      },
    });
    const result = await form.run();
    assert.deepEqual(result, { value: { value: 42, quantity_after: 12 }, refreshFailed: true });
    assert.equal(state.calls.length, 1);
    const stale = fieldHarness({
      refresh: async (_policy, owns) => {
        assert.equal(owns(), true);
        stale.page.identity = 'record-8';
        assert.equal(owns(), false);
      },
    });
    assert.equal(await stale.run(), undefined);
  });

  await t.test('cancelling one caller cannot dismiss another caller’s prompt', async () => {
    let dismissedToken;
    let openedToken;
    const confirmation = deferred();
    const form = fieldHarness({
      confirm: (_prompt, token) => { openedToken = token; return confirmation.promise; },
      dismissConfirmation: (token) => { dismissedToken = token; confirmation.resolve(false); },
    });
    const pending = form.run();
    const otherOwner = {};
    assert.equal(await form.run({ selection: [4] }, { promptOwner: otherOwner }), undefined);
    form.actions.cancelPrompt(otherOwner);
    assert.equal(dismissedToken, undefined);
    form.actions.cancelPrompt(form.promptOwner);
    assert.equal(dismissedToken, openedToken);
    assert.equal(await pending, undefined);
    assert.equal(state.calls.length, 0);
  });
});

test.after(() => { delete globalThis.__nativeActionTest; });
