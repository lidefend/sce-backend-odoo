import { evaluateRelationDomainExpression, relationDomainExpression } from './nativeRelationDomain';
import type { FieldDescriptor } from '@sc/schema';
import { contractGapError, requireDeclaredNumber } from '../../app/contract/contractGap';
import { toPositiveInt } from '../../app/contractRuntime';
import { normalizeModelWriteAuthority, normalizeRecordOpenIntent } from '../../app/runtime/recordEntryContract';
import { cleanRelationDisplayLabel, fieldType, normalizeRelationIds } from './fieldUtils';
import type { RelationOption, RelationSearchColumn, RelationSearchRow, RelationUiLabels } from './types';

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
  const switchRaw = row.switch_context && typeof row.switch_context === 'object' && !Array.isArray(row.switch_context)
    ? row.switch_context as Record<string, unknown>
    : {};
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
    switchContext: {
      enabled: switchRaw.enabled === true,
      codeField: String(switchRaw.code_field || switchRaw.codeField || '').trim(),
      labelField: String(switchRaw.label_field || switchRaw.labelField || '').trim(),
      defaultValuesField: String(switchRaw.default_values_field || switchRaw.defaultValuesField || '').trim(),
      defaultClearFields: Array.isArray(switchRaw.default_clear_fields)
        ? switchRaw.default_clear_fields.map((item) => String(item || '').trim()).filter(Boolean)
        : [],
    },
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
  return colorField || '';
}

export function relationReadFields(descriptor?: FieldDescriptor) {
  const fields = new Set(['id', 'name', 'display_name']);
  const entry = relationEntry(descriptor);
  if (entry?.displayField) fields.add(entry.displayField);
  if (entry?.switchContext?.enabled) {
    if (entry.switchContext.codeField) fields.add(entry.switchContext.codeField);
    if (entry.switchContext.labelField) fields.add(entry.switchContext.labelField);
    if (entry.switchContext.defaultValuesField) fields.add(entry.switchContext.defaultValuesField);
  }
  const colorField = relationColorField(descriptor);
  if (colorField) fields.add(colorField);
  return Array.from(fields);
}

export function parseRelationDefaultValues(value: unknown): Record<string, unknown> {
  if (value && typeof value === 'object' && !Array.isArray(value)) return value as Record<string, unknown>;
  const raw = String(value || '').trim();
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed)
      ? parsed as Record<string, unknown>
      : {};
  } catch {
    return {};
  }
}

export function relationOptionFromRow(row: Record<string, unknown>, descriptor?: FieldDescriptor): RelationOption | null {
  const id = Number(row.id);
  if (!Number.isFinite(id) || id <= 0) return null;
  const entry = relationEntry(descriptor);
  const displayField = String(entry?.displayField || '').trim();
  const displayValue = displayField ? row[displayField] : '';
  const label = cleanRelationDisplayLabel(displayValue || row.display_name || row.name);
  if (!label) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: `relation_option.${Math.trunc(id)}.label`,
      requiredDeclarationLayer: 'P0:smart_core:relation_display_projection',
    }, `关系记录 ${Math.trunc(id)} 缺少权威显示标签`);
  }
  const colorField = relationColorField(descriptor);
  const colorValue = colorField ? Number(row[colorField]) : NaN;
  const switchContract = entry?.switchContext?.enabled ? entry.switchContext : null;
  const switchCode = switchContract?.codeField ? String(row[switchContract.codeField] || '').trim() : '';
  const switchLabel = switchContract?.labelField ? String(row[switchContract.labelField] || '').trim() : '';
  const defaultValues = switchContract?.defaultValuesField
    ? parseRelationDefaultValues(row[switchContract.defaultValuesField])
    : {};
  return {
    id: Math.trunc(id),
    label,
    ...(switchCode ? { switchContext: { code: switchCode, label: switchLabel || label, defaultValues } } : {}),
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

export function normalizeRouteQueryValues(query: Record<string, unknown>): Record<string, string | string[]> {
  return Object.fromEntries(
    Object.entries(query).map(([key, value]) => [
      key,
      Array.isArray(value)
        ? value.filter((item): item is string => typeof item === 'string')
        : String(value || ''),
    ]),
  );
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
  if (entry.createMode === 'page' && entry.canCreate && entry.actionId) return 'page';
  if (entry.createMode === 'dialog' && entry.canCreate && entry.actionId && entry.menuId) return 'dialog';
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
  keyword: string;
  options: RelationOption[];
}) {
  if (params.dependency === 'id') return params.recordId;
  const direct = params.formValue ?? params.routeDefaultValue ?? params.routeValue;
  if (direct !== undefined && direct !== null && direct !== '') return direct;
  const keyword = params.keyword.trim().toLowerCase();
  if (!keyword) return direct;
  const option = params.options.find((item) => {
    const label = item.label.trim().toLowerCase();
    return label === keyword || label.includes(keyword) || keyword.includes(label);
  });
  return option?.id || direct;
}

export function dynamicRelationDomainFromDescriptor(params: {
  descriptor?: FieldDescriptor;
  resolveDependencyValue: (fieldName: string) => unknown;
  normalizeDependencyValue: (fieldName: string, value: unknown) => unknown;
  currentFieldValue: (fieldName: string) => unknown;
}) {
  const raw = (params.descriptor as Record<string, unknown> | undefined)?.domain;
  const expression = (params.descriptor as Record<string, unknown> | undefined)?.domain_expression;
  if (expression !== undefined) return evaluateRelationDomainExpression(expression, raw,
    field => {
      const value = params.resolveDependencyValue(field);
      if (value === undefined) throw contractGapError({ kind: 'contract_defect', missing: `relation.domain_dependency.${field}`,
        requiredDeclarationLayer: 'P0:smart_core:relation_domain' }, '关系筛选依赖未提供，无法加载可选内容');
      return params.normalizeDependencyValue(field, value);
    });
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

export function fallbackRelationSearchColumns(descriptor?: FieldDescriptor): RelationSearchColumn[] {
  return [{
    name: 'display_name',
    label: String(descriptor?.string || '名称'),
  }];
}

function hasChineseBusinessLabel(value: unknown) {
  const label = String(value || '').trim();
  return /[\u3400-\u9fff]/u.test(label) && !/^(?:p1_visible|uc_formal|legacy_visible|x_)[\w.-]*$/i.test(label);
}

export function relationSearchColumnsFromContract(dialog: Record<string, unknown>): RelationSearchColumn[] {
  const columns = Array.isArray(dialog.columns) ? dialog.columns : [];
  const out: RelationSearchColumn[] = [];
  for (const item of columns) {
    const row = item && typeof item === 'object' ? item as Record<string, unknown> : {};
    const name = String(row.name || row.field || '').trim();
    if (!name || name === 'id') continue;
    const label = String(row.label || row.string || name).trim() || name;
    if (!hasChineseBusinessLabel(label)) continue;
    out.push({ name, label });
    if (out.length >= 8) break;
  }
  return out;
}

export function normalizeRelationSearchColumns(
  data: Record<string, unknown> | undefined,
  fallbackDescriptor?: FieldDescriptor,
): RelationSearchColumn[] {
  const fields = data?.fields && typeof data.fields === 'object'
    ? data.fields as Record<string, FieldDescriptor>
    : {};
  const views = data?.views && typeof data.views === 'object'
    ? data.views as Record<string, unknown>
    : {};
  const tree = views.tree && typeof views.tree === 'object'
    ? views.tree as Record<string, unknown>
    : {};
  const rawColumns = Array.isArray(tree.columns_schema) && tree.columns_schema.length
    ? tree.columns_schema
    : Array.isArray(tree.columns)
      ? tree.columns
      : [];
  const out: RelationSearchColumn[] = [];
  for (const item of rawColumns) {
    const row = item && typeof item === 'object' ? item as Record<string, unknown> : null;
    const name = String(row?.name || item || '').trim();
    if (!name || name === 'id') continue;
    const field = fields[name];
    const label = String(row?.label || row?.string || field?.string || name).trim();
    if (!hasChineseBusinessLabel(label)) continue;
    out.push({ name, label });
    if (out.length >= 6) break;
  }
  if (!out.length) return fallbackRelationSearchColumns(fallbackDescriptor);
  return out;
}

export function relationSearchReadFields(columns: RelationSearchColumn[], dialog: Record<string, unknown> = {}) {
  const out = new Set<string>(['id', 'display_name', 'name']);
  const contractFields = Array.isArray(dialog.read_fields) ? dialog.read_fields : [];
  for (const field of contractFields) {
    const name = String(field || '').trim();
    if (name) out.add(name);
  }
  for (const column of columns) {
    if (column.name) out.add(column.name);
  }
  return Array.from(out);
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
  return String(dialog.order || 'id desc').trim() || 'id desc';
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
      const label = cleanRelationDisplayLabel(values.display_name || values.name || values[firstColumn]);
      if (!label) {
        throw contractGapError({
          kind: 'contract_defect',
          missing: `relation_search_row.${Math.trunc(id)}.label`,
          requiredDeclarationLayer: 'P0:smart_core:relation_search_display_projection',
        }, `关系搜索结果 ${Math.trunc(id)} 缺少权威显示标签`);
      }
      return { id: Math.trunc(id), label, values };
    })
    .filter((item): item is RelationSearchRow => Boolean(item));
}

export function closedRelationSearchDialogState() {
  return {
    open: false,
    fieldName: '',
    title: '',
    keyword: '',
    loading: false,
    error: '',
    options: [] as RelationOption[],
    rows: [],
    columns: [] as RelationSearchColumn[],
    selectedId: null,
    createMode: 'none' as const,
    labels: {} as RelationUiLabels,
  };
}

export function openRelationSearchDialogState(params: {
  fieldName: string;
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
    labels: params.labels,
    title: params.labels.dialog_title || `${descriptorLabel}：搜索更多`,
    keyword: String(params.keyword || ''),
    error: '',
    options: [] as RelationOption[],
    rows: [],
    columns: params.columns,
    selectedId: null,
    createMode: params.createMode,
  };
}
