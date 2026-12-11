import { computed, type Ref } from 'vue';
import { ApiError } from '../../api/client';
import { createTraceId } from '../../services/trace';
import { readBatchReceipt, type BatchResultPolicy } from '../runtime/actionViewBatchResultProtocol';
import type { useActionViewBatchResultRuntime } from './useActionViewBatchResultRuntime';
import { canonicalIntentRequestValue } from '../../api/intentRequestIdentity';
import { beginBooleanActivity } from '../contextEpoch';
import type { SceneListProfile } from '../resolvers/sceneRegistry';
import { executeActionViewSelectionExport } from '../runtime/actionViewSelectionExportRuntime';
import {
  SELECTION_SCOPE,
  resolveSurfaceCapabilities,
  type CollectionCapabilities,
} from '../runtime/actionViewCollectionCapabilityRuntime';
import {
  batchUpdateActionViewRecords,
  unlinkActionViewRecord,
} from '../runtime/actionViewDataRuntime';
import {
  buildBatchUpdateRequest,
  resolveBatchActionFailureMessage,
  resolveBatchActionGuardMessage,
  resolveBatchActionResultMessage,
  resolveBatchDeleteFailureMessage,
  resolveBatchOperationFailureMessage,
  sameBatchSelection,
} from '../runtime/actionViewBatchRuntime';
import {
  resolveBatchActionGuardDecision,
  resolveBatchDeleteExecutionSeed,
} from '../runtime/actionViewBatchActionFlowRuntime';

/** The batch declaration the effective contract publishes for this surface. */
export type ActionBatchPolicy = NonNullable<SceneListProfile['batch_policy']>;

type ExportColumnOption = Parameters<typeof executeActionViewSelectionExport>[0]['columnOptions'][number];

/** Only the part of a declared action this surface dispatches on. */
type DeclaredAction = { key: string; enabled?: boolean };

type BatchConfirmation = {
  confirm: (options: { actionLabel: string; message: string }) => Promise<boolean>;
};

type UseActionViewSelectionActionRuntimeOptions<Action extends DeclaredAction> = {
  /** The contract's single declared action list; this surface reads its scope. */
  capabilities: Readonly<Ref<CollectionCapabilities>>;
  selectionEnabled: Readonly<Ref<boolean>>;
  batchPolicy: Readonly<Ref<ActionBatchPolicy>>;
  selectedIds: Ref<number[]>;
  batchBusy: Ref<boolean>;
  batchMessage: Ref<string>;
  batchConfirmationRef: Readonly<Ref<BatchConfirmation | null>>;
  columns: Readonly<Ref<string[]>>;
  listColumnOptions: Readonly<Ref<ExportColumnOption[]>>;
  listColumnVisibility: Readonly<Ref<Record<string, boolean>>>;
  contractColumnLabels: Readonly<Ref<Record<string, string>>>;
  contractActions: Readonly<Ref<Action[]>>;
  text: (key: string, fallback: string) => string;
  resolveTargetModel: () => string;
  resolveEffectiveRequestContext: () => Record<string, unknown>;
  resolveBatchWriteContext?: () => Record<string, unknown> | null;
  resultPolicy?: Readonly<Ref<BatchResultPolicy | null>>;
  retainBatchResult?: ReturnType<typeof useActionViewBatchResultRuntime>['retain'];
  buildIfMatchMap: (ids: number[]) => Record<number, string>;
  buildIdempotencyKey: (action: string, ids: number[], extra: Record<string, unknown>) => string;
  clearSelection: () => void;
  captureOperation: () => () => boolean;
  reload: () => Promise<boolean>;
  runDeclaredAction: (action: Action) => void;
  executeExport?: typeof executeActionViewSelectionExport;
};

/**
 * The selection surface of a collection: which batch actions it offers and what
 * each one executes.
 *
 * The effective contract declares which batch actions exist and the intent each
 * one executes through; this runtime only maps that declaration onto the client
 * executors it actually has, and reports the ones it cannot run instead of
 * dropping them. It never decides that a batch action exists.
 */
export function useActionViewSelectionActionRuntime<Action extends DeclaredAction>(
  options: UseActionViewSelectionActionRuntimeOptions<Action>,
) {
  let uncertainBatch: { signature: string; key: string; ownsOperation: () => boolean } | null = null;

  const selectionActions = computed(() => {
    // The contract declares which actions exist, in which scope, and how each one
    // executes; this surface only offers the declared selection scope and maps the
    // declared intent onto a client executor.
    return resolveSurfaceCapabilities(options.capabilities.value, SELECTION_SCOPE, options.text).map((row) => {
      if (!row.enabled) return row;
      if (row.executor === 'unlink' && options.batchPolicy.value.delete_mode !== 'unlink') {
        return { ...row, enabled: false, hint: resolveBatchActionGuardMessage({
          reason: 'delete_mode_unavailable', text: options.text,
        }) };
      }
      if (row.executor !== 'batch_write') return row;
      if (!options.resultPolicy?.value || !options.resolveBatchWriteContext?.()) {
        return { ...row, enabled: false, hint: options.text('batch_msg_result_policy_missing', '当前列表缺少批量结果协议或结构化业务范围') };
      }
      const advertisedValue = row.action === 'activate'
        ? options.batchPolicy.value.activate_value
        : options.batchPolicy.value.archive_value;
      if (options.batchPolicy.value.active_field === 'active' && advertisedValue === (row.action === 'activate')) return row;
      return {
        ...row,
        enabled: false,
        hint: options.text('capability_hint_execution_unresolved', '批量状态字段或取值与当前执行协议不一致'),
      };
    });
  });

  function lookupSelectionCapability(key: string) {
    return options.selectionEnabled.value ? selectionActions.value.find((row) => row.key === key) : undefined;
  }

  function reportUnavailable(hint?: string) {
    options.batchMessage.value = hint
      || options.text('capability_hint_execution_unresolved', '该操作的执行声明暂不可用');
  }

  async function handleSelectionAction(key: string) {
    if (options.batchBusy.value || !options.selectionEnabled.value) return;
    if (key.startsWith('batch:')) {
      const declaration = lookupSelectionCapability(key);
      if (!declaration?.enabled) {
        reportUnavailable(declaration?.hint);
        return;
      }
      if (declaration.executor === 'export_csv') {
        const ownsOperation = options.captureOperation();
        const ids = [...options.selectedIds.value];
        const model = options.resolveTargetModel();
        if (!ownsOperation() || !model || !ids.length || ids.some((id) => !Number.isSafeInteger(id) || id <= 0)) return;
        await (options.executeExport || executeActionViewSelectionExport)({
          model,
          ids,
          columns: options.columns.value,
          columnOptions: options.listColumnOptions.value,
          visibility: options.listColumnVisibility.value,
          columnLabels: options.contractColumnLabels.value,
          context: options.resolveEffectiveRequestContext(),
          ownsOperation,
          setBusy: (busy) => { options.batchBusy.value = busy; },
          onSuccess: (count) => {
            if (!ownsOperation()) return;
            if (sameBatchSelection(ids, options.selectedIds.value)) options.clearSelection();
            options.batchMessage.value = options.text('batch_msg_export_done', `已导出 ${count} 条记录`);
          },
          onFailure: (error) => {
            if (!ownsOperation()) return;
            options.batchMessage.value = resolveBatchOperationFailureMessage({
              error,
              fallback: options.text('batch_msg_export_failed', '导出失败，请稍后重试'),
              text: options.text,
            });
          },
        });
        return;
      }
      if (declaration.action === 'archive' || declaration.action === 'activate' || declaration.action === 'delete') {
        await runBatchPolicyAction(declaration.action);
      }
      return;
    }
    const target = options.contractActions.value.find((action) => action.key === key);
    if (target?.enabled) options.runDeclaredAction(target);
  }

  async function runBatchPolicyAction(action: 'archive' | 'activate' | 'delete') {
    if (options.batchBusy.value) return;
    const ownsOperation = options.captureOperation();
    if (!ownsOperation()) return;
    const targetModel = options.resolveTargetModel();
    const selected = [...new Set(options.selectedIds.value)];
    if (selected.some((id) => !Number.isSafeInteger(id) || id <= 0)) return;
    const key = `batch:${action}`;
    const declaration = lookupSelectionCapability(key);
    const requiredExecutor = action === 'delete' ? 'unlink' : 'batch_write';
    if (!declaration?.enabled || declaration.executor !== requiredExecutor) {
      reportUnavailable(declaration?.hint);
      return;
    }
    const guard = resolveBatchActionGuardDecision({
      targetModel,
      selectedCount: selected.length,
      action,
      hasActiveField: Boolean(options.batchPolicy.value.active_field),
      deleteMode: String(options.batchPolicy.value.delete_mode || 'none'),
    });
    if (!guard.ok) {
      options.batchMessage.value = resolveBatchActionGuardMessage({
        reason: guard.reason as 'missing_target_model' | 'missing_selection' | 'active_field_required' | 'delete_mode_unavailable',
        text: options.text,
      });
      return;
    }
    const context = action === 'delete' ? options.resolveEffectiveRequestContext() : options.resolveBatchWriteContext?.();
    const policy = options.resultPolicy?.value;
    if (!context || (action !== 'delete' && !policy)) return;
    const request = {
      model: targetModel,
      ids: selected,
      context: canonicalIntentRequestValue(context) as Record<string, unknown>,
    };
    const releaseBusy = beginBooleanActivity(options.batchBusy);
    function ownsSelection() {
      return sameBatchSelection(selected, options.selectedIds.value);
    }
    function canDispatchDelete() {
      const current = lookupSelectionCapability(key);
      return ownsOperation() && ownsSelection() && options.resolveTargetModel() === targetModel
        && current?.enabled && current.executor === 'unlink' && options.batchPolicy.value.delete_mode === 'unlink';
    }
    async function publishResult(idempotentReplay: boolean, succeeded: number, failed: number) {
      if (!ownsOperation()) return;
      if (succeeded && ownsSelection()) options.clearSelection();
      const message = resolveBatchActionResultMessage({
        action, idempotentReplay, succeeded, failed, text: options.text,
      });
      options.batchMessage.value = message;
      if (!succeeded) return;
      let refreshed = false;
      try {
        refreshed = await options.reload();
      } catch {
        // The mutation already returned a confirmed result.
      }
      if (ownsOperation() && !refreshed) {
        options.batchMessage.value = `${message} · ${options.text('batch_msg_refresh_failed', '列表刷新失败，请重新加载列表')}`;
      }
    }
    function reportUnverifiedResult() {
      if (!ownsOperation()) return;
      if (ownsSelection()) options.clearSelection();
      options.batchMessage.value = options.text('batch_msg_result_unverified', '服务端已返回，但操作结果无法核对。请先刷新列表。');
    }

    try {
      if (action === 'delete') {
        const seed = resolveBatchDeleteExecutionSeed({
          selectedIds: selected,
          buildIdempotencyKey: options.buildIdempotencyKey,
        });
        const confirmed = await options.batchConfirmationRef.value?.confirm({
          actionLabel: '批量删除',
          message: options.text('batch_confirm_delete', `确认删除选中的 ${selected.length} 条记录？`),
        });
        if (!confirmed || !canDispatchDelete()) return;
        options.retainBatchResult?.(null);
        const preflight = await unlinkActionViewRecord({
          ...request,
          idempotencyKey: seed.dryRunIdempotencyKey,
          dryRun: true,
        });
        if (!canDispatchDelete()) return;
        if (preflight?.dry_run !== true || preflight.deleted_count !== 0 || preflight.model !== targetModel || !sameBatchSelection(selected, preflight.ids)) {
          options.batchMessage.value = options.text('batch_msg_delete_preflight_invalid', '未能确认当前选中记录的删除预检结果。');
          return;
        }
        const result = await unlinkActionViewRecord({
          ...request,
          idempotencyKey: seed.idempotencyKey,
        });
        if (result?.dry_run !== false || result.model !== targetModel || !sameBatchSelection(selected, result.ids)
          || result.deleted_count !== selected.length) {
          reportUnverifiedResult();
          return;
        }
        await publishResult(result.idempotent_replay === true, result.deleted_count, 0);
        return;
      }

      if (!policy) return;
      const ifMatchMap = options.buildIfMatchMap(selected);
      const signature = JSON.stringify(canonicalIntentRequestValue({ ...request, action, ifMatchMap }));
      if (!uncertainBatch?.ownsOperation() || uncertainBatch.signature !== signature) {
        uncertainBatch = { signature, key: `batch:${createTraceId()}`, ownsOperation };
      }
      const attempt = uncertainBatch;
      options.retainBatchResult?.(null);
      const result = await batchUpdateActionViewRecords(buildBatchUpdateRequest({
        ...request, action, ifMatchMap, idempotencyKey: attempt.key,
      }));
      const receipt = readBatchReceipt(result, { ...request, action });
      if (!receipt) {
        reportUnverifiedResult();
        return;
      }
      if (uncertainBatch === attempt) uncertainBatch = null;
      if (ownsOperation()) options.retainBatchResult?.({ request, receipt, policy, ownsOperation });
      await publishResult(receipt.replayed, receipt.succeeded, receipt.failed);
    } catch (error) {
      if (action !== 'delete' && error instanceof ApiError && error.status > 0 && error.status < 500
        && error.reasonCode !== 'IDEMPOTENCY_IN_FLIGHT') uncertainBatch = null;
      if (!ownsOperation()) return;
      options.batchMessage.value = resolveBatchOperationFailureMessage({
        error,
        fallback: action === 'delete'
          ? resolveBatchDeleteFailureMessage(error, options.text)
          : resolveBatchActionFailureMessage({ action, text: options.text }),
        text: options.text,
      });
    } finally {
      releaseBusy();
    }
  }

  return {
    selectionActions,
    handleSelectionAction,
    runBatchPolicyAction,
  };
}
