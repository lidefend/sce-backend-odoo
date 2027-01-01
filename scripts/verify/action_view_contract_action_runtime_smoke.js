#!/usr/bin/env node
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');
const ts = require('../../frontend/apps/web/node_modules/typescript');

const ROOT = path.resolve(__dirname, '..', '..');
const SOURCE = path.join(
  ROOT,
  'frontend/apps/web/src/app/runtime/actionViewContractActionRuntime.ts',
);

function loadRuntime() {
  const source = fs.readFileSync(SOURCE, 'utf8');
  const transpiled = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2020,
      esModuleInterop: true,
    },
  }).outputText;
  const module = { exports: {} };
  const sandbox = {
    module,
    exports: module.exports,
    require: (name) => {
      if (name.endsWith('routeQuery')) {
        return { buildEntryTargetRouteTarget: () => ({ name: 'action', query: {} }) };
      }
      if (name.endsWith('navigationContext')) {
        return {
          contractActionCarryQuery: () => ({}),
          entryTargetMenuId: () => 0,
          entryTargetModel: () => '',
        };
      }
      if (name.endsWith('contractGap')) {
        return {
          contractGapError: (defect, message) => Object.assign(new Error(message), {
            name: 'ContractGapError',
            defect,
          }),
        };
      }
      if (name.endsWith('contracts/v2/pageEntry')) {
        return {
          buildPageRouteTarget: (sceneKey, query = {}) => ({ name: 'page', params: { sceneKey }, query }),
          resolveScenePageKey: (value) => String(value || '').replace(/^\/p\//, '').split(/[/?#]/, 1)[0],
        };
      }
      throw new Error(`unexpected require: ${name}`);
    },
  };
  vm.runInNewContext(transpiled, sandbox, { filename: SOURCE });
  return module.exports;
}

async function main() {
  const runtime = loadRuntime();
  const batchRequest = runtime.buildContractActionButtonRequest({
    model: 'x.model', recordId: [3, 4], methodName: 'action_confirm',
    actionKey: 'confirm', contractActionId: 'action.confirm',
    backendIdentity: 'button:object:action_confirm', sourceWidgetId: 'page.row',
    executionScope: 'recordset', kind: 'object',
  });
  if (JSON.stringify(batchRequest.res_id) !== '[3,4]' || batchRequest.button.execution_scope !== 'recordset') {
    throw new Error('native collection action must retain the complete selected set in one intent request');
  }

  if (runtime.stableActionContractId('  Project/Done ', 'fallback') !== 'Project.Done') {
    throw new Error('stableActionContractId must normalize spaces and slashes');
  }
  if (runtime.stableActionContractId('123', 'fallback') !== 'id.123') {
    throw new Error('stableActionContractId must prefix non-alpha ids');
  }

  const visible = runtime.applyActionViewV2ButtonStatus(
    { key: 'Project/Done', enabled: true, hint: '' },
    { 'btn.Project.Done': { visible: true, disabled: true, reasonCode: 'policy_blocked' } },
  );
  if (!visible || visible.enabled !== false || visible.hint !== 'policy_blocked') {
    throw new Error('applyActionViewV2ButtonStatus must apply disabled status by stable button id');
  }

  const hidden = runtime.applyActionViewV2ButtonStatus(
    { key: 'archive', enabled: true, hint: '' },
    { archive: { visible: false, disabled: false } },
  );
  if (hidden !== null) {
    throw new Error('applyActionViewV2ButtonStatus must remove invisible buttons');
  }

  const untouched = runtime.applyActionViewV2ButtonStatus(
    { key: 'open', enabled: true, hint: 'keep' },
    {},
  );
  if (!untouched || untouched.enabled !== true || untouched.hint !== 'keep') {
    throw new Error('applyActionViewV2ButtonStatus must preserve buttons without status');
  }

  const confirmationModule = { exports: {} };
  const confirmationPath = path.join(ROOT, 'frontend/packages/schema/src/actionConfirmationWire.ts');
  vm.runInNewContext(ts.transpileModule(fs.readFileSync(confirmationPath, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText, {
    module: confirmationModule, exports: confirmationModule.exports,
  }, { filename: confirmationPath });
  const promptModule = { exports: {} };
  const promptPath = path.join(ROOT, 'frontend/apps/web/src/app/contract/actionPrompt.ts');
  vm.runInNewContext(ts.transpileModule(fs.readFileSync(promptPath, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText, {
    module: promptModule, exports: promptModule.exports,
    require: (name) => {
      if (name.endsWith('actionConfirmationWire')) return confirmationModule.exports;
      if (name.endsWith('contractRuntime')) return { parseMaybeJsonRecord: value => value || {} };
      if (name.endsWith('contractGap')) return { contractGapError: (_facts, message) => new Error(message) };
      throw new Error(`unexpected prompt dependency ${name}`);
    },
  }, { filename: promptPath });
  const apiClient = { ApiError: class ApiError extends Error {} };
  const batchPath = path.join(ROOT, 'frontend/apps/web/src/app/runtime/actionViewBatchRuntime.ts');
  const batchModule = { exports: {} };
  vm.runInNewContext(ts.transpileModule(fs.readFileSync(batchPath, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText, {
    module: batchModule, exports: batchModule.exports,
    require: (name) => {
      if (name === '../../api/client') return apiClient;
      throw new Error(`unexpected batch dependency ${name}`);
    },
  }, { filename: batchPath });
  const hookPath = path.join(ROOT, 'frontend/apps/web/src/app/action_runtime/useActionViewActionRuntime.ts');
  const hookModule = { exports: {} };
  vm.runInNewContext(ts.transpileModule(fs.readFileSync(hookPath, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText, {
    module: hookModule, exports: hookModule.exports,
    require: (name) => {
      if (name === '../../api/client') return apiClient;
      if (name === '../runtime/actionViewBatchRuntime') return batchModule.exports;
      if (name.endsWith('actionPrompt')) return promptModule.exports;
      if (name.endsWith('contextEpoch')) return { beginBooleanActivity: (busy) => { busy.value = true; return () => { busy.value = false; }; } };
      if (name.endsWith('actionFeedback')) return { actionFeedbackFor: (response) => response?.runtimePatch?.actionFeedback?.[0] };
      if (name.endsWith('contractGap')) return { contractGapError: (_facts, message) => new Error(message) };
      throw new Error(`unexpected hook dependency ${name}`);
    },
  }, { filename: hookPath });
  const projectionModule = { exports: {} };
  const projectionPath = path.join(ROOT, 'frontend/apps/web/src/app/projectionRefreshRuntime.ts');
  vm.runInNewContext(ts.transpileModule(fs.readFileSync(projectionPath, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText, { module: projectionModule, exports: projectionModule.exports }, { filename: projectionPath });
  const requests = [];
  const events = [];
  let generation = 0;
  let navigate = true;
  let pendingButton = async () => ({});
  let pendingMutation = async () => ({});
  let pendingScene = async () => {};
  let confirm = async () => true;
  let reason = async () => 'synthetic reason';

  const batchBusy = { value: false };
  const batchMessage = { value: '' };
  const hook = hookModule.exports.useActionViewActionRuntime({
    selectedIds: { value: [3, 4, 5] }, batchBusy, batchMessage,
    captureOperation: () => { const owner = generation; return () => owner === generation; },
    requestConfirmation: async () => { events.push('confirm'); return confirm(); },
    requestReason: async () => { events.push('reason'); return reason(); },
    pageText: (_key, fallback) => fallback,
    resolveSelectionBlockMessage: () => '', resolveActionContextRecordId: () => null,
    resolveExecIds: ({ selectedIds }) => selectedIds, resolveRunIds: (ids) => ids,
    resolveCounters: ({ successCount, failureCount, ok }) => ({
      successCount: successCount + Number(ok), failureCount: failureCount + Number(!ok),
    }),
    resolveDoneMessage: ({ successCount }) => `done:${successCount}`,
    buildButtonRequest: runtime.buildContractActionButtonRequest,
    executeButton: async (request) => { requests.push(request); return pendingButton(); },
    executeSceneMutation: async (input) => { events.push(`mutation:${input.recordId}`); return pendingMutation(); },
    resolveResponseNavigation: () => ({ nextActionId: 7 }), shouldNavigate: () => navigate,
    buildRouteTarget: (value) => value, routerPush: async () => { events.push('navigation'); },
    load: async () => { events.push('scene'); await pendingScene(); },
    sessionLoadAppInit: async () => { events.push('shell'); },
    executeProjectionRefresh: projectionModule.exports.executeProjectionRefresh,
    recordIntentTrace: () => events.push('trace'),
  });
  const collectionAction = { key: 'confirm', model: 'x.model', methodName: 'action_confirm',
    kind: 'object', selection: 'multi', executionScope: 'recordset', contractActionId: 'action.confirm',
    backendIdentity: 'button:object:action_confirm', sourceWidgetId: 'page.row' };
  await hook.runContractAction(collectionAction);
  if (requests.length !== 1 || JSON.stringify(requests[0].res_id) !== '[3,4,5]' || events.join(',') !== 'navigation') {
    throw new Error('collection navigation must follow one request containing every selected record');
  }
  let missingScopeRejected = false;
  try { await hook.runContractAction({ ...collectionAction, executionScope: undefined }); }
  catch { missingScopeRejected = true; }
  if (!missingScopeRejected || requests.length !== 1) {
    throw new Error('undeclared multi selection must fail before sending any request');
  }
  const assertState = (condition, message) => { if (!condition) throw new Error(message); };
  events.length = 0;
  let release;
  pendingButton = () => new Promise((resolve) => { release = resolve; });
  const oldNative = hook.runContractAction({ ...collectionAction, executionScope: 'record' });
  await hook.runContractAction(collectionAction);
  generation += 2;
  release({});
  await oldNative;
  assertState(requests.length === 2 && events.length === 0 && !batchMessage.value && !batchBusy.value,
    'a delayed native response cannot navigate, dispatch more records or refresh after A-B-A');

  navigate = false;
  pendingButton = async () => ({});
  await hook.runContractAction({ ...collectionAction, refreshPolicy: { mode: 'none', on_success: [] } });
  assertState(events.length === 0 && batchMessage.value === '已选 3 条记录。本次请求已处理，实际变更数量未提供。', 'explicit no-refresh still publishes action completion');

  await hook.runContractAction({
    ...collectionAction, refreshPolicy: { on_success: ['workbench_projection', 'role_surface_projection'] },
  });
  assertState(events.join(',') === 'shell,trace', 'both shell projections share a single session refresh');

  events.length = 0;
  const sceneStarted = new Promise((resolve) => {
    pendingScene = () => new Promise((done) => { release = done; resolve(); });
  });
  const refresh = hook.runContractAction({
    ...collectionAction, refreshPolicy: { on_success: ['scene_projection', 'workbench_projection'] },
  });
  await sceneStarted;
  generation += 1;
  release();
  await refresh;
  assertState(events.join(',') === 'scene', 'leaving during the first refresh suppresses later stages and trace publication');

  events.length = 0;
  batchMessage.value = '';
  pendingMutation = () => new Promise((_resolve, reject) => { release = reject; });
  const oldMutation = hook.runContractAction({ ...collectionAction, mutation: { intent: 'record.write' } });
  generation += 1;
  release(new Error('stale mutation failure'));
  await oldMutation;
  assertState(events.join(',') === 'mutation:3' && !batchMessage.value && !batchBusy.value,
    'stale mutation failures cannot dispatch later records or publish feedback');

  events.length = 0;
  navigate = true;
  pendingButton = async () => ({ runtimePatch: { actionFeedback: [{ status: 'denied', message: 'action denied' }] } });
  await hook.runContractAction(collectionAction);
  assertState(events.length === 0 && batchMessage.value === 'action denied',
    'declared rejection cannot trigger navigation or refresh even from a successful transport envelope');
  events.length = 0;
  const beforePrompts = requests.length;
  const protectedAction = {
    ...collectionAction, nativeButton: true, requiresConfirmation: true,
    confirmationMessage: 'Published confirmation', requiredParams: ['reason'],
    reasonPresentation: { title: 'Reason', label: 'Reason', help: 'Explain', submitLabel: 'Submit', cancelLabel: 'Cancel' },
    refreshPolicy: { on_success: [] },
  };
  confirm = async () => false;
  await hook.runContractAction(protectedAction);
  assertState(events.join(',') === 'confirm' && requests.length === beforePrompts, 'confirmation cancellation sends no write');
  confirm = async () => true;
  reason = async () => null;
  events.length = 0;
  await hook.runContractAction(protectedAction);
  assertState(events.join(',') === 'confirm,reason' && requests.length === beforePrompts, 'reason cancellation sends no write');

  let enteredReason;
  const waitingForReason = new Promise(resolve => { enteredReason = resolve; });
  reason = () => new Promise(resolve => { release = resolve; enteredReason(); });
  events.length = 0;
  const staleReason = hook.runContractAction(protectedAction);
  await waitingForReason;
  await hook.runContractAction(protectedAction);
  generation += 1;
  release('late input');
  await staleReason;
  assertState(events.join(',') === 'confirm,reason' && requests.length === beforePrompts,
    'between confirmation and input, duplicate clicks stay single flight and stale input cannot dispatch');

  reason = async () => '  declared reason  ';
  events.length = 0;
  navigate = false;
  pendingButton = async () => ({});
  await hook.runContractAction(protectedAction);
  assertState(events.join(',') === 'confirm,reason' && requests.length === beforePrompts + 1
    && requests.at(-1).action_params.reason === 'declared reason'
    && JSON.stringify(requests.at(-1).res_id) === '[3,4,5]',
    'confirmed parameters are sent once on the same declared record set');

  events.length = 0;
  await hook.runContractAction({ ...protectedAction, requiresConfirmation: false, requiredParams: ['unsupported'] });
  assertState(events.length === 0 && requests.length === beforePrompts + 1
    && batchMessage.value.includes('未支持'), 'unsupported required parameters have an explicit outcome and no write');

  const beforeRecord = requests.length;
  let recordAvailable = true;
  let stillOnHierarchy = true;
  const recordInvocation = {
    recordId: 42,
    canDispatch: () => recordAvailable,
    isCurrent: () => stillOnHierarchy,
    refreshScene: async () => { events.push('hierarchy'); },
  };
  const hierarchyAction = {
    ...protectedAction, enabled: false, selection: 'single', executionScope: 'record',
  };
  confirm = async () => { recordAvailable = false; return true; };
  events.length = 0;
  await hook.runContractAction(hierarchyAction, recordInvocation);
  assertState(events.join(',') === 'confirm' && requests.length === beforeRecord,
    'a change in the recorded command selection during a prompt prevents dispatch');

  confirm = async () => true;
  recordAvailable = true;
  events.length = 0;
  await hook.runContractAction(hierarchyAction, recordInvocation);
  assertState(events.join(',') === 'confirm,reason' && requests.length === beforeRecord + 1
    && requests.at(-1).res_id === 42 && requests.at(-1).action_params.reason === 'declared reason',
    'the hierarchy command uses its selected record and respects the no-refresh declaration');

  events.length = 0;
  const refreshable = { ...hierarchyAction, requiresConfirmation: false, requiredParams: [],
    refreshPolicy: { on_success: ['scene_projection'] } };
  await hook.runContractAction(refreshable, recordInvocation);
  assertState(events.join(',') === 'hierarchy,trace', 'hierarchy refresh reads its own projection only');

  events.length = 0;
  pendingButton = () => new Promise(resolve => { release = resolve; });
  const lateHierarchy = hook.runContractAction(refreshable, recordInvocation);
  stillOnHierarchy = false;
  release({});
  await lateHierarchy;
  assertState(events.length === 0 && batchMessage.value === '',
    'leaving the hierarchy suppresses late feedback and refresh');

  const nativeWithoutStatus = runtime.applyActionViewV2ButtonStatus(
    { key: 'confirm', contractActionId: 'action.confirm', backendIdentity: 'native.confirm', nativeButton: true, enabled: true, hint: '' }, {},
  );
  assertState(nativeWithoutStatus.enabled === false, 'native actions must have an explicit status verdict');

  console.log('[action_view_contract_action_runtime_smoke] PASS');
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
