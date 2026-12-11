import { inspectRecordWritePolicy, isRecordRowVersion } from '../../../../../packages/schema/src/recordWriteWire';
import { memberWriteCommands } from './many2manyMembers';
import { asDict } from './primaryRecordSource';
import { readMany2oneIdentity } from './relationCandidates';
import { writeNativeSelection, type NativeSelectionPolicy } from './fieldSelection';
import { isNumericFieldType, numericWriteValue, type NumericFieldPolicy } from './numericField';
import { isTemporalFieldType, temporalWriteValue, type TemporalPolicy } from './temporalField';
import { isPlainScalarType, plainScalarWriteValue, type PlainScalarPolicy } from './plainScalarField';
import { isAttachmentField } from './attachmentField';
import { isReadonlyStructuredType } from './structuredField';
import { equalRecordValue, type RelationWriteCommands } from './relationPersistence';

type Dict = Record<string, unknown>;
type Operation = 'create' | 'write';
export { inspectRecordWriteReceipt } from '../../../../../packages/schema/src/recordWriteWire';

export function persistenceOperation(action: { intent: string; target: Dict; semantics: Dict }, model: string): Operation | null {
  const { semantics, target } = action;
  const operation = semantics.operation;
  return action.intent === 'api.data' && semantics.kind === 'persistence' && semantics.executor === 'record.save'
    && (operation === 'create' || operation === 'write') && target.operation === operation && target.model === model
    ? operation : null;
}

export function mobileRecordVersionPolicy(runtime: Dict) {
  if (!Object.prototype.hasOwnProperty.call(runtime, 'recordVersionPolicy')) return null;
  const policy = inspectRecordWritePolicy(asDict(runtime.recordVersionPolicy));
  if (policy.invalid) throw new Error(`记录版本契约无效（${policy.invalid}），请重新加载。`);
  return policy;
}

export function recordPersistenceReadParams(params: Dict, runtime: Dict): Dict {
  if (params.op !== 'read') return params;
  const policy = mobileRecordVersionPolicy(runtime);
  if (!policy) return params;
  const fields = Array.isArray(params.fields) ? params.fields : [];
  return { ...params, fields: [...new Set(['id', ...fields, policy.tokenField])] };
}

export function captureRecordPersistence(params: Dict, runtime: Dict, row: Dict) {
  const operation = params.op === 'read' ? 'write' : params.op === 'default_get' ? 'create' : null;
  if (!operation) throw new Error('页面缺少正式的记录读取或默认值来源。');
  const id = operation === 'write' && Array.isArray(params.ids) && params.ids.length === 1 ? params.ids[0] : 0;
  if (operation === 'write' && (!Number.isSafeInteger(id) || id <= 0 || row.id !== id)) {
    throw new Error('当前记录与读取契约不一致，请重新加载。');
  }
  const policy = operation === 'write' ? mobileRecordVersionPolicy(runtime) : null;
  const data = { ...row };
  const token = policy ? row[policy.tokenField] : null;
  if (policy) delete data[policy.tokenField];
  const requested = Array.isArray(params.fields) ? params.fields : [];
  const fields = requested.filter((field): field is string => typeof field === 'string'
    && /^[A-Za-z_][A-Za-z0-9_]*$/.test(field) && field !== policy?.tokenField);
  const scope = Object.fromEntries([
    'context', 'company_id', 'current_company_id', 'project_id', 'current_project_id', 'record_context_id',
    'current_record_context_id', 'operation_strategy', 'active_test',
  ].filter(key => Object.prototype.hasOwnProperty.call(params, key)).map(key => [key, params[key]]));
  if (operation === 'write' && !scope.current_project_id && scope.project_id) {
    scope.current_project_id = scope.project_id;
  }
  return {
    operation: operation as Operation, id: Number(id), model: params.model, policy,
    fields: [...new Set(fields)], row: data,
    scope: JSON.parse(JSON.stringify(scope)) as Dict,
    token: isRecordRowVersion(token) ? token : null,
  };
}

export type MobilePersistenceBaseline = ReturnType<typeof captureRecordPersistence>;

interface RecordFieldPolicies {
  attachmentFields?: ReadonlySet<string>;
  memberFields?: ReadonlySet<string>;
  selections?: ReadonlyMap<string, NativeSelectionPolicy>;
  numerics?: ReadonlyMap<string, NumericFieldPolicy>;
  temporals?: ReadonlyMap<string, TemporalPolicy>;
  plainScalars?: ReadonlyMap<string, PlainScalarPolicy>;
}

export function buildMobilePersistence(
  baseline: MobilePersistenceBaseline, operation: Operation, model: string, id: number,
  draft: Dict, fields: ReadonlyMap<string, string>, relationCommands: RelationWriteCommands,
  policies: RecordFieldPolicies = {},
) {
  if (operation !== baseline.operation || model !== baseline.model || id !== baseline.id) {
    throw new Error('保存动作与当前记录不一致，请重新加载。');
  }
  if (baseline.policy && !baseline.token) throw new Error('缺少有效的记录版本，请重新加载后再保存。');
  const vals: Dict = {};
  for (const name of baseline.fields) {
    const type = fields.get(name);
    if (!type || name === 'id' || name.startsWith('_') || isReadonlyStructuredType(type)
      || isAttachmentField(type) || policies.attachmentFields?.has(name)) continue;
    const value = draft[name];
    if (type === 'selection') {
      const selected = writeNativeSelection(policies.selections?.get(name), value, baseline.row[name], operation);
      if (selected !== undefined) vals[name] = selected;
      continue;
    }
    if (isNumericFieldType(type)) {
      const numeric = numericWriteValue(value, baseline.row[name], policies.numerics?.get(name) ?? { type, label: name }, operation);
      if (numeric !== undefined) vals[name] = numeric;
      continue;
    }
    if (isTemporalFieldType(type)) {
      const temporal = temporalWriteValue(policies.temporals?.get(name), value, baseline.row[name], operation);
      if (temporal !== undefined) vals[name] = temporal;
      continue;
    }
    if (isPlainScalarType(type)) {
      const scalar = plainScalarWriteValue(value, baseline.row[name], policies.plainScalars?.get(name) ?? { type, label: name }, operation);
      if (scalar !== undefined) vals[name] = scalar;
      continue;
    }
    if (value === undefined) continue;
    if (operation === 'write' && equalRecordValue(value, baseline.row[name])) continue;
    if (type === 'many2many' && policies.memberFields?.has(name)) {
      const commands = memberWriteCommands(baseline.row[name], value, operation === 'create');
      if (commands.length) vals[name] = commands;
      continue;
    }
    if (type === 'one2many' || type === 'many2many') {
      if (!equalRecordValue(value, baseline.row[name])) throw new Error('父记录的明细值有独立变更，请核对明细后再保存。');
      continue;
    }
    if (type === 'many2one') {
      const relatedId = readMany2oneIdentity(value);
      if (relatedId === null) throw new Error('关系字段缺少有效的记录身份，请重新选择。');
      const initialId = readMany2oneIdentity(baseline.row[name]);
      if (relatedId === initialId && (operation === 'write' || relatedId === false)) continue;
      vals[name] = relatedId;
    } else vals[name] = value;
  }
  for (const [field, commands] of Object.entries(relationCommands)) {
    if (!baseline.fields.includes(field) || fields.get(field) !== 'one2many' || policies.attachmentFields?.has(field)) {
      throw new Error('明细字段缺少正式的父记录写入投影。');
    }
    vals[field] = commands;
  }
  if (operation === 'write' && !Object.keys(vals).length) return null;
  const returnFields = ['id', ...baseline.fields.filter(field => field !== 'id'
    && Object.prototype.hasOwnProperty.call(baseline.row, field))];
  return {
    ...baseline.scope, op: operation, model, vals,
    ...(operation === 'write' ? { ids: [id] } : {}),
    ...(baseline.policy ? { if_match: baseline.token, return_fields: returnFields } : {}),
  };
}
