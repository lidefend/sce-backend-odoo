import { contractGapError } from '../../app/contract/contractGap';
import type { ContractAction } from './types';

export function resolveFormPersistenceAuthorityError(action: ContractAction | null, operation: 'create' | 'write') {
  if (!action) {
    return contractGapError({
      kind: 'contract_defect',
      missing: 'actionContract.actionRuleList[actionId=form.save]',
      requiredDeclarationLayer: 'P0:smart_core:form_persistence_action',
    }, '可编辑表单未声明保存动作');
  }
  const semantics = action.actionSemantics;
  if (
    semantics?.kind !== 'persistence'
    || semantics.executor !== 'record.save'
    || (semantics.operation !== undefined && semantics.operation !== operation)
    || (semantics.purpose !== 'save' && semantics.purpose !== 'save_draft')
  ) {
    return contractGapError({
      kind: 'contract_defect',
      failureClass: 'contract_mismatch',
      missing: 'actionContract.actionRuleList[actionId=form.save].actionSemantics',
      requiredDeclarationLayer: 'P0:smart_core:action_semantics_vocabulary',
    }, '保存动作语义声明非法');
  }
  return null;
}
