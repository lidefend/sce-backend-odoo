import type { Ref } from 'vue';
import { ApiError } from '../../api/client';
import type { ExecuteButtonRequest, PageBlockActionFeedback } from '@sc/schema';
import { contractGapError } from '../contract/contractGap';
import { collectActionParams, contractActionConfirmationPrompt, type ActionPromptDeclaration, type ReasonPresentation } from '../contract/actionPrompt';
import type { buildContractActionButtonRequest } from '../runtime/actionViewContractActionRuntime';
import { actionFeedbackFor } from '../contract/actionFeedback';
import { sameBatchSelection } from '../runtime/actionViewBatchRuntime';
import { beginBooleanActivity } from '../contextEpoch';
import type { ProjectionRefreshContext } from '../projectionRefreshRuntime';
import type { ProjectionRefreshPolicy } from '../sceneActionProtocol';

type Dict = Record<string, unknown>;

type ContractActionSelection = 'none' | 'single' | 'multi';

type MutationPayload = {
  intent?: string;
  params?: Dict;
  requires_record?: boolean;
  payload_schema?: {
    required?: string[];
  };
  type?: string;
  model?: string;
  operation?: string;
  [key: string]: unknown;
};

type ContractActionButtonLike = ActionPromptDeclaration & {
  key: string;
  label?: string;
  enabled?: boolean;
  kind?: string;
  actionId?: number;
  contractActionId?: string;
  backendIdentity?: string;
  sourceWidgetId?: string;
  sourceChannel?: string;
  executionScope?: string;
  nativeButton?: boolean;
  serverActionId?: number;
  serverActionXmlId?: string;
  url?: string;
  target?: string;
  entryTarget?: Dict;
  sceneKey?: string;
  mutation?: MutationPayload;
  model?: string;
  context?: Dict;
  methodName?: string;
  selection?: ContractActionSelection;
  refreshPolicy?: ProjectionRefreshPolicy;
};

type SceneMutationInput = {
  mutation: MutationPayload;
  actionKey: string;
  recordId?: number | null;
  model?: string;
  context?: Dict;
  params?: Dict;
};

type ContractActionResponseNavigation = {
  nextActionId: number | null;
  entryTarget: Dict | null;
  query?: Dict;
};

export type RecordActionInvocation = {
  recordId: number;
  isCurrent: () => boolean;
  canDispatch: () => boolean;
  refreshScene: (ownsOperation: () => boolean) => Promise<void>;
};

type UseActionViewActionRuntimeOptions = {
  downloadReport?: (id: string, ids: number[], owns: () => boolean) => Promise<void>;
  selectedIds: Ref<number[]>;
  batchBusy: Ref<boolean>;
  batchMessage: Ref<string>;
  pageText: (key: string, fallback: string) => string;
  captureOperation: () => () => boolean;
  load: () => Promise<void>;
  sessionLoadAppInit: () => Promise<void>;
  recordIntentTrace: (payload: { intent: string; writeMode: string; latencyMs?: number }) => void;
  resolveActionContextRecordId: () => number | null;
  resolveOpenNavigation: (input: {
    actionId?: number;
    url?: string;
    entryTarget?: Dict;
    sceneKey?: string;
  }) => { kind: 'action' | 'url' | 'none'; actionId?: number; url: string; entryTarget?: Dict };
  buildRouteTarget: (input: number | ContractActionResponseNavigation) => unknown;
  routerPush: (target: unknown) => Promise<unknown>;
  resolveNavigationUrl: (url: string) => string;
  openWindow: (url: string, target: string) => void;
  resolveMissingOpenTargetMessage: (text: (key: string, fallback: string) => string) => string;
  resolveExecIds: (input: { selectedIds: number[]; contextRecordId: number | null }) => number[];
  resolveRunIds: (ids: number[]) => number[];
  resolveCounters: (input: { successCount: number; failureCount: number; ok: boolean }) => { successCount: number; failureCount: number };
  resolveDoneMessage: (input: { successCount: number; failureCount: number; text: (key: string, fallback: string) => string }) => string;
  resolveRequiresRecordContextMessage: (text: (key: string, fallback: string) => string) => string;
  resolveSelectionBlockMessage: (input: { selection: ContractActionSelection; selectedCount: number; text: (key: string, fallback: string) => string }) => string;
  resolveMissingModelMessage: (text: (key: string, fallback: string) => string) => string;
  executeProjectionRefresh: (options: ProjectionRefreshContext) => Promise<unknown>;
  executeSceneMutation: (options: SceneMutationInput) => Promise<unknown>;
  executeButton: (payload: ExecuteButtonRequest) => Promise<unknown>;
  buildButtonRequest: typeof buildContractActionButtonRequest;
  isActionCurrent?: (action: ContractActionButtonLike) => boolean;
  requestConfirmation?: (prompt: { actionLabel: string; message: string; selectedCount?: number }) => Promise<boolean>;
  requestReason?: (prompt: ReasonPresentation) => Promise<string | null>;
  resolveResponseNavigation: (response: unknown) => ContractActionResponseNavigation;
  shouldNavigate: (input: ContractActionResponseNavigation) => boolean;
};

function resolveSelectedIdsForAction(selection: ContractActionSelection, selectedIds: number[]) {
  if (selection === 'none') return [];
  if (selection === 'single') {
    return selectedIds.length === 1 ? [selectedIds[0]] : [];
  }
  return selectedIds.length ? [...selectedIds] : [];
}

function mutationRequiresRecordContext(action: ContractActionButtonLike) {
  if (action.mutation?.requires_record === true) return true;
  const required = Array.isArray(action.mutation?.payload_schema?.required)
    ? action.mutation?.payload_schema?.required
    : [];
  const requiredKeys = required.map((item) => String(item || '').trim().toLowerCase());
  return requiredKeys.includes('record_id')
    || requiredKeys.includes('id');
}

function buildMutationContext(action: ContractActionButtonLike, recordId: number) {
  return { ...(action.context || {}), record_id: recordId } as Dict;
}

export function useActionViewActionRuntime(options: UseActionViewActionRuntimeOptions) {
  async function applyActionRefreshPolicy(
    ownsOperation: () => boolean, policy?: ProjectionRefreshPolicy, invocation?: RecordActionInvocation,
  ) {
    const refreshScene = invocation ? () => invocation.refreshScene(ownsOperation) : options.load;
    if (!ownsOperation()) return;
    if (!policy) {
      await refreshScene();
      return;
    }
    if (!policy.on_success.length) return;

    await options.executeProjectionRefresh({
      policy,
      ownsOperation,
      refreshScene,
      refreshSession: options.sessionLoadAppInit,
      recordTrace: ({ intent, writeMode, latencyMs }) => {
        options.recordIntentTrace({ intent, writeMode: writeMode ?? '', latencyMs: latencyMs ?? undefined });
      },
    });
  }

  async function runContractAction(action: ContractActionButtonLike, invocation?: RecordActionInvocation) {
    if (options.batchBusy.value || (invocation ? !invocation.canDispatch() : action.enabled === false)) return;
    const ownsView = options.captureOperation();
    const ownsOperation = () => ownsView() && options.isActionCurrent?.(action) !== false
      && invocation?.isCurrent() !== false;
    if (!ownsOperation()) return;
    if (invocation) options.batchMessage.value = '';
    const releaseBusy = beginBooleanActivity(options.batchBusy);
    try {
      let actionParams: Dict = {};
      if (action.requiresConfirmation || action.actionSafety?.requiresConfirm || action.requiresReason || action.requiredParams?.length) {
        const promptedSelection = !invocation && (action.selection === 'single' || action.selection === 'multi')
          ? [...options.selectedIds.value] : null;
        const canFinishPrompt = () => {
          if (!ownsView()) return false;
          if (promptedSelection && !sameBatchSelection(promptedSelection, options.selectedIds.value)) {
            options.batchMessage.value = options.pageText(
              'batch_msg_selection_changed', '勾选的记录已变化，请重新核对后再办理。',
            );
            return false;
          }
          return ownsOperation() && (!invocation || invocation.canDispatch());
        };
        try {
          const confirmation = contractActionConfirmationPrompt(action);
          if (confirmation) {
            const prompt = promptedSelection && action.selection === 'multi' && action.executionScope === 'recordset'
              ? { ...confirmation, selectedCount: promptedSelection.length }
              : confirmation;
            if (!await options.requestConfirmation?.(prompt)) return;
          }
          if (!canFinishPrompt()) return;
          const supplied = await collectActionParams(action, (failure) => {
            if (!ownsOperation()) return;
            options.batchMessage.value = failure === 'unsupported_params'
              ? '当前动作包含未支持的必填参数'
              : failure === 'missing_contract' ? '当前动作缺少原因输入声明' : '请填写操作原因';
          }, options.requestReason);
          if (supplied === null || !canFinishPrompt()) return;
          actionParams = supplied;
        } catch (error) {
          if (ownsOperation()) options.batchMessage.value = error instanceof Error ? error.message : '当前动作缺少确认声明';
          return;
        }
      }
      if (invocation && !invocation.canDispatch()) return;
      await executeCurrentAction(action, actionParams, ownsOperation, invocation);
    } finally {
      releaseBusy();
    }
  }

  async function executeCurrentAction(
    action: ContractActionButtonLike, actionParams: Dict, ownsOperation: () => boolean, invocation?: RecordActionInvocation,
  ) {
    const kind = String(action.kind || '').trim();
    const selection = action.selection || 'none';
    if (kind === 'report') {
      try {
        const ids = [...options.selectedIds.value];
        if (invocation || !options.downloadReport || !action.contractActionId || selection !== 'multi' || !ids.length) {
          throw new Error('请先选择报表记录');
        }
        await options.downloadReport(action.contractActionId, ids, ownsOperation);
      } catch (error) {
        if (ownsOperation()) options.batchMessage.value = error instanceof Error ? error.message : '报表下载失败';
      }
      return;
    }
    if (kind === 'open') {
      if (Object.keys(actionParams).length) {
        options.batchMessage.value = '页面导航无法接收动作参数';
        return;
      }
      const openNavigation = options.resolveOpenNavigation({
        actionId: action.actionId,
        url: action.url,
        entryTarget: action.entryTarget,
        sceneKey: action.sceneKey,
      });
      if (openNavigation.kind === 'action' && openNavigation.actionId) {
        await options.routerPush(options.buildRouteTarget({
          nextActionId: openNavigation.actionId,
          entryTarget: openNavigation.entryTarget || null,
        }));
        return;
      }
      if (openNavigation.kind === 'url') {
        const navUrl = options.resolveNavigationUrl(openNavigation.url);
        options.openWindow(navUrl, action.target === 'self' ? '_self' : '_blank');
        return;
      }
      options.batchMessage.value = options.resolveMissingOpenTargetMessage(options.pageText);
      return;
    }

    if (action.mutation) {
      const ids = invocation ? [invocation.recordId] : resolveSelectedIdsForAction(selection, options.selectedIds.value);
      const contextRecordId = options.resolveActionContextRecordId();
      const execIds = options.resolveExecIds({ selectedIds: ids, contextRecordId });
      if (!execIds.length && mutationRequiresRecordContext(action)) {
        options.batchMessage.value = options.resolveRequiresRecordContextMessage(options.pageText);
        return;
      }

      let successCount = 0;
      let failureCount = 0;
      const runIds = options.resolveRunIds(execIds);
      for (const id of runIds) {
        try {
          await options.executeSceneMutation({
            mutation: action.mutation,
            actionKey: action.key,
            recordId: id > 0 ? id : null,
            model: action.model,
            context: buildMutationContext(action, id),
            params: actionParams,
          });
          if (!ownsOperation()) return;
          ({ successCount, failureCount } = options.resolveCounters({
            successCount,
            failureCount,
            ok: true,
          }));
        } catch {
          if (!ownsOperation()) return;
          ({ successCount, failureCount } = options.resolveCounters({
            successCount,
            failureCount,
            ok: false,
          }));
        }
      }
      options.batchMessage.value = options.resolveDoneMessage({ successCount, failureCount, text: options.pageText });
      if (successCount > 0) {
        await applyActionRefreshPolicy(ownsOperation, action.refreshPolicy, invocation);
      }
      return;
    }

    const ids = invocation ? [invocation.recordId] : resolveSelectedIdsForAction(selection, options.selectedIds.value);
    const selectionMessage = options.resolveSelectionBlockMessage({
      selection,
      selectedCount: ids.length,
      text: options.pageText,
    });
    if (selectionMessage) {
      options.batchMessage.value = selectionMessage;
      return;
    }
    if (!action.model) {
      options.batchMessage.value = options.resolveMissingModelMessage(options.pageText);
      return;
    }
    const contextRecordId = options.resolveActionContextRecordId();
    const execIds = options.resolveExecIds({ selectedIds: ids, contextRecordId });
    const allowsEmptyContext = action.executionScope === 'context' && (kind === 'server' || kind === 'server_action');
    if (!execIds.length && !allowsEmptyContext) {
      options.batchMessage.value = options.resolveRequiresRecordContextMessage(options.pageText);
      return;
    }

    let successCount = 0;
    let failureCount = 0;
    let terminalFeedback: PageBlockActionFeedback | undefined;
    let recordsetBusinessError = '';
    if (
      selection === 'multi'
      && action.executionScope !== 'record'
      && action.executionScope !== 'recordset'
    ) {
      throw contractGapError({ kind: 'contract_defect', missing: 'action.executionScope', requiredDeclarationLayer: 'P0: native collection action execution' }, 'Collection action execution scope is not declared');
    }
    const requests = action.executionScope === 'recordset' || !execIds.length ? [execIds] : execIds;
    for (const id of requests) {
      try {
        const response = await options.executeButton(options.buildButtonRequest({
          model: action.model,
          recordId: id,
          executionScope: action.executionScope,
          methodName: action.methodName,
          actionKey: action.key,
          nativeButton: action.nativeButton,
          contractActionId: action.contractActionId,
          backendIdentity: action.backendIdentity,
          sourceWidgetId: action.sourceWidgetId,
          sourceChannel: action.sourceChannel,
          kind,
          context: action.context,
          actionParams,
          serverActionId: action.serverActionId,
          serverActionXmlId: action.serverActionXmlId,
        }));
        if (!ownsOperation()) return;
        const feedback = actionFeedbackFor(response, action.contractActionId);
        terminalFeedback = feedback || terminalFeedback;
        const ok = !feedback || feedback.status === 'success';
        if (ok) {
          const navigation = options.resolveResponseNavigation(response);
          if (options.shouldNavigate(navigation)) {
            await options.routerPush(options.buildRouteTarget(navigation));
            return;
          }
        }
        ({ successCount, failureCount } = options.resolveCounters({ successCount, failureCount, ok }));
      } catch (error) {
        if (!ownsOperation()) return;
        terminalFeedback = actionFeedbackFor(error, action.contractActionId) || terminalFeedback;
        if (action.executionScope === 'recordset' && error instanceof ApiError && error.reasonCode === 'BUSINESS_RULE_FAILED') {
          recordsetBusinessError = error.message.trim();
        }
        ({ successCount, failureCount } = options.resolveCounters({
          successCount,
          failureCount,
          ok: false,
        }));
      }
    }
    const resultMessage = terminalFeedback?.message || recordsetBusinessError;
    if (resultMessage) {
      options.batchMessage.value = resultMessage;
    } else if (selection === 'multi' && action.executionScope === 'recordset' && successCount === 1 && !failureCount) {
      options.batchMessage.value = options.pageText(
        'batch_msg_recordset_acknowledged', '已选 {count} 条记录。本次请求已处理，实际变更数量未提供。',
      ).replace('{count}', String(execIds.length));
    } else {
      options.batchMessage.value = options.resolveDoneMessage({ successCount, failureCount, text: options.pageText });
    }
    if (successCount > 0) {
      try {
        await applyActionRefreshPolicy(ownsOperation, action.refreshPolicy, invocation);
      } catch (error) {
        if (!invocation) throw error;
        if (ownsOperation()) {
          options.batchMessage.value += `。${options.pageText('action_refresh_failed', '操作已执行，页面刷新失败')}`;
        }
      }
    }
  }

  return { runContractAction };
}
