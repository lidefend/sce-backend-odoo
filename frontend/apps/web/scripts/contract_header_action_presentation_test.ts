import './native_action_notification_test';
import { normalizeActionSemantics } from '@sc/schema';
import assert from 'node:assert/strict';

import { buildContractFormActions, isUnifiedSubmitAction, isUnifiedSubmitMethod, resolveAuthorizedWindowActionTarget } from '../src/pages/contractForm/contractActionPresentation';
import { findRouteAuthority, type RouteAuthorityContract, type RouteAuthorityEntry } from '../src/app/routeAuthority';
import { decodeContractV2ActionRule, decodeContractV2Snapshot } from '../src/app/contracts/v2/schema';
import { createContractV2Store, resolveContractV2ActionRules } from '../src/app/contracts/v2/store';
import { resolvePrimaryCreateFooterAction } from '../src/pages/contractForm/actionContract';
import { groupContractHeaderActions, resolvePrimaryBusinessActionState } from '../src/pages/contractForm/contractHeaderActionPresentation';
import { presentContractHeaderActions } from '../src/pages/contractForm/headerActionPresentation';
import { usePrimaryFormActionRuntime } from '../src/pages/contractForm/usePrimaryFormActionRuntime';
import { useFormActionRuntime } from '../src/pages/contractForm/useFormActionRuntime';
import { buildFormActionExecutionPlan, collectActionParams } from '../src/pages/contractForm/actionExecutionPlan';
import { resolveCanonicalFormActionExecution } from '../src/pages/contractForm/canonicalFormActionExecutor';
import {
  evaluateNativeModifierValue,
  resolveDeclaredModifierFieldValue,
  resolveNativeOccurrenceBehavior,
  resolveNativeRelationActiveActions,
} from '../src/pages/contractForm/nativeLayoutUtils';

const action = (overrides: Record<string, unknown>) => ({
  key: 'action',
  label: 'Action',
  sourceWidgetId: 'page.header',
  level: 'header',
  mutation: true,
  enabled: true,
  presentationTier: 'secondary',
  ...overrides,
}) as never;

const reasonPromptTitles: string[] = [];
assert.deepEqual(await collectActionParams(
  action({
    label: '提交合同',
    requiresReason: true,
    requiredParams: [],
    reasonPresentation: {
      title: '提交合同原因',
      label: '提交原因',
      help: '请说明提交原因。',
      submitLabel: '确认提交',
      cancelLabel: '取消',
    },
  }),
  () => assert.fail('a submitted reason must not be reported missing'),
  async (presentation) => {
    reasonPromptTitles.push(presentation.title);
    return '  合同条款已确认  ';
  },
), { reason: '合同条款已确认' });
assert.deepEqual(reasonPromptTitles, ['提交合同原因']);

let missingReasonCount = 0;
assert.equal(await collectActionParams(
  action({ label: '驳回', requiresReason: true, requiredParams: [] }),
  () => { missingReasonCount += 1; },
  async () => '   ',
), null);
assert.equal(missingReasonCount, 1);

let missingReasonContractCount = 0;
assert.equal(await collectActionParams(
  action({ label: '驳回', requiresReason: true, requiredParams: [] }),
  (failure) => {
    if (failure === 'missing_contract') missingReasonContractCount += 1;
  },
  async () => {
    assert.fail('a missing reason declaration must not open the reason dialog');
  },
), null);
assert.equal(missingReasonContractCount, 1);

let cancelledReasonCount = 0;
assert.equal(await collectActionParams(
  action({
    label: '驳回',
    requiresReason: true,
    requiredParams: ['reason'],
    reasonPresentation: {
      title: '驳回付款申请',
      label: '拒绝原因',
      help: '请说明拒绝原因。',
      submitLabel: '确认驳回',
      cancelLabel: '取消',
    },
  }),
  () => { cancelledReasonCount += 1; },
  async () => null,
), null);
assert.equal(cancelledReasonCount, 0);

for (const [method, expected] of [
  [' action_submit ', true], ['action_submit_progress', true], ['action_confirm', true],
  ['button_confirm', true], ['', false], ['action_delete', false],
] as const) {
  assert.equal(isUnifiedSubmitMethod(method), expected);
  assert.equal(isUnifiedSubmitAction(action({ methodName: method })), expected);
}
assert.equal(isUnifiedSubmitAction(null), false);
assert.equal(isUnifiedSubmitAction(undefined), false);

console.log('[extracted_action_helpers] PASS submit_methods=6');

const activeRelationVisibility = {
  kind: 'any',
  exprs: [
    { kind: 'field_compare', field: 'type', operator: '!=', value: 'pay' },
    { kind: 'field_compare', field: 'state', operator: '!=', value: 'approved' },
    { kind: 'not', expr: { kind: 'field_truthy', field: 'has_active_relation' } },
  ],
};
const modifierMainData = { has_active_relation: true };
const modifierFormData = { type: 'pay', state: 'approved' };
assert.equal(evaluateNativeModifierValue(
  activeRelationVisibility,
  (field) => resolveDeclaredModifierFieldValue(modifierMainData, modifierFormData, field),
), false, 'normalized mainData supplies hidden modifier dependencies omitted from form hydration');
assert.equal(evaluateNativeModifierValue(
  activeRelationVisibility,
  (field) => resolveDeclaredModifierFieldValue(modifierMainData, { ...modifierFormData, has_active_relation: false }, field),
), true, 'hydrated formData remains authoritative when it contains the dependency');

const evaluateDraftModifier = (value: unknown) => evaluateNativeModifierValue(
  value,
  (field) => resolveDeclaredModifierFieldValue({}, { state: 'draft' }, field),
);
assert.deepEqual(resolveNativeOccurrenceBehavior({
  type: 'field', name: 'amount', modifiers: {
    invisible: false,
    readonly: { kind: 'field_compare', field: 'state', operator: '=', value: 'draft' },
    required: true,
  },
}, evaluateDraftModifier), {
  invisible: false,
  readonly: true,
  required: true,
}, 'first same-name occurrence evaluates its own dynamic behavior');
assert.deepEqual(resolveNativeOccurrenceBehavior({
  type: 'field', name: 'amount', modifiers: {
    invisible: { kind: 'field_compare', field: 'state', operator: '=', value: 'done' },
    readonly: false,
    required: false,
  },
}, evaluateDraftModifier), {
  invisible: false,
  readonly: false,
  required: false,
}, 'second same-name occurrence remains independent from the first occurrence');
assert.equal(resolveNativeOccurrenceBehavior({
  type: 'field', name: 'amount', modifiers: {
    invisible: { kind: 'field_compare', field: 'state', operator: '=', value: 'done' },
  },
}, (value) => evaluateNativeModifierValue(value, (field) => field === 'state' ? 'done' : undefined)).invisible, true,
'the occurrence responds to record context changes');
assert.deepEqual(resolveNativeRelationActiveActions({
  type: 'field',
  name: 'partner_id',
  fieldDescriptor: { relationActiveActions: { create: false, write: true } },
}, evaluateDraftModifier), {
  create: false,
  write: true,
}, 'many2one relation actions remain separate from field readonly behavior');
assert.deepEqual(resolveNativeRelationActiveActions({
  type: 'field',
  name: 'partner_id',
  componentConfig: { relationActiveActions: { create: false, write: true } },
}, evaluateDraftModifier), {
  create: null,
  write: null,
}, 'componentConfig is not a fallback authority for relation actions');
assert.deepEqual(resolveNativeRelationActiveActions({
  type: 'field',
  name: 'partner_id',
  fieldDescriptor: {
    relationActiveActions: {
      create: {
        kind: 'field_compare', semantics: 'python', field: 'state', operator: '==', value: 'draft',
      },
      write: {
        kind: 'not',
        expr: {
          kind: 'field_compare', semantics: 'python', field: 'state', operator: '==', value: 'done',
        },
      },
    },
  },
}, evaluateDraftModifier), {
  create: true,
  write: true,
}, 'dynamic relation action expressions evaluate through the shared modifier engine');
assert.deepEqual(resolveNativeRelationActiveActions({
  type: 'field',
  name: 'partner_id',
  fieldDescriptor: { relationActiveActions: { create: true } },
}, evaluateDraftModifier), {
  create: true,
  write: null,
}, 'an undeclared write action is not inferred');
assert.deepEqual(resolveNativeRelationActiveActions({
  type: 'field',
  name: 'partner_id',
  fieldDescriptor: { relationActiveActions: { write: false } },
}, evaluateDraftModifier), {
  create: null,
  write: false,
}, 'an undeclared create action is not inferred');
assert.deepEqual(resolveNativeRelationActiveActions({
  type: 'field',
  name: 'partner_id',
  fieldDescriptor: { relationActiveActions: { create: true, write: false } },
  componentConfig: { relationActiveActions: { create: false, write: true } },
}, evaluateDraftModifier), {
  create: true,
  write: false,
}, 'descriptor declarations win over conflicting componentConfig values');
assert.deepEqual(resolveNativeRelationActiveActions({
  type: 'field',
  name: 'partner_id',
  fieldDescriptor: {},
  componentConfig: { relationActiveActions: { create: true, write: true } },
}, evaluateDraftModifier), {
  create: null,
  write: null,
}, 'a missing descriptor declaration does not fall back to legacy config');
assert.deepEqual(resolveNativeRelationActiveActions({
  type: 'field',
  name: 'tag_ids',
  fieldDescriptor: { relationActiveActions: { create: true } },
}, evaluateDraftModifier), {
  create: true,
  write: null,
}, 'many2many_tags consumes its declared create action only');
assert.throws(
  () => resolveNativeRelationActiveActions({
    type: 'field',
    name: 'partner_id',
    fieldDescriptor: {
      relationActiveActions: {
        create: {
          kind: 'unsupported',
          raw: "context.get('can_create')",
          reason: 'unsupported_expression',
        },
      },
    },
  }, evaluateDraftModifier),
  /原生条件契约不可求值/,
  'a structurally declared unsupported expression fails closed at evaluation instead of enabling the action',
);
assert.deepEqual(resolveNativeRelationActiveActions({
  type: 'field',
  name: 'reference',
  attributes: { can_create: '0' },
}, evaluateDraftModifier), {
  create: null,
  write: null,
}, 'raw unsupported attributes never become relation action verdicts');

const rule = (key: string, sourceWidgetId: string, targetScope: string, overrides: Record<string, unknown> = {}) => ({
  actionId: `action.${key}`,
  actionKey: key,
  backendIdentity: `button:object:action_${key}`,
  label: key,
  triggerType: 'click',
  sourceWidgetId,
  targetScope,
  button: { name: `action_${key}`, type: 'object' },
  presentation: { tier: 'primary' },
  allowed: true,
  enabled: true,
  disabled: false,
  entitlementEvaluated: true,
  ...overrides,
});

const explicitStatuses = (...rows: Array<Record<string, unknown>>) => Object.fromEntries(rows.map((row) => {
  const key = String(row.actionKey || row.key || row.actionId || '').trim();
  return [`btn.${key}`, {
    btnId: `btn.${key}`,
    backendIdentity: String(row.backendIdentity || row.backend_identity || '').trim(),
    visible: true,
    disabled: false,
  }];
}));

const decodeSnapshotWithActions = (actionRuleList: Array<Record<string, unknown>>) => decodeContractV2Snapshot({
  pageInfo: {
    pageId: 'x.document.form', sceneKey: 'x.document.form', pageName: 'Document', model: 'x.document',
    viewType: 'form', layoutType: 'form', renderMode: 'governed', contractVersion: '2.7.0', clientType: 'web_pc',
  },
  layoutContract: {
    pageId: 'x.document.form', layoutType: 'form', adaptMode: 'pc', containerTree: [], layoutHints: {},
  },
  statusContract: {
    globalStatus: { pageVisible: true },
    widgetStatus: [],
    buttonStatus: actionRuleList.map((row) => ({
      btnId: `btn.${String(row.actionKey || row.key || row.actionId || '').trim()}`,
      backendIdentity: String(row.backendIdentity || row.backend_identity || '').trim(),
      visible: true,
      disabled: false,
    })),
    containerStatus: [], selectorStatus: [],
  },
  actionContract: { actionRuleList, dependencyGraph: {} },
  dataContract: { mainData: {}, tableRows: {}, relationRows: {}, dictData: {}, pagination: {}, dataSource: {}, dataMeta: {} },
  runtimeContract: { patchStrategy: 'incremental', cachePolicy: 'etag', optimistic: false, lazyContainer: [], virtualization: {}, retryPolicy: {} },
  meta: {
    etag: 'upc-v2-sha256-test', snapshotId: 'snapshot.upc.v2.test', traceId: 'trace.test', requestId: 'request.test', sourceType: 'ui.contract',
    lifecycle: {
      lifecycleVersion: '1.0.0', stage: 'runtime_delivery',
      definition: { schemaId: 'smart_core.unified_page_contract_v2', schemaVersion: '2.7.0', schemaSha256: 'test', contractVersion: '2.7.0', normativeStatus: 'stable' },
      generation: { generator: 'test', generatorVersion: '2.2.0', sourceType: 'ui.contract', sourceSha256: 'test' },
      runtime: { requestId: 'request.test', traceId: 'trace.test', clientType: 'web_pc', traceSource: 'request_context' },
      integrity: { algorithm: 'sha256', contractSha256: 'test' }, authority: {},
    },
  },
});

const routeEntry = (actionId: number, actionXmlid: string, menuId: number): RouteAuthorityEntry => ({
  action_id: actionId, action_xmlid: actionXmlid, menu_id: menuId, menu_xmlid: menuId ? `menu.${menuId}` : '',
  route_kind: menuId ? 'PRIMARY_NAV' : 'CONTEXTUAL_ROUTE', name: actionXmlid, model: 'x.document',
  view_modes: ['form'], domain: '', context: '', route: '', allowed_operation: '', required_capability: '',
  context_requirements: {}, source: 'test',
});
const routeContract = (entries: RouteAuthorityEntry[]): RouteAuthorityContract => ({
  contract_version: '2.0.0', schema_version: '2.0.0', source: 'test',
  principal_scope: { user_id: 7, company_id: 3, role_code: 'tester' },
  primary_actions: entries.filter((entry) => entry.route_kind === 'PRIMARY_NAV'),
  role_home_actions: [], contextual_actions: entries.filter((entry) => entry.route_kind === 'CONTEXTUAL_ROUTE'),
  admin_actions: [], denied_actions: [], menu_containers: [],
});

const builtRules = [
  rule('normalized-root', 'page.root', 'header'),
  rule('second-primary', 'page.root', 'header'),
  rule('root-header-url', 'page.root', 'header', { button: {}, target: { url: '/integration/status' } }),
  rule('root-page-submit', 'page.root', 'page'),
  rule('root-body', 'page.root', 'body', {
    backendIdentity: 'native_button:object:action_root_body:/form/sheet/button[1]:0',
    nativeIdentity: { canonical_region: 'layout' },
  }),
  rule('root-widget', 'page.root', 'widget', {
    nativeIdentity: { canonical_region: 'stat_buttons' },
  }),
  rule('row-action', 'page.row', 'row'),
];
const built = buildContractFormActions({
  contract: null,
  model: 'res.partner',
  recordId: 7,
  renderProfile: 'readonly',
  sceneReadyActions: [],
  v2ButtonStatus: explicitStatuses(...builtRules),
  workflowActionRows: [],
  v2ActionRuleList: builtRules,
  policyContext: {} as never,
});

const grouped = groupContractHeaderActions({
  actions: [action({ key: 'native-header', sourceWidgetId: 'page.header' }), ...built],
  intakeMode: false,
  nativeTree: true,
  configurationMode: false,
  isSubmitAction: () => false,
});

const readonlyPrimary = action({ key: 'readonly-submit', methodName: 'action_submit', presentationTier: 'primary' });
assert.deepEqual(resolvePrimaryBusinessActionState({
  busy: false, canSave: false, configurationMode: false, hasChanges: false, hasRecord: true,
  intakeMode: false, primaryCreateAction: null, primarySubmitAction: readonlyPrimary,
  quickSubmitDisabled: true,
}), { show: true, disabled: false });
assert.deepEqual(resolvePrimaryBusinessActionState({
  busy: false, canSave: false, configurationMode: false, hasChanges: false, hasRecord: true,
  intakeMode: false, primaryCreateAction: null, primarySubmitAction: { ...readonlyPrimary, enabled: false },
  quickSubmitDisabled: true,
}), { show: true, disabled: true });
assert.deepEqual(resolvePrimaryBusinessActionState({
  busy: false, canSave: false, configurationMode: false, hasChanges: false, hasRecord: true,
  intakeMode: false, primaryCreateAction: null, primarySubmitAction: null,
  quickSubmitDisabled: true,
}), { show: false, disabled: true });
assert.deepEqual(resolvePrimaryBusinessActionState({
  busy: false, canSave: true, configurationMode: false, hasChanges: true, hasRecord: true,
  intakeMode: false, primaryCreateAction: null, primarySubmitAction: readonlyPrimary,
  quickSubmitDisabled: false,
}), { show: true, disabled: true });

assert.deepEqual(built.map((item) => item.key), [
  'normalized-root', 'second-primary', 'root-header-url', 'root-page-submit',
  'root-body', 'root-widget', 'row-action',
], 'equal-tier actions without a priority preserve the declared order');
for (const [mode, targets] of [
  ['none', []], ['partial', ['scene_projection']], ['full', ['scene_projection', 'workbench_projection']],
] as const) {
  const actions = buildContractFormActions({
    contract: null, model: 'res.partner', recordId: 7, renderProfile: 'readonly',
    sceneReadyActions: [], workflowActionRows: [], policyContext: {} as never,
    v2ButtonStatus: explicitStatuses(...builtRules),
    v2ActionRuleList: builtRules.map(row => ({ ...row, refreshMode: mode })),
  });
  assert.deepEqual(actions.find(row => row.key === 'root-body')?.refreshPolicy?.on_success, targets);
}
const reasonRequiredRule = rule('reject_tier', 'page.header', 'page', {
  label: '驳回付款申请',
  targetIds: [],
  dispatchMode: 'server',
  refreshMode: 'partial',
  button: { name: 'reject_tier', type: 'object' },
  presentation: {
    tier: 'secondary',
    requires_reason: true,
    reason_input: {
      title: '驳回付款申请',
      label: '拒绝原因',
      help: '请说明拒绝原因，提交后会正式审批记录。',
      submit_label: '确认驳回',
      cancel_label: '取消',
    },
  },
  allowed: true,
  enabled: true,
});
const reasonRequiredStore = createContractV2Store(
  decodeSnapshotWithActions([reasonRequiredRule]),
);
const reasonRequiredActions = buildContractFormActions({
  contract: null,
  model: 'payment.request',
  recordId: 85,
  renderProfile: 'edit',
  sceneReadyActions: [],
  v2ButtonStatus: explicitStatuses(reasonRequiredRule),
  workflowActionRows: [],
  v2ActionRuleList: resolveContractV2ActionRules(reasonRequiredStore) as Array<Record<string, unknown>>,
  policyContext: {} as never,
});
const reasonRequiredAction = reasonRequiredActions.find((item) => item.key === 'reject_tier');
assert.equal(reasonRequiredAction?.requiresReason, true);
assert.deepEqual(reasonRequiredAction?.reasonPresentation, {
  title: '驳回付款申请',
  label: '拒绝原因',
  help: '请说明拒绝原因，提交后会正式审批记录。',
  submitLabel: '确认驳回',
  cancelLabel: '取消',
});
assert.equal(built.find((item) => item.key === 'root-body')?.level, 'body');
assert.equal(
  built.find((item) => item.key === 'root-body')?.backendIdentity,
  'native_button:object:action_root_body:/form/sheet/button[1]:0',
);
assert.equal(built.find((item) => item.key === 'root-widget')?.level, 'smart');
assert.equal(built.find((item) => item.key === 'row-action')?.level, 'body');
assert.deepEqual(grouped.direct.map((item) => item.key), ['normalized-root', 'native-header']);
assert.deepEqual(grouped.overflow.map((item) => item.key), ['second-primary', 'root-header-url', 'root-page-submit']);
const presented = presentContractHeaderActions({ direct: grouped.direct, overflow: grouped.overflow, excludedKeys: new Set() });
assert.deepEqual(presented.direct.map((item) => item.key), ['normalized-root']);
assert.equal([...presented.direct, ...presented.overflow]
  .filter((item) => item.presentationTier === 'primary' || item.semantic === 'primary_action').length, 1);

const configurationDoesNotClaimPrimary = groupContractHeaderActions({
  actions: [
    action({ key: 'local-mode', label: '字段管理', intent: 'ui.local_mode', enabled: false, presentationTier: 'primary', semantic: 'primary_action' }),
    action({ key: 'business-primary', label: '设置付款条件', intent: 'execute_button', presentationTier: 'primary', semantic: 'primary_action' }),
  ],
  intakeMode: false,
  nativeTree: true,
  configurationMode: false,
  isSubmitAction: () => false,
});
assert.equal(configurationDoesNotClaimPrimary.direct[0]?.key, 'business-primary');
assert.equal(configurationDoesNotClaimPrimary.configuration[0]?.presentationTier, 'overflow');
assert.equal(configurationDoesNotClaimPrimary.configuration[0]?.enabled, false);
let disabledConfigurationIo = 0;
const disabledConfigurationRuntime = useFormActionRuntime({
  confirmActionSafety: async () => { disabledConfigurationIo += 1; return true; },
  applyClientMode: () => { disabledConfigurationIo += 1; },
} as never);
await disabledConfigurationRuntime.runAction(configurationDoesNotClaimPrimary.configuration[0] as never);
assert.equal(disabledConfigurationIo, 0);

const formPrint = rule('form.print', 'page.header', 'page', {
  intent: 'window.print', dispatchMode: 'local', executionScope: 'context',
  backendIdentity: 'contract_action:form.print', button: {}, authorizationAllowed: true,
  presentation: { tier: 'secondary' }, visibleProfiles: ['create', 'edit', 'readonly'],
});
let localPrints = 0;
const localPrintRuntime = useFormActionRuntime({
  busyKind: { value: null }, printCurrentForm: () => { localPrints += 1; },
} as never);
for (const profile of ['readonly', 'edit', 'create'] as const) {
  const [localPrint] = buildContractFormActions({
    model: 'res.partner', recordId: profile === 'create' ? 0 : 7, renderProfile: profile,
    v2ButtonStatus: explicitStatuses(formPrint), v2ActionRuleList: [formPrint],
  });
  assert.equal(localPrint.enabled, true);
  assert.equal(localPrint.kind, 'client');
  await localPrintRuntime.runAction(localPrint);
  await localPrintRuntime.runAction({ ...localPrint, enabled: false });
}
assert.equal(localPrints, 3);

const normalizedWinnerRule = rule('same-action', 'page.root', 'page', {
  label: 'Normalized winner',
  backendIdentity: 'button:object:action_same',
  visibleProfiles: ['readonly'],
  actionSafety: {
    classification: 'danger', requiresConfirm: true,
    confirmMessage: 'Confirm normalized action', reasonCode: 'DANGER_ACTION',
  },
  allowed: true,
  enabled: false,
});
const normalizedWinner = buildContractFormActions({
  contract: null,
  model: 'res.partner',
  recordId: 7,
  renderProfile: 'readonly',
  sceneReadyActions: [action({ key: 'same-action', label: 'scene loser', intent: 'execute_button' })],
  v2ButtonStatus: explicitStatuses(normalizedWinnerRule),
  workflowActionRows: [{
    key: 'same-action', label: 'native loser', kind: 'object', level: 'header',
    payload: { method: 'action_same' }, allowed: false,
  }],
  v2ActionRuleList: [normalizedWinnerRule],
  policyContext: {} as never,
});
assert.equal(normalizedWinner.length, 1);
assert.equal(normalizedWinner[0]?.label, 'Normalized winner');
assert.equal(normalizedWinner[0]?.backendIdentity, 'button:object:action_same');
assert.equal(normalizedWinner[0]?.enabled, false);
assert.equal(normalizedWinner[0]?.authorizationAllowed, false);
assert.deepEqual(normalizedWinner[0]?.visibleProfiles, ['readonly']);
assert.deepEqual(normalizedWinner[0]?.actionSafety, {
  classification: 'danger', requiresConfirm: true,
  confirmMessage: 'Confirm normalized action', reasonCode: 'DANGER_ACTION',
});

const rejectedLegacyFallback = buildContractFormActions({
  contract: null,
  model: 'res.partner',
  recordId: 7,
  renderProfile: 'edit',
  sceneReadyActions: [],
  v2ButtonStatus: {},
  workflowActionRows: [{ key: 'legacy-only', label: 'Legacy only', kind: 'object', level: 'header' }],
  policyContext: {} as never,
});
assert.equal(rejectedLegacyFallback.length, 0, 'V2 form action presentation must reject legacy-only action rows');

const normalizedRecordHandoffRule = rule('open_followup', 'page.header', 'header', {
  label: 'Open follow-up',
  button: {},
  target: { url: '/f/x.followup/new', target: 'self' },
  visibleProfiles: ['readonly'],
  presentation: { tier: 'secondary' },
  allowed: true,
  enabled: true,
});
const normalizedRecordHandoff = buildContractFormActions({
  contract: null,
  model: 'x.document',
  recordId: 81,
  renderProfile: 'readonly',
  sceneReadyActions: [],
  v2ButtonStatus: explicitStatuses(normalizedRecordHandoffRule),
  workflowActionRows: [],
  v2ActionRuleList: [normalizedRecordHandoffRule],
  policyContext: {} as never,
});
assert.equal(normalizedRecordHandoff.length, 1);
assert.equal(normalizedRecordHandoff[0]?.label, 'Open follow-up');
assert.equal(normalizedRecordHandoff[0]?.url, '/f/x.followup/new');
assert.equal(normalizedRecordHandoff[0]?.enabled, true);
assert.deepEqual(normalizedRecordHandoff[0]?.visibleProfiles, ['readonly']);

const governedWindowActionSnapshot = decodeSnapshotWithActions([{
  ...rule('act_619_payment_records', 'page.root', 'page', {
  actionId: 'action.act_619_payment_records',
  backendIdentity: 'window_action:619',
  button: {},
  target: { action_ref: '619', model: 'payment.request', view_type: 'tree', scene_key: 'payment.records' },
  visibleProfiles: ['create', 'edit', 'readonly'],
  presentation: { tier: 'overflow' },
  }),
  targetIds: [], dispatchMode: 'server', refreshMode: 'partial',
}]);
const governedWindowActionRule = governedWindowActionSnapshot.actionContract.actionRuleList[0];
const governedWindowAction = buildContractFormActions({
  model: 'payment.request', recordId: 0, renderProfile: 'create', sceneReadyActions: [],
  v2ButtonStatus: explicitStatuses(governedWindowActionRule),
  v2ActionRuleList: [governedWindowActionRule as unknown as Record<string, unknown>],
  resolveActionReference: (requested) => resolveAuthorizedWindowActionTarget(
    [routeEntry(619, 'smart.action_payment_records', 545)], requested, { query: {} },
  ),
});
assert.equal(governedWindowAction.length, 1, 'the existing Contract V2 action_ref carrier creates one governed adapter');
assert.equal(governedWindowAction[0]?.actionId, 619);
assert.equal(governedWindowAction[0]?.menuId, 545);
assert.equal(governedWindowAction[0]?.backendIdentity, 'window_action:619');
assert.equal(governedWindowAction[0]?.enabled, true);
assert.equal(governedWindowAction[0]?.authorizationAllowed, true);
const governedWindowExecution = resolveCanonicalFormActionExecution(governedWindowActionRule, governedWindowAction);
assert.equal(governedWindowExecution.kind, 'contract-action');
assert.deepEqual(buildFormActionExecutionPlan({
  action: governedWindowAction[0], modelName: 'payment.request', recordId: null,
}), { kind: 'open_action', actionId: 619, menuId: 545, target: undefined, domainRaw: undefined, sceneKey: 'payment.records' });
let governedWindowRoute: Record<string, unknown> | null = null;
const governedWindowRuntime = useFormActionRuntime({
  busyKind: { value: null },
  confirmActionSafety: async () => true,
  currentQuery: () => ({ menu_id: 111, action_id: 222 }),
  sceneKey: () => 'sc.payment.request',
  modelName: () => 'payment.request', recordId: () => null,
  router: { push: async (route: Record<string, unknown>) => { governedWindowRoute = route; } },
} as never);
await governedWindowRuntime.runAction(governedWindowAction[0]);
assert.deepEqual(governedWindowRoute, {
  name: 'page',
  params: { sceneKey: 'payment.records' },
  query: {},
}, 'window action navigation uses the authorized target Scene');

const declaredDraftSave = buildFormActionExecutionPlan({
  action: {
    key: 'leave-for-cross-device-resume',
    label: '保存草稿',
    kind: 'action',
    executionScope: 'record',
    enabled: true,
    actionSemantics: {
      kind: 'persistence',
      purpose: 'save_draft',
      executor: 'record.save',
      origin: 'platform_form_action',
    },
  } as never,
  modelName: 'sample.record',
  recordId: null,
});
assert.equal(declaredDraftSave.kind, 'save', 'record.save semantics, not the business key, define draft persistence');

const directSubmitWithLegacyDraftKey = buildFormActionExecutionPlan({
  action: {
    key: 'save_draft',
    label: '提交',
    kind: 'object',
    executionScope: 'record',
    methodName: 'action_submit',
    targetModel: 'sample.record',
    authorityActionId: 'action.sample_submit',
    backendIdentity: 'native_button:object:action_submit',
    sourceWidgetId: 'page.header',
    enabled: true,
    actionSemantics: {
      kind: 'business',
      purpose: 'submit',
      executor: 'contract.action',
      origin: 'workflow.contract.service',
    },
  } as never,
  modelName: 'sample.record',
  recordId: 17,
});
assert.equal(directSubmitWithLegacyDraftKey.kind, 'record_button');
assert.equal(directSubmitWithLegacyDraftKey.methodName, 'action_submit');
assert.equal(
  buildFormActionExecutionPlan({
    action: {
      key: 'submit_intake',
      label: '提交',
      kind: 'object',
      executionScope: 'record',
      methodName: 'action_submit',
      targetModel: 'sample.record',
      authorityActionId: 'action.sample_submit',
      backendIdentity: 'native_button:object:action_submit',
      sourceWidgetId: 'page.header',
      enabled: true,
      actionSemantics: {
        kind: 'business',
        purpose: 'submit',
        executor: 'contract.action',
        origin: 'workflow.contract.service',
      },
    } as never,
    modelName: 'sample.record',
    recordId: 17,
  }).kind,
  'record_button',
  'submission remains direct and is not converted into a draft save by a legacy key',
);

const recordlessNativeActionSnapshot = decodeSnapshotWithActions([{
  ...rule('enterprise-info', 'page.root', 'page', {
    actionId: 'action.id.965',
    backendIdentity: 'native_button:action:965:/form[1]/sheet[1]/group[1]/button[1]:1',
    executionScope: 'navigation',
    button: { name: '965', type: 'action' },
    target: {
      action_id: 965,
      action_ref: '965',
      model: 'res.company',
      view_type: 'tree',
      entry_target: { type: 'scene', scene_key: 'enterprise.company' },
    },
    visibleProfiles: ['create', 'edit', 'readonly'],
  }),
  targetIds: [], dispatchMode: 'server', refreshMode: 'partial',
}]);
const recordlessNativeActionRule = recordlessNativeActionSnapshot.actionContract.actionRuleList[0];
const invalidExecutionScope = structuredClone(recordlessNativeActionSnapshot);
invalidExecutionScope.actionContract.actionRuleList[0] = {
  ...invalidExecutionScope.actionContract.actionRuleList[0],
  executionScope: 'recordless',
};
assert.throws(
  () => decodeContractV2Snapshot(invalidExecutionScope),
  /executionScope must be record, recordset, navigation, or context/,
  'unknown execution scopes fail closed at the contract boundary',
);
const recordlessNativeActions = buildContractFormActions({
  model: 'res.company', recordId: 0, renderProfile: 'create', sceneReadyActions: [],
  v2ButtonStatus: explicitStatuses(recordlessNativeActionRule),
  v2ActionRuleList: [recordlessNativeActionRule as unknown as Record<string, unknown>],
});
assert.equal(recordlessNativeActions.length, 1);
assert.equal(recordlessNativeActions[0]?.kind, 'action');
assert.equal(recordlessNativeActions[0]?.executionScope, 'navigation');
assert.equal(recordlessNativeActions[0]?.enabled, true);
assert.equal(recordlessNativeActions[0]?.requiresSavedRecord, false);
assert.equal(recordlessNativeActions[0]?.sceneKey, 'enterprise.company');
assert.deepEqual(recordlessNativeActions[0]?.entryTarget, {
  type: 'scene',
  scene_key: 'enterprise.company',
});
assert.deepEqual(buildFormActionExecutionPlan({
  action: recordlessNativeActions[0], modelName: 'res.company', recordId: null,
}), {
  kind: 'open_action',
  actionId: 965,
  menuId: undefined,
  target: undefined,
  domainRaw: undefined,
  entryTarget: { type: 'scene', scene_key: 'enterprise.company' },
  sceneKey: 'enterprise.company',
});
let recordlessNativeRoute: Record<string, unknown> | null = null;
const recordlessNativeRuntime = useFormActionRuntime({
  busyKind: { value: null },
  confirmActionSafety: async () => true,
  currentQuery: () => ({ menu_id: 0, action_id: 966 }),
  sceneKey: () => 'res.company.form',
  modelName: () => 'res.company', recordId: () => null,
  router: { push: async (route: Record<string, unknown>) => { recordlessNativeRoute = route; } },
} as never);
await recordlessNativeRuntime.runAction(recordlessNativeActions[0]);
assert.deepEqual(recordlessNativeRoute, {
  name: 'page',
  params: { sceneKey: 'enterprise.company' },
  query: {},
}, 'a recordless type=action button opens only its route-authority Scene');

const unresolvedRecordlessNativeActions = buildContractFormActions({
  model: 'res.company', recordId: 0, renderProfile: 'create', sceneReadyActions: [],
  v2ButtonStatus: explicitStatuses({
    ...recordlessNativeActionRule,
    target: { action_ref: '965', view_type: 'tree' },
  } as never),
  v2ActionRuleList: [{
    ...recordlessNativeActionRule,
    target: { action_ref: '965', view_type: 'tree' },
  } as unknown as Record<string, unknown>],
});
assert.equal(unresolvedRecordlessNativeActions.length, 1);
assert.equal(unresolvedRecordlessNativeActions[0]?.enabled, false);
assert.equal(unresolvedRecordlessNativeActions[0]?.hint, 'navigation target unresolved');
assert.deepEqual(buildFormActionExecutionPlan({
  action: unresolvedRecordlessNativeActions[0], modelName: 'res.company', recordId: null,
}), { kind: 'disabled' }, 'a missing native action target remains fail closed');

const recordlessServerActionSnapshot = decodeSnapshotWithActions([{
  ...rule('server-refresh', 'page.root', 'page', {
    actionId: 'action.server_refresh',
    backendIdentity: 'native_button:action:7:/form[1]/sheet[1]/group[1]/button[1]:1',
    executionScope: 'context',
    button: { name: '7', type: 'server_action', server_action_id: 7 },
    target: {},
    visibleProfiles: ['create', 'edit', 'readonly'],
  }),
  targetIds: [], dispatchMode: 'server', refreshMode: 'partial',
}]);
const recordlessServerActionRule = recordlessServerActionSnapshot.actionContract.actionRuleList[0];
const recordlessServerActions = buildContractFormActions({
  model: 'res.company', recordId: 0, renderProfile: 'create', sceneReadyActions: [],
  v2ButtonStatus: explicitStatuses(recordlessServerActionRule),
  v2ActionRuleList: [recordlessServerActionRule as unknown as Record<string, unknown>],
});
assert.equal(recordlessServerActions.length, 1);
assert.equal(recordlessServerActions[0]?.kind, 'server');
assert.equal(recordlessServerActions[0]?.executionScope, 'context');
assert.equal(recordlessServerActions[0]?.enabled, true);
assert.equal(recordlessServerActions[0]?.requiresSavedRecord, false);
assert.equal(recordlessServerActions[0]?.serverActionId, 7);
assert.deepEqual(buildFormActionExecutionPlan({
  action: recordlessServerActions[0], modelName: 'res.company', recordId: null,
}), {
  kind: 'record_button',
  model: 'res.company',
  recordId: null,
  methodName: '7',
  buttonType: 'server',
  authorityActionId: 'action.server_refresh',
  backendIdentity: 'native_button:action:7:/form[1]/sheet[1]/group[1]/button[1]:1',
  sourceWidgetId: 'page.root',
  serverActionId: 7,
  serverActionXmlId: '',
  context: {},
  refreshPolicy: { on_success: ['scene_projection'], on_failure: [], mode: 'partial', scope: 'page', debounce_ms: undefined },
});

const boundWindowActionSnapshot = decodeSnapshotWithActions([{
  ...rule('project.project_share_wizard_action', 'page.root', 'page', {
    actionId: 'action.project.project_share_wizard_action',
    backendIdentity: 'window_action:338',
    button: { name: '338', type: 'action' },
    target: {
      action_id: 338,
      xml_id: 'project.project_share_wizard_action',
      model: 'project.share.wizard',
      view_type: 'form',
      context_raw: "{'dialog_size': 'medium'}",
    },
    visibleProfiles: ['readonly'],
  }),
  targetIds: [], dispatchMode: 'server', refreshMode: 'partial',
}]);
const boundWindowActionRule = boundWindowActionSnapshot.actionContract.actionRuleList[0];
const boundWindowActions = buildContractFormActions({
  model: 'project.project', recordId: 2, renderProfile: 'readonly', sceneReadyActions: [],
  v2ButtonStatus: explicitStatuses(boundWindowActionRule),
  v2ActionRuleList: [boundWindowActionRule as unknown as Record<string, unknown>],
  resolveActionReference: () => null,
});
assert.equal(boundWindowActions.length, 1, 'a model-bound action uses its current Contract authority without menu routing');
assert.equal(boundWindowActions[0]?.kind, 'action');
assert.equal(boundWindowActions[0]?.backendIdentity, 'window_action:338');
assert.equal(resolveCanonicalFormActionExecution(boundWindowActionRule, boundWindowActions).kind, 'contract-action');
assert.deepEqual(buildFormActionExecutionPlan({
  action: boundWindowActions[0], modelName: 'project.project', recordId: 2,
}), {
  kind: 'record_button',
  model: 'project.project',
  recordId: 2,
  methodName: '338',
  buttonType: 'action',
  authorityActionId: 'action.project.project_share_wizard_action',
  backendIdentity: 'window_action:338',
  sourceWidgetId: 'page.root',
  serverActionId: null,
  serverActionXmlId: '',
  context: {},
  refreshPolicy: { on_success: ['scene_projection'], on_failure: [], mode: 'partial', scope: 'page', debounce_ms: undefined },
});

const xmlidWindowActionSnapshot = decodeSnapshotWithActions([{
  ...rule('xmlid-window-action', 'page.root', 'page', {
  backendIdentity: 'window_action_ref:base.action_partner_form',
  button: {},
  target: { action_ref: 'base.action_partner_form', model: 'res.partner', view_type: 'form' },
  }),
  targetIds: [], dispatchMode: 'server', refreshMode: 'partial',
}]);
const xmlidWindowActionRule = xmlidWindowActionSnapshot.actionContract.actionRuleList[0];
const xmlidWindowAction = buildContractFormActions({
  model: 'res.partner', recordId: 0, renderProfile: 'create', sceneReadyActions: [],
  v2ButtonStatus: explicitStatuses(xmlidWindowActionRule),
  v2ActionRuleList: [xmlidWindowActionRule as unknown as Record<string, unknown>],
  resolveActionReference: (requested) => resolveAuthorizedWindowActionTarget(
    [routeEntry(88, 'base.action_partner_form', 32)], requested, { query: {} },
  ),
});
assert.equal(xmlidWindowAction.length, 1, 'a legitimate XMLID action_ref carrier must not be discarded');
assert.deepEqual(buildFormActionExecutionPlan({
  action: xmlidWindowAction[0], modelName: 'res.partner', recordId: null,
}), { kind: 'open_action', actionId: 88, menuId: 32, target: undefined, domainRaw: undefined },
'an XMLID resolves only through the authorized menu carrier');

const targetXmlidWindowActionSnapshot = decodeSnapshotWithActions([{
  ...rule('target-xmlid-window-action', 'page.root', 'page', {
    backendIdentity: 'window_action_ref:project.open_view_project_all',
    button: {}, target: { xml_id: 'project.open_view_project_all', model: 'project.project', view_type: 'tree' },
  }),
  targetIds: [], dispatchMode: 'server', refreshMode: 'partial',
}]);
const targetXmlidWindowActionRule = targetXmlidWindowActionSnapshot.actionContract.actionRuleList[0];
const targetXmlidWindowAction = buildContractFormActions({
  model: 'project.project', recordId: 0, renderProfile: 'create', sceneReadyActions: [],
  v2ButtonStatus: explicitStatuses(targetXmlidWindowActionRule),
  v2ActionRuleList: [targetXmlidWindowActionRule as unknown as Record<string, unknown>],
  resolveActionReference: (requested) => resolveAuthorizedWindowActionTarget(
    [routeEntry(91, 'project.open_view_project_all', 44)], requested, { query: {} },
  ),
});
assert.equal(targetXmlidWindowAction[0]?.actionId, 91, 'target.xml_id uses the same authorized resolver');
assert.equal(targetXmlidWindowAction[0]?.menuId, 44);

assert.deepEqual(buildContractFormActions({
  model: 'res.partner', recordId: 0, renderProfile: 'create', sceneReadyActions: [],
  v2ButtonStatus: explicitStatuses(xmlidWindowActionRule),
  v2ActionRuleList: [xmlidWindowActionRule as unknown as Record<string, unknown>],
  resolveActionReference: (requested) => resolveAuthorizedWindowActionTarget([], requested, { query: {} }),
}), [], 'an XMLID absent from the authorized menu carrier remains fail closed');

assert.equal(resolveAuthorizedWindowActionTarget([
  routeEntry(88, 'base.action_partner_form', 32), routeEntry(88, 'base.action_partner_form', 33),
], { actionId: null, actionReference: 'base.action_partner_form', menuId: null }, { query: {} }), null,
'the same action under two menus is an ambiguous authority pair');
assert.deepEqual(resolveAuthorizedWindowActionTarget([
  routeEntry(88, 'base.action_partner_form', 32), routeEntry(88, 'base.action_partner_form', 33),
], { actionId: null, actionReference: 'base.action_partner_form', menuId: 33 }, { query: {} }), { actionId: 88, menuId: 33 },
'an explicit target menu validates one exact authority pair');
assert.ok(findRouteAuthority(routeContract([routeEntry(88, 'base.action_partner_form', 32)]), {
  actionId: 88, menuId: 32, query: { action_id: 88, menu_id: 32 },
}), 'the projected menu/action pair passes the production route authority gate');

const urlWithSingleAuthorizedRoute = buildContractFormActions({
  model: 'x.document', recordId: 7, renderProfile: 'readonly', sceneReadyActions: [],
  v2ButtonStatus: explicitStatuses(normalizedRecordHandoffRule),
  v2ActionRuleList: [normalizedRecordHandoffRule],
  resolveActionReference: (requested) => resolveAuthorizedWindowActionTarget(
    [routeEntry(88, 'base.action_partner_form', 32)], requested, { query: {} },
  ),
});
assert.deepEqual(buildFormActionExecutionPlan({
  action: urlWithSingleAuthorizedRoute[0], modelName: 'x.document', recordId: 7,
}), { kind: 'open_url', url: '/f/x.followup/new', target: 'self' },
'a URL-only action never borrows the principal\'s sole window-action pair');

const contextualEntry = routeEntry(77, 'x.action_contextual', 0);
contextualEntry.context_requirements = { required_query: ['project_id'] };
const contextualRuleSnapshot = decodeSnapshotWithActions([{
  ...rule('contextual-window-action', 'page.root', 'page', {
    backendIdentity: 'window_action:77', button: {}, target: { action_ref: '77' },
  }),
  targetIds: [], dispatchMode: 'server', refreshMode: 'partial',
}]);
const contextualRule = contextualRuleSnapshot.actionContract.actionRuleList[0];
const buildContextualAction = (query: Record<string, unknown>) => buildContractFormActions({
  model: 'x.document', recordId: 7, renderProfile: 'readonly', sceneReadyActions: [],
  v2ButtonStatus: explicitStatuses(contextualRule),
  v2ActionRuleList: [contextualRule as unknown as Record<string, unknown>],
  resolveActionReference: (requested) => resolveAuthorizedWindowActionTarget(
    [contextualEntry], requested, { query },
  ),
});
assert.deepEqual(buildContextualAction({}), [],
'a contextual route missing its required query cannot enter presentation');
assert.equal(buildContextualAction({ project_id: 9 })[0]?.actionId, 77,
'a contextual route enters presentation when its authority context is satisfied');

const emptyWindowActionSnapshot = decodeSnapshotWithActions([{
  ...rule('empty-window-action', 'page.root', 'page', {
    backendIdentity: 'contract_action:empty-window-action', button: {}, target: {},
  }),
  targetIds: [], dispatchMode: 'server', refreshMode: 'partial',
}]);
const emptyWindowActionRule = emptyWindowActionSnapshot.actionContract.actionRuleList[0];
assert.deepEqual(buildContractFormActions({
  model: 'payment.request', recordId: 0, renderProfile: 'create', sceneReadyActions: [],
  v2ButtonStatus: explicitStatuses(emptyWindowActionRule),
  v2ActionRuleList: [emptyWindowActionRule as unknown as Record<string, unknown>],
}), [], 'a genuinely empty open target remains fail closed');

const decodedRuntimeOpenSnapshot = decodeSnapshotWithActions([{
  ...rule('open-runtime-followup', 'page.header', 'page', {
    button: {},
    target: { url: '/f/x.followup/new', target: 'self' },
    presentation: { tier: 'secondary' },
    allowed: true,
    enabled: true,
  }),
  actionId: 'action.open-runtime-followup',
  targetIds: [],
  dispatchMode: 'server',
  refreshMode: 'partial',
}]);
const decodedRuntimeOpenActions = buildContractFormActions({
  contract: null,
  model: 'x.document',
  recordId: 7,
  renderProfile: 'readonly',
  sceneReadyActions: [],
  v2ButtonStatus: explicitStatuses(...decodedRuntimeOpenSnapshot.actionContract.actionRuleList as unknown as Array<Record<string, unknown>>),
  workflowActionRows: [],
  v2ActionRuleList: decodedRuntimeOpenSnapshot.actionContract.actionRuleList as unknown as Array<Record<string, unknown>>,
  policyContext: {} as never,
});
assert.equal(decodedRuntimeOpenActions[0]?.kind, 'open');
assert.equal(decodedRuntimeOpenActions[0]?.url, '/f/x.followup/new');
const explicitEmptyNormalizedAuthority = buildContractFormActions({
  contract: null,
  model: 'res.partner',
  recordId: 7,
  renderProfile: 'edit',
  sceneReadyActions: [],
  v2ButtonStatus: {},
  workflowActionRows: [{ key: 'must-not-leak', label: 'Must not leak', kind: 'object', level: 'header' }],
  v2ActionRuleList: [],
  policyContext: {} as never,
});
assert.deepEqual(explicitEmptyNormalizedAuthority, []);

const sceneCannotCreateAuthority = buildContractFormActions({
  model: 'res.partner', recordId: 7, renderProfile: 'readonly',
  sceneReadyActions: [{
    key: 'scene-only', actionId: 'action.scene-only', backendIdentity: 'button:object:action_scene_only',
    sourceWidgetId: 'page.header', allowed: true, enabled: true, disabled: false, entitlementEvaluated: true,
    target: { method: 'action_scene_only' },
  }],
  v2ButtonStatus: {}, v2ActionRuleList: [],
});
assert.deepEqual(sceneCannotCreateAuthority, [], 'Scene presentation rows cannot create executable authority');

const missingButtonStatusRejected = buildContractFormActions({
  model: 'res.partner', recordId: 7, renderProfile: 'readonly', sceneReadyActions: [],
  v2ButtonStatus: {}, v2ActionRuleList: [rule('missing-status', 'page.header', 'page')],
});
assert.deepEqual(missingButtonStatusRejected, [], 'missing button status must fail closed');

for (const missingKey of ['actionId', 'backendIdentity', 'sourceWidgetId', 'allowed', 'enabled', 'disabled', 'entitlementEvaluated']) {
  const missing = rule(`missing-${missingKey}`, 'page.header', 'page');
  delete missing[missingKey as keyof typeof missing];
  const rejected = buildContractFormActions({
    model: 'res.partner', recordId: 7, renderProfile: 'readonly', sceneReadyActions: [],
    v2ButtonStatus: {}, v2ActionRuleList: [missing],
  });
  assert.deepEqual(rejected, [], `missing ${missingKey} must fail closed`);
}

const duplicateIdentityRejected = buildContractFormActions({
  model: 'res.partner', recordId: 7, renderProfile: 'readonly', sceneReadyActions: [], v2ButtonStatus: {},
  v2ActionRuleList: [
    rule('duplicate-one', 'page.header', 'page', { backendIdentity: 'button:object:duplicate' }),
    rule('duplicate-two', 'page.header', 'page', { backendIdentity: 'button:object:duplicate' }),
  ],
});
assert.deepEqual(duplicateIdentityRejected, [], 'ambiguous backend identity must fail closed');

const statusIdentityMismatchRejected = buildContractFormActions({
  model: 'res.partner', recordId: 7, renderProfile: 'readonly', sceneReadyActions: [],
  v2ButtonStatus: {
    'btn.status-mismatch': {
      btnId: 'btn.status-mismatch', backendIdentity: 'button:object:another_action', visible: true, disabled: false,
    },
  },
  v2ActionRuleList: [rule('status-mismatch', 'page.header', 'page')],
});
assert.deepEqual(statusIdentityMismatchRejected, [], 'status identity mismatch must fail closed');

const deniedBuilt = buildContractFormActions({
  contract: null,
  model: 'res.partner',
  recordId: 0,
  renderProfile: 'create',
  sceneReadyActions: [],
  v2ButtonStatus: { 'btn.denied-page-submit': { visible: true, disabled: true, reasonCode: 'DENIED' } },
  workflowActionRows: [],
  v2ActionRuleList: [rule('denied-page-submit', 'page.root', 'page')],
  policyContext: {} as never,
});
assert.equal(deniedBuilt.length, 1);
assert.equal(deniedBuilt[0]?.enabled, false);
assert.equal(deniedBuilt[0]?.authorizationAllowed, false);
assert.equal(deniedBuilt[0]?.requiresSavedRecord, true);
assert.equal(resolvePrimaryCreateFooterAction({
  actions: deniedBuilt,
}), null);
assert.equal(resolvePrimaryCreateFooterAction({ actions: [] }), null);
const deniedCreatePresentation = groupContractHeaderActions({
  actions: deniedBuilt,
  intakeMode: false,
  nativeTree: true,
  configurationMode: false,
  isSubmitAction: () => true,
});
assert.equal(deniedCreatePresentation.direct[0]?.key, 'denied-page-submit');
assert.equal(deniedCreatePresentation.direct[0]?.enabled, false);

const decodedDeniedRule = decodeContractV2ActionRule({
  ...rule('decoded-denied-submit', 'page.root', 'page'),
  actionId: 'action.decoded-denied-submit',
  backendIdentity: 'button:object:action_decoded_denied_submit',
  targetIds: [],
  dispatchMode: 'server',
  refreshMode: 'partial',
  allowed: false,
  enabled: false,
  disabled: true,
});
assert.equal(decodedDeniedRule.allowed, false);
assert.equal(decodedDeniedRule.enabled, false);
assert.equal(decodedDeniedRule.disabled, true);
assert.equal(decodedDeniedRule.backendIdentity, 'button:object:action_decoded_denied_submit');
const decodedDeniedBuilt = buildContractFormActions({
  contract: null,
  model: 'res.partner',
  recordId: 0,
  renderProfile: 'create',
  sceneReadyActions: [],
  v2ButtonStatus: {
    'btn.decoded-denied-submit': {
      btnId: 'btn.decoded-denied-submit', visible: true, disabled: true, reasonCode: 'DENIED',
    },
  },
  workflowActionRows: [],
  v2ActionRuleList: [decodedDeniedRule as unknown as Record<string, unknown>],
  policyContext: {} as never,
});
assert.equal(decodedDeniedBuilt[0]?.enabled, false);
const deniedExistingBuilt = buildContractFormActions({
  contract: null,
  model: 'res.partner',
  recordId: 7,
  renderProfile: 'edit',
  sceneReadyActions: [],
  v2ButtonStatus: { 'btn.denied-existing-submit': { visible: true, disabled: true, reasonCode: 'DENIED_EXISTING' } },
  workflowActionRows: [],
  v2ActionRuleList: [rule('denied-existing-submit', 'page.root', 'page')],
  policyContext: {} as never,
});
const deniedExistingPresentation = groupContractHeaderActions({
  actions: deniedExistingBuilt,
  intakeMode: false,
  nativeTree: true,
  configurationMode: false,
  isSubmitAction: () => true,
});
assert.equal(deniedExistingPresentation.direct[0]?.key, 'denied-existing-submit');
assert.equal(deniedExistingPresentation.direct[0]?.enabled, false);

const allowedCreateRule = rule('allowed-page-submit', 'page.root', 'page');
const allowedCreateBuilt = buildContractFormActions({
  contract: null,
  model: 'res.partner',
  recordId: 0,
  renderProfile: 'create',
  sceneReadyActions: [],
  v2ButtonStatus: explicitStatuses(allowedCreateRule),
  workflowActionRows: [],
  v2ActionRuleList: [allowedCreateRule],
  policyContext: {} as never,
});
assert.equal(allowedCreateBuilt[0]?.authorizationAllowed, true);
assert.equal(allowedCreateBuilt[0]?.requiresSavedRecord, true);
assert.equal(allowedCreateBuilt[0]?.enabled, false);
const declaredFooterAction = buildContractFormActions({
  contract: null,
  model: 'sc.platform.tenant.onboard.wizard',
  recordId: 0,
  renderProfile: 'create',
  sceneReadyActions: [],
  v2ButtonStatus: explicitStatuses(
    rule('tenant-onboard', 'page.root', 'page', {
      presentation: { tier: 'primary', region: 'footer' },
    }),
  ),
  workflowActionRows: [],
  v2ActionRuleList: [
    rule('tenant-onboard', 'page.root', 'page', {
      presentation: { tier: 'primary', region: 'footer' },
    }),
  ],
  policyContext: {} as never,
})[0];
assert.equal(declaredFooterAction?.level, 'footer');
assert.equal(
  declaredFooterAction?.requiresSavedRecord,
  true,
  'the wizard footer remains executable through the declared save-before-execute path',
);
const allowedCreateAction = resolvePrimaryCreateFooterAction({ actions: allowedCreateBuilt });
assert.equal(allowedCreateAction?.enabled, true);
for (const denial of ['business', 'status']) {
  const denied = buildContractFormActions({
    model: 'res.partner',
    recordId: 0,
    renderProfile: 'create',
    v2ActionRuleList: [{
      ...allowedCreateRule,
      ...(denial === 'business' ? { businessAvailable: false } : {}),
    }],
    v2ButtonStatus: denial === 'status'
      ? { 'btn.allowed-page-submit': { visible: true, disabled: true, reasonCode: 'BLOCKED' } }
      : explicitStatuses(allowedCreateRule),
  });
  assert.equal(denied[0]?.requiresSavedRecord, true);
  assert.equal(denied[0]?.canExecuteAfterSave, false);
  assert.equal(resolvePrimaryCreateFooterAction({ actions: denied }), null);
}
const wizardFooterPrimary = resolvePrimaryCreateFooterAction({
  actions: [
    allowedCreateBuilt[0],
    action({
      key: 'cancel',
      label: '取消',
      level: 'footer',
      kind: 'object',
      methodName: 'object_method',
      selection: 'none',
      presentationTier: 'overflow',
      enabled: false,
      requiresSavedRecord: true,
      authorizationAllowed: true,
    }),
  ],
});
assert.equal(
  wizardFooterPrimary?.key,
  allowedCreateBuilt[0]?.key,
  'a wizard footer primary action must not be discarded because a declared cancel action also exists',
);
const submitPresentation = groupContractHeaderActions({
  actions: allowedCreateBuilt,
  intakeMode: false,
  nativeTree: true,
  configurationMode: false,
  isSubmitAction: () => true,
});
const submittedPrimaryPresentation = presentContractHeaderActions({
  direct: submitPresentation.direct,
  overflow: submitPresentation.overflow,
  excludedKeys: new Set([allowedCreateAction?.key || '']),
});
assert.deepEqual(submittedPrimaryPresentation, { direct: [], overflow: [] });

let saveCalls = 0;
let confirmCalls = 0;
const deniedRuntime = usePrimaryFormActionRuntime({
  primaryCreateFooterAction: () => action({ key: 'denied-runtime', enabled: false }),
  saveRecord: async () => { saveCalls += 1; return 9; },
  confirmActionSafety: async () => { confirmCalls += 1; return true; },
} as never);
await deniedRuntime.runPrimaryFormAction();
assert.equal(saveCalls, 0);
assert.equal(confirmCalls, 0);

const deniedExistingRuntime = usePrimaryFormActionRuntime({
  primaryCreateFooterAction: () => null,
  primarySubmitAction: () => action({ key: 'denied-existing', enabled: false }),
  ensureSavedBeforeRecordAction: async () => { saveCalls += 1; return true; },
  confirmActionSafety: async () => { confirmCalls += 1; return true; },
} as never);
await deniedExistingRuntime.runPrimaryFormAction();
assert.equal(saveCalls, 0);
assert.equal(confirmCalls, 0);

const allowedCreateRuntime = usePrimaryFormActionRuntime({
  busyKind: { value: null },
  primaryCreateFooterAction: () => allowedCreateAction,
  saveRecord: async () => { saveCalls += 1; return 9; },
  confirmActionSafety: async () => { confirmCalls += 1; return false; },
  recordId: { value: 0 },
} as never);
await allowedCreateRuntime.runPrimaryFormAction();
assert.equal(saveCalls, 0, 'cancelling the primary confirmation must not create a record');
assert.equal(confirmCalls, 1);

const intake = groupContractHeaderActions({
  actions: [action({ key: 'normalized-root', sourceWidgetId: 'page.root', level: 'header' })],
  intakeMode: true,
  nativeTree: true,
  configurationMode: false,
  isSubmitAction: () => false,
});
assert.deepEqual(intake, { direct: [], overflow: [], configuration: [] });

console.log('[contract_header_action_presentation_test] PASS real_builder_chain=1 normalized_authority=1 full_snapshot_decode=1 danger_decode=1 submit_true=1 native_fallback=1 root_header_page_object_url=4 body_widget_row_adapters=3 primary=1 config_primary=0 denied_io=0');

// A service-authorized local designer action never requires a saved business row,
// even when its normalized provenance also carries a button name.
const localDesigner = buildContractFormActions({
  model: 'sample.record', recordId: 0, renderProfile: 'create', sceneReadyActions: [],
  v2ButtonStatus: { 'btn.settings': { visible: true, disabled: false, backendIdentity: 'button:object:settings' } },
  v2ActionRuleList: [{ actionId: 'action.settings', actionKey: 'settings', backendIdentity: 'button:object:settings',
    sourceWidgetId: 'page.header', targetScope: 'page', triggerType: 'click', intent: 'ui.local_mode',
    button: { type: 'object', name: 'settings' }, target: { mode: 'form_field_configuration' },
    entitlementEvaluated: true, allowed: true, enabled: true, disabled: false }],
});
assert.equal(localDesigner.length, 1);
assert.equal(localDesigner[0].enabled, true);
assert.equal(localDesigner[0].requiresSavedRecord, false);
assert.deepEqual(buildFormActionExecutionPlan({ action: localDesigner[0], modelName: 'sample.record', recordId: null }),
  { kind: 'local_mode', mode: 'form_field_configuration', toggle: true });
console.log('[contract_header_action_presentation_test] PASS unsaved_designer_entry=1');

// A state-derived hide must never be discarded by the executable adapter.  The
// producer freezes visible:false / ACTION_NOT_VISIBLE_IN_STATE against the fields
// it saw at fetch time; the renderer re-evaluates the declared modifier against
// live values, so the adapter must include the row on the same basis or the form
// renders a button no adapter can execute (the
// CANONICAL_FORM_ACTION_EXECUTION_ADAPTER_MISSING regression).  Authority
// reasons and unresolvable dependencies must still drop the row.
const stateDerivedHeaderRule = rule('state-derived-header', 'page.header', 'page', {
  button: { name: 'action_state_derived_header', type: 'object' },
  visible: { attrs: { invisible: { kind: 'not', expr: { kind: 'field_truthy', field: 'project_id' } } } },
});
const stateDerivedStatus = (patch: Record<string, unknown> = {}) => ({
  'btn.state-derived-header': {
    btnId: 'btn.state-derived-header',
    backendIdentity: 'button:object:action_state-derived-header',
    visible: false, disabled: false, reasonCode: 'ACTION_NOT_VISIBLE_IN_STATE',
    ...patch,
  },
});
const buildStateDerived = (values: Record<string, unknown>, recordId: number, status = stateDerivedStatus()) => (
  buildContractFormActions({
    contract: null, model: 'sc.current.account.workspace', recordId,
    renderProfile: recordId ? 'edit' : 'create', sceneReadyActions: [],
    v2ButtonStatus: status, workflowActionRows: [], v2ActionRuleList: [stateDerivedHeaderRule],
    policyContext: {} as never, values,
  })
);
const stateDerivedUnsaved = buildStateDerived({ project_id: 12 }, 0);
assert.equal(stateDerivedUnsaved.length, 1, 'a state-derived hide must not drop the executable adapter row');
assert.equal(stateDerivedUnsaved[0]?.enabled, false, 'an unsaved record keeps the action non-executable');
assert.equal(stateDerivedUnsaved[0]?.requiresSavedRecord, true);
assert.equal(stateDerivedUnsaved[0]?.hint, 'requires record id');
const stateDerivedSaved = buildStateDerived({ project_id: 12 }, 7);
assert.equal(stateDerivedSaved.length, 1);
assert.equal(stateDerivedSaved[0]?.enabled, true, 'a persisted record makes the declared action executable');
assert.equal(stateDerivedSaved[0]?.requiresSavedRecord, false);
assert.deepEqual(buildStateDerived({}, 7), [], 'an unresolvable declared dependency must still fail closed');
assert.deepEqual(
  buildStateDerived({ project_id: 12 }, 7, stateDerivedStatus({ reasonCode: 'ACTION_NOT_ALLOWED' })), [],
  'an authority reason must still block the adapter row',
);
console.log('[contract_header_action_presentation_test] PASS state_derived_adapter=3');

// CONTRACT-ACT-01: the real contract save producer may change its label; Web
// emphasis must follow normalized intent, never text or array position.
{
  const { resolveCanonicalHeaderActionPresentation } = await import('../src/pages/contractForm/contractFormHeaderCanonicalActions');
  const makeAction = (key: string, label: string, semantics?: Record<string, unknown>) => ({
    key, label, icon: '', tier: 'secondary' as const, visible: true, enabled: true,
    reasonCode: '', visibleProfiles: ['edit' as const], safety: {},
    actionRef: decodeContractV2ActionRule({
      actionId: key, backendIdentity: `contract_action:${key}`, actionKey: key,
      triggerType: 'submit', sourceWidgetId: 'page.root', targetIds: ['page.root'],
      dispatchMode: 'serverBlocking', targetScope: 'page', refreshMode: 'partial',
      intent: 'api.data', target: { model: 'project.project', operation: 'write' },
      ...(semantics ? { actionSemantics: semantics } : {}),
    }),
  });
  const save = makeAction('form.save', 'Persist changes', {
    kind: 'persistence', purpose: 'save_draft', executor: 'record.save',
    origin: 'platform_form_action', operation: 'write',
  });
  const persistedSave = makeAction('form.save', 'Store changes', {
    kind: 'persistence', purpose: 'save', executor: 'record.save',
    origin: 'platform_form_action', operation: 'write',
  });
  const impostor = makeAction('unknown', '保存并审批');
  const present = (actions: typeof save[], renderProfile: 'edit' | 'readonly' = 'edit') => resolveCanonicalHeaderActionPresentation({
    floorplan: null, actions, renderProfile, rendererActive: true, dirty: true,
  });
  assert.equal(present([save, impostor]).direct.filter((item) => item.tier === 'primary').length, 1);
  assert.equal(present([save, impostor]).direct.find((item) => item.tier === 'primary')?.key, 'form.save');
  assert.equal(present([impostor]).direct.some((item) => item.tier === 'primary'), false);
  assert.equal(present([save], 'readonly').direct.length, 0);
  assert.equal(present([persistedSave]).direct[0]?.tier, 'primary');
  assert.equal(present([persistedSave]).direct[0]?.actionRef.actionSemantics?.purpose, 'save');
  console.log('[contract_action_intent] PASS label_independence=2 readonly=1 zero_primary=1');
}

{
  const { readFileSync } = await import('node:fs');
  const { execFileSync } = await import('node:child_process');
  const { resolveCanonicalHeaderActionPresentation: present } = await import('../src/pages/contractForm/contractFormHeaderCanonicalActions');
  const { formClientCommands } = await import('../../../packages/schema/src/actionSemantics');
  const legacy = JSON.parse(readFileSync('frontend/apps/web/scripts/fixtures/contract_act_legacy_runtime_save.json', 'utf8'));
  const oldRule = decodeContractV2ActionRule(legacy.action);
  assert.equal(oldRule.actionSemantics?.purpose, 'save_draft');
  assert.equal(resolveCanonicalFormActionExecution(oldRule, []).kind, 'save');
  // Exercise the actual Python producer, not a fabricated new semantic type.
  const produced = JSON.parse(execFileSync('python3', ['-c', `
import runpy,json
m=runpy.run_path('addons/smart_core/tests/test_unified_page_contract_v2_mobile_compact.py')
a=m['assembler']
rows=[]
for mode in ['create','edit','readonly']:
 c=a.assemble_unified_page_contract_v2({'model':'project.project','view_type':'form','head':{'render_profile':mode},'permissions':{'read':True,'write':True,'create':True},'fields':{'name':{'name':'name','type':'char'}}},source_type='ui.contract',client_type='web_pc',request_id='contract-act-test')
 rows.append([r for r in c['actionContract']['actionRuleList'] if r['actionId']=='form.save'])
print(json.dumps(rows))
`], { encoding: 'utf8' }));
  assert.equal(produced[2].length, 0);
  for (const [index, operation] of ['create', 'write'].entries()) {
    const rule = decodeContractV2ActionRule(produced[index][0]);
    assert.equal(rule.label, '保存');
    assert.equal(rule.actionSemantics?.purpose, 'save');
    assert.equal(rule.actionSemantics?.operation, operation);
    assert.equal(rule.target?.operation, operation);
    assert.equal(rule.backendIdentity, 'contract_action:form.save');
    assert.equal(resolveCanonicalFormActionExecution(rule, []).kind, 'save');
    const action = { key: rule.actionId, label: 'Enregistrer le brouillon', icon: '', tier: 'secondary' as const, visible: true, enabled: true, reasonCode: '', visibleProfiles: ['edit' as const], safety: {}, actionRef: rule };
    const web = present({ floorplan: null, actions: [action], renderProfile: index ? 'edit' : 'create', rendererActive: true, dirty: false, busy: true, busyKind: 'save' });
    assert.equal(web.direct[0].tier, 'primary');
    assert.equal(web.direct[0].enabled, false);
    assert.equal(web.direct[0].loading, true);
    assert.equal(web.direct[0].actionRef, rule);
    const alternate = { overflow: [action], direct: [] }; // data-only alternative terminal arrangement
    assert.equal(alternate.overflow[0].actionRef, web.direct[0].actionRef);
    assert.equal(action.enabled, true, 'projection cannot mutate authority');
    const conflict = decodeContractV2ActionRule({ ...produced[index][0], actionSemantics: { conflict: true } });
    assert.equal(conflict.actionSemanticsInvalid, true);
    assert.equal(resolveCanonicalFormActionExecution(conflict, []).kind, 'error');
    const unknown = { ...action, key: 'unknown', actionRef: { ...rule, actionId: 'unknown', backendIdentity: 'contract_action:unknown', actionSemantics: undefined }, tier: 'secondary' as const };
    assert.equal(present({ floorplan: null, actions: [unknown], renderProfile: 'edit', rendererActive: true, dirty: true }).direct[0].tier, 'secondary');
  }
  assert.equal(formClientCommands.back.actionSemantics.purpose, 'return');
  assert.equal(formClientCommands.discard.actionSemantics.purpose, 'discard_changes');
  console.log('[contract_action_production] PASS real_legacy_input=1 python_producer_modes=3 loading_identity=2 terminal_arrangements=2 conflict=2 unknown=2 client_commands=2');
}

{
  const { resolveCanonicalHeaderActionPresentation: present } = await import('../src/pages/contractForm/contractFormHeaderCanonicalActions');
  const rule = (key: string, purpose?: string) => decodeContractV2ActionRule({
    actionId: key, actionKey: key, backendIdentity: `button:object:${key}`,
    triggerType: 'click', sourceWidgetId: 'page.header', targetIds: [],
    dispatchMode: 'server', targetScope: 'page', refreshMode: 'partial',
    intent: 'execute', button: { name: key, type: 'object' },
    ...(purpose ? { actionSemantics: { kind: 'business', purpose, executor: 'contract.action', origin: 'declared_business_registry' } } : {}),
  });
  const command = (key: string, purpose?: string) => ({
    key, label: '保存 / localized', icon: '', tier: 'primary' as const, visible: true,
    enabled: true, reasonCode: '', visibleProfiles: ['edit' as const, 'readonly' as const],
    safety: { classification: 'danger', requires_confirm: true }, actionRef: rule(key, purpose),
  });
  const submit = command('action_submit', 'submit');
  const approve = command('action_approve', 'approve');
  const cancel = command('action_cancel', 'cancel_record');
  const reject = command('action_reject', 'reject');
  const adapt = (actions: typeof submit[]) => present({ floorplan: null, actions, renderProfile: 'readonly', rendererActive: true, dirty: false });
  assert.equal(adapt([approve]).direct[0].tier, 'primary', 'explicit approval presentation can retain confirmation without being reclassified as rejection');
  assert.equal(adapt([submit, approve]).direct.filter(a => a.tier === 'primary').length, 0, 'conflicting explicit primaries do not silently pick last or first');
  assert.equal(adapt([cancel, reject]).direct.filter(a => a.tier === 'primary').length, 0);
  assert.equal(adapt([command('unknown')]).direct[0].tier, 'secondary');
  const blocked = { ...submit, enabled: false, reasonCode: 'UNSAVED_CHANGES' };
  assert.equal(adapt([blocked]).direct[0].enabled, false);
  assert.equal(adapt([blocked]).direct[0].reasonCode, 'UNSAVED_CHANGES');
  for (const action of [submit, approve, cancel, reject, command('unknown')]) {
    const binding = { key: action.key, backendIdentity: action.actionRef.backendIdentity, enabled: action.enabled, label: action.label } as never;
    const execution = resolveCanonicalFormActionExecution(action.actionRef, [binding]);
    assert.equal(execution.kind, 'contract-action');
    if (execution.kind === 'contract-action') assert.equal(execution.action, binding);
    assert.equal(adapt([action]).direct[0].actionRef, action.actionRef);
  }
  // Lifecycle purposes are consumed, not inferred: a forward step keeps its
  // declared emphasis, a reversal is never auto-promoted, and a purpose outside
  // the published vocabulary stays visibly undeclared.
  const activate = command('action_set_running', 'start_execution');
  const complete = command('action_complete', 'complete');
  const reopen = command('action_reopen', 'reopen');
  assert.equal(activate.actionRef.actionSemantics?.purpose, 'start_execution');
  assert.equal(activate.actionRef.actionSemanticsInvalid, undefined);
  assert.equal(adapt([activate]).direct[0].tier, 'primary');
  assert.equal(adapt([complete]).direct[0].tier, 'primary');
  assert.equal(adapt([reopen]).direct[0].tier, 'secondary');
  assert.equal(adapt([complete, activate]).direct.filter(a => a.tier === 'primary').length, 0);
  const unpublished = command('action_unpublished', 'approve_v2');
  assert.equal(unpublished.actionRef.actionSemanticsInvalid, true);
  assert.equal(adapt([unpublished]).direct[0].tier, 'secondary');
  console.log('[contract_action_business_boundaries] PASS confirmation=1 primary_conflict=1 destructive=2 unknown=1 disabled_reason=1 unchanged_bindings=5 lifecycle_purposes=4 undeclared_purpose=1');
}

for (const purpose of ['pause_execution', 'advance_phase', 'close_record'] as const) {
  const declaration = { kind: 'business', purpose, executor: 'contract.action', origin: 'workflow.contract.service' };
  assert.deepEqual(normalizeActionSemantics({ actionId: purpose, backendIdentity: 'native:declared', actionSemantics: declaration }), declaration);
  assert.equal(normalizeActionSemantics({ actionId: purpose, backendIdentity: 'native:declared', actionSemantics: { ...declaration, executor: 'client.back' } }), undefined);
}
console.log('[project-lifecycle-semantics] PASS declared_pairs=3 rejected_pairs=3');

const declaredHeaderSubmitRule = { ...allowedCreateRule, sourceWidgetId: 'page.header',
  actionSemantics: { kind: 'business', purpose: 'submit', executor: 'contract.action', origin: 'workflow.contract.service' } };
const declaredHeaderSubmit = buildContractFormActions({ model: 'sc.expense.claim', recordId: 0, renderProfile: 'create',
  sceneReadyActions: [], v2ButtonStatus: explicitStatuses(declaredHeaderSubmitRule), v2ActionRuleList: [declaredHeaderSubmitRule] });
assert.equal(resolvePrimaryCreateFooterAction({ actions: declaredHeaderSubmit })?.enabled, true);
assert.equal(resolvePrimaryCreateFooterAction({ actions: declaredHeaderSubmit.map(action => ({ ...action, authorizationAllowed: false })) }), null);
assert.equal(resolvePrimaryCreateFooterAction({ actions: declaredHeaderSubmit.map(action => ({ ...action, actionSemantics: undefined })) }), null);
assert.equal(resolvePrimaryCreateFooterAction({ actions: [...declaredHeaderSubmit, ...declaredHeaderSubmit] }), null);
console.log('[declared-header-create-submit] PASS cases=4');

const nativeHeaderPrimary = {
  ...declaredHeaderSubmit[0],
  actionSemantics: undefined,
  nativeIdentity: { type: 'object', locator: '/form[1]/header[1]/button[1]' },
  presentationTier: 'primary',
};
assert.equal(resolvePrimaryCreateFooterAction({ actions: [nativeHeaderPrimary] })?.enabled, true);
assert.equal(resolvePrimaryCreateFooterAction({ actions: [
  { ...nativeHeaderPrimary, authorizationAllowed: false },
] }), null);
assert.equal(resolvePrimaryCreateFooterAction({ actions: [
  { ...nativeHeaderPrimary, presentationTier: 'secondary' },
] }), null);
assert.equal(resolvePrimaryCreateFooterAction({ actions: [nativeHeaderPrimary, nativeHeaderPrimary] }), null);


const platformSaveRule = {
  actionId: 'form.save',
  actionKey: 'form.save',
  sourceActionKey: 'form.save',
  backendIdentity: 'contract_action:form.save',
  label: '保存草稿',
  intent: 'api.data',
  triggerType: 'submit',
  sourceWidgetId: 'page.root',
  sourceChannel: 'platform_form_action',
  targetScope: 'page',
  target: { model: 'x.document', operation: 'write' },
  button: {},
  actionSemantics: {
    kind: 'persistence',
    purpose: 'save_draft',
    executor: 'record.save',
    origin: 'platform_form_action',
    operation: 'write',
  },
  allowed: true,
  enabled: true,
  disabled: false,
  entitlementEvaluated: true,
};
const platformSaveActions = buildContractFormActions({
  model: 'x.document',
  recordId: 7,
  renderProfile: 'edit',
  sceneReadyActions: [],
  v2ButtonStatus: explicitStatuses(platformSaveRule),
  v2ActionRuleList: [platformSaveRule],
});
assert.equal(platformSaveActions.length, 1);
assert.equal(platformSaveActions[0].authorityActionId, 'form.save');
assert.equal(platformSaveActions[0].label, '保存草稿');
assert.equal(platformSaveActions[0].actionSemantics?.purpose, 'save_draft');
const explicitlyInvalidSave = decodeContractV2ActionRule({
  ...platformSaveRule, targetIds: [], dispatchMode: 'serverBlocking', refreshMode: 'partial',
  actionSemantics: { ...platformSaveRule.actionSemantics, executor: 'record.unlink' },
});
assert.equal(explicitlyInvalidSave.actionSemanticsInvalid, true);
const invalidSaveActions = buildContractFormActions({
  model: 'x.document', recordId: 7, renderProfile: 'edit',
  v2ButtonStatus: explicitStatuses(platformSaveRule), v2ActionRuleList: [explicitlyInvalidSave],
});
assert.equal(invalidSaveActions[0].actionSemantics, undefined,
  'an explicitly invalid save declaration cannot become a legacy save in the executable adapter');
console.log('[platform-form-save] PASS action=form.save purpose=save_draft invalid_semantics_blocked=1');
