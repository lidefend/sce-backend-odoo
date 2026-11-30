import assert from 'node:assert/strict';
import { build } from 'esbuild';
import test from 'node:test';
const state = { loads: [], calls: [], rules: [] };
globalThis.__nativeActionTest = state;
const output = await build({
  entryPoints: ['frontend/apps/web/src/api/executeModelAction.ts'], bundle: true, write: false,
  platform: 'node', format: 'esm', plugins: [{ name: 'native-action-boundaries', setup(builder) {
    builder.onResolve({filter: /app\/contracts\/v2\/client$/}, () => ({path: 'contract', namespace: 'fixture'}));
    builder.onResolve({filter: /^\.\/executeButton$/}, () => ({path: 'execute', namespace: 'fixture'}));
    builder.onLoad({filter: /.*/, namespace: 'fixture'}, ({path}) => ({contents: path === 'contract' ? `
      export async function loadModelContractV2(model, options) {
        const s = globalThis.__nativeActionTest; s.loads.push({model, options});
        return {snapshot: {actionContract: {actionRuleList: structuredClone(s.rules)}}};
      }` : `export async function executeButton(request) {
        globalThis.__nativeActionTest.calls.push(request); return {result: {raw_action: {value: 42}}};
      }`, loader: 'js'}));
  }}],
});
const {executeModelAction} = await import('data:text/javascript;base64,' + Buffer.from(output.outputFiles[0].text).toString('base64'));
const rule = {button: {name: 'action_apply', type: 'object'}, allowed: true, enabled: true, disabled: false,
  actionId: 'action.apply', backendIdentity: 'object:action_apply', sourceWidgetId: 'field.lines', sourceChannel: 'runtime_business_action'};
const input = {model: 'x.document', recordId: 7, method: 'action_apply', params: {selection: [3]}, meta: {action_id: 9, menu_id: 10}};

test('native action execution', async (t) => {
  await t.test('authorized action resolves the current contract identity', async () => {
    state.rules = [rule];
    assert.deepEqual(await executeModelAction(input), {value: 42});
    assert.equal(state.calls[0].button.action_id, rule.actionId);
    assert.equal(state.calls[0].button.backend_identity, rule.backendIdentity);
    assert.deepEqual(state.calls[0].action_params, {selection: [3]});
    assert.deepEqual(state.calls[0].meta, input.meta);
    assert.equal(state.loads[0].options.actionId, 9);
    assert.equal(state.loads[0].options.menuId, 10);
  });

  await t.test('prior authorization cannot authorize a later denial', async () => {
    state.rules = [{...rule, allowed: false, reasonCode: 'REVIEW_REASSIGNED'}];
    await assert.rejects(executeModelAction(input), /REVIEW_REASSIGNED/);
    assert.equal(state.loads.length, 2);
    assert.equal(state.calls.length, 1);
  });

  for (const [name, rules] of [
    ['missing rule', []],
    ['ambiguous rule', [rule, rule]],
    ['missing backend identity', [{...rule, backendIdentity: ''}]],
  ]) {
    await t.test(`${name} fails closed`, async () => {
      state.rules = rules;
      await assert.rejects(executeModelAction(input), error => error.name === 'ContractGapError');
      assert.equal(state.calls.length, 1);
    });
  }
});

test.after(() => {
  delete globalThis.__nativeActionTest;
});
