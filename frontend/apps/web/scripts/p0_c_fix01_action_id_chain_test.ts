import { buildContractFormActions } from '../src/pages/contractForm/contractActionPresentation';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { computed, ref } from 'vue';
import { ApiError } from '../src/api/client';

import { normalizeSceneActionProtocol } from '../src/app/sceneActionProtocol';
import { normalizeV2ActionRows } from '../src/app/action_runtime/useActionViewActionPresentationRuntime';
import { useActionViewContractActionButtonRuntime } from '../src/app/action_runtime/useActionViewContractActionButtonRuntime';
import { useActionViewActionRuntime } from '../src/app/action_runtime/useActionViewActionRuntime';
import { buildContractActionButtonRequest, resolveContractActionDoneMessage } from '../src/app/runtime/actionViewContractActionRuntime';
import { decodeContractV2ActionRule } from '../src/app/contracts/v2/schema';
import type { ContractV2NormalizedStore } from '../src/app/contracts/v2/types';

const fixturePath = path.resolve(
  process.cwd(),
  'addons/smart_construction_core/tests/fixtures/p0_c_fix01_action_button.json',
);
const requestFixture = JSON.parse(fs.readFileSync(fixturePath, 'utf8')) as {
  name: string;
  type: string;
  action_id: string;
  backend_identity: string;
  source_widget_id: string;
};

const rule = {
  actionId: requestFixture.action_id,
  actionKey: 'toggle_active',
  label: '启用/停用',
  intent: 'execute_button',
  backendIdentity: requestFixture.backend_identity,
  sourceWidgetId: requestFixture.source_widget_id,
  button: {
    name: requestFixture.name,
    type: requestFixture.type,
  },
  triggerType: 'click',
  targetIds: [],
  dispatchMode: 'server',
  targetScope: 'page',
  refreshMode: 'partial',
  allowed: true,
  enabled: true,
  disabled: false,
  entitlementEvaluated: true,
  authorizationAllowed: true,
  businessAvailable: true,
};
const treeToolbarRule = {
  actionId: 'action.button_immediate_install',
  actionKey: 'button_immediate_install',
  label: 'Activate',
  intent: 'execute',
  backendIdentity: 'native_button:object:button_immediate_install:/tree[1]/header[1]/button[1]:1',
  sourceWidgetId: 'page.header',
  sourceChannel: 'native_tree_toolbar_action',
  executionScope: 'record',
  selection: 'multi',
  button: {
    name: 'button_immediate_install',
    type: 'object',
  },
  triggerType: 'click',
  targetIds: [],
  dispatchMode: 'server',
  targetScope: 'page',
  refreshMode: 'partial',
  allowed: true,
  enabled: true,
  disabled: false,
  entitlementEvaluated: true,
  authorizationAllowed: true,
  businessAvailable: true,
};
const treeNavigationRule = {
  actionId: 'action.id.607',
  actionKey: 'id.607',
  label: '导入工程量清单',
  intent: 'open',
  backendIdentity: 'native_button:action:607:/tree[1]/header[1]/button[1]:1',
  sourceWidgetId: 'page.header',
  sourceChannel: 'native_tree_toolbar_action',
  executionScope: 'navigation',
  selection: 'none',
  button: {
    name: '607',
    type: 'action',
  },
  target: {
    action_id: 607,
    model: 'project.boq.import.wizard',
    view_type: 'form',
    view_modes: ['form'],
    entry_target: {
      type: 'scene',
      scene_key: 'entry.smart_construction_core.action_project_boq_import_wizard',
      route: '/s/entry.smart_construction_core.action_project_boq_import_wizard',
    },
  },
  triggerType: 'click',
  targetIds: [],
  dispatchMode: 'server',
  targetScope: 'page',
  refreshMode: 'partial',
  allowed: true,
  enabled: true,
  disabled: false,
  entitlementEvaluated: true,
  authorizationAllowed: true,
  businessAvailable: null,
};
const store = {
  snapshot: {
    actionContract: {
      actionRuleList: [rule, treeToolbarRule, treeNavigationRule],
      surfacePolicies: {},
    },
    runtimeContract: {},
  },
  widgetsByFieldCode: new Map(),
} as unknown as ContractV2NormalizedStore;

const rows = normalizeV2ActionRows(store);
const noRefreshRule = structuredClone(store);
noRefreshRule.snapshot.actionContract.actionRuleList[0].refreshMode = 'none';
const noRefresh = normalizeSceneActionProtocol(normalizeV2ActionRows(noRefreshRule)[0]);
assert.deepEqual(noRefresh?.refresh_policy?.on_success, []);
assert.equal(noRefresh?.refresh_policy?.mode, 'none');
assert.equal(rows.length, 3);
const toolbarRow = rows.find((row) => row.key === 'button_immediate_install');
assert.ok(toolbarRow);
assert.equal(toolbarRow.selection, 'multi');
assert.equal(toolbarRow.unified_page_contract_v2_source_channel, 'native_tree_toolbar_action');
const navigationRow = rows.find((row) => row.key === 'id.607');
assert.ok(navigationRow);
assert.equal(navigationRow.kind, 'open');
assert.equal(navigationRow.native_button, false);
assert.equal(navigationRow.selection, 'none');
assert.equal(navigationRow.execution_scope, 'navigation');
const declaredRefresh = { on_success: ['role_surface_projection'], mode: 'partial' };
const decodedPromptRule = decodeContractV2ActionRule({
  ...treeToolbarRule,
  requiredParams: ['reason'],
  refreshPolicy: declaredRefresh,
  required_params: ['record_note'],
  requiresReason: true,
});
assert.deepEqual(decodedPromptRule.required_params, ['record_note', 'reason']);
assert.equal(decodedPromptRule.requires_reason, true);
assert.throws(() => decodeContractV2ActionRule({ ...treeToolbarRule, requiredParams: 'reason' }));
const decodedStore = structuredClone(store);
decodedStore.snapshot.actionContract.actionRuleList = [decodedPromptRule];
const decodedRow = normalizeV2ActionRows(decodedStore)[0];
assert.deepEqual(decodedRow.required_params, ['record_note', 'reason']);
assert.deepEqual(normalizeSceneActionProtocol(decodedRow)?.refresh_policy?.on_success, ['role_surface_projection']);
const selectedIds = ref([7]);
const buttonRuntime = useActionViewContractActionButtonRuntime({
  selectedIds,
  resolvedModelRef: ref('res.partner'),
  modelRef: ref('res.partner'),
  pageText: (_key: string, fallback: string) => fallback,
  isActionViewNumericToken: (value: unknown) => /^\d+$/.test(String(value || '')),
  hasActionViewNoiseMarker: () => false,
  normalizeSceneActionProtocol: () => null,
  parseContractContextRaw: (value: unknown) => (
    value && typeof value === 'object' && !Array.isArray(value)
      ? value as Record<string, unknown>
      : {}
  ),
  normalizeActionKind: (value: unknown) => String(value || ''),
  toPositiveInt: (value: unknown) => {
    const parsed = Number(value || 0);
    return Number.isInteger(parsed) && parsed > 0 ? parsed : null;
  },
  detectObjectMethodFromActionKey: (_key: string, methodName: string) => methodName,
});
const action = buttonRuntime.toContractActionButton(rows[0], new Set());
assert.ok(action);
assert.equal(action.contractActionId, requestFixture.action_id);
assert.equal(action.backendIdentity, requestFixture.backend_identity);
assert.equal(action.sourceWidgetId, requestFixture.source_widget_id);

selectedIds.value = [];
const unselectedToolbarAction = buttonRuntime.toContractActionButton(toolbarRow, new Set());
assert.ok(unselectedToolbarAction);
assert.equal(unselectedToolbarAction.selection, 'multi');
assert.equal(unselectedToolbarAction.sourceChannel, 'native_tree_toolbar_action');
assert.equal(unselectedToolbarAction.enabled, false);
selectedIds.value = [7];
const selectedToolbarAction = buttonRuntime.toContractActionButton(toolbarRow, new Set());
assert.ok(selectedToolbarAction);
assert.equal(selectedToolbarAction.enabled, true);
const unselectedNavigationAction = buttonRuntime.toContractActionButton(navigationRow, new Set());
assert.ok(unselectedNavigationAction);
assert.equal(unselectedNavigationAction.kind, 'open');
assert.equal(unselectedNavigationAction.enabled, true);
assert.equal(unselectedNavigationAction.entryTarget?.scene_key, 'entry.smart_construction_core.action_project_boq_import_wizard');

const built = buildContractActionButtonRequest({
  model: action.model,
  recordId: 7,
  methodName: action.methodName,
  actionKey: action.key,
  contractActionId: action.contractActionId,
  backendIdentity: action.backendIdentity,
  sourceWidgetId: action.sourceWidgetId,
  kind: action.kind,
});
assert.deepEqual(built.button, requestFixture);

let captured: unknown = null;
let confirmBatch = async () => true;
let promptedCount: number | undefined;
let currentAction = true;
let feedbackMessage = '';
let buttonError: ApiError | undefined;
const batchMessage = ref('');
const reports: Array<[string, number[]]> = [];
const runtime = useActionViewActionRuntime({
  requestConfirmation: (prompt) => {
    promptedCount = prompt.selectedCount;
    return confirmBatch();
  },
  isActionCurrent: () => currentAction,
  downloadReport: async (id, ids) => { reports.push([id, ids]); },
  captureOperation: () => () => true,
  selectedIds,
  batchBusy: ref(false),
  batchMessage,
  pageText: (_key: string, fallback: string) => fallback,
  load: async () => undefined,
  sessionLoadAppInit: async () => undefined,
  recordIntentTrace: () => undefined,
  resolveActionContextRecordId: () => 7,
  resolveOpenNavigation: () => ({ kind: 'none', url: '' }),
  buildRouteTarget: (value: unknown) => value,
  routerPush: async (value: unknown) => value,
  resolveNavigationUrl: (value: string) => value,
  openWindow: () => undefined,
  resolveMissingOpenTargetMessage: () => '',
  resolveExecIds: ({ selectedIds }) => selectedIds.length ? selectedIds : [7],
  resolveRunIds: (ids: number[]) => ids,
  resolveCounters: ({ successCount, failureCount, ok }) => ({
    successCount: successCount + (ok ? 1 : 0),
    failureCount: failureCount + (ok ? 0 : 1),
  }),
  resolveDoneMessage: resolveContractActionDoneMessage,
  resolveRequiresRecordContextMessage: () => '',
  resolveSelectionBlockMessage: () => '',
  resolveMissingModelMessage: () => '',
  executeProjectionRefresh: async () => undefined,
  executeSceneMutation: async () => undefined,
  executeButton: async (payload) => {
    captured = payload;
    if (buttonError) throw buttonError;
    return {
      result: { type: 'refresh', success: true, reason_code: 'OK' },
      runtimePatch: {
        actionFeedback: [{
          schemaVersion: '1.0.0',
          actionId: requestFixture.action_id,
          status: 'success',
          reasonCode: 'OK',
          message: feedbackMessage,
          traceId: 'trace-p0c-fix01',
        }],
      },
    };
  },
  buildButtonRequest: buildContractActionButtonRequest,
  resolveResponseNavigation: () => ({ nextActionId: null, entryTarget: null }),
  shouldNavigate: () => false,
});
await runtime.runContractAction(action);
assert.deepEqual((captured as { button: unknown }).button, requestFixture);
captured = null;
await runtime.runContractAction(selectedToolbarAction);
assert.equal(
  (captured as { button: { source_channel?: string } }).button.source_channel,
  'native_tree_toolbar_action',
);

selectedIds.value = [7, 8, 9];
const recordsetAction = { ...action, selection: 'multi' as const, executionScope: 'recordset' };
await runtime.runContractAction(recordsetAction);
assert.deepEqual((captured as { res_id: number[] }).res_id, [7, 8, 9]);
assert.equal(batchMessage.value, '已选 3 条记录。本次请求已处理，实际变更数量未提供。');
feedbackMessage = '三人均已撤销，本次无需变更。';
await runtime.runContractAction(recordsetAction);
assert.equal(batchMessage.value, feedbackMessage);
const revokeRoleAction = {
  ...recordsetAction,
  key: 'action_revoke',
  label: '移除选中用户的角色职责',
  methodName: 'action_revoke',
  model: 'sc.user.role.assignment',
  contractActionId: 'action.action_revoke',
};
buttonError = new ApiError('请选择同一角色下需要调整的用户。', 400, undefined, { reasonCode: 'BUSINESS_RULE_FAILED' });
await runtime.runContractAction(revokeRoleAction);
assert.equal(batchMessage.value, buttonError.message);
assert.deepEqual(selectedIds.value, [7, 8, 9]);
buttonError.details = { runtimePatch: { actionFeedback: [{
  schemaVersion: '1.0.0', actionId: revokeRoleAction.contractActionId, status: 'denied',
  reasonCode: 'ROLE_SCOPE', message: '请分开办理采购和仓管。', traceId: 'role-test',
}] } };
await runtime.runContractAction(revokeRoleAction);
assert.equal(batchMessage.value, '请分开办理采购和仓管。');
buttonError = undefined;
const scheduleBatchesAction = {
  ...recordsetAction, key: 'action_schedule', methodName: 'action_schedule',
  label: '确认批量办理', model: 'sc.business.role.change',
  requiresConfirmation: true, confirmationMessage: '按每批预览的用户及权限变化提交后台办理；各批独立处理并遵循企业审批配置。',
};
// The toolbar projection reads the selection length. Replacing a row in the
// same reactive array can preserve the button identity at the same length.
selectedIds.value = [7, 8];
const projectedButton = computed(() => buttonRuntime.toContractActionButton(toolbarRow, new Set()));
const originalButton = projectedButton.value;
selectedIds.value[1] = 9;
assert.equal(projectedButton.value, originalButton);
selectedIds.value = [7, 9];
assert.notEqual(projectedButton.value, originalButton);
for (const stillCurrent of [true, false]) {
  selectedIds.value = [7, 8];
  currentAction = true;
  captured = null;
  batchMessage.value = '';
  const decision = Promise.withResolvers<boolean>();
  confirmBatch = () => decision.promise;
  const pending = runtime.runContractAction(scheduleBatchesAction);
  assert.equal(promptedCount, 2, 'confirmation must identify the number of selected list rows');
  selectedIds.value = [7, 9];
  currentAction = stillCurrent;
  decision.resolve(true);
  await pending;
  assert.equal(captured, null, 'changed batches require a new confirmation');
  assert.match(batchMessage.value, /勾选.*变化.*重新/);
}
currentAction = true;
captured = null;
batchMessage.value = '';
confirmBatch = async () => false;
await runtime.runContractAction(scheduleBatchesAction);
assert.equal(captured, null);
assert.equal(batchMessage.value, '');
confirmBatch = async () => true;
await runtime.runContractAction(scheduleBatchesAction);
assert.deepEqual((captured as unknown as { res_id: number[] }).res_id, [7, 9]);
selectedIds.value = [7];
feedbackMessage = '';

let missingActionExecuted = false;
const missingRuntime = useActionViewActionRuntime({
  captureOperation: () => () => true,
  selectedIds,
  batchBusy: ref(false),
  batchMessage: ref(''),
  pageText: (_key: string, fallback: string) => fallback,
  load: async () => undefined,
  sessionLoadAppInit: async () => undefined,
  recordIntentTrace: () => undefined,
  resolveActionContextRecordId: () => 7,
  resolveOpenNavigation: () => ({ kind: 'none', url: '' }),
  buildRouteTarget: (value: unknown) => value,
  routerPush: async (value: unknown) => value,
  resolveNavigationUrl: (value: string) => value,
  openWindow: () => undefined,
  resolveMissingOpenTargetMessage: () => '',
  resolveExecIds: () => [7],
  resolveRunIds: (ids: number[]) => ids,
  resolveCounters: ({ successCount, failureCount, ok }) => ({
    successCount: successCount + (ok ? 1 : 0),
    failureCount: failureCount + (ok ? 0 : 1),
  }),
  resolveDoneMessage: () => 'missing identity',
  resolveRequiresRecordContextMessage: () => '',
  resolveSelectionBlockMessage: () => '',
  resolveMissingModelMessage: () => '',
  executeProjectionRefresh: async () => undefined,
  executeSceneMutation: async () => undefined,
  executeButton: async () => {
    missingActionExecuted = true;
    return {};
  },
  buildButtonRequest: buildContractActionButtonRequest,
  resolveResponseNavigation: () => ({ nextActionId: null, entryTarget: null }),
  shouldNavigate: () => false,
});
await missingRuntime.runContractAction({ ...action, contractActionId: '' });
assert.equal(missingActionExecuted, false, 'missing canonical actionId must stop before execute_button');

console.log('P0_C_FIX01_ACTION_ID_CHAIN=PASS');

const printRule = decodeContractV2ActionRule({
  ...treeToolbarRule, actionKey: 'report.32', actionId: 'action.report.32', label: 'Partner report',
  intent: 'file.download', backendIdentity: 'ir.actions.report:32', executionScope: 'recordset',
  target: { report_action_id: 32 }, button: {},
});
const reportStore = structuredClone(store);
reportStore.snapshot.actionContract.actionRuleList = [printRule];
const [reportRow] = normalizeV2ActionRows(reportStore);
selectedIds.value = [];
const noSelection = buttonRuntime.toContractActionButton(reportRow, new Set());
assert.equal(noSelection?.enabled, false);
selectedIds.value = [12, 21];
const printAction = buttonRuntime.toContractActionButton(reportRow, new Set());
assert.ok(printAction?.enabled);
assert.equal(printAction.kind, 'report');
await runtime.runContractAction(printAction);
assert.deepEqual(reports, [[printRule.actionId, [12, 21]]]);
reportStore.snapshot.actionContract.actionRuleList = [{ ...printRule, authorizationAllowed: false }];
assert.deepEqual(normalizeV2ActionRows(reportStore), []);
const formReports = buildContractFormActions({
  model: 'res.partner', renderProfile: 'readonly', recordId: 12,
  v2ButtonStatus: { 'btn.report.32': { btnId: 'btn.report.32', visible: true, disabled: false,
    backendIdentity: printRule.backendIdentity } },
  v2ActionRuleList: [{ ...printRule, sourceChannel: 'native_form_toolbar.header',
    executionScope: 'record', selection: 'none' }],
});
assert.equal(formReports.length, 1);
assert.equal(formReports[0].kind, 'report');
assert.equal(formReports[0].enabled, true);
assert.equal(formReports[0].authorityActionId, printRule.actionId);
