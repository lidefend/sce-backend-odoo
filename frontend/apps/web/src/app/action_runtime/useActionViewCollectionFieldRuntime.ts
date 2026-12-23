import { computed, ref, shallowRef } from 'vue';
import { ApiError } from '../../api/client';
import { readRecord, writeRecord } from '../../api/data';
import { canonicalIntentRequestValue } from '../../api/intentRequestIdentity';
import { inspectRecordWritePolicy, inspectRecordWriteReceipt, isRecordRowVersion } from '../../../../../packages/schema/src/recordWriteWire';

type Dict = Record<string, unknown>;

function dict(value: unknown): Dict {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Dict : {};
}

export function resolveCollectionFieldAction(surface: Dict, field: string) {
  if (!/^[a-zA-Z_][a-zA-Z0-9_]*$/.test(field)) return null;
  const declaration = dict(dict(surface.collection_field_actions)[field]);
  const read = dict(declaration.read);
  const policy = inspectRecordWritePolicy(dict(declaration.version_policy));
  const fields: [string, string, string] = ['id', field, policy.tokenField];
  if (declaration.type !== 'field_toggle' || declaration.field !== field || declaration.value_type !== 'boolean'
    || declaration.action_param !== 'field_action' || read.intent !== 'api.data' || read.operation !== 'read'
    || read.records_field !== 'records' || policy.invalid || new Set(fields).size !== fields.length
    || !Array.isArray(read.fields) || read.fields.length !== fields.length || !fields.every((name, index) => read.fields[index] === name)
    || !Array.isArray(declaration.return_fields) || declaration.return_fields.length !== 1 || declaration.return_fields[0] !== field) return null;
  return { field, fields, returnFields: [field] as const, tokenField: policy.tokenField, conflictReason: policy.conflictReasonCode };
}

export function collectionFieldReadScope(payload: Dict) {
  const raw = payload.context_raw;
  if (typeof payload.model !== 'string' || !payload.model
    || (raw !== undefined && raw !== null && (typeof raw !== 'string' || !['', '{}'].includes(raw.trim())))
    || (payload.context !== undefined && (!payload.context || typeof payload.context !== 'object' || Array.isArray(payload.context)))) return null;
  const filters = payload.filter_context;
  if (filters !== undefined && (!Array.isArray(filters)
    || filters.some((layer) => !layer || typeof layer !== 'object' || Array.isArray(layer)))) return null;
  const context = (Array.isArray(filters) ? filters : []).reduce<Dict>(
    (merged, layer) => ({ ...merged, ...dict(layer) }), dict(payload.context),
  );
  return { model: payload.model, context: dict(canonicalIntentRequestValue(context)) };
}

type FieldBinding = {
  scope: { model: string; context: Dict };
  action: NonNullable<ReturnType<typeof resolveCollectionFieldAction>>;
  id: number;
  value: boolean;
  ownsDispatch: () => boolean;
  ownsSurface: () => boolean;
};

export function useActionViewCollectionFieldRuntime(options: {
  bind: (row: Dict, field: string) => FieldBinding | null;
  read?: (input: { model: string; ids: number[]; fields: string[]; context: Dict; fieldAction: string }) => Promise<{ records?: unknown }>;
  write?: (input: { model: string; ids: number[]; vals: Dict; context: Dict; fieldAction: string;
    ifMatch: string; returnFields: readonly [string] }) => Promise<Dict>;
  refresh: () => Promise<boolean>;
}) {
  const read = options.read ?? readRecord;
  const write = options.write ?? writeRecord;
  const pending = shallowRef<FieldBinding | null>(null);
  const message = ref('');
  const busy = computed(() => pending.value?.ownsSurface() === true);

  async function refresh(binding: FieldBinding, success: string, failure: string) {
    let refreshed = false;
    try {
      refreshed = await options.refresh();
    } catch {
      // Report the settlement against the surface that issued the action.
    }
    if (binding.ownsSurface()) message.value = refreshed ? success : failure;
  }

  async function toggle(row: Dict, field: string) {
    const binding = options.bind(row, field);
    if (!binding?.ownsDispatch() || busy.value) return;
    pending.value = binding;
    message.value = '';
    const { action, scope, id, value } = binding;
    const base = { model: scope.model, context: scope.context, ids: [id], fieldAction: action.field };
    let phase: 'read' | 'write' | 'receipt' = 'read';

    try {
      const receipt = await read({ ...base, fields: action.fields });
      if (!binding.ownsDispatch()) return;
      const records = receipt.records;
      const record = dict(Array.isArray(records) && records.length === 1 ? records[0] : null);
      const token = record[action.tokenField];
      if (record.id !== id || typeof record[field] !== 'boolean' || !isRecordRowVersion(token)) {
        message.value = '当前记录缺少可用的收藏状态或版本，请刷新列表。';
        return;
      }
      if (record[field] !== value) {
        await refresh(binding, '收藏状态已更新。', '收藏状态已变化，请刷新列表。');
        return;
      }
      phase = 'write';
      const written = await write({ ...base, vals: { [field]: !value }, ifMatch: token, returnFields: action.returnFields });
      phase = 'receipt';
      if (!binding.ownsDispatch()) return;
      const result = inspectRecordWriteReceipt(written, id, token, action.returnFields);
      const confirmed = result.kind === 'available' && result.row[field] === !value;
      if (result.kind === 'unavailable') {
        await refresh(binding, '修改已写入，当前范围已无法读取该记录。', '修改已写入，请刷新列表核对记录范围。');
      } else if (confirmed) {
        await refresh(binding, value ? '已取消收藏。' : '已收藏。', '收藏状态已写入，列表刷新失败，请刷新后核对。');
      } else {
        await refresh(binding, '写入已返回，已重新读取收藏状态。', '写入已返回，请刷新列表核对收藏状态。');
      }
    } catch (err) {
      if (!binding.ownsDispatch()) return;
      if (phase === 'write' && err instanceof ApiError && (err.reasonCode === action.conflictReason || err.status === 409)) {
        await refresh(binding, '收藏状态已变化，请核对后重试。', '记录版本已变化，请刷新列表后重试。');
      } else if (phase !== 'read' && (!(err instanceof ApiError) || !err.status || Number(err.status) >= 500)) {
        await refresh(binding, '已重新读取收藏状态，请核对结果。', '收藏结果待核对，请刷新列表。');
      } else {
        message.value = err instanceof Error && err.message ? err.message : '无法更新收藏，请刷新后重试。';
      }
    } finally {
      if (pending.value === binding) pending.value = null;
    }
  }

  function clearMessage() {
    message.value = '';
  }

  return { busy, message, toggle, clearMessage };
}
