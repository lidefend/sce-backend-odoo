import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { ApiError } from '../src/api/client';
import { createRelationQuickCreateRuntime, resolveRelationQuickCreate } from '../src/pages/contractForm/relationQuickCreate';

const schema = JSON.parse(readFileSync('docs/architecture/unified_page_contract_v2/unified_page_contract_v2.schema.json', 'utf8'));
const constants = Object.fromEntries(Object.entries(schema.$defs.relationQuickCreate.properties)
  .flatMap(([name, field]) => field && typeof field === 'object' && 'const' in field ? [[name, field.const]] : []));
const input = { model: 'x.parent', recordId: 7, field: 'target_id', widgetId: 'field.target_id', target: 'x.target' };
const source = { model: input.model, record_id: 7, field: input.field, occurrence_key: 'native/field',
  kind: 'menu', action_id: 3, menu_id: 4 };
const declaration = { ...constants, model: input.target, source, match_field: 'name',
  match: 'exact_then_single_contains', normalization: 'trim_keyword_case_insensitive_literal' };

function storeFor(rule: unknown = declaration, auth = 'edit', relationDraftPolicy?: unknown) {
  return {
    snapshot: { pageInfo: { model: input.model, viewType: 'form' }, layoutContract: { containerTree: [
      { type: 'field', name: input.field, widgetId: 'other.position', fieldInfo: {},
        nativeIdentity: { authoritative: true, occurrenceKey: 'native/other' } },
      { type: 'field', name: input.field, widgetId: input.widgetId, fieldInfo: { relationQuickCreate: rule, relationDraftPolicy },
        nativeIdentity: { authoritative: true, occurrenceKey: source.occurrence_key } },
    ] } },
    widgetStatusById: new Map([[input.widgetId, { auth, visible: true }]]),
  } as unknown as Parameters<typeof resolveRelationQuickCreate>[0];
}

test('binds only the authorized field occurrence and its original source', () => {
  const store = storeFor();
  assert.deepEqual(resolveRelationQuickCreate(store, input), { model: 'x.target', source });
  assert.equal(resolveRelationQuickCreate(store, { ...input, widgetId: 'other.position' }), null);
  assert.equal(resolveRelationQuickCreate(store, { ...input, recordId: 8 }), null);
  assert.equal(resolveRelationQuickCreate(storeFor(declaration, 'read'), input), null);
  assert.equal(resolveRelationQuickCreate(storeFor({ ...declaration, operation: 'create' }), input), null);
  assert.equal(resolveRelationQuickCreate(storeFor({ ...declaration, source: { ...source, menu_id: 0 } }), input), null);
  assert.equal(resolveRelationQuickCreate(storeFor({ ...declaration, source: { ...source, occurrence_key: 'native/other' } }), input), null);
  assert.deepEqual(resolveRelationQuickCreate(storeFor({ ...declaration, match: 'exact_value',
    normalization: 'contract_tax_percentage', source: { ...source, record_id: 0 },
  }), { ...input, recordId: null })?.source.record_id, 0);
});

test('quick creation on a new parent requires an independent declared occurrence', () => {
  const rule = { ...declaration, source: { ...source, record_id: 0 } };
  const create = { ...input, recordId: null };
  const policy = (status: string) => ({ quick_create: {
    parent_field_authority: 'saved_record', accepts_draft_values: false, dependency_status: status,
    dependency_required_code: 'RELATION_DRAFT_CONTEXT_REQUIRED',
  } });
  assert.equal(resolveRelationQuickCreate(storeFor(rule, 'edit', policy('requires_saved_parent')), create), null);
  assert.equal(resolveRelationQuickCreate(storeFor(rule, 'edit', policy('unresolved')), create), null);
  assert.equal(resolveRelationQuickCreate(storeFor(rule, 'edit', policy('independent')), create)?.source.record_id, 0);
  assert.equal(resolveRelationQuickCreate(storeFor(declaration, 'edit', policy('saved_parent')), input)?.source.record_id, 7);
});

test('passes scope and keyword unchanged except surrounding whitespace, then uses the server label', async () => {
  let calls = 0;
  const context = { allowed_company_ids: [5], current_project_id: 17 };
  const execute = createRelationQuickCreateRuntime({
    bind: (field, widgetId) => resolveRelationQuickCreate(storeFor(), { ...input, field, widgetId }),
    capture: () => () => true,
    readScope: () => context,
    request: async value => {
      calls += 1;
      assert.deepEqual(value, { model: 'x.target', source, keyword: '9 %', context });
      return { id: 19, label: '9%', outcome: 'matched' };
    },
  });
  await assert.rejects(execute(input.field, 'other.position', '9 %'), /未授权/);
  assert.deepEqual(await execute(input.field, input.widgetId, ' 9 % '), { id: 19, label: '9%' });
  assert.equal(calls, 1);
});

test('does not retry conflicts, or publish stale or malformed outcomes', async () => {
  const deferred = Promise.withResolvers<{ id: number; label: string; outcome: 'created' }>();
  let context = { current_project_id: 17 };
  let calls = 0;
  const execute = createRelationQuickCreateRuntime({
    bind: (field, widgetId) => resolveRelationQuickCreate(storeFor(), { ...input, field, widgetId }),
    capture: () => () => true,
    readScope: () => context,
    request: async () => {
      calls++;
      if (calls === 1) return deferred.promise;
      if (calls === 2) throw new ApiError('Ambiguous relation', 409, undefined, { reasonCode: 'RELATION_QUICK_CREATE_CONFLICT' });
      return { id: 0, label: 'Unusable', outcome: 'created' };
    },
  });
  const pending = execute(input.field, input.widgetId, 'First');
  await assert.rejects(execute(input.field, input.widgetId, 'Second'), /正在处理/);
  context = { current_project_id: 18 };
  deferred.resolve({ id: 7, label: 'Old scope', outcome: 'created' });
  assert.equal(await pending, null);
  await assert.rejects(execute(input.field, input.widgetId, 'Conflict'), /Ambiguous relation/);
  assert.equal(calls, 2);
  await assert.rejects(execute(input.field, input.widgetId, 'Malformed'), /无法核对/);
});
