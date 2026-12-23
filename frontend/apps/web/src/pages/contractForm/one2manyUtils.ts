import { formatDisplayValue } from '../../utils/display';
import { resolveTypedNativeField } from '../../app/nativeModifierContext';
import { contractGapError } from '../../app/contract/contractGap';
import { nativeModifierRelationValue } from '../../app/nativeModifierRelationValue';
import { buildOne2ManyInlineCommands } from '../../app/x2manyCommands';
import {
  BusinessErrorCodes,
  businessErrorKey,
  createBusinessErrorTarget,
  createBusinessFieldError,
  type BusinessFieldError,
} from '../../app/businessValidationError';
import { formatNumericFieldValue } from '../../utils/fieldSemantics.ts';
import {
  formatMonetaryInputValue,
  normalizeDeclaredDigits,
  presentDeclaredBusinessValue,
} from '../../app/presentation/businessValuePresentation';
import { fieldType, fromDatetimeInputValue, toDateInputValue, toDatetimeInputValue } from './fieldUtils';
import type { One2ManyColumn, One2ManyInlineRow } from './types';
import type { FieldDescriptor } from '@sc/schema';
import { evaluateNativeModifierValue } from './nativeLayoutUtils';
import { analyzeDynamicRelationDomain, relationEntry } from './relationDescriptor';

export function requireEmbeddedFieldDescriptor(subview: unknown, column: string): FieldDescriptor {
  const surface = subview && typeof subview === 'object' && !Array.isArray(subview)
    ? subview as Record<string, unknown> : {};
  const fields = surface.fields && typeof surface.fields === 'object' && !Array.isArray(surface.fields)
    ? surface.fields as Record<string, unknown> : {};
  const value = fields[column];
  const descriptor = value && typeof value === 'object' && !Array.isArray(value)
    ? value as FieldDescriptor : undefined;
  const type = String((descriptor as Record<string, unknown> | undefined)?.type
    || (descriptor as Record<string, unknown> | undefined)?.ttype || '').trim();
  if (!descriptor || !type || (['many2one', 'one2many', 'many2many'].includes(type)
    && !relationEntry(descriptor))) {
    throw contractGapError({ kind: 'contract_defect', missing: `subview.fields.${column}`,
      requiredDeclarationLayer: 'P0:smart_core:embedded_native_field_projection',
    }, `明细字段 ${column} 缺少当前子视图的契约描述`);
  }
  return descriptor;
}

export function subviewColumnCount(subview: unknown): number {
  if (!subview || typeof subview !== 'object' || Array.isArray(subview)) return 0;
  const tree = (subview as Record<string, unknown>).tree;
  if (!tree || typeof tree !== 'object' || Array.isArray(tree)) return 0;
  const occurrences = (tree as Record<string, unknown>).column_occurrences;
  if (Array.isArray(occurrences) && occurrences.length) return occurrences.length;
  const columns = (tree as Record<string, unknown>).columns;
  if (!Array.isArray(columns)) return 0;
  return columns.length;
}

export function one2manySubviewPolicies(subview: unknown) {
  const policies = subview && typeof subview === 'object' && !Array.isArray(subview)
    ? (subview as Record<string, unknown>).policies
    : undefined;
  return policies && typeof policies === 'object'
    ? policies as Record<string, unknown>
    : {};
}

export function selectOne2manySubview(legacySubview: unknown, nativeSubview: unknown) {
  const nativeColumns = subviewColumnCount(nativeSubview);
  return nativeColumns > 0 ? nativeSubview : (legacySubview || nativeSubview);
}

export function one2manyCreateControls(subview: unknown) {
  const surface = subview as { tree?: { create_controls?: unknown } } | undefined;
  const controls = surface?.tree?.create_controls;
  if (!Array.isArray(controls)) return [];
  return controls.filter((row): row is { key: string; label: string; context: Record<string, unknown> } => (
    row && typeof row.key === 'string' && typeof row.label === 'string'
    && row.context && typeof row.context === 'object' && !Array.isArray(row.context)
  ));
}

function staticNativeBoolean(value: unknown): boolean | undefined {
  if (value === true || value === 1 || value === '1' || value === 'True' || value === 'true') return true;
  if (value === false || value === 0 || value === '0' || value === 'False' || value === 'false') return false;
  return undefined;
}

function nativeForceSave(value: unknown): boolean {
  if (value === undefined) return false;
  const flag = staticNativeBoolean(value);
  if (flag === undefined) throw contractGapError({ kind: 'contract_defect', missing: 'one2many.force_save',
    requiredDeclarationLayer: 'P0:smart_core:field_occurrence' }, '明细字段强制保存声明无效');
  return flag;
}

function one2manyColumnLabel(value: unknown, fallback: string) {
  const label = String(value || '').trim();
  if (label === 'display_name' || label === 'name') return '名称';
  if (label) return label;
  return fallback === 'display_name' || fallback === 'name' ? '名称' : fallback;
}

function one2manySelectionOptions(value: unknown): Array<[string, string]> | undefined {
  if (!Array.isArray(value)) return undefined;
  const options = value.flatMap((item): Array<[string, string]> => {
    if (Array.isArray(item) && item.length >= 2) return [[String(item[0]), String(item[1])]];
    if (!item || typeof item !== 'object') return [];
    const row = item as Record<string, unknown>;
    if (row.value === undefined || row.label === undefined) return [];
    return [[String(row.value), String(row.label)]];
  });
  return options.length ? options : undefined;
}

function one2manyNativeWidget(
  source: Record<string, unknown> | undefined,
  identityFallback?: Record<string, unknown>,
) {
  const current = source || {};
  const attributes = current.attributes && typeof current.attributes === 'object'
    ? current.attributes as Record<string, unknown> : {};
  const widget = String(attributes.widget || current.widget || '').trim();
  const semantics = current.widget_semantics;
  const semanticsRecord = semantics && typeof semantics === 'object' && !Array.isArray(semantics)
    ? semantics as Record<string, unknown>
    : undefined;
  const componentKey = String(
    current.component_key
    || current.componentKey
    || semanticsRecord?.component_key
    || semanticsRecord?.componentKey
    || identityFallback?.component_key
    || identityFallback?.componentKey
    || '',
  ).trim();
  return {
    ...(widget ? { widget } : {}),
    ...(semanticsRecord ? { widgetSemantics: semanticsRecord } : {}),
    ...(componentKey ? { componentKey } : {}),
  };
}

function one2manyNumericMetadata(
  sources: Array<Record<string, unknown> | undefined>,
  descriptor?: FieldDescriptor | null,
) {
  const descriptorRecord = descriptor as Record<string, unknown> | undefined;
  const digits = sources
    .map((source) => normalizeDeclaredDigits(source?.digits))
    .find(Boolean)
    || normalizeDeclaredDigits(descriptorRecord?.digits);
  const currencyField = sources
    .map((source) => String(source?.currency_field || source?.currencyField || '').trim())
    .find(Boolean)
    || String(descriptorRecord?.currency_field || '').trim();
  return {
    ...(digits ? { digits } : {}),
    ...(currencyField ? { currencyField } : {}),
  };
}

export function one2manyColumnsFromSubview(
  subview: unknown,
  resolveDescriptor: (column: string) => FieldDescriptor | null | undefined,
) {
  const temporalDeclaration = (fieldName: string, ...values: unknown[]): FieldDescriptor['temporal'] | undefined => {
    for (const value of values) {
      if (value === undefined || value === null) continue;
      if (typeof value !== 'object' || Array.isArray(value)) {
        throw contractGapError({
          kind: 'contract_defect',
          missing: `field.${fieldName}.temporal`,
          requiredDeclarationLayer: 'P0:smart_core:temporal_kind_and_timezone_authority_projection',
        }, `字段 ${fieldName} 的 temporal 声明无效`);
      }
      const row = value as Record<string, unknown>;
      if (
        row.kind === 'date'
        && row.timezoneAuthority === 'not_applicable'
      ) {
        return { kind: 'date', timezoneAuthority: 'not_applicable' };
      }
      if (
        row.kind === 'datetime'
        && (row.timezoneAuthority === 'user' || row.timezoneAuthority === 'record')
      ) {
        return { kind: 'datetime', timezoneAuthority: row.timezoneAuthority };
      }
      throw contractGapError({
        kind: 'contract_defect',
        missing: `field.${fieldName}.temporal`,
        requiredDeclarationLayer: 'P0:smart_core:temporal_kind_and_timezone_authority_projection',
      }, `字段 ${fieldName} 的 temporal kind 与 timezoneAuthority 不匹配`);
    }
    return undefined;
  };
  const tree = subview && typeof subview === 'object' && !Array.isArray(subview)
    ? (subview as Record<string, unknown>).tree
    : undefined;
  const treeRecord = tree && typeof tree === 'object' && !Array.isArray(tree)
    ? tree as Record<string, unknown>
    : {};
  const occurrences = treeRecord.column_occurrences;
  const businessColumns = Array.isArray(treeRecord.columns) ? treeRecord.columns : [];
  const schemaColumns = Array.isArray(treeRecord.columns_schema) ? treeRecord.columns_schema : [];
  const businessColumnsByName = new Map([...businessColumns, ...schemaColumns].flatMap((item) => {
    if (!item || typeof item !== 'object' || Array.isArray(item)) return [];
    const row = item as Record<string, unknown>;
    const name = String(row.name || '').trim();
    return name ? [[name, row] as const] : [];
  }));
  const businessNames = new Set(businessColumns.map((item) => String(
    item && typeof item === 'object' && !Array.isArray(item)
      ? (item as Record<string, unknown>).name
      : item,
  ).trim()).filter(Boolean));
  const columnsRaw = Array.isArray(occurrences) && occurrences.length
    ? occurrences.filter((item) => item && typeof item === 'object' && businessNames.has(String((item as Record<string, unknown>).name || '').trim()))
    : businessColumns;
  const out: One2ManyColumn[] = [];
  if (Array.isArray(columnsRaw)) {
    columnsRaw.forEach((item) => {
      if (typeof item === 'string') {
        const normalized = item.trim();
        if (!normalized) return;
        const descriptor = resolveDescriptor(normalized);
        const ttype = fieldType(descriptor) || 'char';
        const descriptorSemantics = {
          required: Boolean(descriptor?.required),
          readonly: Boolean(descriptor?.readonly),
          selection: one2manySelectionOptions(descriptor?.selection),
        };
        const businessColumn = businessColumnsByName.get(normalized);
        const temporal = temporalDeclaration(normalized, businessColumn?.temporal, descriptor?.temporal);
        out.push({
          name: normalized,
          ...one2manyNativeWidget(businessColumn),
          ...(businessColumn?.force_save === undefined ? {} : { forceSave: nativeForceSave(businessColumn.force_save) }),
          label: one2manyColumnLabel(businessColumn?.label || businessColumn?.string || descriptor?.string, normalized),
          ttype: String(businessColumn?.ttype || businessColumn?.type || ttype),
          ...(['float', 'monetary'].includes(String(businessColumn?.ttype || businessColumn?.type || ttype).toLowerCase())
            ? one2manyNumericMetadata([businessColumn], descriptor)
            : {}),
          required: businessColumn?.required === undefined ? descriptorSemantics.required : Boolean(businessColumn.required),
          readonly: businessColumn?.readonly === undefined ? descriptorSemantics.readonly : Boolean(businessColumn.readonly),
          selection: one2manySelectionOptions(businessColumn?.selection) || descriptorSemantics.selection,
          ...(temporal ? { temporal } : {}),
          ...(descriptor?.unit ? { unit: descriptor.unit } : {}),
        });
        return;
      }
      if (!item || typeof item !== 'object') return;
      const row = item as Record<string, unknown>;
      const colName = String(row.name || '').trim();
      if (!colName) return;
      const businessColumn = businessColumnsByName.get(colName) || {};
      const descriptor = row.fieldDescriptor && typeof row.fieldDescriptor === 'object'
        ? row.fieldDescriptor as FieldDescriptor : resolveDescriptor(colName);
      const temporal = temporalDeclaration(
        colName,
        row.temporal,
        businessColumn.temporal,
        descriptor?.temporal,
      );
      const attributes = row.attributes && typeof row.attributes === 'object' && !Array.isArray(row.attributes)
        ? row.attributes as Record<string, unknown>
        : {};
      const modifiers = row.modifiers && typeof row.modifiers === 'object' && !Array.isArray(row.modifiers)
        ? row.modifiers as Record<string, unknown>
        : {};
      const locator = String(row.native_locator || '').trim();
      const occurrenceIndex = Number(row.occurrence_index || 0);
      const ttype = String(row.ttype || row.field_type || fieldType(descriptor) || 'char').trim() || 'char';
      const widget = one2manyNativeWidget(row, businessColumn);
      const relationSelector = ttype === 'many2one'
        || (ttype === 'many2many' && widget.widget === 'autosave_many2many_tags');
      const required = staticNativeBoolean(modifiers.required ?? attributes.required ?? row.required);
      const readonly = staticNativeBoolean(modifiers.readonly ?? attributes.readonly ?? row.readonly);
      const relationValueRequiresSelector = ['many2one', 'many2many', 'one2many'].includes(ttype);
      const relation = String(descriptor?.relation || '').trim();
      const domainAnalysis = analyzeDynamicRelationDomain(descriptor);
      const relationReadable = Boolean(relation && relationEntry(descriptor)?.canRead === true);
      const explicitReadonly = readonly ?? Boolean(descriptor?.readonly);
      out.push({
        key: locator || `${colName}@@${occurrenceIndex || out.length + 1}`,
        name: colName,
        nativeFieldDescriptor: descriptor || undefined,
        ...widget,
        ...((attributes.force_save ?? row.force_save) === undefined ? {} : { forceSave: nativeForceSave(attributes.force_save ?? row.force_save) }),
        label: one2manyColumnLabel(
          attributes.string || row.label || row.string || businessColumn.label || businessColumn.string || descriptor?.string,
          colName,
        ),
        ttype,
        ...(['float', 'monetary'].includes(ttype.toLowerCase())
          ? one2manyNumericMetadata([row, attributes, businessColumn], descriptor)
          : {}),
        required: required ?? Boolean(descriptor?.required),
        readonly: relationSelector
          ? Boolean(explicitReadonly || !relationReadable)
          : Boolean(relationValueRequiresSelector || explicitReadonly),
        ...(relationSelector ? {
          relation: relation || undefined,
          relationReadable,
          relationDomainSupported: true,
          relationDependencies: domainAnalysis.dependencies,
          disabledReason: explicitReadonly
            ? '此字段目前仅供查看'
            : !relationReadable
              ? '可选内容暂不可用'
              : undefined,
        } : {}),
        nativeLocator: locator || undefined,
        occurrenceIndex: occurrenceIndex > 0 ? occurrenceIndex : undefined,
        modifiers: Object.keys(modifiers).length ? modifiers : undefined,
        selection: one2manySelectionOptions(row.selection || businessColumn.selection || descriptor?.selection),
        ...(temporal ? { temporal } : {}),
        ...(descriptor?.unit ? { unit: descriptor.unit } : {}),
      });
    });
  }
  return out;
}

export function one2manyDataColumnsFromSubview(
  subview: unknown, resolveDescriptor: (name: string) => FieldDescriptor | null | undefined,
): One2ManyColumn[] {
  const columns = one2manyColumnsFromSubview(subview, resolveDescriptor);
  if (!subview || typeof subview !== 'object' || Array.isArray(subview)) return columns;
  const source = subview as Record<string, unknown>;
  const fail = (): never => { throw contractGapError({ kind: 'contract_defect', missing: 'one2many.form_data_fields',
    requiredDeclarationLayer: 'P0:smart_core:subview' }, '明细表单数据字段声明不完整或无效'); };
  const tree = source.tree && typeof source.tree === 'object' && !Array.isArray(source.tree)
    ? source.tree as Record<string, unknown> : {};
  if (tree.columns_schema !== undefined) {
    if (!Array.isArray(tree.columns_schema)) return fail();
    const rendered = new Set(columns.map(column => column.name));
    const occurrences = Array.isArray(tree.column_occurrences) ? tree.column_occurrences : [];
    for (const item of tree.columns_schema) {
      if (!item || typeof item !== 'object' || Array.isArray(item)) return fail();
      const schema = item as Record<string, unknown>;
      const name = typeof schema.name === 'string' ? schema.name.trim() : '';
      if (!name) return fail();
      if (rendered.has(name)) continue;
      const declared = occurrences.filter(item => item && typeof item === 'object' && (item as Record<string, unknown>).name === name) as Record<string, unknown>[];
      if (!declared.length) return fail();
      const dataOccurrences = declared.map(row => {
        const ttype = String(row.field_type || row.ttype || schema.type || fieldType(resolveDescriptor(name)) || '').trim();
        if (!ttype) return fail();
        return { ...row, field_type: ttype };
      });
      const fieldMap = source.fields && typeof source.fields === 'object' && !Array.isArray(source.fields)
        ? source.fields as Record<string, unknown> : {};
      const nativeField = fieldMap[name];
      if (nativeField !== undefined && (!nativeField || typeof nativeField !== 'object' || Array.isArray(nativeField))) return fail();
      // Native subview metadata owns field readonly/required/type. Enriched
      // relation navigation may supplement it but cannot erase those facts.
      const descriptor = { ...resolveDescriptor(name), ...(nativeField as FieldDescriptor | undefined) };
      columns.push(...one2manyColumnsFromSubview({ tree: { columns: [schema], column_occurrences: dataOccurrences } }, () => descriptor));
      rendered.add(name);
    }
  }
  if (source.form === undefined) return columns;
  if (!source.form || typeof source.form !== 'object' || Array.isArray(source.form)) return fail();
  const form = source.form as Record<string, unknown>;
  if (!Array.isArray(form.layout)) return fail();
  const treeNames = new Set(columns.map(column => column.name));
  const walk = (nodes: unknown[], ancestors: Array<Record<string, unknown>> = []) => {
    for (const node of nodes) {
      if (!node || typeof node !== 'object' || Array.isArray(node)) return fail();
      const row = node as Record<string, unknown>;
      if (row.type === 'field') {
        const name = typeof row.name === 'string' ? row.name.trim() : '';
        if (!name) return fail();
        if (treeNames.has(name)) continue;
        const info = row.fieldInfo && typeof row.fieldInfo === 'object' && !Array.isArray(row.fieldInfo)
          ? row.fieldInfo as FieldDescriptor : resolveDescriptor(name);
        const ttype = fieldType(info);
        if (!ttype) return fail();
        const parsed = one2manyColumnsFromSubview({ tree: { columns: [name], column_occurrences: [
          { ...row, name, field_type: ttype },
        ] } }, () => info);
        // Selector availability controls the rendered editor, not a declared
        // form-only field's server default/onchange persistence semantics.
        const attributes = (row.attributes || {}) as Record<string, unknown>;
        const modifiers = (row.modifiers || {}) as Record<string, unknown>;
        parsed[0]!.readonly = staticNativeBoolean(modifiers.readonly ?? attributes.readonly) ?? Boolean(info?.readonly);
        if (ancestors.length) parsed[0]!.ancestorModifiers = ancestors;
        columns.push(...parsed);
        continue; // A field owns its nested relation; never flatten grandchildren.
      }
      if (row.children !== undefined) {
        if (!Array.isArray(row.children)) return fail();
        const inherited: Record<string, unknown> = {};
        if (row.modifiers !== undefined && (!row.modifiers || typeof row.modifiers !== 'object' || Array.isArray(row.modifiers))) return fail();
        const modifiers = (row.modifiers || {}) as Record<string, unknown>;
        const attributes = (row.attributes || {}) as Record<string, unknown>;
        for (const key of ['readonly', 'invisible']) {
          if (modifiers[key] !== undefined) inherited[key] = modifiers[key];
          else if (attributes[key] !== undefined) {
            const value = staticNativeBoolean(attributes[key]);
            if (value === undefined) return fail();
            inherited[key] = value;
          }
        }
        walk(row.children, Object.keys(inherited).length ? [...ancestors, inherited] : ancestors);
      }
    }
  };
  walk(form.layout);
  return columns;
}

export function one2manyDataFieldNames(columns: One2ManyColumn[]): string[] {
  const names = new Set<string>();
  for (const column of columns) {
    const name = String(column.name || '').trim();
    if (name && name !== 'id') names.add(name);
    const currencyField = String(column.currencyField || '').trim();
    if (currencyField) names.add(currencyField);
  }
  return [...names];
}

export function resolveOne2manyRowColumnBehavior(
  column: One2ManyColumn,
  rowValues: Record<string, unknown>,
  parentValues: Record<string, unknown> = {},
  modifierPatches: Record<string, Record<string, unknown>> = {},
  columns: One2ManyColumn[] = [column],
) {
  const runtimeModifiers = modifierPatches[column.name] && typeof modifierPatches[column.name] === 'object'
    ? modifierPatches[column.name]
    : {};
  const modifiers = { ...(column.modifiers || {}), ...runtimeModifiers };
  const resolve = (field: string) => {
    const fieldName = String(field || '').trim();
    if (fieldName === '$native.context') return parentValues[fieldName];
    if (fieldName.startsWith('parent.')) return parentValues[fieldName.slice('parent.'.length)];
    return rowValues[fieldName];
  };
  const evaluateModifier = (value: unknown) => evaluateNativeModifierValue(value, resolve, (field) => {
    const actual = resolve(field);
    if (field.startsWith('parent.')) return resolveTypedNativeField(name => parentValues[name], field.slice('parent.'.length));
    if (field === '$native.context') return actual;
    const types = [...new Set(columns.filter(item => item.name === field).map(item => item.ttype))];
    if (types.length > 1) throw contractGapError({ kind: 'contract_defect', missing: `native_modifier.field_type.${field}`, requiredDeclarationLayer: 'P0:smart_core:field_descriptor' }, '原生条件字段类型声明冲突');
    if (actual === undefined) throw contractGapError({ kind: 'contract_defect', missing: `native_modifier.field_value.${field}`, requiredDeclarationLayer: 'P0:smart_core:field_descriptor' }, '原生条件依赖字段尚未加载');
    return nativeModifierRelationValue(actual, types[0]);
  });
  const verdict = (key: 'invisible' | 'readonly' | 'required' | 'column_invisible') => {
    const sources = key === 'readonly' || key === 'invisible' ? [modifiers, ...(column.ancestorModifiers || [])] : [modifiers];
    return sources.map(source => source[key] !== undefined && evaluateModifier(source[key])).some(Boolean);
  };
  const invisible = verdict('invisible');
  const columnInvisible = verdict('column_invisible');
  const readonly = verdict('readonly');
  const required = verdict('required');
  return { invisible, columnInvisible, readonly: Boolean(column.readonly || readonly), required: Boolean(column.required || required) };
}

// Column layout has no row evaluation frame, including when the collection is
// empty. Cell invisible/readonly/required expressions belong to actual rows.
export function resolveOne2manyColumnInvisible(column: One2ManyColumn, parentValues: Record<string, unknown>) {
  return resolveOne2manyRowColumnBehavior({ ...column, ancestorModifiers: [],
    modifiers: { column_invisible: column.modifiers?.column_invisible },
  }, {}, parentValues).columnInvisible;
}

export function one2manyRowActionsFromSubview(subview: unknown) {
  const tree = subview && typeof subview === 'object' && !Array.isArray(subview)
    ? (subview as Record<string, unknown>).tree
    : undefined;
  const actions = tree && typeof tree === 'object' && !Array.isArray(tree)
    ? (tree as Record<string, unknown>).row_actions
    : undefined;
  if (!Array.isArray(actions)) return [];
  return actions.flatMap((item) => {
    if (!item || typeof item !== 'object' || Array.isArray(item)) return [];
    const row = item as Record<string, unknown>;
    const identity = row.native_identity && typeof row.native_identity === 'object' && !Array.isArray(row.native_identity)
      ? row.native_identity as Record<string, unknown>
      : {};
    const payload = row.payload && typeof row.payload === 'object' && !Array.isArray(row.payload)
      ? row.payload as Record<string, unknown>
      : {};
    const safety = row.action_safety && typeof row.action_safety === 'object' && !Array.isArray(row.action_safety)
      ? row.action_safety as Record<string, unknown>
      : {};
    const visible = row.visible && typeof row.visible === 'object' && !Array.isArray(row.visible)
      ? row.visible as Record<string, unknown>
      : {};
    const locator = String(identity.native_locator || '').trim();
    const methodName = String(payload.method || '').trim();
    const kind = String(row.kind || payload.type || '').trim().toLowerCase();
    if (identity.authoritative !== true || identity.canonical_region !== 'row_actions' || !locator) return [];
    const contextRaw = String(payload.context_raw || identity.context_raw || '').trim();
    const confirm = String(payload.confirm || '').trim();
    const visibleAttrs = visible.attrs && typeof visible.attrs === 'object' && !Array.isArray(visible.attrs)
      ? Object.keys(visible.attrs as Record<string, unknown>)
      : [];
    const hasConditionalVisibility = visibleAttrs.length > 0
      || (Array.isArray(visible.domain) && visible.domain.length > 0)
      || (Array.isArray(visible.states) && visible.states.length > 0);
    const enabled = kind === 'object'
      && Boolean(methodName)
      && !contextRaw
      && !confirm
      && safety.classification === 'safe'
      && safety.requires_confirm !== true
      && !hasConditionalVisibility
      && row.allowed !== false
      && row.enabled !== false
      && row.disabled !== true;
    return [{
      key: locator,
      label: String(row.label || identity.string || methodName || '操作').trim(),
      kind,
      methodName: methodName || undefined,
      enabled,
      nativeLocator: locator,
    }];
  });
}

export function one2manyCanCreateFromPolicies(policies: Record<string, unknown>) {
  return policies.can_create === true;
}

export function one2manyCanUnlinkFromPolicies(policies: Record<string, unknown>) {
  return policies.can_unlink === true;
}

export function one2manyCanInlineEditFromPolicies(policies: Record<string, unknown>) {
  return policies.inline_edit === true;
}

export function one2manyCreateLabelFromPolicies(
  policies: Record<string, unknown>,
  fallbackLabel: string,
) {
  const labels = policies.ui_labels && typeof policies.ui_labels === 'object' && !Array.isArray(policies.ui_labels)
    ? policies.ui_labels as Record<string, unknown>
    : {};
  const explicit = String(labels.add_row || labels.create || '').trim();
  if (explicit && explicit !== '添加行') return explicit;
  const label = String(fallbackLabel || '').trim();
  return label ? `添加${label}` : (explicit || '添加行');
}

export function one2manyRemovalLabelsFromPolicies(
  policies: Record<string, unknown>,
  removedCount = 0,
) {
  const labels = policies.ui_labels && typeof policies.ui_labels === 'object' && !Array.isArray(policies.ui_labels)
    ? policies.ui_labels as Record<string, unknown>
    : {};
  const count = String(Math.max(0, Math.trunc(Number(removedCount) || 0)));
  const summaryTemplate = String(
    labels.removed_summary || '已标记删除 {count} 行，提交前可撤销',
  ).trim();
  return {
    remove: String(labels.remove || '删除').trim() || '删除',
    cancelCreate: String(labels.cancel_create || '取消新增').trim() || '取消新增',
    restore: String(labels.restore || '撤销删除').trim() || '撤销删除',
    removedSummary: summaryTemplate.replaceAll('{count}', count),
    pendingRemoval: String(labels.pending_removal || '待删除').trim() || '待删除',
  };
}

export function one2manyPrimaryColumnFromColumns(columns: One2ManyColumn[]) {
  return columns.length ? columns[0].name : 'name';
}

function authoritativeOne2manyRelationLabel(value: unknown) {
  const label = String(value ?? '').trim();
  return /^#\d+$/.test(label) ? '' : label;
}

export function one2manyRowLabelFromPrimary(
  primary: string,
  row: One2ManyInlineRow,
  columns: One2ManyColumn[] = [],
) {
  const value = String(row.values?.[primary] ?? row.values?.name ?? '').trim();
  if (value) {
    const option = columns.find((column) => column.name === primary)?.selection
      ?.find(([key]) => String(key) === value);
    return option?.[1] || value;
  }
  return '未命名';
}

export function one2manyRowStateLabel(row: One2ManyInlineRow) {
  if (row.removed) return '待删除';
  if (row.isNew) return '新增';
  if (row.dirty) return '已修改';
  return '未变更';
}

export function one2manyDraftSummary(rows: One2ManyInlineRow[]) {
  if (!rows.length) return '';
  let created = 0;
  let updated = 0;
  let removed = 0;
  rows.forEach((row) => {
    if (row.removed) {
      removed += 1;
      return;
    }
    if (row.isNew) {
      created += 1;
      return;
    }
    if (row.dirty) updated += 1;
  });
  const parts: string[] = [];
  if (created) parts.push(`新增 ${created}`);
  if (updated) parts.push(`修改 ${updated}`);
  if (removed) parts.push(`删除 ${removed}`);
  return parts.length ? `待提交：${parts.join(' / ')}` : '待提交：无变更';
}

export function createOne2manyDraftRow(params: {
  key: string;
  primary: string;
  columns: One2ManyColumn[];
  defaults?: Record<string, unknown>;
}): One2ManyInlineRow {
  const values = params.columns.reduce<Record<string, unknown>>((acc, column) => {
    acc[column.name] = Object.hasOwn(params.defaults || {}, column.name) ? params.defaults![column.name] : column.ttype === 'boolean' ? false : '';
    return acc;
  }, {});
  for (const currencyField of new Set(
    params.columns.map((column) => String(column.currencyField || '').trim()).filter(Boolean),
  )) {
    if (Object.hasOwn(params.defaults || {}, currencyField)) values[currencyField] = params.defaults![currencyField];
  }
  return {
    key: params.key,
    id: null,
    isNew: true,
    removed: false,
    dirty: true,
    dirtyFields: Object.keys(params.defaults || {}).filter(name => params.columns.some(column => column.name === name)),
    values: { ...values, [params.primary]: values[params.primary] ?? '', id: false },
  };
}

export function ensureOne2manyRows(
  rowsByField: Record<string, One2ManyInlineRow[]>,
  fieldName: string,
) {
  if (!Array.isArray(rowsByField[fieldName])) {
    rowsByField[fieldName] = [];
  }
  return rowsByField[fieldName];
}

/**
 * 声明可见行集合：唯一依据是「该行是否已被声明移除」。
 *
 * 展示文本是否为空不是可见性依据——一个每列都为空值的行仍然是契约声明可见的
 * 记录，不得因为显示值为空就从集合中消失（只读明细集合可见性回归锁）。
 * 记录身份（id/key）与集合数量只由行本身决定，渲染层不参与裁决。
 */
export function visibleOne2manyRows(
  rowsByField: Record<string, One2ManyInlineRow[]>,
  fieldName: string,
): One2ManyInlineRow[] {
  const rows = Array.isArray(rowsByField[fieldName]) ? rowsByField[fieldName] : [];
  return rows.filter((row) => !row.removed);
}

export function appendOne2manyDraftRow(params: {
  rowsByField: Record<string, One2ManyInlineRow[]>;
  fieldName: string;
  key: string;
  primary: string;
  columns: One2ManyColumn[];
  defaults?: Record<string, unknown>;
}) {
  const rows = ensureOne2manyRows(params.rowsByField, params.fieldName);
  rows.push(createOne2manyDraftRow({ key: params.key, primary: params.primary, columns: params.columns, defaults: params.defaults }));
}

export function setOne2manyDraftRowField(params: {
  rowsByField: Record<string, One2ManyInlineRow[]>;
  fieldName: string;
  rowKey: string;
  column: One2ManyColumn;
  columns?: One2ManyColumn[];
  value: unknown;
  parentValues?: Record<string, unknown>;
}) {
  const rows = ensureOne2manyRows(params.rowsByField, params.fieldName);
  const row = rows.find((item) => item.key === params.rowKey);
  if (!row || row.removed) return false;
  const behavior = resolveOne2manyRowColumnBehavior(
    params.column, row.values || {}, params.parentValues || {}, row.modifierPatches || {}, params.columns,
  );
  if (behavior.invisible || behavior.columnInvisible || behavior.readonly) return false;
  const normalized = normalizeOne2manyColumnValue(params.column, params.value);
  const wasPresent = row.isNew ? row.dirtyFields.includes(params.column.name)
    : Object.prototype.hasOwnProperty.call(row.values, params.column.name);
  if (wasPresent) {
    const previous = normalizeOne2manyColumnValue(params.column, row.values[params.column.name]);
    if (previous === normalized || (Array.isArray(normalized) && Array.isArray(previous)
        && previous.length === normalized.length && previous.every((id, index) => id === normalized[index]))) return false;
  }
  row.values = {
    ...(row.values || {}),
    [params.column.name]: normalized,
  };
  row.dirty = true;
  if (!row.dirtyFields.includes(params.column.name)) {
    row.dirtyFields = [...row.dirtyFields, params.column.name];
  }
  return true;
}

export function removeOne2manyDraftRow(rowsByField: Record<string, One2ManyInlineRow[]>, fieldName: string, rowKey: string) {
  const rows = ensureOne2manyRows(rowsByField, fieldName);
  const index = rows.findIndex((item) => item.key === rowKey);
  if (index < 0) return false;
  const row = rows[index];
  if (row.isNew) {
    rows.splice(index, 1);
  } else {
    row.removed = true;
  row.removalCommand = 2;
    row.dirty = true;
  }
  return true;
}

export function restoreOne2manyDraftRow(rowsByField: Record<string, One2ManyInlineRow[]>, fieldName: string, rowKey: string) {
  const rows = ensureOne2manyRows(rowsByField, fieldName);
  const row = rows.find((item) => item.key === rowKey);
  if (!row) return false;
  row.removed = false;
  row.removalCommand = undefined;
  row.dirty = true;
  return true;
}

export function mergeOne2manyHydratedRecords(params: {
  rows: One2ManyInlineRow[];
  columns: One2ManyColumn[];
  records: Array<Record<string, unknown>>;
}) {
  const byId = new Map<number, Record<string, unknown>>();
  params.records.forEach((record) => {
    const id = Number(record.id);
    if (Number.isFinite(id) && id > 0) byId.set(Math.trunc(id), record);
  });
  params.rows.forEach((row) => {
    if (!row.id || row.dirty) return;
    const record = byId.get(Number(row.id));
    if (!record) return;
    const values = params.columns.reduce<Record<string, unknown>>((acc, column) => {
      acc[column.name] = record[column.name] ?? '';
      return acc;
    }, {
      id: record.id,
      display_name: record.display_name,
      name: authoritativeOne2manyRelationLabel(record.name ?? record.display_name ?? row.values?.name),
    });
    for (const currencyField of new Set(
      params.columns.map((column) => String(column.currencyField || '').trim()).filter(Boolean),
    )) {
      values[currencyField] = record[currencyField] ?? row.values?.[currencyField] ?? '';
    }
    row.values = values;
  });
}

export function createOne2manyLinkedRow(id: number, primary: string, label?: string): One2ManyInlineRow {
  const display = authoritativeOne2manyRelationLabel(label);
  return { key: `o2m_id_${id}`, id, isNew: false, removed: false, dirty: false, dirtyFields: [],
    values: { id, [primary]: display, name: display } };
}

// Odoo's ordinary evalContext contains persisted IDs only, never virtual draft keys.
export function one2manyNativeEvaluationIds(rows: One2ManyInlineRow[]): number[] {
  const ids: number[] = [];
  for (const row of rows) {
    if (row.removed || row.isNew) continue;
    if (typeof row.id !== 'number' || !Number.isSafeInteger(row.id) || row.id <= 0 || ids.includes(row.id)) {
      throw contractGapError({ kind: 'contract_defect', missing: 'native_modifier.one2many_identity',
        requiredDeclarationLayer: 'P0:smart_core:relation_identity' }, '明细求值身份无效');
    }
    ids.push(row.id);
  }
  return ids;
}

/**
 * The identity of a row inside its own collection.
 *
 * A row is identified by its own stable parts: the persisted record id once the
 * row exists, and the draft row key while it is unsaved. The rendered value of a
 * column is display text, never identity.
 *
 * A shared column value is therefore not a duplicate: two rows showing the same
 * ``来源类型``/``名称`` are still two different business rows. A value-based
 * uniqueness rule is a business rule, so it can only come from the contract (or
 * from the model that stores the row); this adapter never invents one. What the
 * adapter can state on its own is the invariant it actually owns: the same row
 * identity must not be collected twice.
 */
export function one2manyRowCollectionIdentity(row: One2ManyInlineRow): string {
  const id = Math.trunc(Number(row?.id) || 0);
  if (id > 0) return `id:${id}`;
  const key = String(row?.key ?? '').trim();
  return key ? `key:${key}` : '';
}

export function collectOne2manyDraftValidationFromRows(params: {
  rowsByField: Record<string, One2ManyInlineRow[]>;
  /** Business model that owns the parent record the rows belong to. */
  model: string;
  recordId: number;
  resolvePrimaryColumn: (fieldName: string) => string;
  resolveColumns: (fieldName: string) => One2ManyColumn[];
  parentValues?: Record<string, unknown>;
  resolveParentValues?: (fieldName: string) => Record<string, unknown>;
}) {
  const issues: string[] = [];
  const rowErrors: Record<string, string[]> = {};
  const cellErrors: Record<string, BusinessFieldError> = {};
  Object.entries(params.rowsByField).forEach(([fieldName, rows]) => {
    if (!Array.isArray(rows) || !rows.length) return;
    const hasTouchedRows = rows.some((row) => row.isNew || row.dirty || row.removed);
    if (params.recordId && !hasTouchedRows) return;
    const primary = params.resolvePrimaryColumn(fieldName);
    const columns = params.resolveColumns(fieldName);
    const seenRowIdentities = new Set<string>();
    rows.forEach((row, index) => {
      if (row.removed) return;
      const rowKey = `${fieldName}:${row.key}`;
      const perRow: string[] = [];
      const checkedRequiredFields = new Set<string>();
      columns.forEach((column) => {
        const behavior = resolveOne2manyRowColumnBehavior(
          column, row.values || {}, params.resolveParentValues?.(fieldName) ?? params.parentValues ?? {}, row.modifierPatches || {}, columns,
        );
        if (!behavior.required || behavior.invisible || behavior.columnInvisible || checkedRequiredFields.has(column.name)) return;
        checkedRequiredFields.add(column.name);
        const value = row.values?.[column.name];
        if (isOne2manyEmptyValue(column, value)) {
          const message = `${column.label}不能为空`;
          perRow.push(message);
          // A row is identified by its own stable identity: the persisted record
          // id once the row exists, and the draft row key while it is unsaved.
          // Position and display text are never identity, so reordering rows
          // cannot move an error onto a different row.
          const target = createBusinessErrorTarget({
            model: params.model,
            recordId: params.recordId,
            fieldCode: fieldName,
            row: {
              relationField: fieldName,
              recordId: Number(row.id) > 0 ? Number(row.id) : null,
              rowKey: row.key,
              cellField: column.name,
            },
          });
          const error = createBusinessFieldError({
            code: BusinessErrorCodes.REQUIRED_VALUE_MISSING,
            message,
            target,
          });
          if (error) {
            const key = businessErrorKey(error.target);
            if (key) cellErrors[key] = error;
          }
          issues.push(`${fieldName} 第${index + 1}行${column.label}不能为空`);
        }
      });
      // Duplicate detection is identity-based. A column value is display text,
      // so two rows that share it are still two different rows; keying on the
      // first business column used to reject legitimate collections whose first
      // column is a constant (e.g. a payment request whose imported lines all
      // read 来源类型=结算单明细). Only the same row identity twice is a defect.
      const identity = one2manyRowCollectionIdentity(row);
      if (identity) {
        if (seenRowIdentities.has(identity)) {
          const label = String(row.values?.[primary] ?? row.values?.name ?? '').trim();
          perRow.push(label ? `明细行重复：${label}` : '明细行重复');
          issues.push(`${fieldName} 存在重复明细行${label ? `：${label}` : ''}`);
        } else {
          seenRowIdentities.add(identity);
        }
      }
      if (perRow.length) {
        rowErrors[rowKey] = perRow;
      }
    });
  });
  return { issues, rowErrors, cellErrors };
}

export function buildOne2manyCommandValue(
  original: unknown,
  rows: One2ManyInlineRow[],
  mode: 'onchange' | 'write',
  columns?: One2ManyColumn[],
  parentValues: Record<string, unknown> = {},
) {
  const currencyFields = new Set(columns?.map(column => column.currencyField).filter(Boolean));
  const changedFields = (row: One2ManyInlineRow) => {
    const fields = new Set(row.dirtyFields || []);
    if (mode === 'onchange' && row.isNew) {
      for (const field of currencyFields) {
        if (field && Object.hasOwn(row.values, field)) fields.add(field);
      }
    }
    return [...fields];
  };
  return buildOne2ManyInlineCommands({
    original,
    draftRows: rows.map((row) => ({
      key: row.key,
      id: row.id,
      isNew: row.isNew,
      removed: row.removed,
      removalCommand: row.removalCommand,
      dirty: row.dirty,
      // New rows contain display placeholders for absent defaults. Only the
      // default/edit/onchange presence set is input to native computation;
      // sending placeholders would turn an omitted computed value into a clear.
      values: Object.fromEntries(changedFields(row).filter(key => {
          if (mode === 'onchange' || !columns) return true;
          return columns.some(column => column.name === key
            && (column.forceSave === true
              || !resolveOne2manyRowColumnBehavior(column, row.values, parentValues, row.modifierPatches || {}, columns).readonly));
        }).map((key) => {
          const value = row.values?.[key];
          const column = columns?.find(candidate => candidate.name === key);
          if (column?.widget === 'autosave_many2many_tags' && column.ttype === 'many2many') {
            return [key, one2manyTagCommandValue(value)];
          }
          if (mode !== 'write' || column?.ttype !== 'many2one') return [key, value];
          // Labels are a read/onchange carrier, never an ORM foreign key.
          if (value === false || value === null || value === undefined || value === '') return [key, false];
          const id = Array.isArray(value) && value.length === 2 && typeof value[1] === 'string' ? value[0] : value;
          if (typeof id === 'number' && Number.isSafeInteger(id) && id > 0) return [key, id];
          throw contractGapError({ kind: 'contract_defect', missing: `one2many.${key}.write_relation_identity`,
            requiredDeclarationLayer: 'P0:smart_core:field_descriptor' }, '明细关系值缺少合法记录身份，无法保存');
        })),
    })),
    mode,
  });
}

export function one2manyTagIds(value: unknown): number[] {
  if (!Array.isArray(value)) return [];
  const ids = value.flatMap(item => {
    if (Array.isArray(item) && item[0] === 6 && Array.isArray(item[2])) return item[2];
    if (Array.isArray(item)) return typeof item[1] === 'string' ? [item[0]] : [];
    if (item && typeof item === 'object' && 'id' in item) return [item.id];
    return [item];
  });
  return [...new Set(ids.map(Number).filter(id => Number.isSafeInteger(id) && id > 0))];
}

export function one2manyTagCommandValue(value: unknown) {
  return [[6, 0, one2manyTagIds(value)]];
}

export function normalizeOne2manyColumnValue(column: One2ManyColumn, value: unknown) {
  const ttype = String(column.ttype || '').trim().toLowerCase();
  if (ttype === 'many2many' && column.widget === 'autosave_many2many_tags') return one2manyTagIds(value);
  if (ttype === 'boolean') return Boolean(value);
  if (ttype === 'many2one') {
    const parsed = Number(Array.isArray(value) ? value[0] : value);
    return Number.isFinite(parsed) && parsed > 0 ? Math.trunc(parsed) : false;
  }
  if (ttype === 'integer') {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? Math.trunc(parsed) : false;
  }
  if (ttype === 'float' || ttype === 'monetary') {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : false;
  }
  if (ttype === 'date') return toDateInputValue(value) || false;
  if (ttype === 'datetime') return fromDatetimeInputValue(value);
  if (ttype === 'selection') return String(value ?? '').trim() || false;
  return String(value ?? '');
}

export function one2manyColumnInputType(column: One2ManyColumn): 'text' | 'number' | 'date' | 'datetime-local' {
  const ttype = String(column.ttype || '').trim().toLowerCase();
  if (ttype === 'integer' || ttype === 'float' || ttype === 'monetary') return 'number';
  if (ttype === 'date') return 'date';
  if (ttype === 'datetime') return 'datetime-local';
  return 'text';
}

export function one2manyColumnInputValue(column: One2ManyColumn, value: unknown): string | number {
  const ttype = String(column.ttype || '').trim().toLowerCase();
  if (value === null || value === undefined || (value === false && ttype !== 'boolean')) return '';
  if (ttype === 'monetary') return formatMonetaryInputValue(value, column.digits);
  if (ttype === 'date') return toDateInputValue(value);
  if (ttype === 'datetime') return toDatetimeInputValue(value);
  if (typeof value === 'number' || typeof value === 'string') return value;
  return String(value);
}

export function one2manyColumnDisplayValue(column: One2ManyColumn, value: unknown, timeZone = '') {
  const ttype = String(column.ttype || '').trim().toLowerCase();
  if (value === null || value === undefined || (value === false && ttype !== 'boolean')) return '';
  if (ttype === 'json') return formatDisplayValue(value, { ttype }, { emptyText: '' });
  if (ttype === 'many2one') {
    if (Array.isArray(value)) return value.length > 1 ? String(value[1] ?? '').trim() : '';
    if (typeof value === 'object') {
      const row = value as Record<string, unknown>;
      return String(row.displayName || row.display_name || row.name || row.label || '').trim();
    }
    // A bare relation id is not a product-facing value. The relation read
    // carrier must provide its authoritative display name before we render it.
    return '';
  }
  if (ttype === 'many2many') {
    if (!Array.isArray(value)) return '';
    return value.flatMap((item) => {
      if (Array.isArray(item)) return item.length > 1 ? [String(item[1] ?? '').trim()] : [];
      if (item && typeof item === 'object') {
        const row = item as Record<string, unknown>;
        const label = String(row.displayName || row.display_name || row.name || row.label || '').trim();
        return label ? [label] : [];
      }
      return [];
    }).filter(Boolean).join('、');
  }
  if ((ttype === 'integer' || ttype === 'float')
    && String(column.widget || '').trim().toLowerCase() !== 'float_time'
    && column.componentKey !== 'sc.value.percentage') {
    return formatNumericFieldValue(value, ttype, { digits: column.digits }) ?? '';
  }
  return presentDeclaredBusinessValue({
    field: {
      name: column.name,
      type: ttype,
      componentKey: column.componentKey,
      widget: column.widget,
      digits: column.digits,
      unit: column.unit,
      currencyField: column.currencyField,
      currencyLabel: column.currencyLabel,
      selection: column.selection,
      temporal: column.temporal,
    },
    value,
    timeZone,
    currencyLabel: column.currencyLabel,
    emptyText: '',
    temporalProfile: 'compact',
  }).text;
}

export function isOne2manyEmptyValue(column: One2ManyColumn, value: unknown) {
  const ttype = String(column.ttype || '').trim().toLowerCase();
  if (ttype === 'boolean') return value === null || value === undefined;
  if (ttype === 'many2one') {
    const parsed = Number(Array.isArray(value) ? value[0] : value);
    return !Number.isFinite(parsed) || parsed <= 0;
  }
  if (ttype === 'integer' || ttype === 'float' || ttype === 'monetary') {
    return value === false || value === null || value === undefined || Number.isNaN(Number(value));
  }
  if (ttype === 'date' || ttype === 'datetime' || ttype === 'selection') {
    return !String(value ?? '').trim() || value === false;
  }
  return !String(value ?? '').trim();
}

export function formRuntimeReasonLabel(reason: unknown): string {
  const raw = String(reason || '').trim();
  const key = raw.toUpperCase();
  const mapping: Record<string, string> = {
    ACTION_UNSUPPORTED: '当前操作暂不可用',
    BUSINESS_RULE_FAILED: '业务规则限制',
    CONFLICT: '数据已变化',
    FIELD_CREATE_DISABLED: '当前字段暂不支持新增',
    INLINE_CREATE_READY: '可在明细中新增',
    MISSING_PARAMS: '参数不完整',
    NETWORK_ERROR: '网络连接问题',
    NOT_FOUND: '记录不存在',
    PERMISSION_DENIED: '权限不足',
    RELATION_CREATE_FORBIDDEN: '关联数据暂不允许新增',
    RELATION_READ_FORBIDDEN: '关联数据暂不可查看',
    SYSTEM_ERROR: '系统处理问题',
    VALIDATION_ERROR: '校验未通过',
    WRITE_FAILED: '保存失败',
  };
  if (!raw) return '待确认';
  return mapping[key] || raw.replace(/[_-]+/g, ' ').toLowerCase().replace(/(^|\s)\S/g, (s) => s.toUpperCase());
}

export function formRuntimeRowStateLabel(state: unknown): string {
  const raw = String(state || '').trim().toLowerCase();
  const mapping: Record<string, string> = {
    create: '新增明细',
    update: '已更新明细',
    remove: '已删除明细',
    keep: '保持当前明细',
  };
  return mapping[raw] || '已同步明细变化';
}

export function formRuntimeCommandHintLabel(commands: unknown[]): string {
  const values = commands.map((item) => Number(item)).filter((item) => Number.isFinite(item));
  if (!values.length) return '请检查明细变化';
  const labels = values.map((item) => {
    if (item === 0) return '新增';
    if (item === 1) return '更新';
    if (item === 2) return '删除';
    if (item === 3) return '解除关联';
    if (item === 4) return '关联已有';
    if (item === 5) return '清空';
    if (item === 6) return '替换为指定明细';
    return '同步明细';
  });
  return Array.from(new Set(labels)).join('、');
}

export function matchesOne2manyLinePatch(row: One2ManyInlineRow, patch: { row_key?: unknown; row_id?: unknown }) {
  const key = patch.row_key ?? '';
  const id = patch.row_id ?? 0;
  if (typeof key !== 'string' || typeof id !== 'number') return false;
  if (row.removed || (!key && !id) || !Number.isSafeInteger(id) || id < 0) return false;
  return (!key || key === row.key) && (!id || (!row.isNew && id === row.id));
}

export function one2manyRowHintsFromPatches(params: {
  patches: Array<Record<string, unknown>>;
  fieldName: string;
  row: One2ManyInlineRow;
}) {
  const messages: string[] = [];
  const appendWarning = (warn: unknown) => {
    const item = warn && typeof warn === 'object' && !Array.isArray(warn)
      ? warn as Record<string, unknown>
      : {};
    const message = String(item.message || item.title || '').trim();
    if (message) messages.push(message);
    const reasonCode = String(item.reason_code || '').trim();
    if (reasonCode) messages.push(`处理原因：${formRuntimeReasonLabel(reasonCode)}`);
  };
  if (Array.isArray(params.row.warnings)) params.row.warnings.forEach(appendWarning);
  params.patches.forEach((patch) => {
    if (patch?.field !== params.fieldName) return;
    if (!matchesOne2manyLinePatch(params.row, patch)) return;
    const warns = Array.isArray(patch.warnings) ? patch.warnings : [];
    warns.forEach(appendWarning);
    const rowState = String(patch.row_state || '').trim().toLowerCase();
    if (rowState) messages.push(`处理结果：${formRuntimeRowStateLabel(rowState)}`);
    if (Array.isArray(patch.command_hint) && patch.command_hint.length) {
      messages.push(`处理建议：${formRuntimeCommandHintLabel(patch.command_hint)}`);
    }
  });
  return Array.from(new Set(messages));
}
