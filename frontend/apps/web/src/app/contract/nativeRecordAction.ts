import type { ExecuteButtonRequest } from '@sc/schema';
import { ApiError } from '../../api/client';
import { executeButton } from '../../api/executeButton';
import type { ContractV2ActionRule, ContractV2Snapshot } from '../contracts/v2/types';
import { projectionRefreshPolicyForMode } from '../projectionRefreshRuntime';
import { normalizeSceneActionProtocol } from '../sceneActionProtocol';
import { actionFeedbackFor } from './actionFeedback';
import { normalizeRequiredParams, type ActionPromptDeclaration } from './actionPrompt';
import { contractGapError } from './contractGap';

type Dict = Record<string, unknown>;

export type NativeRecordActionReference = {
  model: string;
  recordId: number;
  method: string;
  sourceWidgetId?: string;
  sourceActionKey?: string;
  actionId?: string;
  backendIdentity?: string;
};

export type NativeRecordActionEntry = NonNullable<ExecuteButtonRequest['meta']>;

function authorityGap(missing: string, message: string): never {
  throw contractGapError({ kind: 'contract_defect', missing,
    requiredDeclarationLayer: 'P0: smart_core record action contract' }, message);
}

export function assertNativeRecordActionEntry(meta: NativeRecordActionEntry) {
  if (!meta.relation_origin && !meta.work_item_origin
    && (!meta.action_id || (!meta.menu_id && !meta.scene_key))) {
    authorityGap('sceneEnvelope.nativeTarget', '当前页面缺少已生效的动作入口');
  }
}

export function resolveNativeRecordAction(snapshot: ContractV2Snapshot, reference: NativeRecordActionReference) {
  if (snapshot.pageInfo.model !== reference.model
    || Number(snapshot.dataContract.mainData.id) !== reference.recordId || reference.recordId <= 0) {
    authorityGap('dataContract.mainData.id', '当前页面缺少对应记录的动作契约');
  }
  const rules = snapshot.actionContract.actionRuleList.filter(rule =>
    (rule.intent === 'execute_button' || rule.intent === 'execute')
    && rule.button?.type === 'object' && rule.button.name === reference.method
    && (!reference.sourceWidgetId || rule.sourceWidgetId === reference.sourceWidgetId)
    && (!reference.sourceActionKey || rule.sourceActionKey === reference.sourceActionKey
      || rule.sourceTrace?.some(source => source.sourceActionKey === reference.sourceActionKey))
    && (!reference.actionId || rule.actionId === reference.actionId)
    && (!reference.backendIdentity || rule.backendIdentity === reference.backendIdentity));
  if (rules.length !== 1) {
    authorityGap('actionContract.actionRuleList', 'ACTION_CONTRACT_AUTHORITY_AMBIGUOUS');
  }
  const [rule] = rules;
  if (![rule.actionId, rule.backendIdentity, rule.sourceWidgetId].every(value => value?.trim())
    || rule.executionScope !== 'record') {
    authorityGap('actionContract.actionRuleList.executionScope', 'ACTION_CONTRACT_AUTHORITY_MISSING');
  }
  const ids = new Set([rule.actionId, `btn.${rule.actionId}`, rule.actionKey, `btn.${rule.actionKey}`]);
  const matches = snapshot.statusContract.buttonStatus.filter(status =>
    status.backendIdentity === rule.backendIdentity || ids.has(status.btnId));
  const [status] = matches;
  if (matches.length !== 1 || status.visible !== true || status.disabled !== false
    || rule.allowed !== true || rule.enabled !== true || rule.disabled !== false
    || rule.entitlementEvaluated !== true || rule.businessAvailable === false) {
    const reasonCode = status?.reasonCode || rule.reasonCode || 'ACTION_NOT_ALLOWED';
    throw new ApiError(status?.reasonMessage || rule.reasonMessage || reasonCode, 403, undefined, { reasonCode });
  }
  return rule;
}

export function missingRecordActionParams(prompt: ActionPromptDeclaration, params: Dict) {
  const required = [...normalizeRequiredParams(prompt.requiredParams), ...(prompt.requiresReason ? ['reason'] : [])];
  return [...new Set(required)].filter(key => !Object.prototype.hasOwnProperty.call(params, key)
    || params[key] == null || (typeof params[key] === 'string' && !params[key].trim()));
}

export function nativeRecordActionRefresh(rule: ContractV2ActionRule) {
  return normalizeSceneActionProtocol({ key: rule.actionId,
    refresh_policy: rule.refreshPolicy ?? projectionRefreshPolicyForMode(rule.refreshMode) })?.refresh_policy;
}

export async function executeNativeRecordAction<T>(options: {
  reference: NativeRecordActionReference;
  rule: ContractV2ActionRule;
  params: Dict;
  meta: NativeRecordActionEntry;
  context?: Dict;
}): Promise<T> {
  const { rule, reference } = options;
  const response = await executeButton({
    model: reference.model, res_id: reference.recordId,
    button: {
      name: reference.method, type: 'object', execution_scope: rule.executionScope,
      action_id: rule.actionId, backend_identity: rule.backendIdentity,
      source_widget_id: rule.sourceWidgetId, source_channel: rule.sourceChannel,
    },
    action_params: options.params, context: options.context, meta: options.meta,
  }).catch((error: unknown) => {
    const feedback = actionFeedbackFor(error, rule.actionId);
    if (feedback && feedback.status !== 'success') {
      throw new ApiError(feedback.message, error instanceof ApiError ? error.status : 400, feedback.traceId, {
        reasonCode: feedback.reasonCode,
      });
    }
    throw error;
  });
  const feedback = response.actionFeedback.find(row => row.actionId === rule.actionId);
  if (feedback && feedback.status !== 'success') {
    throw new ApiError(feedback.message, feedback.status === 'denied' ? 403 : 400, feedback.traceId, {
      reasonCode: feedback.reasonCode,
    });
  }
  if (!feedback && response.actionFeedback.length) {
    authorityGap('runtimePatch.actionFeedback', '当前动作缺少对应的执行结果');
  }
  if (!response.result) authorityGap('result', '当前动作缺少执行结果');
  if (response.result.success === false || response.result.status === 'failure') {
    throw new ApiError(response.result.message || '操作失败', 400, undefined, {
      reasonCode: response.result.reason_code,
    });
  }
  return response.result.raw_action as T | undefined;
}
