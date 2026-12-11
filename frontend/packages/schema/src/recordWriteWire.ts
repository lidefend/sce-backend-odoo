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

export function inspectRecordWritePolicy(raw: Record<string, unknown>) {
  const invalidPolicy = Object.entries(policy).find(([key, value]) => raw[key] !== value)?.[0];
  const actualReceipt = raw.receipt as Record<string, unknown> | undefined;
  const invalidReceipt = Object.entries(receiptPolicy).find(([key, value]) => actualReceipt?.[key] !== value)?.[0];
  const conflictMessage = typeof raw.conflict_message === 'string' ? raw.conflict_message.trim() : '';
  const invalid = invalidPolicy || (invalidReceipt && `receipt.${invalidReceipt}`)
    || (!conflictMessage && 'conflict_message');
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

export function inspectRecordWriteReceipt(
  receipt: Record<string, unknown> | null | undefined, recordId: number, previousToken: string,
) {
  if (!Array.isArray(receipt?.ids) || receipt.ids.length !== 1 || receipt.ids[0] !== recordId
    || !isRecordRowVersion(receipt.record_version) || receipt.record_version === previousToken) {
    return { kind: 'invalid' } as const;
  }
  if (receipt.record_status === 'unavailable' && receipt.record === undefined) return { kind: 'unavailable' } as const;
  if (receipt.record_status !== 'available' || !receipt.record
    || typeof receipt.record !== 'object' || Array.isArray(receipt.record)) return { kind: 'invalid' } as const;
  const row = receipt.record as Record<string, unknown>;
  if (row.id !== recordId) return { kind: 'invalid' } as const;
  return { kind: 'available', row, token: receipt.record_version } as const;
}
