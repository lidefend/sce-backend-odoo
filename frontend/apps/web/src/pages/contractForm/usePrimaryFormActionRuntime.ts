import type { ActionResponseNavigationResult } from './useActionResponseNavigation';
import type { ActionFeedbackOwner } from './useNativeActionFeedback';
import { relationActionOrigin, workItemActionOrigin } from './relationActionOrigin';
import { nextTick, type Ref } from 'vue';
import { actionFeedbackFor } from '../../app/contract/actionFeedback';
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
  completeCreatedActivity?: () => boolean;
  errorMessage: Ref<string>;
  executeButtonRequest?: typeof executeButton;
  hasChanges: () => boolean;
  modelName: () => string;
  navigateActionResponseResult: (result: unknown, owner?: ActionFeedbackOwner) => Promise<ActionResponseNavigationResult>;
  navigateCreatedRecord?: (id: number, policy?: ContractAction['refreshPolicy'], recovery?: 'submit', feedback?: { result: unknown; owner: ActionFeedbackOwner }) => Promise<unknown>;
  primaryCreateFooterAction: () => ContractAction | null;
  primarySubmitAction: () => ContractAction | null;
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
  validateSubmissionRequirements?: (action: ContractAction) => boolean;
}) {
  async function executePrimarySubmitAction(
    action: ContractAction,
    resId: number,
    created = false,
    owner = params.beginActionFeedback?.(),
  ) {
    const ownsOperation = () => owner?.owns() !== false;
    if (!action.enabled || params.busyKind.value || !ownsOperation()) return;
    if (!await params.confirmActionSafety(action) || !ownsOperation() || params.busyKind.value) return;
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
      const response = await (params.executeButtonRequest || executeButton)({
        model: action.targetModel || params.modelName(),
        res_id: resId,
        button: {
          name: action.methodName,
          type: action.kind === 'server' ? 'server' : 'object',
          execution_scope: action.executionScope,
          action_id: String(action.authorityActionId || '').trim(),
          backend_identity: String(action.backendIdentity || '').trim(),
          source_widget_id: String(action.sourceWidgetId || '').trim(),
          server_action_id: action.serverActionId || undefined,
          xml_id: action.serverActionXmlId || undefined,
        },
        context: action.context,
        meta: {
          menu_id: Number(params.routeMenuId() || 0) || undefined,
          action_id: params.actionId() || undefined,
          scene_key: String(params.sceneKey?.() || '').trim() || undefined,
          relation_origin: relationActionOrigin(params.currentQuery?.() || {}),
          work_item_origin: workItemActionOrigin(params.currentQuery?.() || {}),
        },
      });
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

  async function runPrimaryFormAction() {
    const footerAction = params.primaryCreateFooterAction();
    if (footerAction) {
      if (!footerAction.enabled) return;
      if (params.validateSubmissionRequirements?.(footerAction) === false) return;
      const owner = params.beginActionFeedback?.();
      if (owner?.owns() === false) return;
      const saved = await params.saveRecord(undefined, { navigateAfterCreate: false });
      if (!saved) return;
      await nextTick();
      if (owner?.owns() === false) return;
      const submittedRecordId = typeof saved === 'number' ? saved : params.recordId.value;
      if (!submittedRecordId) {
        applyFormRuntimeStatusEvent(params, {
          kind: 'status',
          transaction: 'primaryAction',
          status: 'error',
          errorMessage: '操作失败：请先保存记录后再执行',
        });
        return;
      }
      await executePrimarySubmitAction(footerAction, submittedRecordId, true, owner);
      return;
    }
    const submitAction = params.primarySubmitAction();
    if (!submitAction) {
      await params.saveRecord();
      return;
    }
    if (!submitAction.enabled) return;
    if (params.validateSubmissionRequirements?.(submitAction) === false) return;
    const owner = params.beginActionFeedback?.();
    if (owner?.owns() === false) return;
    let submittedRecordId = params.recordId.value;
    if (params.hasChanges()) {
      const saved = await params.saveRecord();
      if (!saved) return;
      await nextTick();
      if (owner?.owns() === false) return;
      submittedRecordId = typeof saved === 'number' ? saved : params.recordId.value;
    }
    if (!submittedRecordId) {
      applyFormRuntimeStatusEvent(params, {
        kind: 'status',
        transaction: 'primaryAction',
        status: 'error',
        errorMessage: '提交失败：请先保存记录后再提交',
      });
      return;
    }
    await executePrimarySubmitAction(submitAction, submittedRecordId, false, owner);
  }

  return {
    executePrimarySubmitAction,
    runPrimaryFormAction,
  };
}
