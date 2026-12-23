import { initOne2manyRowsFromRelationSource, replayOne2manyOnchange } from './one2manyOnchange';
import { computed, reactive, shallowReactive } from 'vue';
import { resolveCurrencyDisplayLabel } from '../../app/presentation/businessValuePresentation';
import { createContextRequestOwner } from '../../app/contextEpoch';
import type {
  One2ManyColumn,
  One2ManyInlineRow,
  One2manyChildInteraction,
  One2manyInteractionWarning,
  RelationOption,
} from './types';
import {
  appendOne2manyDraftRow,
  buildOne2manyCommandValue,
  collectOne2manyDraftValidationFromRows,
  ensureOne2manyRows,
  mergeOne2manyHydratedRecords,
  matchesOne2manyLinePatch,
  one2manyDataFieldNames,
  one2manyRowHintsFromPatches,
  one2manyNativeEvaluationIds,
  removeOne2manyDraftRow,
  resolveOne2manyRowColumnBehavior,
  resolveOne2manyColumnInvisible,
  restoreOne2manyDraftRow,
  setOne2manyDraftRowField,
  visibleOne2manyRows,
} from './one2manyUtils';

function makeOne2manyKey() {
  return `o2m_${Date.now()}_${Math.random().toString(16).slice(2, 8)}`;
}

function normalizeChildInteraction(value: unknown): One2manyChildInteraction {
  const source = value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
  const envelope = Object.prototype.hasOwnProperty.call(source, 'values')
    || Object.prototype.hasOwnProperty.call(source, 'modifiersPatch')
    || Object.prototype.hasOwnProperty.call(source, 'warnings');
  if (envelope && Object.prototype.hasOwnProperty.call(source, 'values')
    && (!source.values || typeof source.values !== 'object' || Array.isArray(source.values))) {
    throw new Error('明细联动返回的业务值无效');
  }
  if (envelope && Object.prototype.hasOwnProperty.call(source, 'modifiersPatch')
    && (!source.modifiersPatch || typeof source.modifiersPatch !== 'object' || Array.isArray(source.modifiersPatch))) {
    throw new Error('明细联动返回的修饰声明无效');
  }
  if (envelope && Object.prototype.hasOwnProperty.call(source, 'warnings')
    && !Array.isArray(source.warnings)) {
    throw new Error('明细联动返回的提示声明无效');
  }
  const values = envelope
    ? (source.values && typeof source.values === 'object' && !Array.isArray(source.values)
        ? source.values as Record<string, unknown>
        : {})
    : source;
  const modifiers = envelope && source.modifiersPatch && typeof source.modifiersPatch === 'object'
    && !Array.isArray(source.modifiersPatch)
    ? source.modifiersPatch as Record<string, Record<string, unknown>>
    : {};
  const warnings = envelope && Array.isArray(source.warnings)
    ? source.warnings.filter((item): item is One2manyInteractionWarning =>
      Boolean(item && typeof item === 'object' && !Array.isArray(item)))
    : [];
  return { values, modifiersPatch: modifiers, warnings };
}

export async function runOne2manyTagAutosave(params: {
  update: () => Promise<void>;
  ownsDraft: () => boolean;
  needsSave: () => boolean;
  save: () => Promise<unknown>;
  restore: () => Promise<void>;
  onError: () => void;
}) {
  let saved = false;
  try {
    await params.update();
    if (!params.ownsDraft()) return;
    saved = !params.needsSave() || Boolean(await params.save());
  } catch {
    if (params.ownsDraft()) params.onError();
  } finally {
    if (!saved && params.ownsDraft()) {
      try {
        await params.restore();
      } catch {
        if (params.ownsDraft()) params.onError();
      }
    }
  }
}

export function useOne2manyRuntime(params: {
  model: () => string;
  recordId: () => number | null;
  originalValues: () => Record<string, unknown>;
  onchangeLinePatches: () => Array<Record<string, unknown>>;
  resolveColumns: (fieldName: string) => One2ManyColumn[];
  resolveDataColumns?: (fieldName: string) => One2ManyColumn[];
  resolvePrimaryColumn: (fieldName: string) => string;
  resolveRelationOptions: (fieldName: string) => RelationOption[];
  parentValues: (fieldName: string) => Record<string, unknown>;
  markFieldChanged: (fieldName: string) => void;
  loadDefaults?: (fieldName: string, requestIsCurrent: () => boolean, createControlKey?: string) => Promise<Record<string, unknown> | One2manyChildInteraction>;
  loadRowChange?: (fieldName: string, row: { id: number; values: Record<string, unknown>; changed: string[] }, requestIsCurrent: () => boolean) => Promise<Record<string, unknown> | One2manyChildInteraction>;
  markDirty?: (fieldName: string) => void;
  captureRequest?: (key: string) => () => boolean;
  isActive?: () => boolean;
  surfaceIdentity?: () => string;
  canCreate?: (fieldName: string) => boolean;
  canEdit?: (fieldName: string) => boolean;
  canRemove?: (fieldName: string) => boolean;
  createScope?: () => unknown;
  createDraftIdentity?: (fieldName: string) => unknown;
  onCreateError?: (error: unknown) => void;
}) {
  const dataColumns = (name: string) => params.resolveDataColumns?.(name) ?? params.resolveColumns(name);
  const rowsByField = reactive<Record<string, One2ManyInlineRow[]>>({});
  const initialized = reactive<Record<string, boolean>>({});
  const requests = createContextRequestOwner(() => ({
    model: params.model(), recordId: params.recordId(), surface: params.surfaceIdentity?.(),
  }));
  const canInteract = () => params.isActive?.() !== false;
  const loadingDefaults = reactive<Record<string, boolean>>({});
  const changing = reactive<Record<string, boolean>>({});
  const changeErrors = reactive<Record<string, string>>({});
  // Shallow storage keeps the contract lease comparable by reference.
  const pendingRows = shallowReactive(new Map<string, { fields: string[]; identity: string; contract: unknown }>());
  const defaultsPending = computed(() => Object.values(loadingDefaults).some(Boolean) || Object.values(changing).some(Boolean));

  const rowRequestKey = (fieldName: string, rowKey: string) => `row:${fieldName}:${rowKey}`;
  const defaultRequestKey = (fieldName: string) => `default:${fieldName}`;
  const draftIdentity = (fieldName: string) => JSON.stringify(params.createDraftIdentity
    ? params.createDraftIdentity(fieldName) : { parent: params.parentValues(fieldName), rows: rowsByField });

  function beginRequest(family: string, isAllowed: () => boolean) {
    const ticket = requests.begin(family);
    const scope = params.createScope?.();
    const pageOwns = params.captureRequest?.(family) ?? (() => true);
    return {
      owns: () => requests.isCurrent(ticket) && pageOwns() && canInteract() && isAllowed() && params.createScope?.() === scope,
      isLatest: () => requests.isLatest(ticket),
    };
  }

  function clearRowWork(key: string) {
    pendingRows.delete(key);
    delete changeErrors[key];
  }

  function invalidateRowRequest(key: string) {
    requests.invalidate(key);
    delete changing[key];
  }

  function applyChildInteraction(row: One2ManyInlineRow, interaction: One2manyChildInteraction) {
    row.modifierPatches = interaction.modifiersPatch;
    row.warnings = interaction.warnings;
  }

  function projectModifierValues(source: Record<string, unknown>) {
    const values = { ...source };
    const types = values['$native.fieldTypes'] as Record<string, unknown> | undefined;
    for (const name of Object.keys(initialized)) {
      if (initialized[name] && types?.[name] === 'one2many') values[name] = one2manyNativeEvaluationIds(fieldRows(name));
    }
    return values;
  }

  function modifierParentValues(fieldName: string) {
    return projectModifierValues(params.parentValues(fieldName));
  }

  function fieldRows(name: string) {
    return Array.isArray(rowsByField[name]) ? rowsByField[name] : [];
  }

  // 声明可见集合由 one2manyUtils.visibleOne2manyRows 单点裁决：只排除已声明移除的行，
  // 空值展示行不得被丢弃。运行时不在此处新增第二套可见性口径。
  function visibleRows(name: string) {
    return visibleOne2manyRows(rowsByField, name);
  }

  function removedRows(name: string) {
    return fieldRows(name).filter((row) => row.removed);
  }

  function ensureRows(name: string) {
    return ensureOne2manyRows(rowsByField, name);
  }

  function invalidatePendingRequests() {
    requests.invalidate();
    Object.keys(loadingDefaults).forEach(name => { delete loadingDefaults[name]; });
    Object.keys(changing).forEach(key => { delete changing[key]; });
  }

  function clearRows() {
    invalidatePendingRequests();
    pendingRows.clear();
    for (const key of Object.keys(changeErrors)) delete changeErrors[key];
    for (const name of Object.keys(rowsByField)) {
      delete rowsByField[name];
      delete initialized[name];
    }
  }

  async function addRow(name: string, createControlKey?: string) {
    const isAllowed = () => params.canCreate?.(name) !== false;
    if (!canInteract() || !isAllowed() || loadingDefaults[name]) return;
    const request = beginRequest(defaultRequestKey(name), isAllowed);
    let before: string | undefined;
    const ownsRequest = () => request.owns() && (before === undefined || draftIdentity(name) === before);
    loadingDefaults[name] = true;
    try {
      if (!initialized[name]) initializeRows(name, params.originalValues()[name]);
      before = draftIdentity(name);
      const receipt = params.loadDefaults ? await params.loadDefaults(name, ownsRequest, createControlKey) : {};
      if (!ownsRequest()) return;
      const interaction = normalizeChildInteraction(receipt);
      const rowKey = makeOne2manyKey();
      appendOne2manyDraftRow({
        rowsByField, fieldName: name, key: rowKey,
        primary: params.resolvePrimaryColumn(name), columns: dataColumns(name), defaults: interaction.values,
      });
      const row = fieldRows(name).find(item => item.key === rowKey);
      if (row) applyChildInteraction(row, interaction);
      params.markFieldChanged(name);
    } catch (error) {
      if (ownsRequest()) params.onCreateError?.(error);
    } finally {
      if (request.isLatest()) delete loadingDefaults[name];
    }
  }

  function ownsPendingRow(key: string) {
    const pending = pendingRows.get(key);
    return pending?.identity === requests.currentIdentityKey() && pending.contract === params.createScope?.();
  }

  async function setRowField(fieldName: string, rowKey: string, column: One2ManyColumn, value: unknown) {
    if (!canInteract() || params.canEdit?.(fieldName) === false) return;
    if (!params.resolveColumns(fieldName).some(item => item.name === column.name && item.key === column.key)) return;
    const key = rowRequestKey(fieldName, rowKey);
    if (pendingRows.has(key) && !ownsPendingRow(key)) return;
    const changed = setOne2manyDraftRowField({
      rowsByField, fieldName, rowKey, column, columns: dataColumns(fieldName), value, parentValues: modifierParentValues(fieldName),
    });
    if (!changed) return;
    params.markDirty?.(fieldName);
    if (!params.loadRowChange) {
      params.markFieldChanged(fieldName);
      return;
    }
    const fields = pendingRows.get(key)?.fields ?? [];
    pendingRows.set(key, {
      fields: fields.includes(column.name) ? fields : [...fields, column.name],
      identity: requests.currentIdentityKey(),
      contract: params.createScope?.(),
    });
    await runRowChange(fieldName, rowKey);
  }

  async function runRowChange(fieldName: string, rowKey: string): Promise<boolean> {
    const key = rowRequestKey(fieldName, rowKey);
    const pending = pendingRows.get(key);
    const loadRowChange = params.loadRowChange;
    const row = fieldRows(fieldName).find(item => item.key === rowKey && !item.removed);
    const isAllowed = () => params.canEdit?.(fieldName) !== false;
    if (!canInteract() || !isAllowed() || !row || !pending || !loadRowChange || !ownsPendingRow(key)) return false;

    const request = beginRequest(key, isAllowed);
    const liveRow = () => fieldRows(fieldName).find(item => item.key === rowKey && !item.removed);
    const rowDraftIdentity = (current: One2ManyInlineRow) => JSON.stringify([current.values, draftIdentity(fieldName)]);
    let before: string | undefined;
    const ownsDraft = () => {
      if (!request.owns()) return false;
      const current = liveRow();
      return Boolean(current && (before === undefined || rowDraftIdentity(current) === before));
    };
    changing[key] = true;
    delete changeErrors[key];
    try {
      before = rowDraftIdentity(row);
      const columns = dataColumns(fieldName);
      const fields = one2manyDataFieldNames(columns);
      const names = row.isNew ? row.dirtyFields.filter(name => fields.includes(name)) : fields;
      // Existing rows send loaded view values. Virtual rows send only values
      // made present by defaults, edits or a prior completed onchange.
      const values = Object.fromEntries(names.filter(name => name !== 'id'
        && Object.prototype.hasOwnProperty.call(row.values, name)).map(name => [name, row.values[name]]));
      const receipt = await loadRowChange(fieldName, {
        id: row.isNew ? 0 : Number(row.id),
        values: JSON.parse(JSON.stringify(values)),
        changed: pending.fields,
      }, ownsDraft);
      if (!ownsDraft()) return false;
      const interaction = normalizeChildInteraction(receipt);
      const rows = fieldRows(fieldName);
      const index = rows.findIndex(item => item.key === rowKey);
      const [updated] = replayOne2manyOnchange({
        rows: [rows[index]!], commands: [[1, row.isNew ? row.key : row.id, interaction.values]],
        columns, primary: params.resolvePrimaryColumn(fieldName), makeKey: makeOne2manyKey,
      });
      applyChildInteraction(updated!, interaction);
      rows[index] = updated!;
      clearRowWork(key);
      params.markFieldChanged(fieldName);
      return true;
    } catch (error) {
      if (ownsDraft()) changeErrors[key] = error instanceof Error ? error.message : '明细联动未完成';
      return false;
    } finally {
      if (request.isLatest()) delete changing[key];
    }
  }

  function childSettlementIssues() {
    const issues = new Set<string>();
    if (Object.values(loadingDefaults).some(Boolean)) issues.add('明细初始化尚未完成，请稍后保存');
    for (const [name, rows] of Object.entries(rowsByField)) for (const row of rows) {
      if (row.removed) continue;
      const key = rowRequestKey(name, row.key);
      if (changing[key]) issues.add('明细联动尚未完成，请稍后保存');
      else if (pendingRows.has(key)) issues.add(ownsPendingRow(key)
        ? (changeErrors[key] || '明细联动尚未结算，请重新保存')
        : '明细联动所属表单已变化，请重新加载后核对该行');
    }
    return [...issues];
  }

  async function settleChildChanges(ownsSave: () => boolean) {
    if (!canInteract() || !ownsSave() || defaultsPending.value) return false;
    for (const [name, rows] of Object.entries(rowsByField)) {
      for (const row of rows) {
        if (row.removed || !pendingRows.has(rowRequestKey(name, row.key))) continue;
        if (!ownsSave() || !await runRowChange(name, row.key)) return false;
      }
    }
    return ownsSave() && childSettlementIssues().length === 0;
  }

  function visibleColumns(fieldName: string) {
    return params.resolveColumns(fieldName).filter(column => !resolveOne2manyColumnInvisible(column, modifierParentValues(fieldName)));
  }

  function effectiveColumn(fieldName: string, row: One2ManyInlineRow, column: One2ManyColumn) {
    const behavior = resolveOne2manyRowColumnBehavior(
      column,
      row.values || {},
      modifierParentValues(fieldName),
      row.modifierPatches || {},
      dataColumns(fieldName),
    );
    return {
      ...column,
      currencyLabel: column.currencyField
        ? resolveCurrencyDisplayLabel(row.values?.[column.currencyField]) || column.currencyLabel
        : column.currencyLabel,
      invisible: behavior.invisible,
      columnInvisible: behavior.columnInvisible,
      readonly: behavior.readonly,
      required: behavior.required,
    };
  }

  function removeRow(fieldName: string, rowKey: string) {
    if (!canInteract() || params.canRemove?.(fieldName) === false) return;
    const row = fieldRows(fieldName).find(item => item.key === rowKey);
    if (!row || row.removed || !removeOne2manyDraftRow(rowsByField, fieldName, rowKey)) return;
    const key = rowRequestKey(fieldName, rowKey);
    invalidateRowRequest(key);
    if (row.isNew) clearRowWork(key);
    params.markFieldChanged(fieldName);
  }

  function restoreRow(fieldName: string, rowKey: string) {
    if (!canInteract()) return;
    const row = fieldRows(fieldName).find(item => item.key === rowKey && item.removed);
    if (!row || !restoreOne2manyDraftRow(rowsByField, fieldName, rowKey)) return;
    if (pendingRows.has(rowRequestKey(fieldName, rowKey))) void runRowChange(fieldName, rowKey);
    else params.markFieldChanged(fieldName);
  }

  function initializeRows(name: string, source: unknown) {
    // Empty snapshots have no row fields or labels to resolve.
    rowsByField[name] = source == null || source === false || (Array.isArray(source) && !source.length)
      ? []
      : initOne2manyRowsFromRelationSource({
        source, columns: dataColumns(name), relationOptions: params.resolveRelationOptions(name),
        primary: params.resolvePrimaryColumn(name),
      });
    initialized[name] = true;
  }

  function initRows(name: string, source: unknown) {
    requests.invalidate(defaultRequestKey(name));
    delete loadingDefaults[name];
    for (const row of fieldRows(name)) {
      const key = rowRequestKey(name, row.key);
      invalidateRowRequest(key);
      clearRowWork(key);
    }
    initializeRows(name, source);
  }

  function prepareOnchangeRows(name: string, commands: unknown) {
    const baseline = initialized[name] ? fieldRows(name) : initOne2manyRowsFromRelationSource({
      source: params.originalValues()[name], columns: dataColumns(name),
      relationOptions: params.resolveRelationOptions(name), primary: params.resolvePrimaryColumn(name),
    });
    const next = replayOne2manyOnchange({ rows: baseline, commands, columns: dataColumns(name),
      primary: params.resolvePrimaryColumn(name), makeKey: makeOne2manyKey });
    return () => {
      const visibleKeys = new Set(next.filter(row => !row.removed).map(row => row.key));
      for (const row of baseline) {
        if (visibleKeys.has(row.key)) continue;
        const key = rowRequestKey(name, row.key);
        invalidateRowRequest(key);
        if (row.isNew) clearRowWork(key);
      }
      rowsByField[name] = next;
      initialized[name] = true;
    };
  }

  function mergeHydratedRecords(fieldName: string, records: Array<Record<string, unknown>>) {
    mergeOne2manyHydratedRecords({
      rows: ensureRows(fieldName).filter((row) => row.id && !row.isNew),
      columns: dataColumns(fieldName),
      records,
    });
  }

  function buildCommandValue(name: string, mode: 'onchange' | 'write') {
    const original = params.originalValues()[name];
    const persisted = Boolean(params.recordId());
    const rows = persisted ? fieldRows(name) : visibleOne2manyRows(rowsByField, name);
    // A new parent has no stored membership. An explicit empty set can
    // override its defaults without issuing a delete against linked rows.
    if (!persisted && !rows.length && Array.isArray(original) && original.length) return [[6, 0, []]];
    return buildOne2manyCommandValue(
      persisted ? original : undefined, rows, mode, dataColumns(name), modifierParentValues(name),
    );
  }

  function collectValidation() {
    const result = collectOne2manyDraftValidationFromRows({
      rowsByField,
      model: params.model(),
      recordId: params.recordId() ?? 0,
      resolvePrimaryColumn: params.resolvePrimaryColumn,
      resolveColumns: dataColumns,
      resolveParentValues: modifierParentValues,
    });
    result.issues.push(...childSettlementIssues());
    return result;
  }

  function rowHints(fieldName: string, row: One2ManyInlineRow) {
    return one2manyRowHintsFromPatches({
      patches: params.onchangeLinePatches(),
      fieldName,
      row,
    });
  }

  function applyLinePatches(linePatches: Array<{
    field?: unknown;
    row_key?: unknown;
    row_id?: unknown;
    patch?: unknown;
    modifiers_patch?: unknown;
  }>) {
    if (!Array.isArray(linePatches) || !linePatches.length) return;
    linePatches.forEach((line) => {
      const fieldName = line?.field;
      if (typeof fieldName !== 'string' || !fieldName) return;
      const rows = fieldRows(fieldName).filter(row => matchesOne2manyLinePatch(row, line));
      if (rows.length !== 1) return;
      const row = rows[0]!;
      const fields = new Set(one2manyDataFieldNames(dataColumns(fieldName)));
      const declaredEntries = (payload: unknown) => payload && typeof payload === 'object' && !Array.isArray(payload)
        ? Object.entries(payload).filter(([name]) => fields.has(name)) : [];
      const patch = declaredEntries(line.patch);
      if (patch.length) {
        row.values = { ...row.values, ...Object.fromEntries(patch) };
        if (row.isNew) row.dirtyFields = [...new Set([...row.dirtyFields, ...patch.map(([name]) => name)])];
      }
      const modifierPatch = declaredEntries(line.modifiers_patch).filter(([, value]) => (
        value && typeof value === 'object' && !Array.isArray(value)
      ));
      if (modifierPatch.length) {
        row.modifierPatches = { ...row.modifierPatches, ...Object.fromEntries(modifierPatch) };
      }
    });
  }

  return {
    defaultsPending,
    childSettlementIssues,
    settleChildChanges,
    projectModifierValues,
    rowsByField,
    fieldRows,
    visibleRows,
    removedRows,
    ensureRows,
    clearRows,
    invalidatePendingRequests,
    addRow,
    setRowField,
    effectiveColumn,
    visibleColumns,
    removeRow,
    restoreRow,
    initRows,
    prepareOnchangeRows,
    mergeHydratedRecords,
    buildCommandValue,
    collectValidation,
    rowHints,
    applyLinePatches,
  };
}
