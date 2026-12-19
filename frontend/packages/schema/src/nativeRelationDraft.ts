function object(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

export const relationDraftRequired = 'RELATION_DRAFT_CONTEXT_REQUIRED';
export const relationSavedParentMessage = '此关系操作需要已保存的父记录，请先保存表单。';
export const relationDraftInputMessage = '请先填写关联所需的父记录字段，再查询候选。';

type RelationDraftDefaults = Record<string, string | number | boolean>;
type RelationDraftPolicy = {
  status: 'saved_parent' | 'independent' | 'requires_saved_parent' | 'unresolved';
  defaults?: RelationDraftDefaults;
}
  | { status: 'requires_draft_values'; parentField: string; targetField: string; defaults?: RelationDraftDefaults };

function readDraftDefaults(raw: unknown): RelationDraftDefaults | undefined {
  if (raw === undefined) return undefined;
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
    throw new Error('关系操作缺少有效的草稿默认值声明。');
  }
  const output: RelationDraftDefaults = {};
  for (const [name, value] of Object.entries(raw as Record<string, unknown>)) {
    if (!/^[a-zA-Z_]\w*$/.test(name)
      || !['string', 'number', 'boolean'].includes(typeof value)) {
      throw new Error('关系操作缺少有效的草稿默认值声明。');
    }
    if (typeof value === 'number' && !Number.isFinite(value)) {
      throw new Error('关系操作缺少有效的草稿默认值声明。');
    }
    output[name] = value as string | number | boolean;
  }
  return output;
}

export function readRelationDraftPolicy(raw: unknown, operation: 'candidate_query' | 'quick_create'): RelationDraftPolicy | undefined {
  const declaration = object(raw)[operation];
  if (declaration === undefined) return undefined;
  const policy = object(declaration);
  const status = policy.dependency_status;
  const binding = object(policy.draft_input);
  const defaults = readDraftDefaults(policy.draft_defaults);
  if (
    !['saved_record', 'draft_record_defaults'].includes(String(policy.parent_field_authority))
    || policy.dependency_required_code !== relationDraftRequired
  ) {
    throw new Error('关系操作缺少有效的父记录依赖声明。');
  }
  if (status === 'requires_draft_values' && operation === 'candidate_query' && policy.accepts_draft_values === true
    && binding.carrier === 'domain' && binding.operator === '='
    && typeof binding.parent_field === 'string' && /^[a-zA-Z_]\w*$/.test(binding.parent_field)
    && typeof binding.target_field === 'string' && /^[a-zA-Z_]\w*$/.test(binding.target_field)) {
    return {
      status, parentField: binding.parent_field, targetField: binding.target_field,
      ...(defaults ? { defaults } : {}),
    };
  }
  if ((status === 'saved_parent' || status === 'independent' || status === 'requires_saved_parent' || status === 'unresolved')
    && policy.accepts_draft_values === false && policy.draft_input === undefined
    && (status !== 'independent' || policy.parent_field_authority === 'saved_record' || defaults)) {
    return { status, ...(defaults ? { defaults } : {}) };
  }
  throw new Error('关系操作缺少有效的父记录依赖声明。');
}

export function bindRelationDraftCandidate(
  policy: ReturnType<typeof readRelationDraftPolicy>, domain: unknown[] | undefined, value: unknown,
) {
  if (policy?.status === 'requires_saved_parent') throw new Error(relationSavedParentMessage);
  if (policy?.status === 'unresolved') throw new Error('当前字段的关系依赖暂不可用，请重新加载表单。');
  if (policy?.status !== 'requires_draft_values') return domain;
  const id = Array.isArray(value) && value.length === 2 && typeof value[1] === 'string' ? value[0] : value;
  if (typeof id !== 'number' || !Number.isSafeInteger(id) || id <= 0) throw new Error(relationDraftInputMessage);
  const matches = (domain ?? []).filter((clause): clause is unknown[] => Array.isArray(clause)
    && clause[0] === policy.targetField && clause[1] === '=');
  if (matches.some(clause => clause.length !== 3 || clause[2] !== id)) throw new Error(relationDraftInputMessage);
  return matches.length ? domain : [...(domain ?? []), [policy.targetField, '=', id]];
}
