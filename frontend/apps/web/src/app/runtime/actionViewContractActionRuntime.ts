import { buildEntryTargetRouteTarget } from '../routeQuery';
import { contractActionCarryQuery, entryTargetMenuId, entryTargetModel } from '../navigationContext';
import type { ExecuteButtonRequest } from '@sc/schema';
import type { ContractV2ButtonStatus } from '../contracts/v2/types';
import { contractGapError } from '../contract/contractGap';
import { buildPageRouteTarget, resolveScenePageKey } from '../contracts/v2/pageEntry';

export type ContractActionSelection = 'none' | 'single' | 'multi';

export type ActionViewContractStatusButton = {
  key: string;
  enabled: boolean;
  authorityEnabled?: boolean;
  hint: string;
  nativeButton?: boolean;
  contractActionId?: string;
  backendIdentity?: string;
};

export type ContractActionResponseNavigation = {
  nextActionId: number | null;
  entryTarget: Record<string, unknown> | null;
  query?: Record<string, unknown>;
};

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function toPositiveInt(value: unknown): number {
  const parsed = Number(value || 0);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : 0;
}

function resolveEntryTargetActionId(entryTarget: Record<string, unknown> | null): number {
  if (!entryTarget) return 0;
  const refs = asRecord(entryTarget.compatibility_refs);
  const recordEntry = asRecord(entryTarget.record_entry);
  return toPositiveInt(refs.action_id || recordEntry.action_id);
}

export function resolveContractActionOpenNavigation(options: {
  actionId?: number | null;
  url?: string | null;
  entryTarget?: Record<string, unknown> | null;
  sceneKey?: string | null;
}): {
  kind: 'action' | 'url' | 'none';
  actionId: number | null;
  url: string;
  entryTarget?: Record<string, unknown>;
} {
  const actionId = Number(options.actionId || 0);
  if (actionId > 0) {
    const entryTarget = options.entryTarget && typeof options.entryTarget === 'object'
      ? options.entryTarget
      : String(options.sceneKey || '').trim()
        ? { type: 'scene', scene_key: String(options.sceneKey || '').trim() }
        : undefined;
    return { kind: 'action', actionId, url: '', entryTarget };
  }
  const url = String(options.url || '').trim();
  if (url) {
    return { kind: 'url', actionId: null, url };
  }
  return { kind: 'none', actionId: null, url: '' };
}

export function resolveContractActionExecIds(options: {
  selectedIds: number[];
  contextRecordId: number | null;
}): number[] {
  if (options.selectedIds.length) return options.selectedIds;
  if (options.contextRecordId && options.contextRecordId > 0) return [options.contextRecordId];
  return [];
}

export function resolveContractActionSelectionMessage(options: {
  selection: ContractActionSelection;
  selectedCount: number;
}): 'select_single' | 'select_multi' | null {
  if (options.selection === 'none') return null;
  if (options.selectedCount > 0) return null;
  return options.selection === 'single' ? 'select_single' : 'select_multi';
}

export function stableActionContractId(value: unknown, fallback: string): string {
  const raw = String(value || fallback || '').trim();
  const normalized = raw
    .split('')
    .map((char) => {
      if (/^[A-Za-z0-9_.:-]$/.test(char)) return char;
      if (char === ' ' || char === '/') return '.';
      return '';
    })
    .join('')
    .replace(/^\.+|\.+$/g, '');
  const safe = normalized || fallback || 'action';
  return /^[A-Za-z]/.test(safe) ? safe : `id.${safe}`;
}

export function resolveActionViewV2ButtonStatus(
  key: string,
  statusById: Record<string, ContractV2ButtonStatus>,
): ContractV2ButtonStatus | null {
  const stableKey = stableActionContractId(key, 'action');
  const candidates = [`btn.${stableKey}`, key, stableKey].filter(Boolean);
  for (const candidate of candidates) {
    if (statusById[candidate]) return statusById[candidate];
  }
  return null;
}

function resolveNativeButtonStatus(action: ActionViewContractStatusButton, statusById: Record<string, ContractV2ButtonStatus>) {
  const ids = new Set([action.key, `btn.${action.key}`, action.contractActionId, `btn.${action.contractActionId}`]);
  const matches = Object.entries(statusById).filter(([id, row]) =>
    ids.has(id) || Boolean(action.backendIdentity && row.backendIdentity === action.backendIdentity),
  );
  return matches.length === 1 ? matches[0][1] : null;
}

export function applyActionViewV2ButtonStatus<T extends ActionViewContractStatusButton>(
  action: T | null,
  statusById: Record<string, ContractV2ButtonStatus>,
): T | null {
  if (!action) return null;
  const status = action.nativeButton
    ? resolveNativeButtonStatus(action, statusById)
    : resolveActionViewV2ButtonStatus(action.key, statusById);
  if (status?.visible === false) return null;
  if (status?.disabled === true || (action.nativeButton && (status?.visible !== true || status.disabled !== false))) {
    action.enabled = false;
    action.authorityEnabled = false;
    action.hint = status?.reasonMessage || status?.reasonCode || '当前契约未授予此操作';
  }
  return action;
}

export function buildContractActionButtonRequest(options: {
  model: string;
  recordId: number | number[];
  executionScope?: string;
  methodName?: string | null;
  actionKey: string;
  nativeButton?: boolean;
  contractActionId?: string | null;
  backendIdentity?: string | null;
  sourceWidgetId?: string | null;
  sourceChannel?: string | null;
  kind?: string | null;
  context?: Record<string, unknown>;
  actionParams?: Record<string, unknown>;
  serverActionId?: number;
  serverActionXmlId?: string;
}): ExecuteButtonRequest {
  const declared = (value: unknown, missing: string): string => {
    const text = typeof value === 'string' ? value.trim() : '';
    if (!text) {
      throw contractGapError({
        kind: 'contract_defect',
        missing,
        requiredDeclarationLayer: 'P0: ContractV2ActionRule execute-button identity',
      }, `Contract action request is missing ${missing}`);
    }
    return text;
  };
  const name = declared(options.nativeButton ? options.methodName : options.methodName || options.actionKey, 'action.button.name');
  const type = declared(options.nativeButton ? options.kind : options.kind || 'object', 'action.button.type');
  if (options.nativeButton && !['object', 'action', 'server', 'server_action'].includes(type)) {
    throw contractGapError({ kind: 'contract_defect', missing: 'action.button.type',
      requiredDeclarationLayer: 'P0: ContractV2ActionRule execute-button identity' }, '契约按钮类型无法执行');
  }
  return {
    model: options.model,
    res_id: options.recordId,
    button: {
      ...(options.executionScope ? { execution_scope: options.executionScope } : {}),
      name,
      type,
      action_id: declared(options.contractActionId, 'action.actionId'),
      backend_identity: declared(options.backendIdentity, 'action.backendIdentity'),
      source_widget_id: declared(options.sourceWidgetId, 'action.sourceWidgetId'),
      ...(options.sourceChannel ? { source_channel: options.sourceChannel } : {}),
      ...(options.serverActionId ? { server_action_id: options.serverActionId } : {}),
      ...(options.serverActionXmlId ? { xml_id: options.serverActionXmlId } : {}),
    },
    context: options.context,
    ...(options.actionParams && Object.keys(options.actionParams).length ? { action_params: options.actionParams } : {}),
  };
}

export function resolveContractActionRunIds(execIds: number[]): number[] {
  return execIds.length ? execIds : [0];
}

export function resolveContractActionMissingOpenTargetMessage(text: (key: string, fallback: string) => string): string {
  return text('batch_msg_contract_action_missing_action_id', '页面动作缺少 action_id，无法打开目标页面');
}

export function resolveContractActionRequiresRecordContextMessage(text: (key: string, fallback: string) => string): string {
  return text('batch_msg_action_requires_record_context', '当前动作需要记录上下文，暂不支持无记录执行');
}

export function resolveContractActionMissingModelMessage(text: (key: string, fallback: string) => string): string {
  return text('batch_msg_contract_action_missing_model', '页面动作缺少 model，无法执行');
}

export function resolveContractActionDoneMessage(options: {
  successCount: number;
  failureCount: number;
  text: (key: string, fallback: string) => string;
}): string {
  return `${options.text('batch_msg_contract_action_done_prefix', '页面动作执行完成：成功 ')}${options.successCount}${options.text('batch_msg_contract_action_done_middle', '，失败 ')}${options.failureCount}`;
}

export function buildContractActionRouteTarget(options: {
  nextActionId?: number | null;
  entryTarget?: Record<string, unknown> | null;
  carryQuery: Record<string, unknown>;
  currentModel?: string;
  responseQuery?: Record<string, unknown> | null;
  menuId: number;
  keepSceneRoute: boolean;
  routePath: string;
}): {
  path?: string;
  name?: string;
  params?: { actionId: number };
  query: Record<string, unknown>;
} {
  const entryTarget = options.entryTarget && typeof options.entryTarget === 'object'
    ? options.entryTarget
    : null;
  const entryTargetType = String(entryTarget?.type || '').trim();
  const sceneKey = String(entryTarget?.scene_key || '').trim();
  const entryTargetActionId = resolveEntryTargetActionId(entryTarget);
  const nextActionId = toPositiveInt(options.nextActionId) || entryTargetActionId;
  const targetModel = entryTargetModel(entryTarget);
  const currentModel = String(options.currentModel || '').trim();
  const crossesModelBoundary = Boolean(currentModel && targetModel && currentModel !== targetModel);
  const targetMenuId = entryTargetMenuId(entryTarget);
  const routeMenuId = targetMenuId || (crossesModelBoundary ? 0 : options.menuId);
  const query = {
    ...contractActionCarryQuery(options.carryQuery, {
      currentModel,
      targetModel,
    }),
    ...(options.responseQuery || {}),
    menu_id: routeMenuId || undefined,
    action_id: nextActionId || undefined,
  };
  if (entryTargetType && (sceneKey || entryTargetType === 'compatibility')) {
    return buildEntryTargetRouteTarget(entryTarget, {
      query,
      menuId: routeMenuId || undefined,
      actionId: nextActionId,
      keepSceneRoute: options.keepSceneRoute,
      routePath: options.routePath,
    });
  }
  if (options.keepSceneRoute) {
    const sceneKey = resolveScenePageKey(options.routePath);
    return buildPageRouteTarget(sceneKey, query) as never;
  }
  throw contractGapError({
    kind: 'contract_defect',
    missing: 'action.target.entry_target.scene_key',
    requiredDeclarationLayer: 'P0:smart_core:navigation_entry_target',
  }, `动作 ${nextActionId || '<unknown>'} 缺少已生效场景入口`);
}

export function resolveContractActionSelectionBlockMessage(options: {
  selection: ContractActionSelection;
  selectedCount: number;
  text: (key: string, fallback: string) => string;
}): string {
  const selectionMessage = resolveContractActionSelectionMessage({
    selection: options.selection,
    selectedCount: options.selectedCount,
  });
  if (!selectionMessage) return '';
  return selectionMessage === 'select_single'
    ? options.text('batch_msg_select_single_before_run', '请选择 1 条记录后再执行')
    : options.text('batch_msg_select_records_before_run', '请先选择记录后再执行');
}

export function resolveContractActionResponseNavigation(responseRaw: unknown): ContractActionResponseNavigation {
  const response = asRecord(responseRaw);
  const result = asRecord(response.result);
  const effect = asRecord(response.effect);
  const effectTarget = asRecord(effect.target);
  const rawAction = asRecord(result.raw_action);
  const entryTarget = asRecord(
    result.entry_target
      || rawAction.entry_target
      || effectTarget.entry_target,
  );
  const normalizedEntryTarget = String(entryTarget.type || '').trim() ? entryTarget : null;
  const actionId = toPositiveInt(
    result.action_id
      || rawAction.action_id
      || rawAction.id
      || effectTarget.action_id
      || resolveEntryTargetActionId(normalizedEntryTarget),
  );
  const domainRaw = String(result.domain_raw || rawAction.domain_raw || effectTarget.domain_raw || '').trim();
  const contextRaw = String(result.context_raw || rawAction.context_raw || effectTarget.context_raw || '').trim();
  return {
    nextActionId: actionId || null,
    entryTarget: normalizedEntryTarget,
    query: {
      domain_raw: domainRaw || undefined,
      context_raw: contextRaw || undefined,
    },
  };
}

export function resolveContractActionResponseActionId(responseRaw: unknown): number | null {
  return resolveContractActionResponseNavigation(responseRaw).nextActionId;
}

export function shouldNavigateContractAction(options: {
  nextActionId?: number | null;
  entryTarget?: Record<string, unknown> | null;
}): boolean {
  if (options.entryTarget && String(options.entryTarget.type || '').trim()) return true;
  return typeof options.nextActionId === 'number' && options.nextActionId > 0;
}

export function resolveContractActionCounters(options: {
  successCount: number;
  failureCount: number;
  ok: boolean;
}): {
  successCount: number;
  failureCount: number;
} {
  if (options.ok) {
    return {
      successCount: options.successCount + 1,
      failureCount: options.failureCount,
    };
  }
  return {
    successCount: options.successCount,
    failureCount: options.failureCount + 1,
  };
}
