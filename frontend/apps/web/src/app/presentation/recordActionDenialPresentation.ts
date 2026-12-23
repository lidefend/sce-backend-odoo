import {
  resolveContractV2DeletePolicy,
  resolveContractV2GlobalStatus,
  type ContractRecordActionState,
} from '../contracts/v2/store';
import type { ContractV2NormalizedStore } from '../contracts/v2/types';

const operationLabels: Partial<Record<ContractRecordActionState['operation'], string>> = {
  write: '编辑', unlink: '删除',
};
const reasonLabels: Record<string, string> = {
  MODEL_ACCESS_DENIED: '当前账号没有此操作权限',
  RECORD_RULE_DENIED: '当前记录不在可操作范围内',
  RECORD_NOT_FOUND: '记录已不存在或不可访问',
  RECORD_AUTHORITY_UNRESOLVED: '暂时无法确认记录权限',
  BUSINESS_DOCUMENT_STATE_NOT_DELETABLE: '当前业务状态不允许删除',
  DELETE_POLICY_DENIED: '当前记录的删除策略不允许此操作',
  DELETE_POLICY_STATE_DENIED: '当前业务状态不允许删除',
};

/** Explain only explicit denials for supported record operations; never grant an action. */
export function describeRecordActionDenials(states: ContractRecordActionState[], options: { deleteAvailable?: boolean } = {}): string[] {
  return states.flatMap((state) => {
    if (state.operation === 'unlink' && options.deleteAvailable === false) return [];
    const label = operationLabels[state.operation];
    if (!label || state.allowed || !state.reasonCode) return [];
    return [`不可${label}：${reasonLabels[state.reasonCode] || '当前页面未允许此操作'}`];
  });
}

export function describeFormRecordActionDenials(
  store: ContractV2NormalizedStore | null,
  states: ContractRecordActionState[],
): string[] {
  const policy = resolveContractV2DeletePolicy(store);
  const status = resolveContractV2GlobalStatus(store);
  return describeRecordActionDenials(states, {
    deleteAvailable: policy.source !== 'delete_policy_default_denied'
      && status?.viewCapabilities?.unlink !== false
      && status?.entryCapabilities?.unlink !== false,
  });
}
