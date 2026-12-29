import { isReferenceType, referenceDisplay } from '../../../../../packages/schema/src/referenceWire';
import type { FieldDescriptor } from '@sc/schema';
import type { CanonicalFormField, CanonicalFormNode, CanonicalRelationValue } from '../../app/presentation/canonicalFormRenderModel';
import type { FormSectionFieldSchema, TemplateSelectOption } from '../../components/template/formSection.types';
import type { RelationFieldAdapter } from '../../components/template/relationField.types';
import { fieldIsBusinessRelationCollection } from '../../app/presentation/canonicalFormFloorplan';
import {
  normalizeDeclaredDigits,
  resolveCurrencyDisplayLabel,
} from '../../app/presentation/businessValuePresentation';
import { contractGapError, requireDeclaredText } from '../../app/contract/contractGap';
import { projectMany2oneCapabilities } from '../../components/template/formSection.mapper';
import {
  MANY2ONE_CREATE_OPTION,
  MANY2ONE_OPEN_RECORD_OPTION,
  MANY2ONE_SEARCH_MORE_OPTION,
} from './types';
// 主从关系（one2many）每页记录数是契约声明事实（relation_entry.page_size）。
// canonical/task 形态与 native 形态共用同一声明投影：只原样透出声明值，
// 缺失或非法由渲染层停机回声明层，前端不补任何默认值。
import { relationEntry } from './relationDescriptor';

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function text(value: unknown): string {
  return String(value ?? '').trim();
}

function selectionOptions(value: unknown): TemplateSelectOption[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((item) => {
    if (Array.isArray(item) && item.length >= 2) {
      const optionValue = text(item[0]);
      const optionLabel = text(item[1]);
      return optionValue && optionLabel ? [{ value: optionValue, label: optionLabel }] : [];
    }
    const row = asRecord(item);
    const optionValue = text(row.value || row.key || row.id);
    const optionLabel = text(row.label || row.name);
    return optionValue && optionLabel ? [{ value: optionValue, label: optionLabel }] : [];
  });
}

function declaredSelectionOptions(field: CanonicalFormField): TemplateSelectOption[] {
  const descriptor = asRecord(field.fieldDescriptor);
  const options = selectionOptions(descriptor.selection);
  const fieldType = text(descriptor.fieldType).toLowerCase();
  if (fieldType === 'selection' && !options.length && descriptor.selectionDynamic !== true) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: `field.${field.fieldCode || '(unknown)'}.selection`,
      requiredDeclarationLayer: 'P0:smart_core:field_selection_projection',
    }, `选择字段 ${field.fieldCode || '(unknown)'} 缺少有效的 selection key/label 声明`);
  }
  return options;
}

function inputValue(value: unknown, fieldType = ''): string | number | boolean | null {
  // JSON 字段只读展示：它没有可编辑输入值，也不允许把对象字符串化后充当输入。
  if (fieldType === 'json') return '';
  if (value === null || value === undefined || value === false) return value as null | boolean;
  if (Array.isArray(value)) return value.length > 1 ? String(value[1] ?? '') : String(value[0] ?? '');
  if (['string', 'number', 'boolean'].includes(typeof value)) return value as string | number | boolean;
  return String(value);
}

function relationValue(value: unknown): CanonicalRelationValue | null {
  const row = asRecord(value);
  if (!Object.prototype.hasOwnProperty.call(row, 'id')) return null;
  return {
    id: row.id as string | number,
    displayName: text(row.displayName),
    model: text(row.model),
  };
}

function fieldDescriptor(field: CanonicalFormField): FieldDescriptor {
  const canonicalDescriptor = asRecord(field.fieldDescriptor);
  const selection = declaredSelectionOptions(field).map((option) => [option.value, option.label] as [string, string]);
  return {
    ...canonicalDescriptor,
    name: field.fieldCode,
    string: field.label,
    type: field.fieldType,
    ttype: field.fieldType,
    required: field.required,
    readonly: field.readonly || field.disabled,
    ...(selection.length ? { selection } : {}),
  };
}

export type CanonicalRelationProjection = Pick<
  RelationFieldAdapter,
  | 'relationKeyword'
  | 'relationOptionsForField'
  | 'selectedRelationOptions'
  | 'relationCreateMode'
  | 'relationInlineCreate'
  | 'relationCreateLabel'
  | 'relationInlineCreateLabel'
  | 'canOpenRelationRecord'
  | 'relationOpenLabel'
  | 'relationSearchLabel'
>;

export function canonicalFieldToFormSection(
  field: CanonicalFormField,
  relationProjection?: CanonicalRelationProjection,
  resolveCanonicalField?: (fieldCode: string) => CanonicalFormField | undefined,
): FormSectionFieldSchema {
  const config = asRecord(field.componentConfig);
  const descriptorRecord = asRecord(field.fieldDescriptor);
  const type = requireDeclaredText(descriptorRecord.fieldType, {
    missing: `field.${field.fieldCode || '(unknown)'}.fieldType`,
    requiredDeclarationLayer: 'P0:smart_core:field_descriptor',
  }).toLowerCase();
  const descriptor = asRecord(fieldDescriptor(field));
  const selection = declaredSelectionOptions(field);
  const semanticType = text(descriptor.semanticType).toLowerCase();
  const presentationType = semanticType === 'money' ? 'monetary' : type;
  const relationshipCollection = fieldIsBusinessRelationCollection(field);
  let relation = type === 'many2one' ? relationValue(field.value) : null;
  const runtimeRelationOptions = type === 'many2one' && relationProjection
    ? relationProjection.relationOptionsForField(field.fieldCode, field.widgetId)
      .filter((option): option is NonNullable<typeof option> => Boolean(option))
      .map((option) => ({
        value: option.id,
        label: option.label,
      }))
    : [];
  const selectedRelation = type === 'many2one' && relationProjection
    ? relationProjection.selectedRelationOptions(field.fieldCode).find((option) => (
      !relation || String(option.id) === String(relation.id)
    ))
    : undefined;
  // The read response may hydrate a selected record after the page snapshot.
  // Preserve its authoritative label alongside the id for readonly consumers;
  // a transient search keyword is never a record display name.
  if (relation && !relation.displayName && selectedRelation?.label) {
    relation = { ...relation, displayName: selectedRelation.label };
  }
  const relationKeyword = type === 'many2one' && relationProjection
    ? relationProjection.relationKeyword(field.fieldCode, field.widgetId)
    : '';
  const many2oneCapabilities = type === 'many2one' && relationProjection
    ? projectMany2oneCapabilities({
      fieldName: field.fieldCode,
      descriptor,
      resolveRelationCreateMode: (name) => relationProjection.relationCreateMode(name, field.widgetId),
      resolveRelationInlineCreate: (name) => relationProjection.relationInlineCreate(name, field.widgetId),
      resolveCanOpenRelationRecord: (name) => relationProjection.canOpenRelationRecord(name),
      resolveRelationRecordOpenLabel: (name) => relationProjection.relationOpenLabel(name),
      resolveRelationSearchLabel: (name) => relationProjection.relationSearchLabel(name),
      resolveRelationCreateLabel: (name) => relationProjection.relationCreateLabel(name),
      resolveRelationInlineCreateLabel: (name) => relationProjection.relationInlineCreateLabel(name, field.widgetId),
      relationTextValue: relationKeyword || relation?.displayName || selectedRelation?.label || '',
      many2oneCreateToken: MANY2ONE_CREATE_OPTION,
      many2oneSearchToken: MANY2ONE_SEARCH_MORE_OPTION,
      many2oneOpenToken: MANY2ONE_OPEN_RECORD_OPTION,
    })
    : { relationCreateMode: 'none' as const };
  const digits = ['float', 'monetary'].includes(type)
    ? normalizeDeclaredDigits(descriptor.digits)
    : undefined;
  const currencyField = semanticType === 'money'
    ? text(descriptor.currencyField)
    : '';
  const currencyLabel = semanticType === 'money'
    ? resolveCurrencyDisplayLabel(config.currencyValue)
    : '';
  const widget = text(descriptor.widgetType).toLowerCase();
  const widgetSemantics = asRecord(descriptor.widgetOptions);
  const readonlyEmptyText = text(widgetSemantics.readonly_empty_text);
  const dateRangeEndField = widget === 'daterange' && text(widgetSemantics.kind) === 'date_range'
    ? text(widgetSemantics.end_field)
    : '';
  const dateRangeEnd = dateRangeEndField ? resolveCanonicalField?.(dateRangeEndField) : undefined;
  return {
    key: field.widgetId,
    name: field.fieldCode,
    label: field.label,
    hideLabel: field.hideLabel,
    type: presentationType,
    widget,
    nativeLocator: field.nativeLocator || undefined,
    occurrenceIndex: field.occurrenceIndex || undefined,
    sourcePosition: field.sourcePosition ?? undefined,
    widgetSemantics,
    readonlyEmptyText: readonlyEmptyText || undefined,
    componentConfig: config,
    componentKey: field.componentResolution.componentKey,
    componentReadiness: field.componentResolution.readiness,
    componentRenderer: field.componentResolution.renderer,
    componentRendererVersion: field.componentResolution.rendererVersion,
    componentSupportedContractVersion: field.componentResolution.supportedContractVersion,
    contractVersion: field.componentResolution.contractVersion,
    pageContractVersion: field.pageContractVersion,
    componentFallback: field.componentResolution.fallback,
    presentationMode: field.presentationMode,
    renderProfile: field.renderProfile,
    semanticRole: field.semanticRole || undefined,
    sectionNavigationTarget: relationshipCollection ? `field:${field.widgetId}:relation` : undefined,
    sectionContentKind: relationshipCollection ? 'relation-collection' : undefined,
    sectionSourceIdentity: relationshipCollection ? field.widgetId : undefined,
    digits,
    unit: descriptor.unit as FormSectionFieldSchema['unit'],
    temporal: descriptor.temporal as FormSectionFieldSchema['temporal'],
    currencyField: currencyField || undefined,
    currencyLabel: currencyLabel || undefined,
    required: field.required,
    invalid: field.invalid,
    errorText: field.errorText || undefined,
    readonly: field.readonly || field.disabled,
    auth: field.auth || undefined,
    helpText: typeof field.fieldDescriptor.help === 'string' ? field.fieldDescriptor.help : undefined,
    maxLength: field.maxLength,
    inputPlaceholder: field.placeholder || undefined,
    password: field.password,
    span: field.span,
    value: relation ? relation.displayName : field.value,
    readonlyDisplayText: isReferenceType(type) ? field.referenceText ?? referenceDisplay(
      type, field.fieldCode, '', { [field.fieldCode]: field.value },
    ) : undefined,
    relationValue: relation || field.value,
    inputValue: relation ? relation.id : inputValue(field.value, type),
    dateRangeEndField: dateRangeEndField || undefined,
    dateRangeEndInputValue: dateRangeEnd
      ? inputValue(dateRangeEnd.value)
      : dateRangeEndField ? inputValue(config.dateRangeEndValue) : undefined,
    // Display text of the selected record only. The transient search keyword is
    // projected on its own channel so it can never be presented as the value.
    many2oneTextValue: relation?.displayName || selectedRelation?.label || undefined,
    relationQueryKeyword: relationKeyword || undefined,
    selectionOptions: selection,
    relationOptions: runtimeRelationOptions,
    ...many2oneCapabilities,
    one2manyPageSize: type === 'one2many' ? relationEntry(descriptor)?.pageSize : undefined,
    descriptor,
    fileName: text(descriptor.filename),
  };
}

export function visibleCanonicalFields(node: CanonicalFormNode): CanonicalFormField[] {
  return node.fields.filter((field) => field.visible);
}

export function canonicalSectionFields(node: CanonicalFormNode): CanonicalFormField[] {
  return visibleCanonicalFields(node);
}

export type CanonicalRelationVisibilityProjection = Pick<
  RelationFieldAdapter,
  'visibleOne2manyRows'
>;

export function canonicalFieldHasPresentableValue(
  field: CanonicalFormField,
  relationProjection?: CanonicalRelationVisibilityProjection,
): boolean {
  const type = text(field.fieldType).toLowerCase();
  if (!field.readonly || !relationProjection || type !== 'one2many') return true;
  return relationProjection.visibleOne2manyRows(field.fieldCode).length > 0;
}

export function canonicalNodeHasPresentableContent(
  node: CanonicalFormNode,
  relationProjection?: CanonicalRelationVisibilityProjection,
): boolean {
  if (!node.visible) return false;
  if (node.nativePresentation.nodeComponent) return true;
  if (visibleCanonicalFields(node).some((field) => canonicalFieldHasPresentableValue(field, relationProjection))) return true;
  if (node.text.trim() || node.action || node.nativeWidget) return true;
  if (['chatter', 'activity', 'attachment'].includes(node.kind.toLowerCase())) return true;
  return node.children.some((child) => canonicalNodeHasPresentableContent(child, relationProjection));
}

export function visibleCanonicalChildren(node: CanonicalFormNode): CanonicalFormNode[] {
  return node.children.filter((child) => (
    child.visible
    && canonicalNodeHasContent(child)
  ));
}

export function canonicalNodeHasContent(node: CanonicalFormNode): boolean {
  if (!node.visible) return false;
  if (visibleCanonicalFields(node).length) return true;
  if (node.text.trim()) return true;
  if (node.action || node.nativeWidget) return true;
  if (['chatter', 'activity', 'attachment'].includes(node.kind.toLowerCase())) return true;
  return node.children.some(canonicalNodeHasContent);
}
