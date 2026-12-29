import type { ApprovalEntry, ProductMyWorkFact, ProductMyWorkItem } from '../../api/myWork';
import {
  formatMonetaryDisplayValue,
  normalizeDeclaredDigits,
} from './businessValuePresentation';
import { buildPagePath } from '../contracts/v2/pageEntry';
import { contractGapError } from '../contract/contractGap';
import { FIELD_VALUE_EMPTY_TEXT, formatTemporalFieldValue } from '../../utils/fieldSemantics';
import { runtimeIntlLocale } from '../../utils/localizedDisplay';

export type ProductMyWorkFactPresentation = {
  key: string;
  fact: ProductMyWorkFact;
  display: string;
};

export function approvalStepRoute(entry: ApprovalEntry | undefined, origin: ProductMyWorkItem['target']['work_item_origin']) {
  if (!entry?.route || origin?.source !== 'tier.review' || !Number.isSafeInteger(origin.id) || origin.id <= 0) return '';
  return entry.route + '?work_item_id=' + origin.id;
}

export function readApprovalFocus(raw: unknown, source?: unknown): number | undefined {
  if (raw === undefined && source === undefined) return undefined;
  if ((source !== undefined && source !== 'tier.review') || typeof raw !== 'string' || !/^[1-9]\d*$/.test(raw) || !Number.isSafeInteger(Number(raw))) {
    throw new Error('审批步骤链接无效，请从审批清单重新选择。');
  }
  return Number(raw);
}

type ApprovalRow = Pick<ProductMyWorkItem, 'key'> & {
  target: Pick<ProductMyWorkItem['target'], 'work_item_origin'>;
};

export function approvalSelectionKey(item: ApprovalRow) {
  const origin = item.target.work_item_origin;
  return origin ? JSON.stringify([item.key, origin.source, origin.id]) : item.key;
}

export function resolveApprovalSelection<T extends ApprovalRow>(
  items: T[], chosen: string, index: number, query: { focus_step?: number; result_step?: number },
  confirmedStep?: number,
) {
  if (query.focus_step !== undefined) {
    return items.find(item => item.target.work_item_origin?.source === 'tier.review'
      && item.target.work_item_origin.id === query.focus_step);
  }
  const current = items.find(item => approvalSelectionKey(item) === chosen);
  if (current) return current;
  if (chosen && (!query.result_step || query.result_step !== confirmedStep)) return undefined;
  return items[Math.max(0, Math.min(index, items.length - 1))];
}

export function resolveProductMyWorkDetail(item: Pick<ProductMyWorkItem, 'scene_key' | 'target'>) {
  const targetScene = typeof item.target?.scene_key === 'string' ? item.target.scene_key.trim() : '';
  const itemScene = typeof item.scene_key === 'string' ? item.scene_key.trim() : '';
  const sceneKey = targetScene || itemScene;
  if (!/^[a-zA-Z0-9_][a-zA-Z0-9_.:-]*$/.test(sceneKey)) return null;
  if (targetScene && itemScene && targetScene !== itemScene) return null;

  const rawId: unknown = item.target?.record_id;
  const recordId = typeof rawId === 'string' && /^\d+$/.test(rawId.trim())
    ? Number(rawId)
    : rawId;
  if (typeof recordId !== 'number' || !Number.isSafeInteger(recordId) || recordId <= 0) return null;
  const origin = item.target.work_item_origin;
  if (origin && (origin.source !== 'tier.review' || !Number.isSafeInteger(origin.id) || origin.id <= 0)) return null;
  const query = {
    record_id: recordId,
    ...(origin ? { work_item_source: origin.source, work_item_id: origin.id } : {}),
  };
  return { recordId, route: buildPagePath(sceneKey, query) };
}

function normalizedDigits(value: unknown) {
  const digits = normalizeDeclaredDigits([20, Number(value)]);
  if (!digits) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: 'product_my_work.fact.money.digits',
      requiredDeclarationLayer: 'P0:smart_core:money_fact_digits_projection',
    }, '我的工作金额事实缺少契约声明精度 digits');
  }
  return digits;
}

export function formatProductMyWorkFact(fact: ProductMyWorkFact, timeZone = '', locale = ''): string {
  if (fact.display_role === 'money') {
    const money = fact.money;
    if (money?.value == null || !Number.isFinite(Number(money.value))) return FIELD_VALUE_EMPTY_TEXT;
    const digits = normalizedDigits(money.digits);
    return formatMonetaryDisplayValue(
      Number(money.value),
      digits,
      money.currency || money.currency_symbol || '',
      runtimeIntlLocale(locale),
      FIELD_VALUE_EMPTY_TEXT,
    );
  }
  if (fact.display_role === 'datetime') {
    return formatTemporalFieldValue(fact.value, 'datetime', 'compact', timeZone) || FIELD_VALUE_EMPTY_TEXT;
  }
  return String(fact.value ?? '').trim() || FIELD_VALUE_EMPTY_TEXT;
}

export function productMyWorkIdentityDisplay(
  label: string,
  amount?: ProductMyWorkFact,
  timeZone = '',
): string {
  const identity = String(label || '').trim();
  if (!identity || amount?.display_role !== 'money') return identity;
  const amountDisplay = formatProductMyWorkFact(amount, timeZone).trim();
  if (!amountDisplay || amountDisplay === FIELD_VALUE_EMPTY_TEXT) return identity;
  const segments = identity.split(/\s+\/\s+/);
  const money = amount.money;
  // The native record label uses the declared symbol before a grouped number.
  // Intl may present the same CNY amount as CN¥ in the amount chip.
  const symbol = money?.currency_symbol?.trim();
  const nativeAmount = symbol && money
    ? symbol + formatMonetaryDisplayValue(money.value, normalizedDigits(money.digits), '', 'en-US')
    : '';
  const visibleSegments = segments.filter(segment => segment !== amountDisplay && segment !== nativeAmount);
  if (visibleSegments.length === segments.length) return identity;
  return visibleSegments.join(' / ').trim() || identity;
}

export function productMyWorkTaskFacts(
  facts: ProductMyWorkFact[],
  hasAmountChip: boolean,
): ProductMyWorkFact[] {
  return hasAmountChip
    ? facts.filter((fact) => fact.display_role !== 'money')
    : facts;
}

export function productMyWorkSearchMatches(
  searchText: unknown,
  query: unknown,
  locale = '',
): boolean {
  const requested = String(query ?? '').trim();
  if (!requested) return true;
  const resolvedLocale = runtimeIntlLocale(locale);
  return String(searchText ?? '')
    .toLocaleLowerCase(resolvedLocale)
    .includes(requested.toLocaleLowerCase(resolvedLocale));
}

export function partitionProductMyWorkFacts(
  facts: ProductMyWorkFact[],
  visibleLimit = 3,
  timeZone = '',
): { primary: ProductMyWorkFactPresentation[]; supplementary: ProductMyWorkFactPresentation[] } {
  const rows = facts.map((fact, index) => ({
    key: `${String(fact.key || 'fact')}:${index}`,
    fact,
    display: formatProductMyWorkFact(fact, timeZone),
    index,
  }));
  const businessRows = rows.filter((row) => row.fact.field_group !== 'audit');
  const amount = businessRows.find((row) => row.fact.display_role === 'money');
  const ordered = [amount, ...businessRows.filter((row) => row !== amount)].filter(
    (row): row is typeof rows[number] => Boolean(row),
  );
  const primaryIndexes = new Set(ordered.slice(0, Math.max(1, visibleLimit)).map((row) => row.index));
  return {
    primary: rows.filter((row) => primaryIndexes.has(row.index)),
    supplementary: rows.filter((row) => !primaryIndexes.has(row.index)),
  };
}

export function matchesReviewDecision(
  item: Pick<ProductMyWorkItem, 'decisions'>,
  rule: { button?: { name?: string; type?: string }; sourceActionKey?: string },
) {
  return item.decisions?.find(decision => decision.method && rule.button?.type === 'object'
    && decision.method === rule.button.name && (decision.purpose === 'approve' || decision.purpose === 'reject')
    && (!decision.source_key || decision.source_key === rule.sourceActionKey));
}
