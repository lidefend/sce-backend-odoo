import type { ActionResponseNavigationResult } from './useActionResponseNavigation';
import type { ActionFeedbackOwner } from './useNativeActionFeedback';
import type { Ref } from 'vue';
import type { Router, LocationQueryRaw } from 'vue-router';
import { actionFeedbackFor } from '../../app/contract/actionFeedback';
import { executeButton } from '../../api/executeButton';
import { pickContractNavQuery } from '../../app/navigationContext';
import { buildEntryTargetRouteTarget } from '../../app/routeQuery';
import { contractGapError, isContractGapError } from '../../app/contract/contractGap';
import { buildFormActionExecutionPlan, buildFormButtonRequest } from './actionExecutionPlan';
import {
  applyFormRuntimeStatusEvent,
  beginFormRuntimeBusy,
} from './runtimeStateApplier';
import type { BusyKind, ContractAction, SubmissionFeedback, UiStatus } from './types';

type SceneMutationInput = {
  mutation: NonNullable<ContractAction['mutation']>;
  actionKey: string;
  recordId: number | null;
  model: string;
  context?: Record<string, unknown>;
  params: Record<string, unknown>;
};

export function useFormActionRuntime(params: {
  printCurrentForm?: () => void;
  openDocumentLayout?: (call: (input: Record<string, unknown>) => Promise<unknown>) => void;
  downloadReport?: (id: string, recordId: number, owns: () => boolean) => Promise<void>;
  beginActionFeedback?: () => ActionFeedbackOwner;
  actionId: () => number;
  applyClientMode: (mode: string, toggle?: boolean) => boolean | void;
  applyProjectionRefreshPolicy: (policy?: ContractAction['refreshPolicy'], ownsOperation?: () => boolean) => Promise<void>;
  busyKind: Ref<BusyKind>;
  busyActionIdentity?: Ref<string>;
  collectActionParams: (action: ContractAction) => Promise<Record<string, unknown> | null>;
  confirmActionSafety: (action: ContractAction) => Promise<boolean>;
  currentQuery: () => LocationQueryRaw;
  ensureSavedBeforeRecordAction: () => Promise<boolean>;
  invalidateRecordContractCache?: () => void;
  errorMessage: Ref<string>;
  executeSceneMutation: (input: SceneMutationInput) => Promise<unknown>;
  executeRecordButton?: typeof executeButton;
  modelName: () => string;
  navigateActionResponseResult: (result: unknown, owner?: ActionFeedbackOwner) => Promise<ActionResponseNavigationResult>;
  recordId: () => number | null;
  reload: () => Promise<void>;
  resolveNavigationUrl: (url: string) => string;
  routeMenuId: () => unknown;
  sceneKey?: () => string;
  router: Router;
  saveRecord: (refreshPolicy?: ContractAction['refreshPolicy']) => Promise<boolean | number>;
  status: Ref<UiStatus>;
  submissionFeedback: Ref<SubmissionFeedback>;
  validateSubmissionRequirements?: (action: ContractAction) => boolean;
}) {
  const executeRecordButton = params.executeRecordButton ?? executeButton;
  const activityIdentity = (action: ContractAction) => (
    String(action.backendIdentity || action.key || '').trim()
  );

  async function runAction(action: ContractAction) {
    if (!action.enabled || params.busyKind.value) return;
    if (action.intent === 'window.print') {
      if (action.kind === 'client' && action.executionScope === 'context' && action.authorizationAllowed === true) {
        params.printCurrentForm?.();
      }
      return;
    }
    if (params.validateSubmissionRequirements?.(action) === false) return;
    const owner = params.beginActionFeedback?.();
    const ownsOperation = () => owner?.owns() !== false;
    if (!ownsOperation() || !await params.confirmActionSafety(action) || !ownsOperation()) return;
    if (action.intent === 'file.download') {
      const recordId = params.recordId();
      if (!recordId || !action.authorityActionId || !params.downloadReport) return;
      const release = beginFormRuntimeBusy(params, 'runAction', 'action', activityIdentity(action));
      try {
        await params.downloadReport(action.authorityActionId, recordId, ownsOperation);
      } catch (error) {
        if (ownsOperation()) params.errorMessage.value = error instanceof Error ? error.message : '报表下载失败';
      } finally {
        release();
      }
      return;
    }
    const plan = buildFormActionExecutionPlan({
      action,
      modelName: params.modelName(),
      recordId: params.recordId(),
    });
    if (plan.kind === 'disabled') return;
    if (plan.kind === 'local_mode') {
      params.applyClientMode(plan.mode, plan.toggle);
      return;
    }
    if (plan.kind === 'save') {
      await params.saveRecord(plan.refreshPolicy);
      return;
    }
    if (plan.kind === 'cancel') {
      await params.router.push({
        name: 'workbench',
        query: pickContractNavQuery(params.currentQuery() as Record<string, unknown>, {
          scene: undefined,
        }),
      });
      return;
    }
    if (plan.kind === 'open_action') {
      const entryTarget = plan.entryTarget || (
        plan.sceneKey
          ? { type: 'scene', scene_key: plan.sceneKey }
          : null
      );
      if (!entryTarget) {
        throw contractGapError({
          kind: 'contract_defect',
          missing: 'action.target.entry_target.scene_key',
          requiredDeclarationLayer: 'P0:smart_core:navigation_entry_target',
        }, `表单动作 ${plan.actionId} 缺少已生效场景入口`);
      }
      await params.router.push(buildEntryTargetRouteTarget(entryTarget, {
        query: pickContractNavQuery(params.currentQuery() as Record<string, unknown>, {
          target: plan.target || undefined,
          domain_raw: plan.domainRaw || undefined,
        }),
        menuId: plan.menuId,
        actionId: plan.actionId,
      }) as never);
      return;
    }
    if (plan.kind === 'open_url') {
      const navUrl = params.resolveNavigationUrl(plan.url);
      if (plan.target === 'self') {
        const destination = new URL(navUrl, window.location.origin);
        if (destination.origin === window.location.origin) {
          await params.router.push(`${destination.pathname}${destination.search}${destination.hash}`);
          return;
        }
      }
      window.open(navUrl, plan.target === 'self' ? '_self' : '_blank', 'noopener,noreferrer');
      return;
    }
    if (plan.kind === 'open_missing_target') {
      applyFormRuntimeStatusEvent(params, {
        kind: 'status',
        transaction: 'runAction',
        status: 'error',
        errorMessage: '打开操作缺少目标页面',
      });
      return;
    }
    if (plan.kind === 'scene_mutation') {
      const actionParams = await params.collectActionParams(action);
      if (actionParams === null || !ownsOperation() || params.busyKind.value) return;
      const actionIdentity = activityIdentity(action);
      const releaseBusy = beginFormRuntimeBusy(params, 'runAction', 'action', actionIdentity);
      let committed = false;
      try {
        const response = await params.executeSceneMutation({
          mutation: plan.mutation,
          actionKey: plan.actionKey,
          recordId: plan.recordId,
          model: plan.model,
          context: plan.context,
          params: actionParams,
        });
        if (!ownsOperation()) return;
        committed = true;
        const data = response && typeof response === 'object' ? (response as { data?: unknown }).data : undefined;
        await params.applyProjectionRefreshPolicy(plan.refreshPolicy, ownsOperation);
        await owner?.publish(data);
        return;
      } catch (err) {
        if (!ownsOperation()) return;
        if (committed) {
          params.submissionFeedback.value = { kind: 'warn', message: '操作已完成，但页面未能更新，请重新加载查看。' };
          return;
        }
        applyFormRuntimeStatusEvent(params, {
          kind: 'status',
          transaction: 'runAction',
          status: 'error',
          errorMessage: err instanceof Error ? err.message : '场景操作执行失败',
        });
        return;
      } finally {
        releaseBusy();
      }
    }
    if (plan.kind === 'record_button') {
      if (action.requiredParams?.length === 1 && action.requiredParams[0] === 'document_layout') {
        const source = { actionId: params.actionId(), menuId: params.routeMenuId(),
          sceneKey: params.sceneKey?.(), query: params.currentQuery() };
        params.openDocumentLayout?.(async (input) => {
          if (!ownsOperation()) throw new Error('当前企业或页面已变更，请重新打开打印样式。');
          const response = await executeRecordButton(buildFormButtonRequest(plan, source,
            action.executionScope, { document_layout: input }));
          const result = response.result?.raw_action;
          if (!ownsOperation() || result?.tag !== 'document_layout') throw new Error('无法读取当前企业打印样式。');
          if (input.operation === 'save') params.invalidateRecordContractCache?.();
          return result.params;
        });
        return;
      }
      const actionParams = await params.collectActionParams(action);
      if (actionParams === null || !ownsOperation() || params.busyKind.value) return;
      if (plan.recordId !== null
        && (!await params.ensureSavedBeforeRecordAction() || !ownsOperation())) return;
      const actionIdentity = activityIdentity(action);
      const releaseBusy = beginFormRuntimeBusy(params, 'runAction', 'action', actionIdentity);
      let committed = false;
      try {
        const response = await executeRecordButton(buildFormButtonRequest(plan, {
          actionId: params.actionId(), menuId: params.routeMenuId(),
          sceneKey: params.sceneKey?.(), query: params.currentQuery(),
        }, action.executionScope, actionParams));
        if (!ownsOperation()) return;
        const feedback = actionFeedbackFor(response, plan.authorityActionId);
        if (feedback && feedback.status !== 'success') {
          params.submissionFeedback.value = { kind: 'error', message: feedback.message };
          return;
        }
        params.invalidateRecordContractCache?.();
        committed = true;
        const result = response?.result;
        const navigation = await params.navigateActionResponseResult(result, owner);
        if (navigation || !ownsOperation()) return;
        if (plan.refreshPolicy) {
          await params.applyProjectionRefreshPolicy(plan.refreshPolicy, ownsOperation);
        } else {
          await params.reload();
        }
        if (!ownsOperation()) return;
        if (feedback?.message) params.submissionFeedback.value = { kind: 'success', message: feedback.message };
        await owner?.publish(result);
        return;
      } catch (err) {
        if (!ownsOperation()) return;
        if (isContractGapError(err) && ['entry_target.scene_key', 'action_response.entry_target.scene_key'].includes(err.defect.missing)) {
          params.submissionFeedback.value = { kind: 'error', message: `暂时无法打开「${action.label}」对应的页面，请联系管理员。` };
          return;
        }
        if (committed) {
          params.submissionFeedback.value = { kind: 'warn', message: '操作已完成，但页面未能更新，请重新加载查看。' };
          return;
        }
        const feedback = actionFeedbackFor(err, plan.authorityActionId);
        if (feedback && feedback.status !== 'success') {
          params.submissionFeedback.value = { kind: 'error', message: feedback.message };
          return;
        }
        applyFormRuntimeStatusEvent(params, {
          kind: 'status',
          transaction: 'runAction',
          status: 'error',
          errorMessage: err instanceof Error ? err.message : '操作执行失败',
        });
      } finally {
        releaseBusy();
      }
    }
  }

  return {
    runAction,
  };
}
