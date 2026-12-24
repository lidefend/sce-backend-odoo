import { contractGapError } from '../contract/contractGap';

export type NativeTaxGroup = {
  tax_group_id: number;
  tax_group_name: string;
  tax_group_amount: number;
  formatted_tax_group_amount: string;
  formatted_tax_group_base_amount: string;
  hide_base_amount?: boolean;
};

type NativeTaxTotals = Record<string, unknown> & {
  formatted_amount_untaxed: string;
  formatted_amount_total: string;
  subtotals: { name: string; formatted_amount: string }[];
  groups_by_subtotal: Record<string, NativeTaxGroup[]>;
  display_tax_base?: boolean;
  display_rounding?: boolean;
  formatted_rounding_amount?: string;
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value && typeof value === 'object' && !Array.isArray(value));
}

export function readNativeTaxTotals(value: unknown): NativeTaxTotals | null {
  if (value == null || value === false) return null;
  const invalid = () => contractGapError({
    kind: 'contract_defect',
    missing: 'native_tax_totals.value_shape',
    requiredDeclarationLayer: 'P0:smart_core:native_widget',
  }, '原生税额汇总缺少可消费的金额和税组数据');
  if (!isRecord(value) || typeof value.formatted_amount_untaxed !== 'string'
    || typeof value.formatted_amount_total !== 'string' || !Array.isArray(value.subtotals)
    || !isRecord(value.groups_by_subtotal)) throw invalid();
  const groups = value.groups_by_subtotal;
  for (const row of value.subtotals) {
    if (!isRecord(row) || typeof row.name !== 'string' || typeof row.formatted_amount !== 'string'
      || !Object.hasOwn(groups, row.name)) throw invalid();
    const entries = groups[row.name];
    if (!Array.isArray(entries) || entries.some(group => !isRecord(group)
      || !Number.isSafeInteger(group.tax_group_id) || typeof group.tax_group_name !== 'string'
      || typeof group.tax_group_amount !== 'number' || !Number.isFinite(group.tax_group_amount)
      || typeof group.formatted_tax_group_amount !== 'string'
      || typeof group.formatted_tax_group_base_amount !== 'string')) throw invalid();
  }
  return value as NativeTaxTotals;
}
