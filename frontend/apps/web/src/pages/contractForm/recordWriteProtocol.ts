import { contractGapError } from '../../app/contract/contractGap';
import { canonicalizeSubmissionValues } from './saveRecordHelpers';

export type RecordWriteBaseline = {
  model: string;
  recordId: number;
  contextEpoch: number;
  actorId: number | null;
  context: Record<string, unknown>;
  returnFields: readonly [string, ...string[]];
  token: string;
};

export type RecordWritePolicy = {
  tokenField: string;
  conflictReasonCode: string;
  conflictMessage: string;
};

export function resolveRecordWritePolicy(raw: Record<string, unknown> | undefined): RecordWritePolicy | null {
  if (raw === undefined) return null;
  const required = {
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
  };
  const receipt = {
    version_field: 'record_version',
    version_required: true,
    fields_param: 'return_fields',
    fields_required: true,
    record_field: 'record',
    status_field: 'record_status',
    available_status: 'available',
    unavailable_status: 'unavailable',
  };
  const invalidPolicy = Object.entries(required).find(([key, value]) => raw[key] !== value)?.[0];
  const actualReceipt = raw.receipt as Record<string, unknown> | undefined;
  const invalidReceipt = Object.entries(receipt).find(([key, value]) => actualReceipt?.[key] !== value)?.[0];
  const conflictMessage = typeof raw.conflict_message === 'string' ? raw.conflict_message.trim() : '';
  const invalid = invalidPolicy || (invalidReceipt && `receipt.${invalidReceipt}`)
    || (!conflictMessage && 'conflict_message');
  if (invalid) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: `runtimeContract.recordVersionPolicy.${invalid}`,
      requiredDeclarationLayer: 'P0:smart_core:page_assembler',
    }, '当前表单缺少有效的记录版本协议，请重新加载。');
  }
  return { tokenField: required.token_field, conflictReasonCode: required.conflict_reason_code, conflictMessage };
}

export function isRecordRowVersion(value: unknown): value is string {
  return typeof value === 'string' && value.startsWith('row:') && value.length > 'row:'.length;
}

export function matchesRecordWriteScope(baseline: RecordWriteBaseline | null, current: {
  model: string;
  recordId: number;
  contextEpoch: number;
  actorId: number | null;
  context: Record<string, unknown>;
}): baseline is RecordWriteBaseline {
  return Boolean(baseline && baseline.model === current.model && baseline.recordId === current.recordId
    && baseline.contextEpoch === current.contextEpoch && baseline.actorId === current.actorId
    && isRecordRowVersion(baseline.token) && baseline.returnFields[0] === 'id'
    && canonicalizeSubmissionValues(baseline.context) === canonicalizeSubmissionValues(current.context));
}

export function resolveRecordWriteReceipt(receipt: {
  ids?: unknown;
  record_status?: unknown;
  record_version?: unknown;
  record?: unknown;
} | null | undefined, baseline: RecordWriteBaseline) {
  if (!Array.isArray(receipt?.ids) || receipt.ids.length !== 1 || receipt.ids[0] !== baseline.recordId
    || !isRecordRowVersion(receipt.record_version) || receipt.record_version === baseline.token) {
    return { kind: 'invalid' } as const;
  }
  if (receipt.record_status === 'unavailable' && receipt.record === undefined) return { kind: 'unavailable' } as const;
  if (receipt.record_status !== 'available' || !receipt.record
    || typeof receipt.record !== 'object' || Array.isArray(receipt.record)) return { kind: 'invalid' } as const;
  const row = receipt.record as Record<string, unknown>;
  if (row.id !== baseline.recordId) return { kind: 'invalid' } as const;
  const readableFields: RecordWriteBaseline['returnFields'] = [
    'id', ...baseline.returnFields.slice(1).filter((field) => Object.prototype.hasOwnProperty.call(row, field)),
  ];
  const updatedBaseline = { ...baseline, returnFields: readableFields, token: receipt.record_version };
  return {
    kind: readableFields.length === baseline.returnFields.length ? 'available' as const : 'restricted' as const,
    row,
    baseline: updatedBaseline,
  };
}
