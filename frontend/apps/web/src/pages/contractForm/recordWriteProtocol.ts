import { inspectRecordWritePolicy, inspectRecordWriteReceipt, isRecordRowVersion } from '../../../../../packages/schema/src/recordWriteWire';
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
  const { invalid, tokenField, conflictReasonCode, conflictMessage } = inspectRecordWritePolicy(raw);
  if (invalid) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: `runtimeContract.recordVersionPolicy.${invalid}`,
      requiredDeclarationLayer: 'P0:smart_core:page_assembler',
    }, '当前表单缺少有效的记录版本协议，请重新加载。');
  }
  return { tokenField, conflictReasonCode, conflictMessage };
}

export { isRecordRowVersion };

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
  field_results?: unknown;
} | null | undefined, baseline: RecordWriteBaseline) {
  const result = inspectRecordWriteReceipt(receipt, baseline.recordId, baseline.token, baseline.returnFields);
  if (result.kind !== 'available') return result;
  const { row, token } = result;
  const readableFields: RecordWriteBaseline['returnFields'] = [
    'id', ...baseline.returnFields.slice(1).filter((field) => Object.prototype.hasOwnProperty.call(row, field)),
  ];
  const updatedBaseline = { ...baseline, returnFields: readableFields, token };
  return {
    kind: readableFields.length === baseline.returnFields.length ? 'available' as const : 'restricted' as const,
    row,
    baseline: updatedBaseline,
  };
}
