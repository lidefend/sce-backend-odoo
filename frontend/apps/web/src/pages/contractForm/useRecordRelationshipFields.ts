import { nativeRelationColorTree } from '../../app/presentation/nativeRelationColorTree';
import { triggerOnchange } from '../../api/onchange';
import { requireEmbeddedFieldDescriptor, one2manyCreateControls, one2manyDataColumnsFromSubview, one2manyDataFieldNames, one2manyTagCommandValue, one2manyTagIds } from './one2manyUtils';
import { isContractGapError } from '../../app/contract/contractGap';
/* eslint-disable @typescript-eslint/no-explicit-any */
import type { FieldDescriptor } from '@sc/schema';
import { computed, reactive, watch } from 'vue';
import { defaultContractFormRecord } from '../../app/runtime/contractFormDataRuntime';
import { resolveContractV2FormFieldMap } from '../../app/contracts/v2';
import { businessRowErrorKey } from '../../app/businessValidationError';
import type { NativeFormLayoutNode } from '../../components/template/NativeFormTreeRenderer.vue';
import type { NativeLayoutLikeNode } from './nativeLayoutUtils';
import { resolveContractFormReadContext } from './contractRuntimeVm';
import { normalizeOnchangeResponse } from './onchangeNormalization';
import { relationCandidateKey, relationColorField } from './relationDescriptor';
import type { One2ManyColumn, One2ManyInlineRow, One2manyChildInteraction, RelationOption } from './types';

type FieldDependencies = Record<string, any>;

function requestedHydrationRecords(records: unknown, requested: Set<number>): Array<Record<string, unknown>> {
  return Array.isArray(records)
    ? records.filter(record => typeof record?.id === 'number' && requested.delete(record.id))
    : [];
}

export function useRecordRelationshipFields(dependencies: FieldDependencies) {
  const { contractFieldLabel, ensureOne2manyRows, fieldType, findNativeFieldNodeInTree, formData, isWritableFieldVisible, mergeHydratedOne2manyRecords, mergeRelationOptions, nativeFieldSubviewFromTree, nativeFormLayoutNodes, nativeNodeFieldDescriptorFromNode, normalizeRelationIds, one2manyCanCreateFromPolicies, one2manyCanInlineEditFromPolicies, one2manyCanUnlinkFromPolicies, one2manyColumnsFromSubview, one2manyCreateLabelFromPolicies, one2manyDraftSummary, one2manyFieldRows, one2manyPrimaryColumnFromColumns, one2manyRemovalLabelsFromPolicies, one2manyRowLabelFromPrimary, one2manySubviewPolicies, one2manyValidation, readContractFormRecord, relationEntry, relationModel, relationOptions, relationOptionsForFieldFromRuntime, relationOptionsFromRecords, relationReadFields, selectOne2manySubview, selectedRelationOptionsFromRuntime, v2ContractStore } = dependencies;
  const { captureRelationRequest, relationRuntimeGeneration } = dependencies;
  // Cell renderers repeatedly resolve relation metadata. Reuse its projection
  // until the reactive contract changes, including in-place descriptor updates.
  const projectedFormFields = computed(() => resolveContractV2FormFieldMap(v2ContractStore.value) as Record<string, FieldDescriptor>);
  const formFields = () => projectedFormFields.value;
  const one2manyHydrating = reactive<Record<string, boolean>>({});

  watch(relationRuntimeGeneration, () => {
    Object.keys(one2manyHydrating).forEach((name) => { delete one2manyHydrating[name]; });
  }, { flush: 'sync' });

  function isOne2manyHydrating(name: string) {
    return one2manyHydrating[String(name || '').trim()] === true;
  }
  function relationIds(name: string): number[] {
    return normalizeRelationIds(formData[name]);
  }

  function selectedRelationOptions(name: string): RelationOption[] {
    return selectedRelationOptionsFromRuntime(name, formData[name]);
  }

  function many2oneValue(name: string) {
    const ids = relationIds(name);
    if (!ids.length) return '';
    return String(ids[0]);
  }

  function relationOptionsForField(name: string, widgetId?: string) {
    return relationOptionsForFieldFromRuntime(name, formData[name], relationCandidateKey(name, widgetId));
  }

  function captureHydrationScope(ownsRequest: () => boolean) {
    const contract = v2ContractStore.value;
    const contextIdentity = JSON.stringify(resolveContractFormReadContext(contract));
    return {
      context: JSON.parse(contextIdentity) as Record<string, unknown>,
      isCurrent: () => Boolean(contract) && ownsRequest() && v2ContractStore.value === contract
        && JSON.stringify(resolveContractFormReadContext(contract)) === contextIdentity,
    };
  }

  function selectedLabelProjection(name: string) {
    const descriptor = effectiveFieldDescriptor(name);
    if (!descriptor || !['many2one', 'many2many'].includes(fieldType(descriptor))) return null;
    const entry = relationEntry(descriptor);
    if (entry?.canRead !== true) return null;
    const relation = relationModel(name);
    if (!relation) return null;
    const fields: string[] = relationReadFields(descriptor);
    return {
      descriptor, relation, fields,
      identity: JSON.stringify([relation, fields, entry.displayField, relationColorField(descriptor)]),
    };
  }

  async function hydrateSelectedRelationOptions({ readonlyColorOnly = false } = {}) {
    await Promise.all(Object.entries(formFields()).map(async ([name, descriptor]) => {
      const type = fieldType(descriptor);
      if (!['many2one', 'many2many'].includes(type)) return;
      const ids = relationIds(name);
      if (!ids.length) return;
      const projection = selectedLabelProjection(name);
      if (!projection) return;
      const needsColor = nativeRelationColorTree(projection.descriptor) !== null;
      if (readonlyColorOnly && !needsColor) return;
      const hydratedIds = () => new Set((relationOptions.value[name] || [])
        .filter((option: RelationOption) => !needsColor || typeof option.color === 'number')
        .map((option: RelationOption) => option.id));
      const existingIds = hydratedIds();
      const missingIds = [...new Set(ids.filter(id => !existingIds.has(id)))];
      if (!missingIds.length) return;
      const scope = captureHydrationScope(captureRelationRequest(`selected:${name}`));
      if (!scope.isCurrent()) return;
      const isCurrent = () => scope.isCurrent() && selectedLabelProjection(name)?.identity === projection.identity
        && JSON.stringify(relationIds(name)) === JSON.stringify(ids);
      try {
        const response = await readContractFormRecord({
          model: projection.relation,
          ids: missingIds,
          fields: projection.fields,
          context: scope.context,
        });
        if (!isCurrent()) return;
        const latestLabels = hydratedIds();
        const accepted = new Set(missingIds.filter(id => !latestLabels.has(id)));
        const records = requestedHydrationRecords(response.records, accepted);
        const options: RelationOption[] = relationOptionsFromRecords(records, projection.descriptor);
        if (options.length) mergeRelationOptions(name, options);
      } catch (err) {
        if (!isCurrent()) return;
        if (isContractGapError(err)) throw err;
      }
    }));
  }

  function one2manyRelationModel(name: string) {
    const descriptor = formFields()[name] as Record<string, unknown> | undefined;
    return String(descriptor?.relation || '').trim();
  }

  function one2manyRelationFieldDescriptor(fieldName: string, column: string) {
    const model = one2manyRelationModel(fieldName);
    if (!model) return null;
    const declared = (formFields()[fieldName] as Record<string, unknown> | undefined)?.subview;
    const subview = selectOne2manySubview(declared, nativeFieldSubview(fieldName));
    return requireEmbeddedFieldDescriptor(subview, column);
  }

  function nativeNodeFieldDescriptor(nodeRaw: NativeFormLayoutNode, fallback?: FieldDescriptor): FieldDescriptor | undefined {
    return nativeNodeFieldDescriptorFromNode(nodeRaw as NativeLayoutLikeNode, fallback, contractFieldLabel);
  }

  function findNativeFieldNode(name: string): NativeFormLayoutNode | null {
    return findNativeFieldNodeInTree(nativeFormLayoutNodes.value as NativeLayoutLikeNode[], name) as NativeFormLayoutNode | null;
  }

  function effectiveFieldDescriptor(name: string): FieldDescriptor | undefined {
    const normalized = String(name || '').trim();
    if (!normalized) return undefined;
    const fallback = formFields()[normalized];
    const nativeNode = findNativeFieldNode(normalized);
    return nativeNode ? nativeNodeFieldDescriptor(nativeNode, fallback) : fallback;
  }

  function nativeFieldSubview(name: string): Record<string, unknown> | null {
    return nativeFieldSubviewFromTree(nativeFormLayoutNodes.value as NativeLayoutLikeNode[], name);
  }

  function one2manyColumns(name: string): One2ManyColumn[] {
    const descriptorSubview = (formFields()[name] as Record<string, unknown> | undefined)?.subview;
    const nativeSubview = nativeFieldSubview(name);
    const fieldSubview = selectOne2manySubview(descriptorSubview, nativeSubview);
    return one2manyColumnsFromSubview(fieldSubview, (column) => one2manyRelationFieldDescriptor(name, column));
  }

  function one2manyDataColumns(name: string): One2ManyColumn[] {
    const descriptorSubview = (formFields()[name] as Record<string, unknown> | undefined)?.subview;
    const fieldSubview = selectOne2manySubview(descriptorSubview, nativeFieldSubview(name));
    return one2manyDataColumnsFromSubview(fieldSubview, (column) => one2manyRelationFieldDescriptor(name, column));
  }

  function one2manyPolicies(name: string) {
    const descriptorSubview = (formFields()[name] as Record<string, unknown> | undefined)?.subview;
    const nativeSubview = nativeFieldSubview(name);
    const fieldSubview = selectOne2manySubview(descriptorSubview, nativeSubview);
    return one2manySubviewPolicies(fieldSubview);
  }

  function one2manyCanCreate(name: string) {
    return one2manyCanCreateFromPolicies(one2manyPolicies(name));
  }

  function one2manyCanUnlink(name: string) {
    return one2manyCanUnlinkFromPolicies(one2manyPolicies(name));
  }

  function one2manyCanInlineEdit(name: string) {
    return one2manyCanInlineEditFromPolicies(one2manyPolicies(name));
  }

  function one2manyRowRecordId(row: One2ManyInlineRow) {
    const id = Number(row.id || 0);
    return !row.isNew && Number.isFinite(id) && id > 0 ? Math.trunc(id) : 0;
  }

  function one2manyCreateLabel(name: string, fieldLabel = '') {
    const label = String(fieldLabel || contractFieldLabel(name) || formFields()[name]?.string || '').trim();
    return one2manyCreateLabelFromPolicies(one2manyPolicies(name), label);
  }

  function one2manyRemovalLabels(name: string, removedCount = 0) {
    return one2manyRemovalLabelsFromPolicies(one2manyPolicies(name), removedCount);
  }

  function one2manyPrimaryColumn(name: string) {
    return one2manyPrimaryColumnFromColumns(one2manyColumns(name));
  }

  function one2manyRowLabel(fieldName: string, row: One2ManyInlineRow) {
    const columns = one2manyColumns(fieldName);
    return one2manyRowLabelFromPrimary(one2manyPrimaryColumnFromColumns(columns), row, columns);
  }

  function one2manySummary(name: string) {
    return one2manyDraftSummary(one2manyFieldRows(name));
  }

  async function loadOne2manyCreateDefaults(name: string, parent: {
    model: string; res_id: number | null; view_id?: unknown; values: Record<string, unknown>;
  }, requestIsCurrent: () => boolean = () => true, createControlKey?: string): Promise<One2manyChildInteraction> {
    const model = one2manyRelationModel(name);
    if (!model || !one2manyCanCreate(name)) throw new Error('当前明细未开放新增');
    const descriptor = effectiveFieldDescriptor(name);
    // The native child onchange binds the inverse from the parent draft.
    const fields = one2manyDataFieldNames(one2manyDataColumns(name))
      .filter(field => field !== descriptor?.relation_field);
    if (!fields.length) throw new Error('当前明细缺少字段契约');
    const fieldContext = descriptor?.context;
    if (fieldContext != null && (typeof fieldContext !== 'object' || Array.isArray(fieldContext))) {
      throw new Error('明细默认值上下文尚未解析');
    }
    const subview = selectOne2manySubview(
      (formFields()[name] as Record<string, unknown> | undefined)?.subview, nativeFieldSubview(name),
    );
    const control = createControlKey === undefined ? undefined
      : one2manyCreateControls(subview).find(option => option.key === createControlKey);
    if (createControlKey !== undefined && !control) throw new Error('当前明细未声明此新建操作');
    const context = JSON.parse(JSON.stringify({ ...resolveContractFormReadContext(v2ContractStore.value),
      ...(fieldContext as Record<string, unknown> | undefined), ...control?.context }));
    const parentSnapshot = JSON.parse(JSON.stringify(parent));
    const result = await (dependencies.fetchCreateDefaults || defaultContractFormRecord)({ model, fields, context });
    if (!requestIsCurrent()) throw new Error('明细默认值请求已失效');
    if (!result?.record || typeof result.record !== 'object' || Array.isArray(result.record)) {
      throw new Error('未能取得明细默认值，请重试');
    }
    const defaults = Object.fromEntries(Object.entries(result.record).filter(([name]) => fields.includes(name)));
    const initialized = normalizeOnchangeResponse(await (dependencies.initializeChild || triggerOnchange)({
      ...parentSnapshot, changed_fields: [], context,
      child_initialization: { field: name, fields, values: defaults },
    }));
    if (!requestIsCurrent()) throw new Error('明细默认值请求已失效');
    if (Object.keys(initialized.patch).some(field => !fields.includes(field))
      || Object.keys(initialized.modifiersPatch).some(field => !fields.includes(field))) {
      throw new Error('明细初始化返回字段与声明不一致');
    }
    if (initialized.linePatches.length) {
      throw new Error('明细初始化包含尚未接入的嵌套明细补丁');
    }
    return {
      values: { ...defaults, ...initialized.patch },
      modifiersPatch: initialized.modifiersPatch,
      warnings: initialized.warnings,
    };
  }

  async function loadOne2manyRowChange(name: string, row: { id: number; values: Record<string, unknown>; changed: string[] }, parent: {
    model: string; res_id: number | null; view_id?: unknown; values: Record<string, unknown>;
  }, requestIsCurrent: () => boolean = () => true): Promise<One2manyChildInteraction> {
    const descriptor = effectiveFieldDescriptor(name);
    const inverse = descriptor?.relation_field;
    const columns = one2manyDataColumns(name).filter(column => column.name !== inverse);
    const fields = one2manyDataFieldNames(columns).filter(field => field !== inverse);
    const values = { ...row.values };
    if (inverse) delete values[inverse];
    for (const column of columns) {
      // Native onchange consumes a foreign key. Keep the label in the draft for display.
      const value = values[column.name];
      if (column.ttype === 'many2one' && Array.isArray(value)) {
        if (value.length !== 2 || !Number.isSafeInteger(value[0]) || value[0] <= 0 || typeof value[1] !== 'string') {
          throw new Error('明细关系值缺少合法记录身份，无法联动');
        }
        values[column.name] = value[0];
      }
      if (column.ttype === 'many2many' && column.widget === 'autosave_many2many_tags'
          && Object.hasOwn(values, column.name)) {
        values[column.name] = one2manyTagCommandValue(values[column.name]);
      }
    }
    const fieldContext = descriptor?.context;
    if (fieldContext != null && (typeof fieldContext !== 'object' || Array.isArray(fieldContext))) throw new Error('明细联动上下文尚未解析');
    const response = normalizeOnchangeResponse(await (dependencies.initializeChild || triggerOnchange)(JSON.parse(JSON.stringify({
      ...parent, changed_fields: [], context: { ...resolveContractFormReadContext(v2ContractStore.value),
        ...(fieldContext as Record<string, unknown> | undefined) },
      child_onchange: { field: name, fields, values, changed_fields: row.changed, record_id: row.id },
    }))));
    if (!requestIsCurrent()) throw new Error('明细联动请求已失效');
    if (Object.keys(response.patch).some(field => !fields.includes(field))
      || Object.keys(response.modifiersPatch).some(field => !fields.includes(field))) {
      throw new Error('明细联动返回字段与声明不一致');
    }
    if (response.linePatches.length) {
      throw new Error('明细联动包含尚未接入的嵌套明细补丁');
    }
    return {
      values: response.patch,
      modifiersPatch: response.modifiersPatch,
      warnings: response.warnings,
    };
  }

  async function hydrateOne2manyRows(name: string, ownsRequest = captureRelationRequest(`one2many:${name}`)) {
    const scope = captureHydrationScope(ownsRequest);
    if (!scope.isCurrent()) return;
    const readProjection = () => {
      if (relationEntry(effectiveFieldDescriptor(name))?.canRead !== true) return null;
      const relation = relationModel(name);
      if (!relation) return null;
      const columns = one2manyDataFieldNames(one2manyDataColumns(name));
      if (!columns.length) return null;
      const fields = [...new Set(['id', 'display_name', ...columns])];
      return { relation, fields, identity: JSON.stringify([relation, fields]) };
    };
    const projection = readProjection();
    if (!projection) return;
    const persistedRows = (rows: One2ManyInlineRow[]) => rows.filter(row =>
      !row.isNew && !row.removed && !row.dirty && Number.isSafeInteger(row.id) && Number(row.id) > 0);
    const requestedRows = new Map(persistedRows(ensureOne2manyRows(name)).map(row => [Number(row.id), row.key]));
    if (!requestedRows.size) return;
    const response = await readContractFormRecord({
      model: projection.relation,
      ids: [...requestedRows.keys()],
      fields: projection.fields,
      context: scope.context,
    }).catch(() => null);
    if (!Array.isArray(response?.records) || !scope.isCurrent() || readProjection()?.identity !== projection.identity) return;
    const accepted = new Set(persistedRows(one2manyFieldRows(name))
      .filter(row => requestedRows.has(Number(row.id)) && requestedRows.get(Number(row.id)) === row.key)
      .map(row => Number(row.id)));
    const records = requestedHydrationRecords(response.records, accepted);
    if (!records.length) return;
    const tagColumns = one2manyColumns(name).filter(column =>
      column.ttype === 'many2many' && column.widget === 'autosave_many2many_tags');
    await Promise.all(tagColumns.map(async column => {
      const descriptor = column.nativeFieldDescriptor || one2manyRelationFieldDescriptor(name, column.name);
      const relation = descriptor?.relation;
      if (!relation || relationEntry(descriptor)?.canRead !== true) return;
      const ids = new Set(records.flatMap(record => one2manyTagIds(record[column.name])));
      if (!ids.size) return;
      const reply = await readContractFormRecord({
        model: relation, ids: [...ids], fields: relationReadFields(descriptor), context: scope.context,
      }).catch(() => null);
      if (!scope.isCurrent()) return;
      const rows = requestedHydrationRecords(reply?.records, ids);
      const options: RelationOption[] = relationOptionsFromRecords(rows, descriptor);
      const labels = new Map(options.map(option => [option.id, option.label]));
      for (const record of records) {
        record[column.name] = one2manyTagIds(record[column.name]).map(id =>
          labels.has(id) ? [id, labels.get(id)] : id);
      }
    }));
    if (scope.isCurrent() && readProjection()?.identity === projection.identity) {
      mergeHydratedOne2manyRecords(name, records);
    }
  }

  function prepareVisibleOne2manyHydration() {
    const fields = formFields();
    const names = Object.entries(fields)
      .filter(([, descriptor]) => fieldType(descriptor) === 'one2many')
      .map(([name]) => name)
      .filter((name) => isWritableFieldVisible(name) || one2manyFieldRows(name).length > 0);
    names.forEach((name) => { one2manyHydrating[name] = true; });
    return names;
  }

  async function hydrateVisibleOne2manyRows() {
    const names = prepareVisibleOne2manyHydration();
    await Promise.all(names.map(async (name) => {
      const isCurrent = captureRelationRequest(`one2many:${name}`);
      try {
        await hydrateOne2manyRows(name, isCurrent);
      } finally {
        if (isCurrent()) one2manyHydrating[name] = false;
      }
    }));
  }

  function one2manyRowErrors(fieldName: string, rowKey: string) {
    return one2manyValidation.value.rowErrors[`${fieldName}:${rowKey}`] || [];
  }

  function one2manyCellError(fieldName: string, rowKey: string, columnName: string) {
    const error = one2manyValidation.value.cellErrors[businessRowErrorKey(fieldName, rowKey, columnName)];
    return error ? error.message : '';
  }


  return { loadOne2manyRowChange, loadOne2manyCreateDefaults, relationIds, selectedRelationOptions, many2oneValue, relationOptionsForField, hydrateSelectedRelationOptions, one2manyRelationModel, one2manyRelationFieldDescriptor, nativeNodeFieldDescriptor, findNativeFieldNode, effectiveFieldDescriptor, nativeFieldSubview, one2manyColumns, one2manyDataColumns, one2manyPolicies, one2manyCanCreate, one2manyCanInlineEdit, one2manyCanUnlink, one2manyRowRecordId, one2manyCreateLabel, one2manyRemovalLabels, one2manyPrimaryColumn, one2manyRowLabel, one2manySummary, hydrateOne2manyRows, prepareVisibleOne2manyHydration, hydrateVisibleOne2manyRows, isOne2manyHydrating, one2manyRowErrors, one2manyCellError };
}
