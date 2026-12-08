/* eslint-disable @typescript-eslint/no-explicit-any */
import type { Ref } from 'vue';
import type { PageBlockActionFeedback } from '@sc/schema';
import { contractGapError } from '../contract/contractGap';
import { firstActionFeedback } from '../contract/actionFeedback';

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

type ContractActionButtonLike = {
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
  url?: string;
  target?: string;
  entryTarget?: Dict;
  sceneKey?: string;
  mutation?: MutationPayload;
  model?: string;
  context?: Dict;
  methodName?: string;
  selection?: ContractActionSelection;
  refreshPolicy?: Dict;
};

type ProjectionRefreshInput = {
  policy: Dict;
  refreshScene: () => Promise<void>;
  refreshWorkbench: () => Promise<void>;
  refreshRoleSurface: () => Promise<void>;
  recordTrace: (input: { intent: string; writeMode: string; latencyMs?: number }) => void;
};

type SceneMutationInput = {
  mutation: MutationPayload;
  actionKey: string;
  recordId?: number | null;
  model?: string;
  context?: Dict;
};

type ExecuteButtonInput = {
  model: string;
  res_id: number | number[];
  button: {
    name: string;
    type: string;
    action_id?: string;
    backend_identity?: string;
    source_widget_id?: string;
    execution_scope?: string;
  };
  context?: Dict;
};

type ContractActionResponseNavigation = {
  nextActionId: number | null;
  entryTarget: Dict | null;
  query?: Dict;
};

type UseActionViewActionRuntimeOptions = {
  selectedIds: Ref<number[]>;
  batchBusy: Ref<boolean>;
  batchMessage: Ref<string>;
  pageText: (key: string, fallback: string) => string;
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
  executeProjectionRefresh: (options: ProjectionRefreshInput) => Promise<void>;
  executeSceneMutation: (options: SceneMutationInput) => Promise<unknown>;
  executeButton: (payload: ExecuteButtonInput) => Promise<unknown>;
  buildButtonRequest: (input: {
    model: string;
    recordId: number | number[];
    executionScope?: string;
    methodName?: string;
    actionKey: string;
    contractActionId?: string;
    backendIdentity?: string;
    sourceWidgetId?: string;
    sourceChannel?: string;
    kind: string;
    context?: Dict;
  }) => ExecuteButtonInput;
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
  async function applyActionRefreshPolicy(policy?: Dict) {
    if (!policy || !Array.isArray(policy.on_success) || !policy.on_success.length) {
      await options.load();
      return;
    }
    await options.executeProjectionRefresh({
      policy,
      refreshScene: async () => {
        await options.load();
      },
      refreshWorkbench: async () => {
        await options.sessionLoadAppInit();
      },
      refreshRoleSurface: async () => {
        await options.sessionLoadAppInit();
      },
      recordTrace: ({ intent, writeMode, latencyMs }) => {
        options.recordIntentTrace({ intent, writeMode, latencyMs });
      },
    });
  }

  async function runContractAction(action: ContractActionButtonLike) {
    if (action.enabled === false) return;
    const kind = String(action.kind || '').trim();
    const selection = action.selection || 'none';
    if (kind === 'open') {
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
      const ids = resolveSelectedIdsForAction(selection, options.selectedIds.value);
      const contextRecordId = options.resolveActionContextRecordId();
      const execIds = options.resolveExecIds({ selectedIds: ids, contextRecordId });
      if (!execIds.length && mutationRequiresRecordContext(action)) {
        options.batchMessage.value = options.resolveRequiresRecordContextMessage(options.pageText);
        return;
      }

      options.batchBusy.value = true;
      try {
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
            });
            ({ successCount, failureCount } = options.resolveCounters({
              successCount,
              failureCount,
              ok: true,
            }));
          } catch {
            ({ successCount, failureCount } = options.resolveCounters({
              successCount,
              failureCount,
              ok: false,
            }));
          }
        }
        options.batchMessage.value = options.resolveDoneMessage({ successCount, failureCount, text: options.pageText });
        if (successCount > 0) {
          await applyActionRefreshPolicy(action.refreshPolicy);
        }
      } finally {
        options.batchBusy.value = false;
      }
      return;
    }

    const ids = resolveSelectedIdsForAction(selection, options.selectedIds.value);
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
    if (!execIds.length) {
      options.batchMessage.value = options.resolveRequiresRecordContextMessage(options.pageText);
      return;
    }

    options.batchBusy.value = true;
    try {
      let successCount = 0;
      let failureCount = 0;
      let terminalFeedback: PageBlockActionFeedback | undefined;
      if (
        selection === 'multi'
        && action.executionScope !== 'record'
        && action.executionScope !== 'recordset'
      ) {
        throw contractGapError({ kind: 'contract_defect', missing: 'action.executionScope', requiredDeclarationLayer: 'P0: native collection action execution' }, 'Collection action execution scope is not declared');
      }
      const requests = action.executionScope === 'recordset' ? [execIds] : execIds;
      for (const id of requests) {
        try {
          const response = await options.executeButton(options.buildButtonRequest({
            model: action.model,
            recordId: id,
            executionScope: action.executionScope,
            methodName: action.methodName,
            actionKey: action.key,
            contractActionId: action.contractActionId,
            backendIdentity: action.backendIdentity,
            sourceWidgetId: action.sourceWidgetId,
            sourceChannel: action.sourceChannel,
            kind,
            context: action.context,
          }));
          terminalFeedback = firstActionFeedback(
            (response as Record<string, unknown> | null)?.runtimePatch,
          ) || terminalFeedback;
          const navigation = options.resolveResponseNavigation(response);
          if (options.shouldNavigate(navigation)) {
            await options.routerPush(options.buildRouteTarget(navigation));
            return;
          }
          ({ successCount, failureCount } = options.resolveCounters({
            successCount,
            failureCount,
            ok: true,
          }));
        } catch (error) {
          const details = error && typeof error === 'object'
            ? (error as { details?: Record<string, unknown> }).details
            : undefined;
          terminalFeedback = firstActionFeedback(details?.runtimePatch) || terminalFeedback;
          ({ successCount, failureCount } = options.resolveCounters({
            successCount,
            failureCount,
            ok: false,
          }));
        }
      }
      options.batchMessage.value = terminalFeedback?.message
        || options.resolveDoneMessage({ successCount, failureCount, text: options.pageText });
      if (successCount > 0) {
        await applyActionRefreshPolicy(action.refreshPolicy);
      }
    } finally {
      options.batchBusy.value = false;
    }
  }

  return {
    applyActionRefreshPolicy,
    runContractAction,
  };
}
