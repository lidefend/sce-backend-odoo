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

function finiteAmount(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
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
  if (['amount_untaxed', 'amount_total', 'rounding_amount', 'amount_total_rounded']
    .some(key => Object.hasOwn(value, key) && !finiteAmount(value[key]))
    || ['display_tax_base', 'display_rounding']
      .some(key => Object.hasOwn(value, key) && typeof value[key] !== 'boolean')
    || (Object.hasOwn(value, 'formatted_rounding_amount') && typeof value.formatted_rounding_amount !== 'string')) throw invalid();

  const groups = value.groups_by_subtotal;
  const subtotalNames = new Set<string>();
  const groupIds = new Set<number>();
  for (const row of value.subtotals) {
    if (!isRecord(row) || typeof row.name !== 'string' || !row.name || subtotalNames.has(row.name)
      || typeof row.formatted_amount !== 'string' || (Object.hasOwn(row, 'amount') && !finiteAmount(row.amount))
      || !Object.hasOwn(groups, row.name)) throw invalid();
    subtotalNames.add(row.name);
    const entries = groups[row.name];
    if (!Array.isArray(entries)) throw invalid();
    for (const group of entries) {
      if (!isRecord(group) || typeof group.tax_group_id !== 'number' || !Number.isSafeInteger(group.tax_group_id)
        || group.tax_group_id <= 0 || groupIds.has(group.tax_group_id) || typeof group.tax_group_name !== 'string'
        || !finiteAmount(group.tax_group_amount)
        || (Object.hasOwn(group, 'tax_group_base_amount') && !finiteAmount(group.tax_group_base_amount))
        || (Object.hasOwn(group, 'hide_base_amount') && typeof group.hide_base_amount !== 'boolean')
        || typeof group.formatted_tax_group_amount !== 'string'
        || typeof group.formatted_tax_group_base_amount !== 'string') throw invalid();
      groupIds.add(group.tax_group_id);
    }
  }
  if (Object.keys(groups).length !== subtotalNames.size) throw invalid();
  return value as NativeTaxTotals;
}

// Draft metadata belongs to the form. Only the native value crosses the API boundary.
function isNativeTaxTotalsDraft(value: unknown): value is { pendingNativeTaxTotals: unknown } {
  return isRecord(value) && Object.hasOwn(value, 'pendingNativeTaxTotals');
}

export function nativeTaxTotalsRequestValue(value: unknown) {
  return isNativeTaxTotalsDraft(value) ? value.pendingNativeTaxTotals : value;
}

export function resolveNativeTaxTotalsPresentation(value: unknown) {
  const pending = isNativeTaxTotalsDraft(value);
  const totals = readNativeTaxTotals(nativeTaxTotalsRequestValue(value));
  return { totals, pending, totalLabel: pending ? null : totals?.formatted_amount_total };
}

export function updateNativeTaxGroup(totals: NativeTaxTotals, subtotal: string, groupId: number, amount: number) {
  return {
    pendingNativeTaxTotals: {
      ...totals,
      groups_by_subtotal: {
        ...totals.groups_by_subtotal,
        [subtotal]: totals.groups_by_subtotal[subtotal].map(group => group.tax_group_id === groupId
          ? { ...group, tax_group_amount: amount }
          : group),
      },
    },
  };
}
