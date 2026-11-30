import { contractGapError } from '../app/contract/contractGap';
import { loadModelContractV2 } from '../app/contracts/v2/client';
import { executeButton } from './executeButton';

/** Resolve a freshly delivered native action, then use the shared executor. */
export async function executeModelAction<T>(input: {
  model: string;
  recordId: number;
  method: string;
  params?: Record<string, unknown>;
  context?: Record<string, unknown>;
  meta?: Record<string, unknown>;
}): Promise<T> {
  const meta = input.meta || {};
  const loaded = await loadModelContractV2(input.model, {
    recordId: input.recordId, viewType: 'form', renderProfile: 'edit',
    actionId: Number(meta.action_id || 0) || undefined,
    menuId: Number(meta.menu_id || 0) || undefined,
    context: input.context,
  });
  const matches = loaded.snapshot.actionContract.actionRuleList.filter((rule) => (
    rule.button?.name === input.method && rule.button?.type === 'object'
  ));
  if (matches.length !== 1) throw contractGapError({
    kind: 'contract_defect', missing: 'actionContract.actionRuleList',
    requiredDeclarationLayer: 'P0:smart_core:action_contract',
  }, 'ACTION_CONTRACT_AUTHORITY_AMBIGUOUS');
  const rule = matches[0];
  for (const field of ['actionId', 'backendIdentity', 'sourceWidgetId'] as const) {
    if (typeof rule[field] !== 'string' || !rule[field].trim()) throw contractGapError({
      kind: 'contract_defect', missing: `actionContract.actionRuleList.${field}`,
      requiredDeclarationLayer: 'P0:smart_core:action_contract',
    }, 'ACTION_CONTRACT_AUTHORITY_MISSING');
  }
  if (rule.allowed !== true || rule.enabled === false || rule.disabled === true) {
    throw new Error(String(rule.reasonCode || 'ACTION_NOT_ALLOWED'));
  }
  const response = await executeButton({
    model: input.model, res_id: input.recordId,
    button: { name: input.method, type: 'object', action_id: rule.actionId,
      backend_identity: rule.backendIdentity, source_widget_id: rule.sourceWidgetId,
      source_channel: rule.sourceChannel },
    action_params: input.params || {}, context: input.context, meta,
  });
  return response.result?.raw_action as T;
}
