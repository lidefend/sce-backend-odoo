const policy = {
  enabled: true,
  strategy: 'row_version_if_match',
  token_field: '_sc_record_version',
  request_param: 'if_match',
  request_required: true,
  scope: 'same_as_record_read',
  write_intent: 'api.data',
  write_operation: 'write',
  atomic_compare_and_write: true,
  conflict_reason_code: 'RECORD_VERSION_CONFLICT',
  reload_action: 'reload_record',
} as const;

const receiptPolicy = {
  version_field: 'record_version',
  version_required: true,
  fields_param: 'return_fields',
  fields_required: true,
  record_field: 'record',
  status_field: 'record_status',
  available_status: 'available',
  unavailable_status: 'unavailable',
} as const;

const fieldResultsPolicy = {
  response_field: 'field_results',
  mapping: 'return_fields_order',
  included_when_record_status: 'available',
  status_field: 'status',
  available_status: 'available',
  omitted_status: 'omitted',
  reason_field: 'reason',
} as const;

function asRecord(value: unknown): Record<string, unknown> | undefined {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown> : undefined;
}

export function inspectRecordWriteReceiptDeclaration(raw: unknown): string | undefined {
  const actualReceipt = asRecord(raw);
  const invalidReceipt = Object.entries(receiptPolicy).find(([key, value]) => actualReceipt?.[key] !== value)?.[0];
  const declaration = asRecord(actualReceipt?.field_results);
  const reasons = asRecord(declaration?.reasons);
  const invalidFieldResults = Object.entries(fieldResultsPolicy).some(([key, value]) => declaration?.[key] !== value)
    || reasons?.unavailable !== 'field_identity_or_read_access_unavailable'
    || reasons?.not_projected !== 'readable_field_missing_from_projection';
  return (invalidReceipt && `receipt.${invalidReceipt}`) || (invalidFieldResults ? 'receipt.field_results' : undefined);
}

export function inspectRecordWritePolicy(raw: Record<string, unknown>) {
  const invalidPolicy = Object.entries(policy).find(([key, value]) => raw[key] !== value)?.[0];
  const conflictMessage = typeof raw.conflict_message === 'string' ? raw.conflict_message.trim() : '';
  const invalid = invalidPolicy || inspectRecordWriteReceiptDeclaration(raw.receipt) || (!conflictMessage && 'conflict_message');
  return {
    invalid,
    tokenField: policy.token_field,
    conflictReasonCode: policy.conflict_reason_code,
    conflictMessage,
  };
}

export function isRecordRowVersion(value: unknown): value is string {
  return typeof value === 'string' && value.startsWith('row:') && value.length > 'row:'.length;
}

function inspectFieldResults(value: unknown, row: Record<string, unknown>, fields: readonly string[]) {
  if (!fields.length || !Array.isArray(value) || value.length !== fields.length
    || Object.keys(row).some(field => field !== 'id' && !fields.includes(field))) return null;
  const readbackFields = new Set<string>();
  const omitted = new Map<string, string>();
  for (const [index, field] of fields.entries()) {
    const entry = asRecord(value[index]);
    const present = Object.prototype.hasOwnProperty.call(row, field);
    if (present) {
      if (entry?.status !== 'available' || Object.keys(entry).length !== 1) return null;
      continue;
    }
    if (entry?.status !== 'omitted' || Object.keys(entry).length !== 2
      || (entry.reason !== 'unavailable' && entry.reason !== 'not_projected')) return null;
    const prior = omitted.get(field);
    if (prior && prior !== entry.reason) return null;
    omitted.set(field, entry.reason);
    if (entry.reason === 'not_projected') readbackFields.add(field);
  }
  return [...readbackFields];
}

export function inspectRecordWriteReceipt(
  receipt: Record<string, unknown> | null | undefined, recordId: number, previousToken: string,
  returnFields: readonly string[],
) {
  if (!Array.isArray(receipt?.ids) || receipt.ids.length !== 1 || receipt.ids[0] !== recordId
    || !isRecordRowVersion(receipt.record_version) || receipt.record_version === previousToken) {
    return { kind: 'invalid' } as const;
  }
  if (receipt.record_status === 'unavailable' && receipt.record === undefined && receipt.field_results === undefined) {
    return { kind: 'unavailable' } as const;
  }
  if (receipt.record_status !== 'available' || !receipt.record
    || typeof receipt.record !== 'object' || Array.isArray(receipt.record)) return { kind: 'invalid' } as const;
  const row = receipt.record as Record<string, unknown>;
  if (row.id !== recordId) return { kind: 'invalid' } as const;
  const readbackFields = inspectFieldResults(receipt.field_results, row, returnFields);
  if (!readbackFields) return { kind: 'invalid' } as const;
  return { kind: 'available', row, token: receipt.record_version, ...(readbackFields.length ? { readbackFields } : {}) } as const;
}
