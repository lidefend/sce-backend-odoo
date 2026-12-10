import { contractGapError, requireDeclaredNumber } from '../contract/contractGap';

export type ActionViewSurfaceBudgetKey = 'filters_max' | 'filters_primary_max' | 'actions_primary_max';

export function resolveDeclaredSurfaceBudget(
  surfacePolicies: Record<string, unknown>,
  key: ActionViewSurfaceBudgetKey,
): number {
  const missing = `actionContract.surfacePolicies.${key}`;
  const value = requireDeclaredNumber(surfacePolicies[key], {
    missing,
    requiredDeclarationLayer: 'P0:smart_core:actionContract.surfacePolicies',
    min: 0,
  });
  if (!Number.isInteger(value) || value < 0) throw contractGapError({
    kind: 'contract_defect',
    missing,
    requiredDeclarationLayer: 'P0:smart_core:actionContract.surfacePolicies',
  }, `${key} must be a non-negative integer`);
  return value;
}
