import { approvalSelectionKey, approvalStepRoute, matchesReviewDecision, readApprovalFocus, resolveApprovalSelection } from '../src/app/presentation/productMyWorkPresentation';
import assert from 'node:assert/strict';
import { readActionPromptDeclaration } from '../src/app/contract/actionPrompt';

import {
  buildContractFormActions,
  resolveNativeContractActionState,
} from '../src/pages/contractForm/contractActionPresentation';
import { collectActionParams, buildFormActionExecutionPlan } from '../src/pages/contractForm/actionExecutionPlan';
import { useFormActionRuntime } from '../src/pages/contractForm/useFormActionRuntime';
import { resolveCanonicalFormActionExecution } from '../src/pages/contractForm/canonicalFormActionExecutor';
import type { ContractV2ButtonStatus } from '../src/app/contracts/v2/types';

const approveIdentity = 'native_button:object:action_approval_decision:/form[1]/header[1]/button[2]:1';
const rejectIdentity = 'native_button:object:action_approval_reject:/form[1]/header[1]/button[3]:1';

const approveRow = {
  actionId: 'action.action_approval_decision',
  actionKey: 'action_approval_decision',
  backendIdentity: approveIdentity,
  sourceWidgetId: 'page.header',
  label: '审批通过',
  level: 'header',
  targetScope: 'page',
  button: { name: 'action_approval_decision', type: 'object' },
  actionSemantics: {
    kind: 'business', purpose: 'approve', executor: 'contract.action',
    origin: 'workflow.contract.service',
  },
  presentation: { tier: 'primary', semantic: 'default' },
  visibleProfiles: ['edit', 'readonly'],
  allowed: true,
  enabled: true,
  disabled: false,
  entitlementEvaluated: true,
};

const rejectRow = {
  actionId: 'action.action_approval_reject',
  actionKey: 'action_approval_reject',
  backendIdentity: rejectIdentity,
  sourceWidgetId: 'page.header',
  label: '驳回',
  level: 'header',
  targetScope: 'page',
  button: { name: 'action_approval_reject', type: 'object' },
  actionSemantics: {
    kind: 'business', purpose: 'reject', executor: 'contract.action',
    origin: 'workflow.contract.service',
  },
  required_params: [],
  presentation: {
    tier: 'secondary',
    semantic: 'destructive',
    requires_reason: false,
    reason_input: {
      title: '驳回付款申请',
      label: '驳回意见（选填）',
      help: '可直接驳回。填写的意见会保存在本步审批记录中。',
      submit_label: '确认驳回',
      cancel_label: '取消',
    },
  },
  visibleProfiles: ['edit', 'readonly'],
  allowed: true,
  enabled: true,
  disabled: false,
  entitlementEvaluated: true,
};

const statuses: Record<string, ContractV2ButtonStatus> = {
  approve: {
    btnId: 'btn.action_approval_decision',
    backendIdentity: approveIdentity,
    visible: true,
    disabled: false,
  },
  reject: {
    btnId: 'btn.action_approval_reject',
    backendIdentity: rejectIdentity,
    visible: true,
    disabled: false,
  },
};

const actions = buildContractFormActions({
  model: 'payment.request',
  recordId: 41,
  renderProfile: 'readonly',
  sceneReadyActions: [],
  v2ButtonStatus: statuses,
  v2ActionRuleList: [approveRow, rejectRow],
});

assert.deepEqual(
  actions.map((action) => action.key),
  ['action_approval_decision', 'action_approval_reject'],
  'the consumer must present the two delivered decision actions in declared order',
);
const prioritizedActions = buildContractFormActions({
  model: 'payment.request',
  recordId: 41,
  renderProfile: 'readonly',
  sceneReadyActions: [],
  v2ButtonStatus: statuses,
  v2ActionRuleList: [
    { ...approveRow, label: 'A low priority', presentation_priority: 10 },
    { ...rejectRow, label: 'Z high priority', presentation: { ...rejectRow.presentation, tier: 'primary' }, presentation_priority: 400 },
  ],
});
assert.deepEqual(
  prioritizedActions.map((action) => action.key),
  ['action_approval_reject', 'action_approval_decision'],
  'declared presentation priority must precede local label ordering within one tier',
);
const equalPriorityActions = buildContractFormActions({
  model: 'payment.request',
  recordId: 41,
  renderProfile: 'readonly',
  sceneReadyActions: [],
  v2ButtonStatus: statuses,
  v2ActionRuleList: [
    { ...rejectRow, label: 'Z declared first', presentation: { ...rejectRow.presentation, tier: 'primary' }, presentation_priority: 100 },
    { ...approveRow, label: 'A declared second', presentation_priority: 100 },
  ],
});
assert.deepEqual(
  equalPriorityActions.map((action) => action.key),
  ['action_approval_reject', 'action_approval_decision'],
  'equal declared priority must preserve contract declaration order instead of sorting by label',
);
const approve = actions.find((action) => action.key === 'action_approval_decision');
const reject = actions.find((action) => action.key === 'action_approval_reject');
assert.equal(approve?.enabled, true);
assert.equal(approve?.actionSemantics?.purpose, 'approve');
assert.equal(reject?.enabled, true);
assert.equal(reject?.actionSemantics?.purpose, 'reject');
assert.equal(reject?.requiresReason, false);
assert.deepEqual(reject?.requiredParams, []);
assert.deepEqual(reject?.reasonPresentation, {
  title: '驳回付款申请',
  label: '驳回意见（选填）',
  help: '可直接驳回。填写的意见会保存在本步审批记录中。',
  submitLabel: '确认驳回',
  cancelLabel: '取消',
});

assert.deepEqual(
  resolveCanonicalFormActionExecution(approveRow, actions),
  { kind: 'contract-action', action: approve },
  'the renderer must resolve the exact delivered backend identity',
);
assert.deepEqual(
  buildFormActionExecutionPlan({
    action: approve!,
    modelName: 'payment.request',
    recordId: 41,
  }),
  {
    kind: 'record_button',
    model: 'payment.request',
    recordId: 41,
    methodName: 'action_approval_decision',
    buttonType: 'object',
    authorityActionId: 'action.action_approval_decision',
    backendIdentity: approveIdentity,
    sourceWidgetId: 'page.header',
    serverActionId: null,
    serverActionXmlId: '',
    context: {},
    refreshPolicy: undefined,
  },
  'execution must use the delivered rule rather than infer a method from the model',
);
assert.deepEqual(
  buildFormActionExecutionPlan({
    action: reject!,
    modelName: 'payment.request',
    recordId: 41,
  }),
  {
    kind: 'record_button',
    model: 'payment.request',
    recordId: 41,
    methodName: 'action_approval_reject',
    buttonType: 'object',
    authorityActionId: 'action.action_approval_reject',
    backendIdentity: rejectIdentity,
    sourceWidgetId: 'page.header',
    serverActionId: null,
    serverActionXmlId: '',
    context: {},
    refreshPolicy: undefined,
  },
  'a reason-bearing decision must still execute as a declared record button',
);

let missingReason = '';
assert.equal(
  await collectActionParams({ ...reject!, requiresReason: true }, (reason) => { missingReason = reason; }, async () => '   '),
  null,
  'an empty required decision reason must prevent execution',
);
assert.equal(missingReason, 'missing_reason');
assert.deepEqual(
  await collectActionParams(reject!, () => assert.fail('a filled reason must pass'), async () => '  依据不足  '),
  { reason: '依据不足' },
  'the declared reason input must be collected without a model-specific branch',
);

let missingReasonRequests = 0;
const cancelledRejectRuntime = useFormActionRuntime({
  busyKind: { value: null },
  collectActionParams: async () => null,
  confirmActionSafety: async () => true,
  ensureSavedBeforeRecordAction: async () => true,
  executeRecordButton: async () => {
    missingReasonRequests += 1;
    throw new Error('missing reason must not issue a request');
  },
  modelName: () => 'payment.request',
  recordId: () => 41,
} as never);
await cancelledRejectRuntime.runAction(reject!);
assert.equal(missingReasonRequests, 0, 'cancelling the dialog must stop before execute_button');

let capturedRejectRequest: Record<string, unknown> | null = null;
let filledReasonRequests = 0;
let filledReasonCollections = 0;
let filledReasonSaveChecks = 0;
let filledCacheInvalidations = 0;
const filledRejectRuntime = useFormActionRuntime({
  actionId: () => 0,
  applyProjectionRefreshPolicy: async () => {},
  busyKind: { value: null },
  collectActionParams: async () => {
    filledReasonCollections += 1;
    return { reason: '依据不足' };
  },
  confirmActionSafety: async () => true,
  currentQuery: () => ({}),
  ensureSavedBeforeRecordAction: async () => {
    filledReasonSaveChecks += 1;
    return true;
  },
  errorMessage: { value: '' },
  executeRecordButton: async (request) => {
    filledReasonRequests += 1;
    capturedRejectRequest = request as unknown as Record<string, unknown>;
    return { result: { type: 'noop' } };
  },
  executeSceneMutation: async () => ({}),
  invalidateRecordContractCache: () => { filledCacheInvalidations += 1; },
  modelName: () => 'payment.request',
  navigateActionResponseResult: async () => false,
  recordId: () => 41,
  reload: async () => {},
  routeMenuId: () => undefined,
  status: { value: null },
  submissionFeedback: { value: null },
} as never);
await filledRejectRuntime.runAction(reject!);
assert.equal(filledReasonSaveChecks, 1, 'a reason-bearing record action must pass the save precondition once');
assert.equal(filledReasonCollections, 1, 'a filled reason must be collected exactly once');
assert.equal(filledReasonRequests, 1, 'a filled reason must issue exactly one execute_button request');
assert.equal(filledCacheInvalidations, 1, 'a successful record action must invalidate record-specific contract cache');
assert.equal(
  (capturedRejectRequest as { action_params?: Record<string, unknown> } | null)?.action_params?.reason,
  '依据不足',
  'the declared reason must be carried by the same execute_button request as its action identity',
);

assert.deepEqual(
  resolveNativeContractActionState(approve, true),
  { disabled: true, title: '' },
  'a busy form must disable the decision control',
);

const staleActions = buildContractFormActions({
  model: 'payment.request',
  recordId: 41,
  renderProfile: 'readonly',
  sceneReadyActions: [],
  v2ButtonStatus: {
    ...statuses,
    approve: { ...statuses.approve, visible: false },
    reject: { ...statuses.reject, visible: false },
  },
  v2ActionRuleList: [approveRow, rejectRow],
});
assert.deepEqual(
  staleActions,
  [],
  'a completed or no-longer-authorized task must remove both decision controls',
);

const review = { decisions: [{ method: 'current_decision', purpose: 'approve' as const, source_key: 'work_step' }] };
const delivered = { button: { name: 'current_decision', type: 'object' }, sourceActionKey: 'work_step' };
assert.equal(matchesReviewDecision(review, delivered)?.purpose, 'approve');
assert.equal(matchesReviewDecision({}, delivered), undefined);
assert.equal(matchesReviewDecision(review, { ...delivered, sourceActionKey: 'ordinary' }), undefined);
assert.equal(matchesReviewDecision(review, { ...delivered, button: { type: 'object', name: 'validate_tier' } }), undefined);
assert.equal(matchesReviewDecision(review, { ...delivered, button: { type: 'action', name: 'current_decision' } }), undefined);
const optional = readActionPromptDeclaration({ presentation: {
  requires_reason: false, reason_input: { label: '审批意见' },
} });
assert.equal(optional.optionalReason, true);
assert.equal(optional.requiresReason, false);
assert.equal(readActionPromptDeclaration(rejectRow).optionalReason, true);
assert.deepEqual(await collectActionParams(reject!, () => assert.fail(), async prompt => {
  assert.equal(prompt.optional, true);
  return '   ';
}), {});
assert.equal(await collectActionParams(reject!, () => assert.fail(), async () => null), null);
assert.equal(readActionPromptDeclaration({ presentation: { requires_reason: false } }).optionalReason, false);
assert.equal(readActionPromptDeclaration({ presentation: { reason_input: { label: '说明' } } }).optionalReason, false);
const queue = [21, 22, 23].map(id => ({ key: String(id), target: { work_item_origin: { source: 'tier.review', id } } }));
const published = { title: '我的审批', route: '/s/my_approval.workspace' };
const origin = queue[1].target.work_item_origin;
const href = approvalStepRoute(published, origin);
assert.equal(href, published.route + '?work_item_id=22');
const focus = readApprovalFocus(new URL(href, 'https://fixture.invalid').searchParams.get('work_item_id'));
assert.equal(resolveApprovalSelection(queue, '', -1, { focus_step: focus }), queue[1]);
assert.equal(approvalStepRoute(undefined, origin), '');
assert.equal(approvalStepRoute(published, undefined), '');
assert.equal(approvalStepRoute(published, { ...origin, source: 'mail.activity' }), '');
assert.equal(approvalStepRoute(published, { ...origin, id: 0 }), '');
assert.equal(readApprovalFocus(undefined), undefined);
assert.equal(readApprovalFocus('22', 'tier.review'), 22);
assert.throws(() => readApprovalFocus('22', 'mail.activity'), /链接无效/);
assert.throws(() => readApprovalFocus(undefined, 'tier.review'), /链接无效/);
for (const raw of [null, '', '0', '-1', '22.0', '0x16', '2e1', '9007199254740992', ['22', '23']]) {
  assert.throws(() => readApprovalFocus(raw), /链接无效/);
}
assert.equal(resolveApprovalSelection([{ key: '22', target: { work_item_origin: { source: 'mail.activity', id: 22 } } }],
  '', -1, { focus_step: 22 }), undefined);
assert.equal(resolveApprovalSelection(queue, '20', 1, { result_step: 20 }), undefined);
assert.equal(resolveApprovalSelection(queue, approvalSelectionKey(queue[1]), 1, { result_step: 22 }), queue[1]);
assert.equal(resolveApprovalSelection(queue, '', -1, {}), queue[0]);
assert.equal(resolveApprovalSelection(queue, '', -1, { focus_step: 23 }), queue[2]);
assert.equal(resolveApprovalSelection(queue, '', -1, { focus_step: 20 }), undefined);
assert.equal(resolveApprovalSelection(queue, '20', 1, {}), undefined);
assert.equal(resolveApprovalSelection(queue, approvalSelectionKey(queue[1]), 0, {}), queue[1]);
assert.equal(resolveApprovalSelection(queue, '20', 1, { result_step: 20 }, 20), queue[1]);
assert.equal(resolveApprovalSelection(queue, '20', 3, { result_step: 20 }, 20), queue[2]);
assert.equal(resolveApprovalSelection([], '20', 0, { result_step: 20 }, 20), undefined);
const sameRound = [101, 103].map(id => ({
  key: 'sc.general.contract:4:101', target: { work_item_origin: { source: 'tier.review', id } },
}));
const oldSelection = approvalSelectionKey(sameRound[0]);
const rotated = [queue[0], sameRound[1]];
assert.notEqual(approvalSelectionKey(sameRound[1]), oldSelection);
assert.equal(resolveApprovalSelection(sameRound, oldSelection, 0, {}), sameRound[0]);
assert.equal(resolveApprovalSelection(rotated, oldSelection, 1, {}), undefined);
assert.equal(resolveApprovalSelection(rotated, oldSelection, 1, { result_step: 101 }), undefined);
assert.equal(resolveApprovalSelection(rotated, oldSelection, 1, { result_step: 101 }, 103), undefined);
assert.equal(resolveApprovalSelection(rotated, oldSelection, 1, { result_step: 101 }, 101), sameRound[1]);
assert.equal(resolveApprovalSelection(rotated, oldSelection, 1, { focus_step: 101 }), undefined);
assert.equal(approvalSelectionKey({ key: sameRound[0].key, target: {} }), sameRound[0].key);
console.log('[approval_contract_closure_test] PASS cases=54');
