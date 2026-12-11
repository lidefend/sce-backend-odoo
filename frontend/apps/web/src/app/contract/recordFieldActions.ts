import type { InjectionKey } from 'vue';
import type { ExecuteButtonRequest } from '@sc/schema';
import { executeButton } from '../../api/executeButton';
import type { ContractV2Snapshot } from '../contracts/v2/types';
import { projectionRefreshPolicyForMode } from '../projectionRefreshRuntime';
import { normalizeSceneActionProtocol, type ProjectionRefreshPolicy } from '../sceneActionProtocol';
import { actionFeedbackFor } from './actionFeedback';
import {
  collectActionParams,
  contractActionConfirmationPrompt,
  readActionPromptDeclaration,
  type ReasonPresentation,
} from './actionPrompt';

type Dict = Record<string, unknown>;

type FieldActionReference = {
  model: string;
  field: string;
  method: string;
};

type FieldActionContext = {
  snapshot: ContractV2Snapshot;
  recordId: number;
  context?: Dict;
  meta: NonNullable<ExecuteButtonRequest['meta']>;
};

export const recordFieldActions: InjectionKey<ReturnType<typeof createRecordFieldActions>> = Symbol('recordFieldActions');

function resolveFieldAction(context: FieldActionContext | null, reference: FieldActionReference) {
  if (!context || context.snapshot.pageInfo.model !== reference.model
    || Number(context.snapshot.dataContract.mainData.id) !== context.recordId) {
    return { reason: '当前页面缺少已保存记录的动作契约' } as const;
  }
  const { snapshot, meta } = context;
  if (!meta.relation_origin && !meta.work_item_origin
    && (!meta.action_id || (!meta.menu_id && !meta.scene_key))) {
    return { reason: '当前页面缺少已生效的动作入口' } as const;
  }
  const rules = snapshot.actionContract.actionRuleList.filter(rule =>
    rule.sourceWidgetId === `field.${reference.field}`
    && rule.intent === 'execute_button' && rule.button?.type === 'object' && rule.button.name === reference.method,
  );
  const [rule] = rules;
  if (rules.length !== 1 || !rule.actionId || !rule.backendIdentity || !rule.sourceWidgetId
    || rule.executionScope !== 'record') {
    return { reason: '当前字段缺少唯一的记录动作契约' } as const;
  }
  const statusIds = new Set([rule.actionId, `btn.${rule.actionId}`, rule.actionKey, `btn.${rule.actionKey}`]);
  const statuses = snapshot.statusContract.buttonStatus.filter(status =>
    status.backendIdentity === rule.backendIdentity || statusIds.has(status.btnId),
  );
  const [status] = statuses;
  if (statuses.length !== 1 || status.visible !== true || status.disabled !== false
    || rule.allowed !== true || rule.enabled !== true || rule.disabled !== false
    || rule.entitlementEvaluated !== true || rule.businessAvailable === false) {
    return { reason: status?.reasonMessage || rule.reasonMessage || status?.reasonCode || rule.reasonCode
      || '当前契约未授予此操作' } as const;
  }
  return { rule, context } as const;
}

export function createRecordFieldActions(options: {
  getContext: () => FieldActionContext | null;
  identity: () => string;
  confirm: (prompt: { actionLabel: string; message: string }) => Promise<boolean>;
  requestReason: (presentation: ReasonPresentation) => Promise<string | null>;
  dismissConfirmation?: () => void;
  dismissReason?: () => void;
  refresh: (policy: ProjectionRefreshPolicy | undefined, ownsOperation: () => boolean) => Promise<void>;
}) {
  let pendingPrompt: { dismiss?: () => void } | undefined;
  async function withPrompt<T>(prompt: () => Promise<T>, dismiss?: () => void): Promise<T> {
    const promptOwner = { dismiss };
    pendingPrompt = promptOwner;
    try {
      return await prompt();
    } finally {
      if (pendingPrompt === promptOwner) pendingPrompt = undefined;
    }
  }

  function disabledReason(reference: FieldActionReference): string {
    return resolveFieldAction(options.getContext(), reference).reason || '';
  }

  async function run<T>(
    reference: FieldActionReference,
    params: Dict,
    ownsOperation: () => boolean,
    refreshAfterSuccess = false,
  ): Promise<{ value: T; refreshFailed: boolean } | undefined> {
    if (!ownsOperation()) return;
    const resolved = resolveFieldAction(options.getContext(), reference);
    if ('reason' in resolved) throw new Error(resolved.reason);
    const { rule, context } = resolved;
    const stillAuthorized = () => ownsOperation()
      && options.getContext()?.snapshot === context.snapshot;
    const prompt = { ...readActionPromptDeclaration({ ...rule }), label: rule.label };
    const confirmation = contractActionConfirmationPrompt(prompt);
    if (confirmation && !await withPrompt(() => options.confirm(confirmation), options.dismissConfirmation)) return;
    if (!stillAuthorized()) return;
    const supplied = await collectActionParams({
      ...prompt,
      requiredParams: prompt.requiredParams?.filter(key =>
        key === 'reason' || !Object.prototype.hasOwnProperty.call(params, key) || params[key] == null,
      ),
    }, (failure) => {
      throw new Error(failure === 'unsupported_params'
        ? '当前动作缺少已声明的必填参数'
        : failure === 'missing_contract' ? '当前动作缺少原因输入声明' : '请填写操作原因');
    }, (presentation) => withPrompt(() => options.requestReason(presentation), options.dismissReason));
    if (supplied === null || !stillAuthorized()) return;

    const response = await executeButton({
      model: reference.model,
      res_id: context.recordId,
      button: {
        name: reference.method,
        type: 'object',
        execution_scope: rule.executionScope,
        action_id: rule.actionId,
        backend_identity: rule.backendIdentity,
        source_widget_id: rule.sourceWidgetId,
        source_channel: rule.sourceChannel,
      },
      action_params: { ...params, ...supplied },
      context: context.context,
      meta: context.meta,
    }).catch((error: unknown) => {
      const feedback = actionFeedbackFor(error, rule.actionId);
      throw feedback?.message ? new Error(feedback.message) : error;
    });
    if (!ownsOperation()) return;
    const feedback = response.actionFeedback.find(row => row.actionId === rule.actionId);
    if (feedback && feedback.status !== 'success') throw new Error(feedback.message);
    if (!feedback && response.actionFeedback.length) throw new Error('当前动作缺少对应的执行结果');
    let refreshFailed = false;
    if (refreshAfterSuccess) {
      const policy = normalizeSceneActionProtocol({ key: rule.actionId, refresh_policy: rule.refreshPolicy
        ?? projectionRefreshPolicyForMode(rule.refreshMode) })?.refresh_policy;
      try {
        await options.refresh(policy, ownsOperation);
      } catch {
        refreshFailed = true;
      }
    }
    return { value: response.result?.raw_action as T, refreshFailed };
  }
  return { identity: options.identity, cancelPrompt: () => pendingPrompt?.dismiss?.(), disabledReason, run };
}
