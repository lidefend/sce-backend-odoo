import { resolveActionConfirmationMessage } from '../../../../../packages/schema/src/actionConfirmationWire';
import { asDict } from './primaryRecordSource';

type Dict = Record<string, unknown>;

function text(value: unknown): string {
  return typeof value === 'string' ? value.trim() : '';
}

function id(value: unknown): number | undefined {
  const number = Number(value);
  return Number.isSafeInteger(number) && number > 0 ? number : undefined;
}

export function commandEntryAuthority(snapshot: Dict, query: Dict) {
  const envelope = asDict(snapshot.sceneEnvelope);
  const native = asDict(snapshot.nativeActionContract);
  const model = text(asDict(snapshot.pageInfo).model);
  if (asDict(envelope.admission).mode === 'scene') {
    const target = asDict(envelope.nativeTarget);
    const sceneKey = text(asDict(envelope.identity).key);
    const actionId = id(target.actionId);
    if (!sceneKey || !actionId || !model || target.model !== model) return null;
    return { action_id: actionId, menu_id: id(target.menuId), scene_key: sceneKey };
  }
  const nativeIdentity = asDict(native.identity);
  const actionId = id(nativeIdentity.actionId);
  if (!actionId || !model || nativeIdentity.model !== model) return null;
  const refs = Array.isArray(native.entryRefs) ? native.entryRefs.map(asDict) : [];
  const menuIds = [...new Set(refs.filter(row => row.kind === 'menu').map(row => id(row.menuId)).filter(Boolean))];
  const requested = id(query.menu_id || query.menuId || (query.subject === 'menu' ? query.id : undefined));
  const menuId = requested && menuIds.includes(requested) ? requested : !requested && menuIds.length === 1 ? menuIds[0] : undefined;
  return menuId ? { action_id: actionId, menu_id: menuId } : null;
}

export type NativeCommand = {
  actionId: string;
  backendIdentity: string;
  sourceWidgetId: string;
  sourceChannel: string;
  executionScope: string;
  button: Dict;
};

export function buildNativeCommand(
  action: NativeCommand, snapshot: Dict, query: Dict, model: string, recordId: number,
) {
  const meta = commandEntryAuthority(snapshot, query);
  const type = text(action.button.type);
  const name = text(action.button.name);
  const scope = action.executionScope;
  const collection = action.sourceChannel === 'native_tree_toolbar_action' || scope === 'recordset';
  if (
    !meta || !model || !action.actionId || !action.backendIdentity || !action.sourceWidgetId || !name
    || !['object', 'action', 'server', 'server_action'].includes(type)
    || !['record', 'recordset', 'context'].includes(scope)
    || (collection && !meta.menu_id)
    || (!recordId && !(scope === 'context' && ['server', 'server_action'].includes(type)))
  ) return null;
  return {
    meta,
    params: {
      model,
      res_id: scope === 'recordset' ? [recordId] : recordId || [],
      button: {
        name, type,
        action_id: action.actionId,
        backend_identity: action.backendIdentity,
        source_widget_id: action.sourceWidgetId,
        source_channel: action.sourceChannel || undefined,
        execution_scope: scope,
        server_action_id: id(action.button.server_action_id || action.button.serverActionId),
        xml_id: text(action.button.xml_id || action.button.xmlId) || undefined,
      },
    },
  };
}

export function commandFeedbackFor(carrier: unknown, actionId: string) {
  const value = asDict(carrier);
  const patch = asDict(value.runtimePatch || asDict(value.details).runtimePatch);
  const rows = Array.isArray(patch.actionFeedback) ? patch.actionFeedback.map(asDict) : [];
  const row = rows.find(item => item.actionId === actionId && item.schemaVersion === '1.0.0');
  if (!row || !['success', 'denied', 'failed'].includes(text(row.status))) return null;
  return { rejected: row.status !== 'success', message: text(row.message) };
}


export function mobileCommandConfirmation(safety: Dict, presentation: Dict, intent: string) {
  const result = resolveActionConfirmationMessage({
    advisoryRequired: presentation.requires_confirmation === true,
    advisoryMessage: text(presentation.warning_message),
    safetyRequired: safety.requiresConfirm === true || safety.requires_confirm === true,
    safetyMessage: text(safety.confirmMessage || safety.confirm_message),
  });
  if (result === undefined) throw new Error('当前动作缺少契约确认内容');
  return result ?? (intent === 'record.delete' ? '删除后不可恢复' : null);
}

export function commandDenialMessage(action: Dict, status: Dict) {
  const message = text(status.reasonMessage) || text(action.reasonMessage) || text(action.blocked_message);
  if (message) return message;
  return [status.reasonCode, action.reasonCode].map(text).find(code => code && code !== 'OK') || '';
}
