import { ApiError } from '../../api/client';
import type { ApiDataBatchResult } from '../../api/data';

export function resolveBatchActionGuard(options: {
  targetModel: string;
  selectedCount: number;
  action: 'archive' | 'activate' | 'delete';
  hasActiveField: boolean;
  deleteMode: string;
}):
  | { ok: true }
  | {
      ok: false;
      reason:
        | 'missing_target_model'
        | 'missing_selection'
        | 'active_field_required'
        | 'delete_mode_unavailable';
    } {
  if (!options.targetModel) return { ok: false, reason: 'missing_target_model' };
  if (options.selectedCount <= 0) return { ok: false, reason: 'missing_selection' };
  if (options.action !== 'delete' && !options.hasActiveField) {
    return { ok: false, reason: 'active_field_required' };
  }
  if (options.action === 'delete' && options.deleteMode !== 'unlink') {
    return { ok: false, reason: 'delete_mode_unavailable' };
  }
  return { ok: true };
}

export function resolveBatchActionGuardMessage(options: {
  reason: 'missing_target_model' | 'missing_selection' | 'active_field_required' | 'delete_mode_unavailable';
  text: (key: string, fallback: string) => string;
}): string {
  if (options.reason === 'active_field_required') {
    return options.text('batch_msg_model_no_active_field', '当前模型不支持 active 字段，无法批量归档/激活');
  }
  if (options.reason === 'delete_mode_unavailable') {
    return options.text('batch_msg_delete_mode_unavailable', '当前场景暂不支持删除，请联系管理员检查删除权限。');
  }
  return '';
}

export function buildBatchUpdateRequest(options: {
  model: string;
  ids: number[];
  action: 'archive' | 'activate';
  ifMatchMap: Record<number, string>;
  idempotencyKey: string;
  context: Record<string, unknown>;
}): Record<string, unknown> {
  return {
    model: options.model,
    ids: options.ids,
    action: options.action,
    ifMatchMap: options.ifMatchMap,
    idempotencyKey: options.idempotencyKey,
    failedOffset: 0,
    exportFailedCsv: true,
    context: options.context,
  };
}

export function sameBatchSelection(expected: readonly number[], actual: unknown): boolean {
  if (!Array.isArray(actual) || actual.length !== expected.length) return false;
  const ids = new Set(actual);
  return ids.size === expected.length && expected.every((id) => ids.has(id));
}

export function resolveBatchWriteSettlement(
  result: ApiDataBatchResult | null | undefined,
  request: { model: string; action: 'archive' | 'activate'; ids: number[] },
) {
  if (!result || result.model !== request.model || result.action !== request.action
    || !sameBatchSelection(request.ids, result.requested_ids) || !Array.isArray(result.results)
    || !sameBatchSelection(request.ids, result.results.map((row) => row?.id))
    || !result.results.every((row) => typeof row.ok === 'boolean')) return null;
  const failed = new Set(result.results.filter((row) => !row.ok).map((row) => row.id));
  const succeeded = request.ids.length - failed.size;
  if (succeeded !== result.succeeded || failed.size !== result.failed) return null;
  return { succeeded, failedIds: request.ids.filter((id) => failed.has(id)) };
}

export function resolveBatchActionResultMessage(options: {
  action: 'archive' | 'activate' | 'delete';
  idempotentReplay: boolean;
  succeeded: number;
  failed: number;
  text: (key: string, fallback: string) => string;
}): string {
  if (options.idempotentReplay) {
    return options.text('batch_msg_idempotent_replay', '批量操作已幂等处理（重复请求被忽略）');
  }
  if (options.action === 'delete') {
    return `${options.text('batch_msg_delete_done_prefix', '批量删除完成：成功 ')}${options.succeeded}${options.text('batch_msg_done_middle', '，失败 ')}${options.failed}`;
  }
  if (options.action === 'activate') {
    return `${options.text('batch_msg_activate_done_prefix', '批量激活完成：成功 ')}${options.succeeded}${options.text('batch_msg_done_middle', '，失败 ')}${options.failed}`;
  }
  return `${options.text('batch_msg_archive_done_prefix', '批量归档完成：成功 ')}${options.succeeded}${options.text('batch_msg_done_middle', '，失败 ')}${options.failed}`;
}

export function resolveBatchActionFailureMessage(options: {
  action: 'archive' | 'activate' | 'delete';
  text: (key: string, fallback: string) => string;
}): string {
  return options.action === 'activate'
    ? options.text('batch_msg_activate_failed', '批量激活失败')
    : options.action === 'archive'
      ? options.text('batch_msg_archive_failed', '批量归档失败')
      : options.text('batch_msg_delete_failed', '批量删除失败');
}

export function resolveBatchDeleteFailureMessage(error: unknown, text: (key: string, fallback: string) => string): string {
  if (error instanceof ApiError && String(error.message || '').trim()) return String(error.message).trim();
  return resolveBatchActionFailureMessage({ action: 'delete', text });
}

export function resolveBatchOperationFailureMessage(options: {
  error: unknown;
  fallback: string;
  text: (key: string, fallback: string) => string;
}): string {
  const base = options.error instanceof ApiError && String(options.error.message || '').trim()
    ? String(options.error.message).trim()
    : options.fallback;
  const reasonCode = options.error instanceof ApiError ? String(options.error.reasonCode || '').trim() : '';
  const traceId = options.error instanceof ApiError ? String(options.error.traceId || '').trim() : '';
  return [
    base,
    reasonCode ? `${options.text('operation_error_reason_prefix', '原因：')}${reasonCode}` : '',
    traceId ? `${options.text('operation_error_trace_prefix', '追踪 ID：')}${traceId}` : '',
  ].filter(Boolean).join(' · ');
}
