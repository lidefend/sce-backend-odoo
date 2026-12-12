import { contractGapError } from '../../app/contract/contractGap';
import * as domain from '../../../../../packages/schema/src/nativeRelationDomain';

function evaluate<T>(callback: () => T): T {
  try {
    return callback();
  } catch (error) {
    if (!(error instanceof domain.NativeRelationDomainError)) throw error;
    throw contractGapError({ kind: 'contract_defect', missing: 'relation.domain_expression',
      requiredDeclarationLayer: 'P0:smart_core:native_relation_domain' }, error.message);
  }
}

export function relationDomainExpression(...args: Parameters<typeof domain.relationDomainExpression>) {
  return evaluate(() => domain.relationDomainExpression(...args));
}

export function evaluateNativeValueExpression(...args: Parameters<typeof domain.evaluateNativeValueExpression>) {
  return evaluate(() => domain.evaluateNativeValueExpression(...args));
}

export function evaluateRelationDomainExpression(...args: Parameters<typeof domain.evaluateRelationDomainExpression>) {
  return evaluate(() => domain.evaluateRelationDomainExpression(...args));
}
