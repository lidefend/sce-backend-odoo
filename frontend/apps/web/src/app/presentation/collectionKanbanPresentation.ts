import { FIELD_VALUE_EMPTY_TEXT } from '../../utils/fieldSemantics';
import { contractGapError } from '../contract/contractGap';
import {
  presentDeclaredBusinessValue,
  resolveCurrencyDisplayLabel,
} from './businessValuePresentation';

export type CollectionKanbanFieldOption = {
  name: string;
  type?: string;
  dataType?: string;
  componentKey?: string;
  widget?: string;
  nativeLabelClasses?: Record<string, unknown>;
  cellRole?: string;
  selection?: Array<{ value: string; label: string }>;
  digits?: [number, number];
  unit?: {
    kind: 'percent' | 'duration' | 'count' | 'quantity';
    code: string;
    label: string;
  };
  currencyField?: string;
  temporal?: {
    kind: 'date' | 'datetime';
    timezoneAuthority: 'user' | 'record' | 'not_applicable';
  };
};

export function presentCollectionKanbanCell(input: {
  field: string;
  value: unknown;
  row?: Record<string, unknown>;
  statusFields?: readonly string[];
  fieldSelections?: Record<string, Array<{ value: string; label: string }>>;
  columnOptions?: readonly CollectionKanbanFieldOption[];
  timeZone?: string;
}) {
  const option = (input.columnOptions || []).find((candidate) => candidate.name === input.field);
  const currencyField = String(option?.currencyField || '').trim();
  const presentation = presentDeclaredBusinessValue({
    field: {
      name: input.field,
      type: option?.type,
      dataType: option?.dataType,
      componentKey: option?.componentKey,
      widget: option?.widget,
      cellRole: option?.cellRole,
      selection: option?.selection || input.fieldSelections?.[input.field],
      digits: option?.digits,
      unit: option?.unit,
      currencyField,
      temporal: option?.temporal,
    },
    value: input.value,
    currencyLabel: currencyField
      ? resolveCurrencyDisplayLabel(input.row?.[currencyField])
      : '',
    emptyText: FIELD_VALUE_EMPTY_TEXT,
    status: option?.widget === 'label_selection' || (input.statusFields || []).includes(input.field),
    timeZone: input.timeZone,
    temporalProfile: 'compact',
  });
  if (option?.widget !== 'label_selection' || presentation.kind !== 'status') return presentation;
  const declared = option.nativeLabelClasses?.[String(input.value)];
  const tone: typeof presentation.tone = declared === 'success' || declared === 'warning' || declared === 'danger' || declared === 'info'
    ? declared : declared === 'default' || declared === 'secondary' ? 'neutral' : 'info';
  return { ...presentation, tone, badgeSemantic: tone === 'neutral' ? 'default' as const : tone };
}

export function presentCollectionKanbanTitle(input: {
  titleField: string;
  value: unknown;
  columnOptions?: readonly CollectionKanbanFieldOption[];
}): string {
  const titleField = String(input.titleField || '').trim();
  if (!titleField) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: 'list_profile.primary_field',
      requiredDeclarationLayer: 'P0:smart_core:contract_governance_list_surface.primary_field',
    }, '看板缺少标题字段声明');
  }
  const option = (input.columnOptions || []).find((candidate) => candidate.name === titleField);
  if (!option || !String(option.type || option.dataType || '').trim()) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: `list_profile.primary_field.${titleField}.field_descriptor`,
      requiredDeclarationLayer: 'P0:smart_core:contract_governance_list_surface.primary_field',
    }, `看板标题字段 ${titleField} 缺少字段描述符`);
  }
  return presentCollectionKanbanCell({
    field: titleField,
    value: input.value,
    columnOptions: input.columnOptions,
  }).text;
}
