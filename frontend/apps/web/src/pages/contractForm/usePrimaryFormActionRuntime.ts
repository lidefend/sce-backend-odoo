import type { ActionResponseNavigationResult } from './useActionResponseNavigation';
import type { ActionFeedbackOwner } from './useNativeActionFeedback';
import { buildFormActionExecutionPlan, buildFormButtonRequest } from './actionExecutionPlan';
import { nextTick, type Ref } from 'vue';
import { actionFeedbackFor } from '../../app/contract/actionFeedback';
import { contractActionConfirmationPrompt } from '../../app/contract/actionPrompt';
import { executeButton } from '../../api/executeButton';
import { sanitizeUiErrorMessage } from './fieldUtils';
import {
  applyFormRuntimeStatusEvent,
  beginFormRuntimeBusy,
} from './runtimeStateApplier';
import type { BusyKind, ContractAction, SubmissionFeedback, UiStatus } from './types';

export function usePrimaryFormActionRuntime(params: {
  beginActionFeedback?: () => ActionFeedbackOwner;
  actionId: () => number;
  applyProjectionRefreshPolicy: (policy?: ContractAction['refreshPolicy'], ownsOperation?: () => boolean) => Promise<void>;
  busyKind: Ref<BusyKind>;
  busyActionIdentity?: Ref<string>;
  confirmActionSafety: (action: ContractAction) => Promise<boolean>;
  collectActionParams?: (action: ContractAction) => Promise<Record<string, unknown> | null>;
  completeCreatedActivity?: () => boolean;
  errorMessage: Ref<string>;
  executeButtonRequest?: typeof executeButton;
  ensureSavedBeforeRecordAction: () => Promise<boolean>;
  modelName: () => string;
  navigateActionResponseResult: (result: unknown, owner?: ActionFeedbackOwner) => Promise<ActionResponseNavigationResult>;
  navigateCreatedRecord?: (id: number, policy?: ContractAction['refreshPolicy'], recovery?: 'submit', feedback?: { result: unknown; owner: ActionFeedbackOwner }) => Promise<unknown>;
  primaryCreateFooterAction: () => ContractAction | null;
  primarySubmitAction: () => ContractAction | null;
  resolveSavedRecordAction?: (id: number, original: ContractAction) => Promise<ContractAction | null>;
  recordId: Ref<number>;
  reload: () => Promise<void>;
  routeMenuId: () => unknown;
  sceneKey?: () => string;
  currentQuery?: () => Record<string, unknown>;
  saveRecord: (
    refreshPolicy?: ContractAction['refreshPolicy'],
    options?: { navigateAfterCreate?: boolean },
  ) => Promise<boolean | number>;
  status: Ref<UiStatus>;
  submissionFeedback: Ref<SubmissionFeedback>;
  validationErrors: Ref<string[]>;
  validateCreateFieldsBeforeConfirmation?: (ownsSurface: () => boolean) => Promise<boolean>;
  validateSubmissionRequirements?: (action: ContractAction) => boolean;
}) {
  let running = false;

  function promptSignature(action: ContractAction) {
    return JSON.stringify([
      contractActionConfirmationPrompt(action),
      action.requiredParams,
      action.requiresReason,
      action.reasonPresentation,
    ]);
  }

  async function preparePrimaryAction(action: ContractAction, owner?: ActionFeedbackOwner) {
    if (!action.enabled || params.busyKind.value || owner?.owns() === false) return null;
    if (!await params.confirmActionSafety(action) || owner?.owns() === false) return null;
    const actionParams = await (params.collectActionParams?.(action) ?? Promise.resolve({}));
    return owner?.owns() === false ? null : actionParams;
  }

  async function submitPreparedAction(
    action: ContractAction,
    resId: number,
    actionParams: Record<string, unknown>,
    created: boolean,
    owner?: ActionFeedbackOwner,
  ) {
    const ownsOperation = () => owner?.owns() !== false;
    if (params.busyKind.value || !ownsOperation()) return;
    const plan = buildFormActionExecutionPlan({ action, modelName: params.modelName(), recordId: resId });
    if (plan.kind !== 'record_button') return;
    const actionIdentity = String(action.backendIdentity || action.key || '').trim();
    const releaseBusy = beginFormRuntimeBusy(params, 'primaryAction', 'action', actionIdentity);
    const recoverCreatedSubmit = async () => {
      if (created && params.navigateCreatedRecord && ownsOperation()) {
        const navigated = await params.navigateCreatedRecord(resId, action.refreshPolicy, 'submit', owner ? { result: null, owner } : undefined);
        if (navigated === true) params.completeCreatedActivity?.();
      }
    };
    let committed = false;
    try {
      const response = await (params.executeButtonRequest || executeButton)(buildFormButtonRequest(plan, {
        actionId: params.actionId(), menuId: params.routeMenuId(),
        sceneKey: params.sceneKey?.(), query: params.currentQuery?.() || {},
      }, action.executionScope, actionParams));
      if (!ownsOperation()) return;
      const feedback = actionFeedbackFor(response, action.authorityActionId);
      if (feedback && feedback.status !== 'success') {
        params.submissionFeedback.value = { kind: 'error', message: feedback.message };
        await recoverCreatedSubmit();
        return;
      }
      committed = true;
      const result = response?.result;
      const navigation = await params.navigateActionResponseResult(result, owner);
      if (navigation === 'invalidated') return;
      if (navigation) {
        if (created) params.completeCreatedActivity?.();
        return;
      }
      if (!ownsOperation()) return;
      if (created && params.navigateCreatedRecord) {
        const navigated = await params.navigateCreatedRecord(resId, action.refreshPolicy, undefined, owner ? { result, owner } : undefined);
        if (navigated === true) params.completeCreatedActivity?.();
        return;
      }
      if (action.refreshPolicy) {
        await params.applyProjectionRefreshPolicy(action.refreshPolicy, ownsOperation);
      } else {
        await params.reload();
      }
      if (!ownsOperation()) return;
      if (feedback?.message) params.submissionFeedback.value = { kind: 'success', message: feedback.message };
      await owner?.publish(result);
    } catch (err) {
      if (!ownsOperation()) return;
      if (committed) {
        params.submissionFeedback.value = { kind: 'warn', message: '操作已完成，但页面未能更新，请重新加载查看。' };
        return;
      }
      const feedback = actionFeedbackFor(err, action.authorityActionId);
      if (feedback && feedback.status !== 'success') {
        params.submissionFeedback.value = { kind: 'error', message: feedback.message };
        await recoverCreatedSubmit();
        return;
      }
      const message = sanitizeUiErrorMessage(err instanceof Error ? err.message : err, '提交失败，请检查填写内容');
      params.validationErrors.value = [message];
      params.submissionFeedback.value = { kind: 'error', message: '提交失败，请检查填写内容' };
      applyFormRuntimeStatusEvent(params, {
        kind: 'status',
        transaction: 'primaryAction',
        status: 'error',
      });
      await recoverCreatedSubmit();
    } finally {
      releaseBusy();
    }
  }

  async function executePrimarySubmitAction(action: ContractAction, resId: number, created = false) {
    if (running) return;
    running = true;
    try {
      const owner = params.beginActionFeedback?.();
      const actionParams = await preparePrimaryAction(action, owner);
      if (actionParams) await submitPreparedAction(action, resId, actionParams, created, owner);
    } finally {
      running = false;
    }
  }

  async function runPrimaryFormAction() {
    if (running) return;
    running = true;
    try {
      const footerAction = params.primaryCreateFooterAction();
      const action = footerAction || params.primarySubmitAction();
      if (!action) {
        await params.saveRecord();
        return;
      }
      if (!action.enabled || params.validateSubmissionRequirements?.(action) === false) return;
      const owner = params.beginActionFeedback?.();
      if (footerAction && contractActionConfirmationPrompt(action)) {
        const valid = await params.validateCreateFieldsBeforeConfirmation?.(() => owner?.owns() !== false);
        if (valid === false) return;
      }
      const actionParams = await preparePrimaryAction(action, owner);
      if (actionParams === null || owner?.owns() === false || params.busyKind.value) return;
      let submittedRecordId = params.recordId.value;
      if (footerAction) {
        const saved = await params.saveRecord(undefined, { navigateAfterCreate: false });
        if (!saved) return;
        submittedRecordId = typeof saved === 'number' ? saved : params.recordId.value;
      } else {
        if (!await params.ensureSavedBeforeRecordAction()) return;
        submittedRecordId = params.recordId.value;
      }
      await nextTick();
      if (owner?.owns() === false) return;
      if (!submittedRecordId) {
        applyFormRuntimeStatusEvent(params, {
          kind: 'status',
          transaction: 'primaryAction',
          status: 'error',
          errorMessage: footerAction
            ? '操作失败：请先保存记录后再执行'
            : '提交失败：请先保存记录后再提交',
        });
        return;
      }
      if (!footerAction) {
        await submitPreparedAction(action, submittedRecordId, actionParams, false, owner);
        return;
      }
      let savedAction: ContractAction | null = null;
      try {
        savedAction = await params.resolveSavedRecordAction?.(submittedRecordId, action) ?? null;
      } catch {
        // Preserve the saved record even if its action contract cannot be read.
      }
      if (owner?.owns() === false) return;
      let savedParams = null;
      if (savedAction?.enabled && params.validateSubmissionRequirements?.(savedAction) !== false) {
        savedParams = promptSignature(savedAction) === promptSignature(action)
          ? actionParams : await preparePrimaryAction(savedAction, owner);
      }
      if (savedAction && savedParams !== null) {
        await submitPreparedAction(savedAction, submittedRecordId, savedParams, true, owner);
      } else if (owner?.owns() !== false) {
        params.submissionFeedback.value = {
          kind: 'warn',
          message: savedAction?.hint || '记录已保存，当前未执行后续操作。',
        };
        const navigated = await params.navigateCreatedRecord?.(submittedRecordId, action.refreshPolicy, 'submit');
        if (navigated === true) params.completeCreatedActivity?.();
      }
    } finally {
      running = false;
    }
  }

  return {
    executePrimarySubmitAction,
    runPrimaryFormAction,
  };
}
