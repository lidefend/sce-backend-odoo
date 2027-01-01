import { nativeRelationColorTree } from '../../app/presentation/nativeRelationColorTree';
import { evaluateRelationDomainExpression, relationDomainExpression } from './nativeRelationDomain';
import type { FieldDescriptor } from '@sc/schema';
import { contractGapError, requireDeclaredNumber } from '../../app/contract/contractGap';
import { toPositiveInt } from '../../app/contractRuntime';
import { normalizeModelWriteAuthority, normalizeRecordOpenIntent } from '../../app/runtime/recordEntryContract';
import { cleanRelationDisplayLabel, fieldType, normalizeRelationIds, parseMany2oneDisplay } from './fieldUtils';
import type { RelationOption, RelationSearchColumn, RelationSearchRow, RelationUiLabels } from './types';

export function relationOccurrenceKeyPrefix(field: string): string {
  return `occurrence:${field}:`;
}

export function relationCandidateKey(field: string, widgetId?: string): string {
  return widgetId ? relationOccurrenceKeyPrefix(field) + widgetId : field;
}

export function relationEntry(descriptor?: FieldDescriptor) {
  const entry = (descriptor as Record<string, unknown> | undefined)?.relationEntry;
  if (!entry || typeof entry !== 'object' || Array.isArray(entry)) return null;
  const row = entry as Record<string, unknown>;
  const actionId = toPositiveInt(row.action_id);
  const menuId = toPositiveInt(row.menu_id);
  const createModeRaw = String(row.create_mode || '').trim().toLowerCase();
  const createMode = ['page', 'dialog', 'quick'].includes(createModeRaw) ? createModeRaw : 'disabled';
  const defaultVals = row.default_vals && typeof row.default_vals === 'object' && !Array.isArray(row.default_vals)
    ? (row.default_vals as Record<string, unknown>)
    : {};
  const defaultFromFields = row.default_from_fields && typeof row.default_from_fields === 'object' && !Array.isArray(row.default_from_fields)
    ? (row.default_from_fields as Record<string, unknown>)
    : {};
  const domain = Array.isArray(row.domain) ? row.domain as unknown[] : [];
  const inlineRaw = row.inline_create && typeof row.inline_create === 'object' && !Array.isArray(row.inline_create)
    ? row.inline_create as Record<string, unknown>
    : {};
  const inlineEnabled = inlineRaw.enabled === true;
  const inlineNameField = String(inlineRaw.name_field || '').trim();
  const inlineMatch = String(inlineRaw.match || '').trim();
  const fieldName = String((descriptor as Record<string, unknown> | undefined)?.name || '(unknown)').trim() || '(unknown)';
  if (inlineEnabled && !inlineNameField) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: `field.${fieldName}.relationEntry.inlineCreate.nameField`,
      requiredDeclarationLayer: 'P0:smart_core:page_assembler._build_relation_inline_create_contract',
    }, `关系字段 ${fieldName} 的内联创建缺少 name_field 声明`);
  }
  if (inlineEnabled && !inlineMatch) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: `field.${fieldName}.relationEntry.inlineCreate.match`,
      requiredDeclarationLayer: 'P0:smart_core:page_assembler._build_relation_inline_create_contract',
    }, `关系字段 ${fieldName} 的内联创建缺少 match 声明`);
  }
  const switchContext = row.switch_context;
  if (switchContext && typeof switchContext === 'object' && 'enabled' in switchContext && switchContext.enabled === true) {
    throw contractGapError({
      kind: 'contract_defect',
      failureClass: 'contract_mismatch',
      missing: `field.${fieldName}.relationEntry.switch_context`,
      requiredDeclarationLayer: 'P0:smart_core:relation_entry_projection',
    }, `关系字段 ${fieldName} 缺少可用的上下文切换配置`);
  }
  const entryTarget = row.entry_target && typeof row.entry_target === 'object' && !Array.isArray(row.entry_target)
    ? row.entry_target as Record<string, unknown>
    : {};
  return {
    model: String(row.model || '').trim(),
    actionId,
    menuId,
    sceneKey: String(row.scene_key || row.sceneKey || entryTarget.scene_key || '').trim(),
    canRead: row.can_read === true,
    canOpen: row.can_open === true,
    entryIntent: normalizeRecordOpenIntent(row.entry_intent) || 'open',
    modelWriteAuthority: normalizeModelWriteAuthority(row.model_write_authority),
    canCreate: Boolean(row.can_create),
    createMode,
    defaultVals,
    defaultFromFields,
    domain,
    order: String(row.order || '').trim(),
    displayField: String(row.display_field || row.displayField || '').trim(),
    reasonCode: String(row.reason_code || '').trim(),
    // P0 契约声明：关系字段候选取数规模（空关键字 options_limit / 有关键字
    // options_search_limit）。投影只原样透出声明值，消费点经 requireDeclaredNumber
    // 缺失或非法即停机；此处不得夹取、不得补前端默认值。声明来源见
    // page_assembler._build_relation_entry_for_field 与 contract-basis 台账绑定。
    options_limit: row.options_limit,
    options_search_limit: row.options_search_limit,
    // P0 契约声明：主从关系明细集合每页记录数。投影只原样透出声明值，
    // 消费点经 requireDeclaredNumber 缺失或非法即停机；此处不得补前端默认值。
    pageSize: row.page_size,
    inlineCreate: {
      enabled: inlineEnabled,
      createOnNoMatch: inlineRaw.create_on_no_match === true,
      nameField: inlineNameField,
      match: inlineMatch,
    },
  };
}

export function relationModel(descriptor?: FieldDescriptor) {
  const descriptorRecord = descriptor as Record<string, unknown> | undefined;
  const relation = String(descriptorRecord?.relation || '').trim();
  const entry = relationEntry(descriptor);
  const entryModel = String(entry?.model || '').trim();
  if (relation && entryModel && relation !== entryModel) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: `field.${String(descriptorRecord?.name || '(unknown)').trim() || '(unknown)'}.relation_model_consistency`,
      requiredDeclarationLayer: 'P0:smart_core:relation_target_projection',
    }, `关系字段 ${String(descriptorRecord?.name || '(unknown)')} 的 relation 与 relationEntry.model 冲突`);
  }
  return relation || entryModel;
}

export function relationOrder(descriptor?: FieldDescriptor) {
  const entry = relationEntry(descriptor);
  return String(entry?.order || '').trim() || 'id desc';
}

export function relationColorField(descriptor?: FieldDescriptor) {
  const row = descriptor && typeof descriptor === 'object' ? descriptor as Record<string, unknown> : {};
  const options = row.widgetOptions && typeof row.widgetOptions === 'object' && !Array.isArray(row.widgetOptions)
    ? row.widgetOptions as Record<string, unknown>
    : {};
  const colorField = String(options.color_field || '').trim();
  return nativeRelationColorTree(descriptor)?.colorField || colorField;
}

export function relationReadFields(descriptor?: FieldDescriptor) {
  const fields = new Set(['id', 'display_name']);
  const entry = relationEntry(descriptor);
  if (entry?.displayField) fields.add(entry.displayField);
  const colorField = relationColorField(descriptor);
  if (colorField) fields.add(colorField);
  return Array.from(fields);
}

export function relationOptionFromRow(row: Record<string, unknown>, descriptor?: FieldDescriptor): RelationOption | null {
  const id = Number(row.id);
  if (!Number.isFinite(id) || id <= 0) return null;
  const entry = relationEntry(descriptor);
  const displayField = String(entry?.displayField || '').trim();
  const displayValue = displayField ? row[displayField] : '';
  // A declared display field can itself be a many2one. Its identity
  // belongs to the related object, not to the option being selected.
  const displayLabel = typeof displayValue === 'object'
    ? parseMany2oneDisplay(displayValue)?.label
    : displayValue;
  const label = cleanRelationDisplayLabel((nativeRelationColorTree(descriptor) && row.display_name)
    || displayLabel || row.display_name || row.name);
  if (!label) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: `relation_option.${Math.trunc(id)}.label`,
      requiredDeclarationLayer: 'P0:smart_core:relation_display_projection',
    }, '候选项缺少名称，请刷新后重试。');
  }
  const colorField = relationColorField(descriptor);
  const colorValue = colorField ? Number(row[colorField]) : NaN;
  return {
    id: Math.trunc(id),
    label,
    ...(Number.isFinite(colorValue) ? { color: Math.trunc(colorValue) } : {}),
  };
}

export function relationOptionsFromRecords(records: unknown, descriptor?: FieldDescriptor): RelationOption[] {
  return (Array.isArray(records) ? records : [])
    .map((row) => relationOptionFromRow(row as Record<string, unknown>, descriptor))
    .filter((item): item is RelationOption => Boolean(item));
}

export function relationOptionsWithSelectedFallback(options: RelationOption[] | undefined): RelationOption[] {
  return Array.isArray(options) ? options.filter((item): item is RelationOption => Boolean(item)) : [];
}

export function selectedRelationOptionsFromValue(options: RelationOption[] | undefined, value: unknown): RelationOption[] {
  const rows = relationOptionsWithSelectedFallback(options);
  const byId = new Map(rows.map((option) => [option.id, option]));
  return normalizeRelationIds(value).flatMap((id) => {
    const option = byId.get(id);
    return option ? [option] : [];
  });
}

export function mergeRelationOptionRows(current: RelationOption[] | undefined, incoming: RelationOption[]) {
  const currentRows = Array.isArray(current) ? current : [];
  const incomingIds = new Set(incoming.map((item) => item.id));
  return [
    ...incoming,
    ...currentRows.filter((item) => !incomingIds.has(item.id)),
  ];
}

export function upsertRelationOptionRows(current: RelationOption[] | undefined, option: RelationOption | null) {
  if (!option) return Array.isArray(current) ? current : [];
  const currentRows = Array.isArray(current) ? current : [];
  if (currentRows.some((item) => item.id === option.id)) return currentRows;
  return [option, ...currentRows];
}

export function exactRelationOption(rows: RelationOption[], keyword: string) {
  const normalized = String(keyword || '').trim().toLowerCase();
  if (!normalized) return null;
  return rows.find((row) => row.label.trim().toLowerCase() === normalized) || null;
}

export function resolveRelationQuickFillOption(rows: RelationOption[], keyword: string, matchMode = 'exact_label') {
  const normalized = String(keyword || '').trim();
  if (!normalized) return null;
  const lowered = normalized.toLowerCase();
  const candidates = rows.filter((row) => row.label.trim().toLowerCase().includes(lowered));
  const exact = exactRelationOption(candidates, normalized);
  if (exact) return exact;
  return matchMode === 'single_contains_or_exact' && candidates.length === 1 ? candidates[0] : null;
}

export function hasAmbiguousRelationMatches(rows: RelationOption[], keyword: string, matchMode = 'exact_label') {
  const normalized = String(keyword || '').trim().toLowerCase();
  if (!normalized) return false;
  const candidates = rows.filter((row) => row.label.trim().toLowerCase().includes(normalized));
  const exactCount = candidates.filter((row) => row.label.trim().toLowerCase() === normalized).length;
  if (exactCount > 1) return true;
  if (exactCount === 1) return false;
  return matchMode === 'single_contains_or_exact' && candidates.length > 1;
}

export function singleContainingRelationOption(rows: RelationOption[], keyword: string) {
  const normalized = String(keyword || '').trim().toLowerCase();
  if (!normalized) return null;
  const candidates = rows.filter((row) => row.label.trim().toLowerCase().includes(normalized));
  return candidates.length === 1 ? candidates[0] : null;
}

export function relationUiLabels(descriptor?: FieldDescriptor): RelationUiLabels {
  const entry = (descriptor as Record<string, unknown> | undefined)?.relationEntry;
  const labels = entry && typeof entry === 'object' && !Array.isArray(entry)
    ? (entry as Record<string, unknown>).ui_labels
    : null;
  if (!labels || typeof labels !== 'object' || Array.isArray(labels)) return {};
  return Object.entries(labels as Record<string, unknown>).reduce<RelationUiLabels>((acc, [key, value]) => {
    const label = String(value || '').trim();
    if (key && label) acc[key] = label;
    return acc;
  }, {});
}

export function relationUiLabel(descriptor: FieldDescriptor | undefined, key: string, fallback = '') {
  return relationUiLabels(descriptor)[key] || fallback || key;
}

export function relationCreateMode(descriptor?: FieldDescriptor): 'page' | 'dialog' | 'quick' | 'none' {
  const entry = relationEntry(descriptor);
  if (!entry) return 'none';
  if (entry.createMode === 'page' && entry.canCreate && entry.sceneKey) return 'page';
  if (entry.createMode === 'dialog' && entry.canCreate && entry.sceneKey) return 'dialog';
  if (entry.createMode === 'quick' && entry.canCreate) return 'quick';
  return 'none';
}

export function relationInlineCreate(descriptor?: FieldDescriptor) {
  const entry = relationEntry(descriptor);
  if (entry?.canCreate === true && entry.inlineCreate?.enabled) {
    return {
      enabled: true,
      createOnNoMatch: entry.inlineCreate.createOnNoMatch,
      nameField: entry.inlineCreate.nameField,
      match: entry.inlineCreate.match,
    };
  }
  return {
    enabled: false,
    createOnNoMatch: false,
    nameField: '',
    match: '',
  };
}

const dynamicDomainTupleSource = String.raw`\(\s*['"]([\w.]+)['"]\s*,\s*['"]([=!<>]{1,2}\??|in|not in|ilike|like)['"]\s*,\s*([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*\)`;
const literalDomainTupleSource = String.raw`\(\s*['"]([\w.]+)['"]\s*,\s*['"]([=!<>]{1,2}\??|in|not in|ilike|like)['"]\s*,\s*(?:(['"])([^'"]*)\3|(-?\d+(?:\.\d+)?)|(True|False|None))\s*\)`;

function literalRelationDomainValue(match: RegExpExecArray) {
  if (match[3]) return match[4] || '';
  if (match[5] !== undefined) return Number(match[5]);
  if (match[6] === 'True') return true;
  if (match[6] === 'False') return false;
  return null;
}

export function analyzeDynamicRelationDomain(descriptor?: FieldDescriptor) {
  const raw = (descriptor as Record<string, unknown> | undefined)?.domain;
  const expression = (descriptor as Record<string, unknown> | undefined)?.domain_expression;
  if (expression !== undefined) {
    if (expression && typeof expression === 'object' && (expression as Record<string, unknown>).kind === 'unsupported') return { supported: false, dependencies: [] as string[] };
    const parsed = relationDomainExpression(expression, raw);
    return { supported: true, dependencies: parsed.dependencies };
  }
  if (raw === undefined || raw === null || raw === '' || raw === false) {
    return { supported: true, dependencies: [] as string[] };
  }
  if (Array.isArray(raw)) return { supported: true, dependencies: [] as string[] };
  if (typeof raw !== 'string') return { supported: false, dependencies: [] as string[] };
  const text = raw.trim();
  if (!text || text === '[]') return { supported: true, dependencies: [] as string[] };
  const deps = new Set<string>();
  const tuplePattern = new RegExp(dynamicDomainTupleSource, 'g');
  let match: RegExpExecArray | null;
  let tupleCount = 0;
  while ((match = tuplePattern.exec(text))) {
    if (['True', 'False', 'None'].includes(match[3] || '')) continue;
    tupleCount += 1;
    const valueField = match[3];
    if (valueField) deps.add(valueField);
  }
  const literalTuplePattern = new RegExp(literalDomainTupleSource, 'g');
  while (literalTuplePattern.exec(text)) tupleCount += 1;
  const unsupportedRemainder = text
    .replace(new RegExp(dynamicDomainTupleSource, 'g'), '')
    .replace(new RegExp(literalDomainTupleSource, 'g'), '')
    .replace(/\s|,|\[|\]/g, '');
  return {
    supported: tupleCount > 0 && unsupportedRemainder.length === 0,
    dependencies: Array.from(deps),
  };
}

export function dynamicDomainDependencyFields(descriptor?: FieldDescriptor) {
  const analysis = analyzeDynamicRelationDomain(descriptor);
  return analysis.supported ? analysis.dependencies : [];
}

export function resolveRelationDomainDependencyValue(params: {
  dependency: string;
  recordId: unknown;
  formValue: unknown;
  routeDefaultValue: unknown;
  routeValue: unknown;
}) {
  if (params.dependency === 'id') return params.recordId;
  return params.formValue ?? params.routeDefaultValue ?? params.routeValue;
}

export function dynamicRelationDomainFromDescriptor(params: {
  descriptor?: FieldDescriptor;
  resolveDependencyValue: (fieldName: string) => unknown;
  normalizeDependencyValue: (fieldName: string, value: unknown) => unknown;
  currentFieldValue: (fieldName: string) => unknown;
  context?: Record<string, unknown>;
}) {
  const raw = (params.descriptor as Record<string, unknown> | undefined)?.domain;
  const expression = (params.descriptor as Record<string, unknown> | undefined)?.domain_expression;
  if (expression !== undefined) return evaluateRelationDomainExpression(expression, raw,
    field => {
      const value = params.resolveDependencyValue(field);
      if (value === undefined) throw contractGapError({ kind: 'contract_defect', missing: `relation.domain_dependency.${field}`,
        requiredDeclarationLayer: 'P0:smart_core:relation_domain' }, '关系筛选依赖未提供，无法加载可选内容');
      return params.normalizeDependencyValue(field, value);
    }, params.context);
  const analysis = analyzeDynamicRelationDomain(params.descriptor);
  // A comodel list request cannot reapply its caller field's domain. Refuse
  // unsupported declarations before transport instead of widening the query.
  if (!analysis.supported) throw contractGapError({
    kind: 'contract_defect', missing: 'relation.domain',
    requiredDeclarationLayer: 'P0:smart_core:relation_domain',
  }, '关系筛选声明暂不支持，无法加载可选内容');
  if (Array.isArray(raw)) return [...raw];
  if (typeof raw !== 'string' || !raw.trim()) return [];
  const out: unknown[] = [];
  const text = raw.trim();
  const tuplePattern = new RegExp(dynamicDomainTupleSource, 'g');
  let match: RegExpExecArray | null;
  let hasDynamicDependency = false;
  let hasUnresolvedDependency = false;
  while ((match = tuplePattern.exec(text))) {
    const [, fieldName, operator, valueField] = match;
    if (!fieldName || !operator || !valueField) continue;
    if (['True', 'False', 'None'].includes(valueField)) continue;
    hasDynamicDependency = true;
    const value = params.resolveDependencyValue(valueField);
    if (value === undefined || value === null || value === '' || value === false) {
      hasUnresolvedDependency = true;
      continue;
    }
    const normalizedValue = params.normalizeDependencyValue(valueField, value);
    if (normalizedValue === undefined || normalizedValue === null || normalizedValue === '' || normalizedValue === false) {
      hasUnresolvedDependency = true;
      continue;
    }
    const effectiveOperator = operator === '=?' ? '=' : operator;
    out.push([fieldName, effectiveOperator, normalizedValue]);
  }
  const literalTuplePattern = new RegExp(literalDomainTupleSource, 'g');
  while ((match = literalTuplePattern.exec(text))) {
    const [, fieldName, operator] = match;
    if (!fieldName || !operator) continue;
    out.push([
      fieldName,
      operator === '=?' ? '=' : operator,
      literalRelationDomainValue(match),
    ]);
  }
  if (hasDynamicDependency && hasUnresolvedDependency) {
    const descriptorRecord = params.descriptor as Record<string, unknown> | undefined;
    const currentFieldName = String(descriptorRecord?.name || descriptorRecord?.field || '').trim();
    if (currentFieldName && fieldType(params.descriptor) === 'many2one') {
      const currentValue = params.normalizeDependencyValue(currentFieldName, params.currentFieldValue(currentFieldName));
      const currentId = Number(currentValue || 0);
      if (Number.isFinite(currentId) && currentId > 0) {
        return [['id', '=', Math.trunc(currentId)]];
      }
    }
    return [['id', '=', -1]];
  }
  return out;
}

export function isBlockAllDomain(domain: unknown) {
  return Array.isArray(domain)
    && domain.length === 1
    && Array.isArray(domain[0])
    && String(domain[0][0] || '') === 'id'
    && String(domain[0][1] || '') === '='
    && Number(domain[0][2]) === -1;
}

export function buildRelationDomainFromParts(params: {
  descriptor?: FieldDescriptor;
  entryDomain: unknown[];
  dynamicDomain: unknown[];
  entryModel: string;
  entryDefaultType: string;
  routeDefaultType: string;
}) {
  const out: unknown[] = [];
  const dynamicResolved = params.dynamicDomain.length > 0 && !isBlockAllDomain(params.dynamicDomain);
  const entryBlocksAll = isBlockAllDomain(params.entryDomain);
  const dynamicBlocksAll = isBlockAllDomain(params.dynamicDomain);
  if (params.entryDomain.length && !(entryBlocksAll && (dynamicResolved || dynamicBlocksAll))) {
    out.push(...params.entryDomain);
  }
  out.push(...params.dynamicDomain);
  if (params.entryDefaultType) out.push(['type', '=', params.entryDefaultType]);
  return out.length ? out : undefined;
}

export function relationDomainFromDescriptor(params: {
  descriptor?: FieldDescriptor;
  dynamicDomain: unknown[];
  routeDefaultType: string;
}) {
  const entry = relationEntry(params.descriptor);
  return buildRelationDomainFromParts({
    descriptor: params.descriptor,
    entryDomain: Array.isArray(entry?.domain) ? entry.domain : [],
    dynamicDomain: params.dynamicDomain,
    entryModel: String(entry?.model || '').trim(),
    entryDefaultType: String(entry?.defaultVals?.type || '').trim(),
    routeDefaultType: params.routeDefaultType,
  });
}

export function runtimeRelationDomainFromModifiers(params: {
  fieldName: string;
  baseModifiers: Record<string, Record<string, unknown>> | null | undefined;
  patchModifiers: Record<string, Record<string, unknown>> | null | undefined;
}) {
  const name = String(params.fieldName || '').trim();
  const out: unknown[] = [];
  const base = (params.baseModifiers?.[name] || {}) as Record<string, unknown>;
  if (Array.isArray(base.domain)) out.push(...base.domain);
  const patch = (params.patchModifiers?.[name] || {}) as Record<string, unknown>;
  if (Array.isArray(patch.domain)) out.push(...patch.domain);
  return out;
}

export function mergeRelationDomains(base: unknown, runtime: unknown) {
  const out: unknown[] = [];
  const runtimeHasDomain = Array.isArray(runtime) && runtime.length > 0;
  const baseOnlyBlocksAll = isBlockAllDomain(base);
  if (Array.isArray(base) && !(runtimeHasDomain && baseOnlyBlocksAll)) out.push(...base);
  if (Array.isArray(runtime)) out.push(...runtime);
  return out.length ? out : undefined;
}

export function relationSearchDialogContract(descriptor?: FieldDescriptor): Record<string, unknown> {
  const entry = (descriptor as Record<string, unknown> | undefined)?.relationEntry;
  if (!entry || typeof entry !== 'object' || Array.isArray(entry)) return {};
  const dialog = (entry as Record<string, unknown>).search_dialog;
  if (!dialog || typeof dialog !== 'object' || Array.isArray(dialog)) return {};
  return dialog as Record<string, unknown>;
}

export function relationSearchColumnsFromContract(dialog: Record<string, unknown>): RelationSearchColumn[] {
  if (!Array.isArray(dialog.columns) || !dialog.columns.length) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: 'relation_entry.search_dialog.columns',
      requiredDeclarationLayer: 'P0:smart_core:page_assembler._build_relation_search_dialog_contract',
    }, '关系搜索缺少已声明的列。');
  }
  return dialog.columns.map((row: { name?: unknown; label?: unknown; type?: unknown; temporal?: unknown }, index) => {
    if (!row || typeof row.name !== 'string' || !row.name.trim()
      || typeof row.label !== 'string' || !row.label.trim()) {
      throw contractGapError({
        kind: 'contract_defect',
        failureClass: 'contract_mismatch',
        missing: `relation_entry.search_dialog.columns[${index}]`,
        requiredDeclarationLayer: 'P0:smart_core:page_assembler._build_relation_search_dialog_contract',
      }, '关系搜索的列缺少字段或标签。');
    }
    const column: RelationSearchColumn = { name: row.name, label: row.label };
    if (typeof row.type === 'string') column.type = row.type;
    const temporal = row.temporal;
    if (temporal && typeof temporal === 'object' && 'kind' in temporal && 'timezoneAuthority' in temporal) {
      if (column.type === 'datetime' && temporal.kind === 'datetime' && temporal.timezoneAuthority === 'user') {
        column.temporalKind = 'datetime';
      } else if (column.type === 'date' && temporal.kind === 'date' && temporal.timezoneAuthority === 'not_applicable') {
        column.temporalKind = 'date';
      }
    }
    return column;
  });
}

export function relationSearchReadFields(columns: RelationSearchColumn[], dialog: Record<string, unknown>) {
  const fields = dialog.read_fields;
  if (!Array.isArray(fields) || !fields.every((field) => typeof field === 'string' && field.trim() === field && field)
      || !fields.includes('id') || columns.some(({ name }) => !fields.includes(name))) {
    throw contractGapError({
      kind: 'contract_defect',
      failureClass: 'contract_mismatch',
      missing: 'relation_entry.search_dialog.read_fields',
      requiredDeclarationLayer: 'P0:smart_core:page_assembler._build_relation_search_dialog_contract',
    }, '关系搜索的读取字段未覆盖已声明的列和记录标识。');
  }
  return [...new Set(fields as string[])];
}

export function relationSearchLimit(dialog: Record<string, unknown>) {
  return requireDeclaredNumber(dialog.limit, {
    missing: 'relation_entry.search_dialog.limit',
    requiredDeclarationLayer: 'P0:smart_core:page_assembler._build_relation_search_dialog_contract',
  });
}

export function relationOptionsLimit(entry: Record<string, unknown> | null) {
  return requireDeclaredNumber(entry?.options_limit, {
    missing: 'relation_entry.options_limit',
    requiredDeclarationLayer: 'P0:smart_core:page_assembler._build_relation_entry_for_field',
  });
}

export function relationOptionsSearchLimit(entry: Record<string, unknown> | null) {
  return requireDeclaredNumber(entry?.options_search_limit, {
    missing: 'relation_entry.options_search_limit',
    requiredDeclarationLayer: 'P0:smart_core:page_assembler._build_relation_entry_for_field',
  });
}

export function relationSearchOrder(dialog: Record<string, unknown>) {
  const order = dialog.order;
  if (typeof order !== 'string') {
    throw contractGapError({
      kind: 'contract_defect',
      missing: 'relation_entry.search_dialog.order',
      requiredDeclarationLayer: 'P0:smart_core:page_assembler._build_relation_search_dialog_contract',
    }, '关系搜索缺少已声明的排序。');
  }
  return order;
}

export function relationSearchText(row: RelationSearchRow, field: string, columns: RelationSearchColumn[]) {
  const text = relationSearchLabel(row.values[field]);
  const name = relationSearchLabel(row.values.name);
  // Preserve the native title and qualify it only with an identity already
  // present in the authorized display name and absent from the visible columns.
  const suffix = row.label.slice(text.length);
  if (typeof row.values[field] === 'string' && text && name && text !== name && row.label.startsWith(text)
      && suffix.replace(/^[\p{P}\s]+/u, '').startsWith(name)
      && !columns.some(column => column.name === 'name' || column.name === 'display_name')) {
    return text + '（' + name + '）';
  }
  return text;
}

export function relationSearchLabel(value: unknown) {
  if (typeof value === 'string') return cleanRelationDisplayLabel(value);
  const label = Array.isArray(value) ? value[1]
    : value && typeof value === 'object' ? (value as Record<string, unknown>).display_name || (value as Record<string, unknown>).name : '';
  return typeof label === 'string' ? cleanRelationDisplayLabel(label) : '';
}

export function relationSearchRowsFromRecords(
  records: unknown[],
  columns: RelationSearchColumn[],
): RelationSearchRow[] {
  return records
    .map((row) => {
      const values = row as Record<string, unknown>;
      const id = Number(values.id);
      if (!Number.isFinite(id) || id <= 0) return null;
      const firstColumn = columns[0]?.name || '';
      const label = relationSearchLabel(values.display_name) || relationSearchLabel(values.name)
        || relationSearchLabel(values[firstColumn]);
      if (!label) {
        throw contractGapError({
          kind: 'contract_defect',
          missing: `relation_search_row.${Math.trunc(id)}.label`,
          requiredDeclarationLayer: 'P0:smart_core:relation_search_display_projection',
        }, '搜索结果缺少名称，请刷新后重试。');
      }
      return { id: Math.trunc(id), label, values };
    })
    .filter((item): item is RelationSearchRow => Boolean(item));
}

export function closedRelationSearchDialogState() {
  return {
    open: false,
    fieldName: '',
    occurrenceKey: undefined as string | undefined,
    title: '',
    keyword: '',
    loading: false,
    error: '',
    scopeChanged: false,
    rows: [],
    columns: [] as RelationSearchColumn[],
    selectedId: null,
    createMode: 'none' as const,
    labels: {} as RelationUiLabels,
  };
}

export function openRelationSearchDialogState(params: {
  fieldName: string;
  occurrenceKey?: string;
  descriptor?: FieldDescriptor;
  labels: RelationUiLabels;
  keyword: string;
  columns: RelationSearchColumn[];
  createMode: 'none' | 'quick' | 'page' | 'dialog';
}) {
  const descriptorRecord = params.descriptor && typeof params.descriptor === 'object'
    ? params.descriptor as Record<string, unknown>
    : {};
  const descriptorLabel = String(descriptorRecord.string || descriptorRecord.label || params.fieldName).trim();
  return {
    open: true,
    fieldName: params.fieldName,
    occurrenceKey: params.occurrenceKey,
    labels: params.labels,
    title: params.labels.dialog_title || `${descriptorLabel}：搜索更多`,
    keyword: String(params.keyword || ''),
    error: '',
    scopeChanged: false,
    rows: [],
    columns: params.columns,
    selectedId: null,
    createMode: params.createMode,
  };
}
