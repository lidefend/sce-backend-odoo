type Dict = Record<string, unknown>;

const reasonCodes = ['CONFLICT', 'NOT_FOUND', 'PERMISSION_DENIED', 'WRITE_FAILED', 'BATCH_ROW_UNAVAILABLE'];
export const batchUnavailableReason = 'BATCH_RESULT_UNAVAILABLE';
const rowUnavailable = 'BATCH_ROW_UNAVAILABLE';

function dict(value: unknown): Dict {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Dict : {};
}

function agrees(value: unknown, expected: Dict): boolean {
  const row = dict(value);
  return Object.entries(expected).every(([field, item]) => row[field] === item);
}

function matchesStrings(input: unknown, expected: string[]) {
  return Array.isArray(input) && input.length === expected.length && expected.every((value, index) => input[index] === value);
}

function isCount(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0;
}

export function resolveBatchResultPolicy(surfacePolicies: Dict) {
  const policy = dict(surfacePolicies.batch_failure_results);
  const query = dict(policy.query);
  const row = dict(query.row);
  if (!agrees(policy, {
    execution_intent: 'api.data.batch', batch_id_field: 'batch_id', expires_at_field: 'expires_at',
    authorization: 'owner_company_business_scope_and_current_record_read', unavailable_reason: batchUnavailableReason,
  }) || !matchesStrings(policy.summary_fields, ['succeeded', 'failed'])
    || !agrees(query, { intent: 'batch.result.query', operation: 'read', model_param: 'model', batch_id_param: 'batch_id',
      cursor_param: 'cursor', limit_param: 'limit', ordering: 'snapshot_request_order', rows_field: 'failures',
      total_field: 'total', next_cursor_field: 'next_cursor' })
    || !agrees(row, { id_field: 'id', reason_field: 'reason_code', retryable_field: 'retryable', message_field: 'message',
      unavailable_reason: rowUnavailable, unavailable_id: null })
    || !matchesStrings(row.reason_codes, reasonCodes)
    || !agrees(policy.export, { operation: 'export_csv', file_field: 'file' })
    || !isCount(policy.retention_seconds) || !policy.retention_seconds
    || !isCount(query.page_size_default) || !query.page_size_default
    || !isCount(query.page_size_max) || query.page_size_default > query.page_size_max) return null;
  return { limit: query.page_size_default };
}

export type BatchResultPolicy = NonNullable<ReturnType<typeof resolveBatchResultPolicy>>;

export function readBatchReceipt(value: unknown, request: { model: string; action: string; ids: readonly number[] }) {
  const { batch_id: batchId, model, action, expires_at: expiresAt, succeeded, failed, idempotent_replay: replayed } = dict(value);
  if (model !== request.model || action !== request.action
    || typeof batchId !== 'string' || !/^[0-9a-f]{32}$/.test(batchId)
    || typeof expiresAt !== 'string' || !Number.isFinite(Date.parse(expiresAt))
    || !isCount(succeeded) || !isCount(failed) || succeeded + failed !== request.ids.length
    || typeof replayed !== 'boolean') return null;
  return { batchId, expiresAt, succeeded, failed, replayed };
}

export type BatchReceipt = NonNullable<ReturnType<typeof readBatchReceipt>>;
export type BatchFailure = { id: number | null; message: string };
export type BatchFailurePage = { rows: BatchFailure[]; next: string | null; lastVisibleIndex: number };

export function readBatchFailurePage(
  value: unknown, receipt: BatchReceipt, ids: readonly number[], offset: number, limit: number, lastVisibleIndex: number,
) {
  const { batch_id, total, failures, next_cursor: next } = dict(value);
  if (batch_id !== receipt.batchId || total !== receipt.failed
    || !Array.isArray(failures) || failures.length !== Math.min(limit, receipt.failed - offset)
    || (offset + failures.length === receipt.failed ? next !== null
      : typeof next !== 'string' || !next || next !== next.trim())) return null;
  const rows: BatchFailure[] = [];
  for (const failure of failures) {
    const entry = dict(failure);
    const { id, reason_code: reason, retryable, message } = entry;
    if (reason === rowUnavailable) {
      if (id !== null || retryable !== false || Object.keys(entry).length !== 3) return null;
      rows.push({ id: null, message: '记录不可用' });
      continue;
    }
    if (typeof id !== 'number' || typeof reason !== 'string' || !reasonCodes.includes(reason)
      || typeof retryable !== 'boolean' || typeof message !== 'string' || !message.trim()) return null;
    const position = ids.indexOf(id);
    if (position <= lastVisibleIndex) return null;
    lastVisibleIndex = position;
    rows.push({ id, message });
  }
  return { rows, next: next as string | null, lastVisibleIndex } satisfies BatchFailurePage;
}

export function readBatchFailureExport(value: unknown, receipt: BatchReceipt) {
  const { batch_id, file } = dict(value);
  const { file_name: filename, content_b64: content, count } = dict(file);
  if (batch_id !== receipt.batchId || count !== receipt.failed || typeof filename !== 'string'
    || !/^[a-zA-Z0-9_.-]+\.csv$/.test(filename) || typeof content !== 'string' || !content
    || content.length % 4 !== 0 || !/^[a-zA-Z0-9+/]+={0,2}$/.test(content)) return null;
  return { filename, content };
}
