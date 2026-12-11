import type { ExecuteButtonRequest } from '@sc/schema';
import { relationActionOrigin, workItemActionOrigin } from './relationActionOrigin';
import type { ContractAction } from './types';

export type FormActionExecutionPlan =
  | { kind: 'disabled' }
  | { kind: 'local_mode'; mode: string; toggle: boolean }
  | { kind: 'save'; refreshPolicy?: ContractAction['refreshPolicy'] }
  | { kind: 'cancel' }
  | {
    kind: 'open_action';
    actionId: number;
    menuId?: number;
    target?: string;
    domainRaw?: string;
    entryTarget?: Record<string, unknown>;
    sceneKey?: string;
  }
  | { kind: 'open_url'; url: string; target?: string }
  | { kind: 'open_missing_target' }
  | {
    kind: 'scene_mutation';
    actionKey: string;
    mutation: NonNullable<ContractAction['mutation']>;
    recordId: number | null;
    model: string;
    context?: Record<string, unknown>;
    refreshPolicy?: ContractAction['refreshPolicy'];
  }
  | {
    kind: 'record_button';
    model: string;
    recordId: number | null;
    methodName: string;
    buttonType: 'object' | 'action' | 'server';
    authorityActionId: string;
    backendIdentity: string;
    sourceWidgetId: string;
    serverActionId: number | null;
    serverActionXmlId: string;
    context?: Record<string, unknown>;
    refreshPolicy?: ContractAction['refreshPolicy'];
  }
  | { kind: 'unsupported' };

export async function collectActionParams(
  action: ContractAction,
  onFailure: (reason: 'missing_reason' | 'missing_contract') => void,
  requestReason?: (presentation: NonNullable<ContractAction['reasonPresentation']>) => Promise<string | null>,
): Promise<Record<string, unknown> | null> {
  const required = new Set((action.requiredParams || []).map((item) => item.toLowerCase()));
  if (!action.requiresReason && !required.has('reason')) return {};
  const presentation = action.reasonPresentation;
  if (!requestReason || !presentation || !presentation.title || !presentation.label || !presentation.help
    || !presentation.submitLabel || !presentation.cancelLabel) {
    onFailure('missing_contract');
    return null;
  }
  const requestedReason = await requestReason(presentation);
  if (requestedReason === null) return null;
  const reason = String(requestedReason).trim();
  if (reason) return { reason };
  onFailure('missing_reason');
  return null;
}

export function buildFormActionExecutionPlan(params: {
  action: ContractAction;
  modelName: string;
  recordId: number | null;
}): FormActionExecutionPlan {
  const { action } = params;
  if (!action.enabled) return { kind: 'disabled' };
  if (action.intent === 'ui.local_mode' || action.intent === 'ui.mode' || action.clientMode) {
    return { kind: 'local_mode', mode: action.clientMode, toggle: true };
  }
  if (action.actionSemantics?.executor === 'record.save') {
    return { kind: 'save', refreshPolicy: action.refreshPolicy };
  }
  const actionKey = String(action.key || '').trim().toLowerCase();
  if (actionKey === 'cancel' && !action.methodName) {
    return { kind: 'cancel' };
  }
  // The contract declares navigation execution and its resolved Scene target.
  // The consumer opens exactly that target without deriving record semantics.
  if (action.executionScope === 'navigation') {
    if (!action.actionId || !action.entryTarget || !action.sceneKey) return { kind: 'unsupported' };
    return {
      kind: 'open_action',
      actionId: action.actionId,
      menuId: action.menuId || undefined,
      target: action.target || undefined,
      domainRaw: action.domainRaw || undefined,
      ...(action.entryTarget ? { entryTarget: action.entryTarget } : {}),
      ...(action.sceneKey ? { sceneKey: action.sceneKey } : {}),
    };
  }
  if (action.kind === 'open') {
    if (action.actionId) {
      return {
        kind: 'open_action',
        actionId: action.actionId,
        menuId: action.menuId || undefined,
        target: action.target || undefined,
        domainRaw: action.domainRaw || undefined,
        ...(action.entryTarget ? { entryTarget: action.entryTarget } : {}),
        ...(action.sceneKey ? { sceneKey: action.sceneKey } : {}),
      };
    }
    if (action.url) {
      return {
        kind: 'open_url',
        url: action.url,
        target: action.target || undefined,
      };
    }
    return { kind: 'open_missing_target' };
  }
  if (action.mutation) {
    return {
      kind: 'scene_mutation',
      actionKey: action.key || '',
      mutation: action.mutation,
      recordId: params.recordId,
      model: action.targetModel || params.modelName,
      context: action.context,
      refreshPolicy: action.refreshPolicy,
    };
  }
  if (
    (action.kind === 'object' || action.kind === 'action' || action.kind === 'server')
    && action.methodName
    && (params.recordId || action.executionScope === 'context')
  ) {
    return {
      kind: 'record_button',
      model: action.targetModel || params.modelName,
      recordId: params.recordId,
      methodName: action.methodName,
      buttonType: action.kind === 'server' ? 'server' : action.kind === 'action' ? 'action' : 'object',
      authorityActionId: String(action.authorityActionId || '').trim(),
      backendIdentity: String(action.backendIdentity || '').trim(),
      sourceWidgetId: String(action.sourceWidgetId || '').trim(),
      serverActionId: action.serverActionId || null,
      serverActionXmlId: String(action.serverActionXmlId || '').trim(),
      context: action.context,
      refreshPolicy: action.refreshPolicy,
    };
  }
  return { kind: 'unsupported' };
}


export function buildFormButtonRequest(
  plan: Extract<FormActionExecutionPlan, { kind: 'record_button' }>,
  source: { actionId: number; menuId: unknown; sceneKey?: string; query: Record<string, unknown> },
  executionScope: string | undefined,
  actionParams: Record<string, unknown>,
): ExecuteButtonRequest {
  return {
    model: plan.model,
    res_id: plan.recordId ?? [],
    button: {
      name: plan.methodName,
      type: plan.buttonType,
      execution_scope: executionScope,
      action_id: plan.authorityActionId,
      backend_identity: plan.backendIdentity,
      source_widget_id: plan.sourceWidgetId,
      server_action_id: plan.serverActionId || undefined,
      xml_id: plan.serverActionXmlId || undefined,
    },
    action_params: Object.keys(actionParams).length ? actionParams : undefined,
    context: plan.context,
    meta: {
      menu_id: Number(source.menuId || 0) || undefined,
      action_id: source.actionId || undefined,
      scene_key: String(source.sceneKey || '').trim() || undefined,
      relation_origin: relationActionOrigin(source.query),
      work_item_origin: workItemActionOrigin(source.query),
    },
  };
}
