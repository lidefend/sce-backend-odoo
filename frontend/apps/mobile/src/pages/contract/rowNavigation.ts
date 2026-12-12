import {
  entryIntentImpliesWrite, materializeRowTargetValue, normalizeRecordOpenIntent, recordEntryRenderProfile,
} from '../../../../../packages/schema/src/recordEntryWire';
import { asDict } from './primaryRecordSource';

type Dict = Record<string, unknown>;
type RowOpen = { kind: 'ready'; target: Dict } | { kind: 'gap'; message: string };

function text(value: unknown): string {
  return typeof value === 'string' ? value.trim() : '';
}

function positiveId(value: unknown): number | undefined {
  const id = typeof value === 'number' || /^\d+$/.test(text(value)) ? Number(value) : NaN;
  return Number.isSafeInteger(id) && id > 0 ? id : undefined;
}

export function isMobileRowNavigation(sourceWidgetId: unknown, intent: unknown, targetWire: unknown): boolean {
  if (text(sourceWidgetId) !== 'page.row') return false;
  const target = asDict(targetWire);
  return ['open', 'open_scene', 'url'].includes(text(intent))
    || Object.prototype.hasOwnProperty.call(target, 'record_entry') || Object.prototype.hasOwnProperty.call(target, 'entry_target')
    || Boolean(text(target.scene_key || target.sceneKey));
}

export function resolveMobileRowOpen(
  targetWire: Dict, row: Dict, current: { sceneKey: string; actionId?: unknown; contextRaw?: unknown },
): RowOpen {
  const target = asDict(materializeRowTargetValue(targetWire, row));
  const entryTarget = asDict(target.entry_target);
  const query = asDict(target.query);
  const declaredScene = text(entryTarget.scene_key || target.scene_key || target.sceneKey);
  const hasRecordEntry = Object.prototype.hasOwnProperty.call(entryTarget, 'record_entry') || Object.prototype.hasOwnProperty.call(target, 'record_entry');

  if (!hasRecordEntry) {
    if (!declaredScene) return { kind: 'gap', message: '记录入口缺少可打开的场景或正式记录目标。' };
    return { kind: 'ready', target: {
      scene_key: declaredScene,
      record_id: positiveId(target.record_id || query.record_id),
      view_type: text(target.view_type || query.view_type),
      context_raw: text(query.context_raw) || (declaredScene === current.sceneKey ? text(current.contextRaw) : ''),
    } };
  }

  const entry = asDict(Object.prototype.hasOwnProperty.call(entryTarget, 'record_entry') ? entryTarget.record_entry : target.record_entry);
  const model = text(entry.model);
  const recordId = positiveId(entry.record_id);
  const intent = normalizeRecordOpenIntent(entry.entry_intent);
  if (!model || !recordId || !intent) return { kind: 'gap', message: '记录入口的模型、记录或打开意图缺失或无效。' };

  const write = typeof entry.model_write_authority === 'boolean' ? entry.model_write_authority : null;
  if (write === null && (Object.prototype.hasOwnProperty.call(entry, 'model_write_authority') || entryIntentImpliesWrite(intent))) {
    return { kind: 'gap', message: '记录入口缺少有效的写权限声明。' };
  }

  const scene = declaredScene || text(entry.scene_key) || current.sceneKey;
  const actionId = positiveId(entry.action_id ?? target.action_id);
  const menuId = positiveId(entry.menu_id ?? target.menu_id);
  if (!scene && !actionId && !menuId) return { kind: 'gap', message: '记录入口缺少场景或原生动作身份。' };
  const sameEntry = scene ? scene === current.sceneKey : Boolean(actionId && actionId === positiveId(current.actionId));
  return { kind: 'ready', target: {
    scene_key: scene,
    action_id: actionId,
    menu_id: menuId,
    model,
    record_id: recordId,
    render_profile: recordEntryRenderProfile(intent, write),
    view_type: text(target.view_type || query.view_type),
    context_raw: text(query.context_raw) || (sameEntry ? text(current.contextRaw) : ''),
  } };
}
